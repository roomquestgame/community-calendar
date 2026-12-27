"""Recover a missing venue or address from a matched first-party occurrence."""

from collections import defaultdict
from datetime import date, datetime, time
import json
import re
from time import monotonic
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.venue_calendar_locator import publisher_schedule_links
from roomquest.venue_resolver import json_nodes, structured_address, words

MAX_PAGES = 2
MAX_HTML = 750_000
MIN_REQUEST_BUDGET = 3
CONTEXT_RPC = "community_collector_occurrence_venue_context"


def capture_detail_fetch(fetch, pages):
    """Retain the description reader's already-authorized HTML for this claim only."""
    def read(url, accept, **options):
        page = fetch(url, accept, **options)
        if (options.get('respect_robots') is True and options.get('follow_redirects') is False
                and options.get('allowed_hosts') == (_host(url),) and _host(url)
                and isinstance(page, (str, bytes)) and len(page) <= MAX_HTML
                and len(pages) < MAX_PAGES):
            pages[url] = page
        return page
    return read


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


def _events(soup):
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
    if str(event.get("eventAttendanceMode", "")).rsplit("/", 1)[-1] == "OnlineEventAttendanceMode":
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
    postal = location.get("address")
    address = structured_address(postal, allow_gb=True)
    locality = None
    if isinstance(postal, dict):
        city = postal.get("addressLocality")
        if isinstance(city, str) and re.fullmatch(r"[A-Za-z][A-Za-z .'’\-]{1,99}", city.strip()):
            locality = city.strip()
        country = postal.get("addressCountry")
        if isinstance(country, dict):
            country = country.get("name")
        country = country.strip().upper() if isinstance(country, str) else ""
        gb = country in {"GB", "UK", "UNITED KINGDOM", "GREAT BRITAIN"}
        if address and gb:
            # Preserve the explicit country. UTC iCalendar occurrences cannot
            # rely on their clock or a separate publisher region to prove GB.
            address += ", United Kingdom"
        elif not address and locality and not postal.get("streetAddress"):
            # A matched occurrence can establish identity/locality even when
            # its publisher omits the street. This is research scope only;
            # downstream full-street and precise-geocoding gates still apply.
            if gb:
                from roomquest.forward_geocoder import normalize_gb_postcode
                raw_postcode = postal.get("postalCode")
                postcode = normalize_gb_postcode(raw_postcode) if isinstance(raw_postcode, str) else ""
                if not raw_postcode or postcode:
                    address = ", ".join(part for part in (locality, postcode, "United Kingdom") if part)
            elif country in {"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}:
                from roomquest.ical_venue_address import _STATE_CODES, _STATES
                region = postal.get("addressRegion")
                region = region.strip() if isinstance(region, str) else ""
                code = _STATE_CODES.get(region.casefold(), region.upper())
                raw_zip = postal.get("postalCode")
                if code in _STATES and (not raw_zip or (isinstance(raw_zip, str) and re.fullmatch(r"\d{5}(?:-\d{4})?", raw_zip))):
                    address = f"{locality}, {code}" + (f" {raw_zip}" if raw_zip else "")
    # Do not carry an unsupported or malformed partial locality independently.
    return name.strip(), address, locality if address else None


def candidates(html, identities, url):
    """Keep missing or conflicting matches visible so neither can win by order."""
    from roomquest.ical_venue_address import occurrence_street

    matches = defaultdict(set)
    soup = BeautifulSoup(html[:MAX_HTML], "html.parser")
    events = list(_events(soup))
    for event in events:
        key = _identity(event.get("name"), event.get("startDate"))
        if key not in identities:
            continue
        row = identities[key]
        place = _place(event)
        if (place and row.get("venue_name") and row.get("event_url") == url
                and event.get("url") and str(event["url"]).rstrip("/") != url.rstrip("/")):
            place = None
        if (place and not place[1] and row.get("venue_name") and row.get("event_url") == url
                and words(place[0]) == words(row["venue_name"])):
            narrative = event.get("description")
            if len(events) == 1 and str(event.get("url") or "").rstrip("/") == url.rstrip("/"):
                # Only a unique event with a matching canonical URL can own
                # the publisher's visible event description. Exclude site footers.
                blocks = soup.select('.tribe-events-single-event-description, [itemtype$="Event"] [itemprop="description"]')
                if len(blocks) == 1:
                    narrative = blocks[0].get_text(" ", strip=True)
            found = occurrence_street(place[0], narrative)
            if found:
                place = (place[0], found[0], found[1])
        matches[key].add(place)
    return [(key, place, url) for key, places in matches.items() for place in places]


def _reviewed_schedules(rules):
    for rule in rules[:20]:
        try:
            title = words(rule["event_title"])
            first = date.fromisoformat(rule["first_date"])
            last = date.fromisoformat(rule["last_date"])
            zone = ZoneInfo(rule["timezone"])
            start = time.fromisoformat(rule["local_start"])
            weekday = rule["weekday"]
            name = rule["venue_name"]
            address = rule["venue_address"]
            url = rule["evidence_url"]
        except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
            continue
        if (title and 0 <= (last - first).days <= 120
                and start.tzinfo is None and type(weekday) is int and 0 <= weekday < 7
                and isinstance(name, str) and name.strip()
                and isinstance(address, str) and address.strip() and _host(url)):
            yield (title, first, last, zone, start, weekday, (name, address), url)


def schedule_candidates(rules, identities):
    """Match reviewed weekly evidence to feed occurrences in venue local time."""
    for title, first, last, zone, start, weekday, place, url in _reviewed_schedules(rules):
        for key in identities:
            name, instant = key
            if name != title:
                continue
            local = instant.astimezone(zone)
            if first <= local.date() <= last and local.weekday() == weekday and local.time() == start:
                yield key, place, url


def _apply(row, place, evidence_url, method):
    name, address = place[:2]
    row["venue_name"] = name
    if address:
        row["venue_address"] = address
    if len(place) == 3 and place[2]:
        row["venue_city"] = place[2]
    row["occurrence_venue_evidence"] = {"url": evidence_url, "method": method}


def enrich(source, rows, *, rpc, fetch, deadline, clock=monotonic, prefetched_pages=None):
    """Add venue evidence before staging and leave street/coordinate checks in place."""
    from roomquest.preview_worker import PreviewError, public_source_url

    source_key = source.get("source_key")
    feed_url = source.get("feed_url") or source.get("url")
    if not isinstance(source_key, str) or not _host(feed_url):
        return
    registered_ical = (source.get("kind") == source.get("platform_adapter") == "ical"
                       and re.fullmatch(r"municipal_[0-9a-f]{24}", source_key))
    pending = defaultdict(list)
    for row in rows:
        if (row.get("venue_address") or row.get("lat") is not None or row.get("lng") is not None
                or row.get("attendance_mode") not in (None, "in_person")):
            continue
        if row.get("venue_name") and not (registered_ical and _host(row.get("event_url"))
                and row["event_url"] != feed_url and urlsplit(row["event_url"]).path.strip("/")
                and not re.search(r"\b(?:online|virtual|webinar|zoom|tbd|unknown)\b", row["venue_name"], re.I)):
            continue
        key = _identity(row.get("title"), row.get("starts_at"))
        if key:
            pending[key].append(row)
    # Without a unique normalized identity, two feed entries may be different events.
    pending = {key: matches[0] for key, matches in pending.items() if len(matches) == 1}
    # Reviewed branch addresses need no lookup. Allow discovery only when the
    # existing optional page budget is free of missing-venue work.
    from roomquest.communico_venues import enrich_branches
    enrich_branches(source, rows, fetch=fetch, deadline=deadline, clock=clock, allow_requests=not pending)
    if not pending or clock() + MIN_REQUEST_BUDGET >= deadline:
        return
    publisher_pages = []
    try:
        evidence = rpc(CONTEXT_RPC, {"p_source_key": source_key}, timeout=1)
    except (OSError, PreviewError):
        evidence = []
    schedules = []
    publisher = None
    if isinstance(evidence, dict):
        schedules = evidence.get("schedules") or []
        publisher = evidence.get("verified_publisher_venue")
        evidence = evidence.get("websites")
    if isinstance(evidence, list):
        publisher_pages.extend(u for u in evidence[:MAX_PAGES] if _host(u))
    # Keep the original blank-venue work ahead of optional named-venue details.
    # A named place can only use its own linked occurrence on a publisher host.
    hosts = {_host(feed_url), *(_host(target) for target in publisher_pages)}
    blank = {key: row for key, row in pending.items() if not row.get("venue_name")}
    named = {key: row for key, row in pending.items() if row.get("venue_name")}

    def detail_urls(records):
        return [row["event_url"] for row in records.values()
                if row.get("event_url") != feed_url and _host(row.get("event_url")) in hosts]

    targets = list(dict.fromkeys(detail_urls(blank) + (publisher_pages if blank else [])
                                 + detail_urls(named)))
    matches = defaultdict(dict)
    open_play = defaultdict(dict)
    recurring = defaultdict(dict)
    if isinstance(schedules, list):
        for key, place, url in schedule_candidates(schedules, pending):
            recurring[key].setdefault(place, url)
    for index in range(MAX_PAGES):
        if index >= len(targets):
            break
        url = targets[index]
        if clock() + MIN_REQUEST_BUDGET >= deadline:
            break
        if not public_source_url(url):
            continue
        # The same collection may already have fetched this exact detail URL
        # for description enrichment with identical host and robots protection
        # and redirects disabled. Reuse only that in-memory response, never a
        # stale body or another host; the existing two-page limit is unchanged.
        html = (prefetched_pages or {}).get(url)
        if html is None:
            try:
                html = fetch(url, "text/html,application/xhtml+xml", respect_robots=True,
                             allowed_hosts=(_host(url),), deadline_at=deadline)
            except (OSError, PreviewError):
                continue
        if blank and url in publisher_pages:
            targets.extend(link for link in publisher_schedule_links(html, url)
                           if link not in targets)
        for key, place, evidence_url in candidates(html, pending, url):
            if key in named and named[key].get("event_url") != evidence_url:
                continue
            matches[key].setdefault(place, evidence_url)
        if isinstance(publisher, dict) and url == publisher.get("website"):
            from roomquest.publisher_open_play import open_play_candidates
            for key, place, evidence_url in open_play_candidates(html, url, publisher, source, pending):
                open_play[key].setdefault(place, evidence_url)
    for key, row in pending.items():
        places = matches.get(key)
        if key in blank:
            places = places or recurring.get(key) or open_play.get(key)
        if not places or len(places) != 1 or None in places:
            continue
        place, evidence_url = next(iter(places.items()))
        locality = place[2] if len(place) == 3 else None
        if row.get("venue_city") and locality and words(row["venue_city"]) != words(locality):
            continue
        if key in named:
            name, address = place[:2]
            if not address or words(name) != words(row["venue_name"]):
                continue
            if row.get("venue_city") and not locality:
                continue
            # The ICS supplies the spelling of the venue; the detail supplies the street.
            place = (row["venue_name"], address, locality)
        if key in matches:
            method = "event_jsonld_title_time"
        elif key in recurring:
            method = "reviewed_recurring_schedule"
        else:
            method = "publisher_open_play_schedule"
        _apply(row, place, evidence_url, method)
