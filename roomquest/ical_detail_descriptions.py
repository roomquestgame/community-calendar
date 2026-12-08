"""Reuse a verified public Event narrative on a due, admitted iCalendar collection."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from time import monotonic, time
from urllib.parse import parse_qsl, urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from roomquest.event_description import description, MAX_EVENT_DESCRIPTION_CHARACTERS
from roomquest.publisher_detail_cache import detail_cache

WEEK = 168 * 3600
CACHE_TTL = 4 * WEEK
MAX_PAGES = 2
MAX_OCCURRENCES = 8
MAX_SECONDS = 4
EVIDENCE_BATCH = 64
NAMESPACE = "ical-public-event-description-v1"


def _key(text):
    return " ".join(text.split()).casefold() if isinstance(text, str) else ""


def _candidate(row, feed, host):
    from roomquest.preview_worker import public_source_url
    url = row.get("event_url")
    if not isinstance(url, str) or not public_source_url(url):
        return False
    parsed = urlsplit(url)
    if (parsed.hostname != host or re.search(r"[\s\\]", url) or parsed.fragment
            or parsed.path in ("", "/", urlsplit(feed).path)
            or any(re.search(r"token|secret|signature|password|credential|api[_-]?key|^key$|^auth$",
                             name, re.I) for name, _ in parse_qsl(parsed.query, keep_blank_values=True))
            or row.get("collector_event_content_v1") or row.get("registered_native_content")
            or not all(isinstance(row.get(k), str) and row[k] for k in ("id", "title", "starts_at"))):
        return False
    primary = row.get("description") or ""
    return isinstance(primary, str) and len(primary) <= 200


def _same_start(row, value):
    if not isinstance(value, str):
        return False
    try:
        # Date-only structured events cannot establish the clock time of a timed listing.
        if len(value) == 10:
            return (row.get("all_day") is True and row.get("start_date") == value
                    and date.fromisoformat(value).isoformat() == value)
        supplied = datetime.fromisoformat(value.replace("Z", "+00:00"))
        expected = datetime.fromisoformat(row["starts_at"].replace("Z", "+00:00"))
        return supplied.tzinfo is not None and expected.tzinfo is not None and supplied == expected
    except ValueError:
        return False


def _events(html):
    if not isinstance(html, (str, bytes)) or len(html) > 1_500_000:
        return []
    soup = BeautifulSoup(html, "html.parser")
    events = []
    for script in soup.select('script[type="application/ld+json"]')[:24]:
        try:
            data = json.loads(script.string or "")
        except (ValueError, RecursionError):
            continue
        objects = data if isinstance(data, list) else [data]
        for obj in objects[:128]:
            if not isinstance(obj, dict):
                continue
            graph = obj.get("@graph")
            for item in [obj, *(graph[:128] if isinstance(graph, list) else [])]:
                if not isinstance(item, dict):
                    continue
                context = item.get("@context", obj.get("@context", ""))
                if isinstance(context, dict):
                    context = context.get("@vocab", "")
                schema = context in ("http://schema.org", "https://schema.org", "http://schema.org/", "https://schema.org/")
                kinds = item.get("@type", [])
                for kind in kinds if isinstance(kinds, list) else [kinds]:
                    if not isinstance(kind, str):
                        continue
                    absolute = kind.startswith(("http://schema.org/", "https://schema.org/"))
                    name = kind.rsplit("/", 1)[-1] if absolute else kind
                    if (schema or absolute) and re.fullmatch(r"(?:[A-Z][A-Za-z]*)?Event|Festival|Hackathon|CourseInstance", name):
                        events.append(item)
                        break
                if len(events) >= 256:
                    return events
    return events


def _matched_text(events, row):
    url = row["event_url"]
    matches = []
    for item in events:
        if _key(item.get("name")) != _key(row["title"]) or not _same_start(row, item.get("startDate")):
            continue
        target = item.get("url") or item.get("@id")
        if not isinstance(target, str) or not target.strip() or urldefrag(urljoin(url, target)).url != url:
            continue
        node_id = item.get("@id")
        if isinstance(node_id, str) and node_id.startswith(("http://", "https://")) and urldefrag(node_id).url != url:
            continue
        identifier = item.get("identifier")
        if isinstance(identifier, dict):
            identifier = identifier.get("value")
        if identifier is not None and str(identifier) not in (row["id"].split("__", 1)[0], url):
            continue
        # An explicitly cancelled/postponed record cannot supply a new active occurrence narrative.
        status = item.get("eventStatus")
        if status and (not isinstance(status, str) or status.rsplit("/", 1)[-1] not in ("EventScheduled", "EventRescheduled")):
            continue
        if "description" in item:
            value = item["description"]
            if value is None or isinstance(value, str):
                matches.append(description(value))
    return matches[0] if len(set(matches)) == 1 else None


def _apply(row, text):
    primary = row.get("description") or ""
    if not text or _key(text) in (_key(primary), _key(row["title"])):
        return
    if not primary or _key(primary) in _key(text) or _key(primary) == _key(row["title"]):
        row["description"] = text
    elif len(text) > len(primary) and _key(text) not in _key(primary):
        row["description"] = (primary + "\n\n" + text)[:MAX_EVENT_DESCRIPTION_CHARACTERS]
    else:
        return
    row["ical_detail_description_v1"] = {"source_text": primary}


def _identity(row, source_text):
    def instant(value):
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise ValueError("missing_occurrence_timezone")
        return dt.astimezone(timezone.utc).isoformat()

    parts = [row["id"], row["event_url"], row["title"], instant(row["starts_at"]), source_text,
             instant(row["ends_at"]) if row.get("ends_at") else None, row.get("venue_name")]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _previous(response, offset, *, metadata_only=False):
    from roomquest.preview_worker import PreviewError
    if not isinstance(response, dict) or type(response.get("truncated")) is not bool:
        raise PreviewError("ical_detail_evidence_incomplete")
    events = response.get("events")
    if not isinstance(events, list) or len(events) > EVIDENCE_BATCH:
        raise PreviewError("ical_detail_evidence_incomplete")
    next_offset = response.get("next_offset")
    if response["truncated"]:
        if not events or type(next_offset) is not int or next_offset != offset + len(events):
            raise PreviewError("ical_detail_evidence_incomplete")
    elif next_offset is not None:
        raise PreviewError("ical_detail_evidence_incomplete")
    by_key = {}
    for event in events:
        if (not isinstance(event, dict) or not all(isinstance(event.get(k), str) for k in
                ("id", "starts_at", "event_url", "title", "source_text"))
                or (not metadata_only and (not isinstance(event.get("description"), str)
                    or not 0 < len(event["description"]) <= MAX_EVENT_DESCRIPTION_CHARACTERS))
                or len(event["source_text"]) > 200):
            raise PreviewError("ical_detail_evidence_invalid")
        try:
            key = _identity(event, event["source_text"])
        except ValueError:
            raise PreviewError("ical_detail_evidence_invalid") from None
        if key in by_key:
            raise PreviewError("ical_detail_evidence_invalid")
        by_key[key] = None if metadata_only else event["description"]
    return by_key, next_offset


def enrich(source, rows, fetch, deadline, *, read_evidence):
    from roomquest.preview_worker import PreviewError, _robots_request_path, public_source_url, robots_allowed
    if (source.get("ical_detail_recovery_enabled") is not True or source.get("ical_content_reuse_enabled") is not True
            or source.get("ical_detail_enrichment_enabled") is not True
            or source.get("kind") != "ical" or source.get("platform_adapter") != "ical"):
        return
    feed = source.get("feed_url")
    if not isinstance(feed, str) or not public_source_url(feed):
        return
    parsed = urlsplit(feed)
    host = parsed.hostname
    if (host.endswith(".libnet.info") or host in ("events.thelibrarydistrict.org", "www.meetup.com")
            or parsed.path.casefold() == "/common/modules/icalendar/icalendar.aspx"):
        return
    groups = defaultdict(list)
    for row in rows:
        if _candidate(row, feed, host):
            try:
                key = _identity(row, row.get("description") or "")
            except ValueError:
                continue
            groups[row["event_url"]].append((key, row))
    if not groups:
        return
    evidence_exists = (source.get("incremental_snapshot") or {}).get("ical_detail_evidence_exists")
    if len(groups) > MAX_PAGES or sum(map(len, groups.values())) > MAX_OCCURRENCES:
        if evidence_exists is False:
            return
        # Sparse source index, with no narrative bodies. Do not request every new
        # occurrence in a large calendar merely to learn which ones have evidence.
        prior = set()
        offset = 0
        while True:
            response = read_evidence(None, offset, metadata_only=True)
            known, more = _previous(response, offset, metadata_only=True)
            prior.update(known)
            if more is None:
                break
            offset = more
        groups = {url: [(k, row) for k, row in members if k in prior] for url, members in groups.items()}
        groups = {url: members for url, members in groups.items() if members}
        if not groups:
            return

    candidates = sorted({(row["id"], row["starts_at"]) for members in groups.values() for _, row in members})
    previous = None
    def accepted():
        nonlocal previous
        if previous is not None:
            return previous
        previous = {}
        if evidence_exists is False:
            return previous
        for index in range(0, len(candidates), EVIDENCE_BATCH):
            keys = [{"id": uid, "starts_at": start} for uid, start in candidates[index:index + EVIDENCE_BATCH]]
            offset = 0
            while offset < len(keys):
                known, more = _previous(read_evidence(keys, offset), offset)
                previous.update(known)
                if more is None:
                    break
                if more >= len(keys):
                    raise PreviewError("ical_detail_evidence_incomplete")
                offset = more
        return previous

    if len(groups) > MAX_PAGES:
        # Previously small eligible groups can span more URLs after several weeks.
        # Keep accepted bodies, without issuing more than two new publisher requests.
        prior = accepted()
        urls = sorted(groups)
        cursor = (int(time()) // WEEK * MAX_PAGES) % len(urls)
        due = {urls[(cursor + index) % len(urls)] for index in range(MAX_PAGES)}
        for url in urls:
            if url not in due:
                for key, row in groups.pop(url):
                    _apply(row, prior.get(key, ""))
    stop = min(deadline if deadline is not None else float("inf"), monotonic() + MAX_SECONDS)
    now = int(time())
    saved = detail_cache(NAMESPACE, feed)
    saved = saved if isinstance(saved, dict) else {}
    checked = {}
    def restore(members):
        # The source's current grant and the accepted-row join above attest to
        # the same feed text, UID, title, start and permalink. A new/changed
        # occurrence proceeds on its own feed text when detail is unavailable.
        prior = accepted()
        for key, row in members:
            _apply(row, prior.get(key, ""))

    for url, members in groups.items():
        known = {}
        for key, row in members:
            entry = saved.get(key)
            if (isinstance(entry, list) and len(entry) == 2 and type(entry[0]) is int and 0 <= now - entry[0] < WEEK
                    and isinstance(entry[1], str) and len(entry[1]) <= MAX_EVENT_DESCRIPTION_CHARACTERS):
                known[key] = entry
        if len(known) == len(members):
            # Negative checks incur no publisher access. A positive cache entry
            # is reused only while robots still permits the actual permalink.
            if any(e[1] for e in known.values()):
                try:
                    permitted = robots_allowed(parsed.netloc, _robots_request_path(url), deadline_at=stop)
                except PreviewError:
                    restore(members)
                    continue
                if not permitted:
                    checked.update({key: [now, ""] for key, _ in members})
                    continue
            for key, row in members:
                _apply(row, known[key][1])
            continue
        if monotonic() + 0.5 >= stop:
            restore(members)
            continue
        try:
            page = fetch(url, "text/html", respect_robots=True, allowed_hosts=(host,),
                         follow_redirects=False, deadline_at=stop)
            items = _events(page)
            removed = False
        except PreviewError as exc:
            if str(exc) in ("publisher_http_404", "publisher_http_410", "robots_denied"):
                items = []
                removed = True
            else:
                restore(members)
                continue
        for key, row in members:
            text = "" if removed else _matched_text(items, row)
            if text is None:
                previous_text = accepted().get(key)
                if previous_text:
                    _apply(row, previous_text)
                    continue
                text = ""
            checked[key] = [now, text]
            _apply(row, text)
    if checked:
        # Retain recent entries from this feed without growing the cache past its transport limit.
        kept = {}
        size = 0
        for key, entry in list(checked.items()) + list(saved.items()):
            if (key in kept or not isinstance(entry, list) or len(entry) != 2 or type(entry[0]) is not int
                    or not 0 <= now - entry[0] < CACHE_TTL or not isinstance(entry[1], str)):
                continue
            size += len(json.dumps([key, entry]).encode())
            if size > 850_000:
                break
            kept[key] = entry
        detail_cache(NAMESPACE, feed, kept, ttl=CACHE_TTL)
