"""BiblioCommons' publisher-rendered pager and exact UTC schedule evidence.

No network requests or inferred timezone/location. The ordinary HTML worker owns
robots, pacing, checkpoint replay, detail fetching and staging.
"""
from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import re
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HOST = re.compile(r"([a-z0-9][a-z0-9-]*)[.]bibliocommons[.]com")
EVENT_ID = re.compile(r"[a-f0-9]{24}")
LOCAL = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?")
UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
MAX_PAGES = 8


def supports_feed_url(url):
    """Exact public BiblioCommons index; no filters or alternative origins."""
    if not isinstance(url, str):
        return False
    try:
        p = urlsplit(url)
        return (p.scheme == 'https' and bool(HOST.fullmatch(p.hostname or ''))
                and p.netloc == p.hostname and p.path == '/v2/events'
                and not p.query and not p.fragment)
    except ValueError:
        return False


def compact_capture(url, payload):
    """Keep the exact SSR parser contract after ordinary traversal.

    All selected event, branch, pager and application identity fields remain
    intact, as does every byte outside this one JSON script. The checkpoint hashes the
    retained replay; inert attributes also record the original decoded body
    digest and size. The transport layer separately owns wire-byte receipts.
    No size bound, request bound, fetch, or source permission changes here.
    """
    if not isinstance(payload, str) or len(payload.encode('utf-8')) > 3_000_000:
        return payload
    parts = urlsplit(url)
    if not HOST.fullmatch(parts.hostname or '') or not re.fullmatch(
            r'/v2/events(?:/[a-f0-9]{24})?/?', parts.path):
        return payload
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(payload, 'html.parser')
    state = _state(soup, url)
    if state is None or not {'localization', 'templates'}.intersection(state):
        return payload
    # These keys are application text dictionaries and UI templates, never
    # events or branch facts. Unknown shapes stay on the unchanged size guard.
    if any(not isinstance(state[k], dict) for k in ('localization', 'templates') if k in state):
        return payload
    script = soup.select_one('script[type="application/json"][data-iso-key="_0"]')
    raw = script.string
    if not isinstance(raw, str) or payload.count(raw) != 1:
        return payload
    # The parser consumes these exact publisher facts. Account/catalog UI,
    # translations and templates repeat on every detail and are not event
    # evidence. Keep complete selected event/search/location objects, not a
    # regenerated event or inferred venue. JSON-LD and rendered HTML are exact.
    try:
        kept = {
            'app': {'apiGatewayURL': state['app']['apiGatewayURL']},
            'analytics': {'siteDataLayer': {k: state['analytics']['siteDataLayer'][k]
                                          for k in ('bc.domain', 'bc.libraryId')}},
            'library': {'id': state['library']['id']},
            'events': {k: state['events'][k] for k in ('eventsSearch', 'eventsDetails') if k in state['events']},
            'entities': {'locations': state.get('entities', {}).get('locations', {})},
        }
    except (KeyError, TypeError):
        return payload
    replacement = json.dumps(kept, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    # Preserve the original markup instead of serializing the full soup.
    start = payload.index(raw)
    before = payload[:start]
    tag_start = before.rfind('<script')
    if tag_start < 0 or not before.endswith('>'):
        return payload
    if 'data-eq-original-' in before[tag_start:]:
        return payload
    original = payload.encode('utf-8')
    provenance = (' data-eq-original-sha256="' + sha256(original).hexdigest()
                  + '" data-eq-original-bytes="' + str(len(original)) + '"')
    result = before[:-1] + provenance + '>' + replacement + payload[start + len(raw):]
    return result if len(result.encode('utf-8')) < len(original) else payload


def _fail(reason):
    raise ValueError("bibliocommons_" + reason)


def _state(soup, url):
    parts = urlsplit(url)
    match = HOST.fullmatch(parts.hostname or "")
    if (not match or parts.scheme != "https" or parts.port or parts.username
            or parts.password or parts.fragment):
        return None
    blocks = soup.select('script[type="application/json"][data-iso-key="_0"]')
    if len(blocks) != 1:
        return None
    try:
        state = json.loads(blocks[0].string or "")
        if (state["app"]["apiGatewayURL"].rstrip("/") != "https://gateway.bibliocommons.com/v2"
                or state["analytics"]["siteDataLayer"]["bc.domain"] != match[1]
                or state["analytics"]["siteDataLayer"]["bc.libraryId"] != state["library"]["id"]):
            _fail("state_identity")
        return state
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("bibliocommons_"):
            raise
        _fail("state_invalid")


def pagination(soup, url, collection_url, previous_pages):
    """Read duplicated desktop/mobile pager only with matching typed SSR state."""
    if urlsplit(url).path.rstrip("/") != "/v2/events":
        return None
    state = _state(soup, url)
    if state is None:
        return None
    try:
        search = state["events"]["eventsSearch"]
        pager = search["pagination"]
        current, pages, count, limit = (pager[k] for k in ("page", "pages", "count", "limit"))
        if (search.get("isFetching") is not False
                or any(type(v) is not int for v in (current, pages, count, limit))
                or not 1 <= pages <= MAX_PAGES or not 1 <= current <= pages
                or not 1 <= limit <= 100 or count <= 0
                or pages != (count + limit - 1) // limit
                or current != len(previous_pages) + 1
                or search.get("query") != {"page": current}):
            _fail("pagination_invalid")
        base, requested = urlsplit(collection_url or ""), urlsplit(url)
        if (base.scheme != requested.scheme or base.netloc != requested.netloc
                or base.path.rstrip("/") != "/v2/events" or base.query
                or parse_qsl(requested.query) != ([] if current == 1 else [("page", str(current))])):
            _fail("pagination_scope")
        results = search["results"]
        if (not isinstance(results, list) or len(results) != min(limit, count - (current - 1) * limit)
                or len(set(results)) != len(results)
                or any(not isinstance(item, str) or not EVENT_ID.fullmatch(item) for item in results)):
            _fail("pagination_inventory")
        links = {n.get("href") for n in soup.select('a[href]')}
        if any(f"{base.scheme}://{base.netloc}/v2/events/{identity}" not in links for identity in results):
            _fail("pagination_inventory")
        visible = soup.select('nav.cp-pagination [aria-current="page"] .pagination__page-number--desktop')
        if not visible or any(n.get_text(strip=True) != str(current) for n in visible):
            _fail("pagination_identity")
        required = {f"{collection_url}?page={page}" for page in range(2, pages + 1)}
        next_page = f"{collection_url}?page={current + 1}" if current < pages else None
        if next_page and next_page not in links:
            _fail("pagination_next_missing")
        # Every next/last page control must remain inside this exact scope.
        for n in soup.select('nav.cp-pagination a[data-page][href]'):
            number = n.get("data-page")
            if not isinstance(number, str) or not number.isdigit() or not 1 <= int(number) <= pages:
                _fail("pagination_scope")
            expected = f"{collection_url}?page={int(number)}"
            if n["href"] != expected:
                _fail("pagination_scope")
        return next_page, required
    except (KeyError, TypeError, AttributeError):
        _fail("pagination_invalid")


def detail_candidates(soup, url, candidates):
    """Corroborate naive JSON-LD against the exact same detail's UTC index."""
    state = _state(soup, url)
    if state is None:
        return None
    parts = urlsplit(url)
    match = re.fullmatch(r"/v2/events/([a-f0-9]{24})", parts.path)
    if not match or parts.query or len(candidates) != 1:
        return None
    original = candidates[0]
    if not isinstance(original, dict) or not LOCAL.fullmatch(str(original.get("startDate", ""))):
        return None
    try:
        identity = match[1]
        details = state["events"]["eventsDetails"]
        event = details["event"]
        definition = event["definition"]
        if (details.get("isFetching") is not False or details.get("id") != identity
                or event["registrationWindow"]["id"] != identity
                or event["registrationWindow"]["libraryId"] != HOST.fullmatch(parts.hostname)[1]
                or original.get("@id") != identity or original.get("url") != url
                or definition.get("title") != original.get("name")
                or definition.get("start") != original.get("startDate")
                or definition.get("end") != original.get("endDate")
                or definition.get("nonBranchLocationId")):
            _fail("detail_identity")
        location = state["entities"]["locations"][definition["branchLocationId"]]
        address = location["address"]
        schema_location = original["location"]
        schema_address = schema_location["address"]
        norm = lambda value: " ".join(str(value or "").split()).casefold()
        expected = {"streetAddress": f"{address['number']} {address['street']}",
                    "addressLocality": address["city"], "addressRegion": address["state"],
                    "postalCode": address["zip"], "addressCountry": address["country"]}
        if (not all(expected.values()) or schema_location.get("name") != location["name"]
                or any(norm(schema_address.get(k)) != norm(v) for k, v in expected.items())):
            _fail("detail_venue_conflict")
        zone = ZoneInfo(location["mapLocation"]["timeZone"])
        result = deepcopy(original)
        for field, index, local in (("startDate", "indexStart", "start"), ("endDate", "indexEnd", "end")):
            raw = event.get(index)
            if not isinstance(raw, str) or not UTC.fullmatch(raw):
                _fail("detail_clock_missing")
            moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            naive = datetime.fromisoformat(definition[local])
            if naive.tzinfo is not None or moment.astimezone(zone).replace(tzinfo=None) != naive:
                _fail("detail_clock_conflict")
            result[field] = raw
        cancelled = definition.get("isCancelled")
        if type(cancelled) is not bool or (cancelled != (original.get("eventStatus") == "https://schema.org/EventCancelled")):
            _fail("detail_status_conflict")
        if datetime.fromisoformat(result["endDate"].replace("Z", "+00:00")) <= datetime.fromisoformat(result["startDate"].replace("Z", "+00:00")):
            _fail("detail_clock_conflict")
        return [result]
    except (KeyError, TypeError, AttributeError, ZoneInfoNotFoundError):
        _fail("detail_state_invalid")

