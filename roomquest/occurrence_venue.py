"""Recover a blank venue from a uniquely matched, first-party occurrence."""

from collections import defaultdict
from datetime import datetime
import json
from time import monotonic
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from roomquest.venue_calendar_locator import publisher_schedule_links
from roomquest.venue_resolver import json_nodes, structured_address, words

MAX_PAGES = 2
MAX_HTML = 750_000
MIN_REQUEST_BUDGET = 3
CONTEXT_RPC = "community_collector_occurrence_venue_context"


def _instant(value):
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        return None
    return result if result.utcoffset() is not None else None


def _identity(title, start):
    name = words(title) if isinstance(title, str) else ""
    instant = _instant(start)
    return (name, instant) if name and instant is not None else None


def _host(url):
    if not isinstance(url, str) or len(url) > 2048:
        return None
    try:
        parts = urlsplit(url)
        if (parts.scheme == "https" and parts.hostname and not parts.username
                and not parts.password and parts.port in (None, 443)):
            return parts.hostname
    except ValueError:
        pass
    return None


def _events(html):
    soup = BeautifulSoup(html[:MAX_HTML], "html.parser")
    for script in soup.select('script[type="application/ld+json"]', limit=30):
        try:
            nodes = json_nodes(json.loads(script.string or script.get_text()))
            for node in nodes:
                types = node.get("@type", [])
                types = types if isinstance(types, list) else [types]
                if any(isinstance(kind, str) and kind.rsplit("/", 1)[-1].endswith("Event")
                       for kind in types):
                    yield node
        except (ValueError, TypeError, RecursionError):
            continue


def _place(event):
    status = event.get("eventStatus")
    if status and str(status).rsplit("/", 1)[-1] not in {"EventScheduled", "EventRescheduled"}:
        return None
    location = event.get("location")
    if not isinstance(location, dict):
        return None
    kind = location.get("@type")
    if kind != "Place" and kind != "https://schema.org/Place":
        return None
    name = location.get("name")
    if not isinstance(name, str) or not 3 <= len(name.strip()) <= 160:
        return None
    address = structured_address(location.get("address"), allow_gb=True)
    return name.strip(), address


def candidates(html, identities, url):
    """Keep missing or conflicting matches visible so neither can win by order."""
    matches = defaultdict(set)
    for event in _events(html):
        key = _identity(event.get("name"), event.get("startDate"))
        if key in identities:
            matches[key].add(_place(event))
    return [(key, place, url) for key, places in matches.items() for place in places]


def enrich(source, rows, *, rpc, fetch, deadline, clock=monotonic):
    """Add venue evidence before staging and leave street/coordinate checks in place."""
    from roomquest.preview_worker import PreviewError, public_source_url

    pending = defaultdict(list)
    for row in rows:
        if (row.get("venue_name") or row.get("venue_address") or row.get("lat") is not None
                or row.get("lng") is not None):
            continue
        key = _identity(row.get("title"), row.get("starts_at"))
        if key:
            pending[key].append(row)
    # Without a unique normalized identity, two feed entries may be different events.
    pending = {key: matches[0] for key, matches in pending.items() if len(matches) == 1}
    if not pending or clock() + MIN_REQUEST_BUDGET >= deadline:
        return
    source_key = source.get("source_key")
    feed_url = source.get("feed_url") or source.get("url")
    if not isinstance(source_key, str) or not _host(feed_url):
        return

    publisher_pages = []
    try:
        evidence = rpc(CONTEXT_RPC, {"p_source_key": source_key}, timeout=1)
    except (OSError, PreviewError):
        evidence = []
    if isinstance(evidence, list):
        publisher_pages.extend(u for u in evidence[:MAX_PAGES] if _host(u))
    # Non-hosted feeds can also point at an exact event on their own domain.
    hosts = {_host(feed_url), *(_host(target) for target in publisher_pages)}
    event_urls = [row.get("event_url") for row in pending.values()]
    urls = [url for url in event_urls if url != feed_url and _host(url) in hosts
            and _host(url) is not None]
    targets = list(dict.fromkeys(urls + publisher_pages))
    matches = defaultdict(dict)
    for index in range(MAX_PAGES):
        if index >= len(targets):
            break
        url = targets[index]
        if clock() + MIN_REQUEST_BUDGET >= deadline:
            break
        if not public_source_url(url):
            continue
        try:
            html = fetch(url, "text/html,application/xhtml+xml", respect_robots=True,
                         allowed_hosts=(_host(url),), deadline_at=deadline)
        except (OSError, PreviewError):
            continue
        if url in publisher_pages:
            targets.extend(link for link in publisher_schedule_links(html, url)
                           if link not in targets)
        for key, place, evidence_url in candidates(html, pending, url):
            matches[key].setdefault(place, evidence_url)
    for key, places in matches.items():
        if len(places) != 1 or None in places:
            continue
        (name, address), evidence_url = next(iter(places.items()))
        row = pending[key]
        row["venue_name"] = name
        if address:
            row["venue_address"] = address
        details = row.get("publisher_details")
        row["publisher_details"] = {
            **(details if isinstance(details, dict) else {}),
            "occurrence_venue_evidence": {"url": evidence_url, "method": "event_jsonld_title_time"},
        }
