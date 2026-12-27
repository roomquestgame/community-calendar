"""Resolve publisher venue identities to evidenced addresses before geocoding.

No search-provider subscription or new geocoding provider. Only server-claimed
publisher/event URLs and explicitly verified venue pages are fetched. A durable
source-scoped cache links future occurrences to the same verified address.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from time import monotonic
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import requests

from roomquest.preview_worker import (
    PreviewError, public_source_url, validate_public_dns, supabase_rpc,
    fetch_publisher,
)

RPC = "community_collector_venues"
MAX_BODY = 750_000
MAX_PAGES = 2
TIMEOUT = 5
STREET = r"\d{1,6}[A-Za-z]?\s+[^,\n]{2,100}?"
ADDRESS = re.compile(
    r"(?P<street>" + STREET + r"(?:Street|St\.?|Road|Rd\.?|Avenue|Ave\.?|Boulevard|Blvd\.?|"
    r"Drive|Dr\.?|Lane|Ln\.?|Court|Ct\.?|Way|Parkway|Pkwy\.?|Place|Pl\.?|"
    r"Circle|Cir\.?|Highway|Hwy\.?|Terrace|Ter\.?))\s*(?:,|[-–—])?\s*"
    r"(?P<city>[A-Za-z][A-Za-z .'-]{1,59}),\s*(?P<state>[A-Z]{2})"
    r"(?P<zip>\s+\d{5}(?:-\d{4})?)?\b", re.I)


def words(value) -> str:
    return re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize(
        "NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()).strip()


def calendar_building_name(value: str) -> str | None:
    """A generic room followed by a named library explicitly binds its building."""
    if not isinstance(value, str) or value.count(',') != 1:
        return None
    room, building = (words(part) for part in value.split(',', 1))
    room_words = {'main', 'library', 'meeting', 'conference', 'community', 'room',
                  'auditorium', 'hall', 'the', 'at', 'in', 'history', 'study',
                  'reading', 'computer', 'training', 'makerspace', 'commons'}
    # A room can carry its own library's name (Example History Room), but
    # another branch/building name must never become that library's address.
    room_words |= set(building.split()) - {'public', 'community', 'library'}
    if (not room or not set(room.split()) <= room_words
            or not set(room.split()) & {'room', 'auditorium', 'hall', 'makerspace', 'commons'}
            or not building.endswith(' library') or len(building) > 100
            or not set(building.split()) - {'the', 'public', 'community', 'library'}):
        return None
    return building


def calendar_physical_building(value: str) -> str | None:
    """Preserve an explicit physical host ahead of an administrative campus."""
    if not isinstance(value, str) or value.count(',') != 1:
        return None
    place, campus = (words(part) for part in value.split(',', 1))
    if not campus.endswith(' library'):
        return None
    # 'Room at X, Y Library' explicitly names X as the physical host.
    match = re.fullmatch(r'[a-z ]+ room at (.+)', place)
    building = match[1] if match else place
    if (not re.fullmatch(r'.+ (?:building|complex|center|centre)', building)
            or len(building) > 100
            or not set(building.split()) - {'the', 'community', 'building', 'complex', 'center', 'centre'}):
        return None
    return re.sub(r'\brec\b', 'recreation', building)


def venue_matches(expected: str, actual: str) -> bool:
    """A room suffix may be dropped; a generic room or campus never identifies a venue."""
    building = calendar_building_name(expected)
    if building and venue_matches(building, actual):
        return True
    physical = calendar_physical_building(expected)
    if physical:
        return words(actual) in (physical, words(expected))
    a, b = words(expected).replace('free public library', 'public library'), words(actual).replace('free public library', 'public library')
    generic = {"meeting", "room", "floor", "hall", "building", "campus", "library",
               "center", "centre", "community", "the", "at", "and", "of", "public"}
    ta, tb = a.split(), b.split()
    if not a or not b or not (set(ta) - generic) or not (set(tb) - generic):
        return False
    if 'library' in ta and 'library' not in tb:
        return False
    return a == b or (len(tb) >= 2 and " " + b + " " in " " + a + " ") or (
        len(ta) >= 2 and " " + a + " " in " " + b + " ") or (
        len((set(ta) & set(tb)) - generic) >= 2
        and len((set(ta) & set(tb)) - generic) >= min(len(set(ta) - generic), len(set(tb) - generic)))


def structured_address(value, *, allow_gb=False) -> str | None:
    if not isinstance(value, dict):
        return None
    street, city, state = (str(value.get(k) or "").strip() for k in
                           ("streetAddress", "addressLocality", "addressRegion"))
    country = value.get("addressCountry", "US")
    if isinstance(country, dict):
        country = country.get("name", "")
    if allow_gb and str(country).upper() in {'GB', 'UK', 'UNITED KINGDOM', 'GREAT BRITAIN'}:
        from roomquest.forward_geocoder import normalize_gb_postcode, gb_address_part
        postcode = normalize_gb_postcode(str(value.get('postalCode') or ''))
        street, city = gb_address_part(street, street=True), gb_address_part(city)
        if street and city and postcode:
            return ','.join((street, city, postcode))
        return None
    if str(country).upper() not in {"US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"}:
        return None
    if not re.match(r"^\d{1,6}[A-Za-z]?\s+", street) or not city or not state:
        return None
    if any(x in (street + city).lower() for x in ("https://", "p.o. box", "virtual", "zoom")):
        return None
    postcode = str(value.get("postalCode") or "").strip()
    return ", ".join(x for x in (street, city, state, postcode) if x)[:400]


def json_nodes(value):
    if isinstance(value, dict):
        yield value
        for key in ("@graph", "itemListElement", "item", "mainEntity"):
            yield from json_nodes(value.get(key))
    elif isinstance(value, list):
        for item in value[:100]:
            yield from json_nodes(item)


def gb_contact_addresses(soup, expected):
    """Read one short semantic address block, never a publisher-wide default."""
    from roomquest.forward_geocoder import normalize_gb_postcode, gb_address_part
    found = set()
    pattern = re.compile(
        r"^([A-Za-z0-9' .–&-]{3,100}?),\s*([A-Za-z' .-]{2,80}?)\s*,?\s+"
        r"([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})(?:,\s*(?:UK|GB|United Kingdom))?$", re.I)
    for tag in soup.select('address,p,h2,h3')[:150]:
        block = BeautifulSoup(str(tag), 'html.parser')
        for br in block.select('br'):
            br.replace_with(', ')
        text = re.sub(r'\s+', ' ', block.get_text(' ', strip=True)).strip()
        # A semantic address can begin with its own explicit place identity.
        # Remove only that matched component, never an arbitrary organization.
        first, separator, rest = text.partition(',')
        if separator and venue_matches(expected, first):
            text = rest.strip()
        if len(text) > 220:
            continue
        match = pattern.fullmatch(text)
        if not match:
            continue
        street, town, postcode = (value.strip() for value in match.groups())
        if not re.search(r'\b(?:street|st|road|rd|lane|ln|avenue|ave|square|hill|way|gardens|place|terrace)\.?$', street, re.I):
            continue
        street, town = gb_address_part(street, street=True), gb_address_part(town)
        postcode = normalize_gb_postcode(postcode)
        if street and town and postcode:
            found.add(','.join((street, town, postcode)))
    return sorted(found)


def publisher_initialism_address(soup, url, claim):
    """Resolve a venue's own short name only on its first-party, single-site homepage."""
    short = (claim.get("venue_name") or "").strip()
    full = words(claim.get("publisher_name"))
    if (claim.get("provider") or not re.fullmatch(r"[A-Z]{3,8}", short) or not full
            or short.lower() != "".join(word[0] for word in full.split())
            or not re.search(r"\b(church|temple|mosque|synagogue|library|museum|theater|theatre|brewery|gallery|country club|concert hall|arts center)$", full)
            or url.rstrip("/") != (claim.get("publisher_url") or "").rstrip("/")
            or urlparse(url).path not in ("", "/") or urlparse(url).query
            or urlparse(url).hostname != urlparse(claim.get("event_url") or "").hostname):
        return None
    if not any(words(tag.get_text(" ", strip=True)) == full for tag in soup.select("h1,title")):
        return None
    # An initialism generated from our registration is only a candidate. The
    # publisher must actually use it on the page and identify a single location.
    if not re.search(rf"\b{short}\b", soup.get_text(" ", strip=True)):
        return None
    labels = [words(t.get_text(" ", strip=True)) for t in soup.select("h1,h2,h3,h4,a")]
    if any(re.fullmatch(r"(?:our |all |find (?:a |our )?)?(?:locations|campuses|branches)", label)
           for label in labels):
        return None
    headings = [h for h in soup.select("h2,h3,h4")
                if words(h.get_text(" ", strip=True)) in ("location", "our location", "street address")]
    if len(headings) != 1:
        return None
    block = headings[0].find_next_sibling()
    if block is None:
        return None
    parts = [s.strip() for s in block.stripped_strings
             if words(s) not in ("view on google maps", "get directions", "map", "directions")]
    from roomquest.ical_venue_address import complete_us_street
    return complete_us_street(", ".join(parts))


def extract_candidates(html: str, url: str, claim: dict) -> list[dict]:
    """Require matched place identity or the exact claimed event's location metadata."""
    if claim.get('provider') == 'event_discovery':
        from roomquest.event_calendar_export import evidence
        answer = evidence(html, url, claim.get('location_identity'))
        return [answer] if answer else []
    soup = BeautifulSoup(html, "html.parser")
    # Global publisher contact information is not event/venue evidence.
    # Strip chrome before *any* extractor (including microdata and JSON-LD
    # embedded in the footer), not only the room-name/plain-text branch.
    for tag in reversed(soup.select('footer,[role="contentinfo"],nav,[role="navigation"]')):
        tag.decompose()
    candidates = []
    expected = claim["venue_name"]
    from roomquest.sharepoint_library_context import address as sharepoint_address
    native_address = sharepoint_address(soup, url, claim)
    if native_address:
        candidates.append({'address': native_address, 'evidence_url': url,
                           'evidence_name': expected, 'method': 'venue_contact'})
    from roomquest.ical_venue_address import complete_us_street
    # A named directory card binds its own street, even when the page header
    # and global contact block describe the directory's administrative office.
    for block in soup.select('.card-content')[:40]:
        headings = block.select('h1,h2,h3,h4')
        if len(headings) != 1 or words(headings[0].get_text(' ', strip=True)) != words(expected):
            continue
        for link in block.select('a[title]')[:20]:
            label = words(link.get('title'))
            if label not in {'map of ' + words(expected), 'link to google map to ' + words(expected)}:
                continue
            address = complete_us_street(', '.join(link.stripped_strings))
            if address:
                candidates.append({'address': address, 'evidence_url': url,
                                   'evidence_name': expected, 'method': 'venue_contact'})
    # Municipal contact cards bind a displayed place name to its address.
    # Read that card, rather than another department's global footer.
    for block in soup.select('.info')[:30]:
        names = block.select('.title,.contactname')
        addresses = block.select('.contactAddress')
        if (not names or len(addresses) != 1
                or any(not venue_matches(expected, name.get_text(' ', strip=True)) for name in names)):
            continue
        address = complete_us_street(', '.join(part.strip(' ,') for part in addresses[0].stripped_strings))
        if address:
            candidates.append({'address': address, 'evidence_url': url,
                               'evidence_name': expected, 'method': 'venue_contact'})
    # A directory's physical-address fieldset is an explicit venue record,
    # unlike its site footer or an unrelated office's contact information.
    for main in soup.select('main')[:1]:
        headings = [h for h in main.select('h1,h2')
                    if venue_matches(expected, h.get_text(' ', strip=True))]
        records = main.select('article.node--type-library-directory')
        if len(headings) != 1 or len(records) != 1:
            continue
        for block in records[0].select('fieldset')[:12]:
            legend = block.find('legend')
            if legend is None or words(legend.get_text(' ', strip=True)) != 'physical address':
                continue
            fields = {}
            for prop, suffix in [('streetAddress', 'physical-address'), ('addressLocality', 'city'),
                                 ('addressRegion', 'state'), ('postalCode', 'zip')]:
                nodes = block.select('.field--name-field-' + suffix)
                if len(nodes) != 1:
                    break
                fields[prop] = nodes[0].get_text(' ', strip=True)
            if len(fields) == 4:
                address = structured_address(fields)
                if address:
                    candidates.append({'address': address, 'evidence_url': url,
                                       'evidence_name': expected, 'method': 'venue_contact'})
    initialism_address = publisher_initialism_address(soup, url, claim)
    if initialism_address:
        candidates.append({"address": initialism_address, "evidence_url": url,
                           "evidence_name": expected, "method": "venue_contact"})
    spektrix = (claim.get('provider') == 'spektrix'
                or (claim.get('research_scope') or {}).get('country') == 'GB')

    def add(place, method, event_match=False):
        if not isinstance(place, dict):
            return
        name = str(place.get("name") or "").strip()
        if not event_match and not venue_matches(expected, name):
            return
        address = structured_address(place.get("address"), allow_gb=spektrix)
        if address:
            candidates.append({"address": address, "evidence_url": url,
                               "evidence_name": expected if calendar_building_name(expected) else name or expected,
                               "method": method,
                               **({'country_code': 'GB'} if spektrix and re.search(
                                   r',[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}$', address) else {})})

    for script in soup.select('script[type="application/ld+json"]')[:30]:
        try:
            nodes = json_nodes(json.loads(script.string or script.get_text()))
            for node in nodes:
                types = node.get("@type", [])
                types = types if isinstance(types, list) else [types]
                is_event = any(str(t).split("/")[-1].endswith("Event") for t in types)
                if is_event and (words(node.get("name")) == words(claim.get("event_title"))
                                 and bool(words(claim.get("event_title")))):
                    locations = node.get("location", [])
                    for place in locations if isinstance(locations, list) else [locations]:
                        add(place, "event_jsonld", event_match=True)
                else:
                    add(node, "venue_jsonld")
        except (ValueError, TypeError, RecursionError):
            continue

    # Schema microdata is common on library, WordPress and campus place pages.
    for tag in soup.select('[itemtype*="Place"], [itemtype*="LocalBusiness"], [itemtype*="Organization"]')[:30]:
        name = tag.select_one('[itemprop="name"]')
        name = name.get("content") or name.get_text(" ", strip=True) if name else ""
        address = {}
        for field in ("streetAddress", "addressLocality", "addressRegion", "postalCode", "addressCountry"):
            element = tag.select_one('[itemprop="' + field + '"]')
            if element:
                address[field] = element.get("content") or element.get_text(" ", strip=True)
        add({"name": name, "address": address}, "venue_microdata")

    # Plain contact pages must identify this venue in their title/heading. Never
    # take an organization's footer address from an unrelated event page.
    headings = [x.get_text(" ", strip=True) for x in soup.select("title,h1,h2")[:20]]
    if any(venue_matches(expected, name) for name in headings):
        if spektrix:
            for address in gb_contact_addresses(soup, expected):
                candidates.append({'address': address, 'country_code': 'GB',
                                   'evidence_url': url, 'evidence_name': expected,
                                   'method': 'venue_contact'})
        for br in soup.select("br"):
            br.replace_with(", ")
        for tag in soup.select("script,style,nav"):
            tag.decompose()
        if claim.get("provider") == "feedzilla_venue_v1" and url == claim.get("evidence_hint"):
            # A cited directory may list its own office in the footer. Only
            # read addresses displayed beside the claimed venue's exact name.
            matches = []
            for heading in soup.select("h1,h2,h3"):
                if words(heading.get_text(" ", strip=True)) != words(expected):
                    continue
                for block in heading.find_next_siblings(limit=4):
                    line = re.sub(r"\s+", " ", block.get_text(" ", strip=True))
                    match = ADDRESS.fullmatch(line) if len(line) <= 200 else None
                    if not match:
                        break
                    matches.append(match)
        else:
            text = re.sub(r"\s+", " ", soup.get_text(" ", strip=True))
            matches = ADDRESS.finditer(text)
        for match in matches:
            # Publisher typography between street and city is a separator,
            # not part of the city name supplied to the shared geocoder.
            address = (f"{match['street'].strip()}, {match['city'].strip()}, "
                       f"{match['state']}{match['zip'] or ''}")
            candidates.append({"address": address, "evidence_url": url,
                               "evidence_name": expected, "method": "venue_contact"})
    # Distinct addresses are an ambiguity, not a reason to choose the first one.
    return list({words(c["address"]): c for c in candidates}.values())


def next_links(html: str, url: str, claim: dict) -> list[str]:
    if claim.get('provider') == 'event_discovery':
        return []  # Its claim is bound to one occurrence, never the publisher's footer.
    soup = BeautifulSoup(html, "html.parser")
    host = (urlparse(url).hostname or "").lower()
    links = []
    for anchor in soup.select("a[href]")[:300]:
        target = urljoin(url, anchor["href"])
        label = anchor.get_text(" ", strip=True)
        # Crawl one publisher-local venue/contact page, never an arbitrary
        # cross-domain link or a generic calendar/advertisement.
        if (public_source_url(target) and urlparse(target).hostname == host and target != url
                and (venue_matches(claim["venue_name"], label)
                     or (words(label) in {"contact", "contact us", "directions", "visit us"}
                         and venue_matches(claim["venue_name"], claim.get("publisher_name", ""))))):
            if target not in links:
                links.append(target)
    return links[:3]


def fetch_page(url: str, *, deadline_at=None) -> str:
    """Use the registration collector's robots-aware bounded transport.

    Venue lookup must not bypass robots/crawl delay merely because an event
    source is registered. The shared publisher transport checks DNS, redirects,
    policies, deadlines and per-host pacing before returning a public page.
    """
    if not public_source_url(url):
        raise PreviewError("invalid_venue_url")
    host = urlparse(url).hostname or ""
    validate_public_dns(host)
    raw = fetch_publisher(
        url, "text/html,application/ld+json", respect_robots=True,
        deadline_at=deadline_at if deadline_at is not None else monotonic() + 8, allowed_hosts=(host,),
    )
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if not isinstance(raw, str):
        raise PreviewError("venue_page_unavailable")
    if len(raw.encode("utf-8")) > MAX_BODY:
        raise PreviewError("venue_page_oversized")
    return raw

def resolve(claim: dict, *, fetcher=None, clock=None, deadline=None) -> dict | None:
    clock = clock or monotonic
    deadline = deadline if deadline is not None else clock() + 12
    # Triggered leases carry the registered page inside the DB-issued venue identity.
    identity = claim.get("location_identity") or {}
    if claim.get("provider") == "feedzilla_venue_v1" and not claim.get("evidence_hint") and identity.get("registration_evidence_url"):
        claim = {**claim, "evidence_hint": identity["registration_evidence_url"]}
    if claim.get("provider") == "event_discovery":
        # One exact event page uses the existing 15-second claim allowance.
        # This admits a publisher crawl delay without adding requests, a fresh
        # budget, or changing the shared transport/network/redirect caps.
        target = claim.get("event_url")
        if not target or not public_source_url(target) or clock() + TIMEOUT + 1 >= deadline:
            return None
        page = fetcher(target) if fetcher is not None else fetch_page(target, deadline_at=deadline)
        candidates = extract_candidates(page, target, claim)
        return candidates[0] if len(candidates) == 1 else None
    # Room evidence shares the claim's total deadline, including all linked pages.
    from roomquest.libcal_room_evidence import eligible, resolve_step
    from roomquest.publisher_pacing import capture_publisher_pacing
    room_claim = eligible(claim)
    # Every venue uses the lease's shared deadline. A fresh per-page 8-second
    # deadline can never accommodate a publisher's valid 10-second crawl delay,
    # so ordinary (including custom-domain LibCal) venues otherwise defer forever.
    fetcher = fetcher or (lambda url: fetch_page(url, deadline_at=deadline))
    checkpoint = claim.get("room_checkpoint") or {}
    if room_claim and checkpoint:
        url = checkpoint[{1:"publisher_site", 2:"room_url", 3:"address_url"}[checkpoint["step"]]]
        with capture_publisher_pacing() as pacing:
            answer = resolve_step(claim, fetcher(url))
        if answer and answer.get("method") == "room_building_continue":
            answer["wait_seconds"] = max(1, pacing["crawl_delay_seconds"], pacing["retry_after_seconds"])
        return answer
    urls = [u for u in (claim.get("evidence_hint"), claim.get("event_url"),
                        claim.get("publisher_url")) if u and public_source_url(u)]
    visited, candidates = set(), []
    while urls and len(visited) < MAX_PAGES and clock() + TIMEOUT + 1 < deadline:
        url = urls.pop(0)
        if url in visited:
            continue
        visited.add(url)
        with capture_publisher_pacing() as pacing:
            html = fetcher(url)
        candidates.extend(extract_candidates(html, url, claim))
        if candidates:
            break
        if room_claim and url == claim.get("event_url"):
            room = resolve_step(claim, html)
            if room:
                room["wait_seconds"] = max(1, pacing["crawl_delay_seconds"], pacing["retry_after_seconds"])
                return room
        urls[0:0] = next_links(html, url, claim)
    unique = {words(c["address"]): c for c in candidates}
    return next(iter(unique.values())) if len(unique) == 1 else None


def rpc(action: str, payload=None):
    if action == "room_continue" or (action == "submit" and (payload or {}).get("method") == "room_building_v1"):
        return supabase_rpc("community_collector_room_proof", {"p_action":action,"p_payload":payload})
    if action == "claim":
        continued = supabase_rpc("community_collector_room_proof", {"p_action":"continue_claim","p_payload":{}})
        if continued:
            return continued
    result = supabase_rpc(RPC, {"p_action": action, "p_payload": payload or {}})
    if action in ("claim","trigger_claim"):
        from roomquest.libcal_room_evidence import eligible
        claims = result if isinstance(result,list) else (result or {}).get("claims", [])
        for claim in claims or []:
            if eligible(claim):
                key = {k:claim[k] for k in ("venue_key","lease_id")}
                claim["room_checkpoint"] = supabase_rpc("community_collector_room_proof", {"p_action":"state","p_payload":key})
    return result


VENUE_FETCH_FAILURES = frozenset({
    "robots_denied", "robots_unavailable", "dns_unavailable", "non_public_dns",
    "source_network_error", "source_fetch_deadline", "collection_deadline",
    "publisher_wait_requires_review", "publisher_pacing_deferred", "publisher_rate_limited",
    "invalid_source_url", "invalid_redirect_url", "redirect_blocked", "redirect_host_not_approved",
    "redirect_missing_location", "too_many_redirects", "invalid_source_encoding",
    "publisher_response_oversized", "publisher_oversized", "venue_page_oversized",
    "invalid_publisher_pdf", "venue_page_unavailable", "invalid_venue_url",
    "directory_conflict", "directory_incomplete", "reviewed_directory_changed",
})


def log_resolution_failure(error, phase):
    """Preserve bounded transport causes without logging URLs or exception text."""
    code = "invalid_evidence"
    if isinstance(error, (PreviewError, ValueError)):
        value = str(error)
        if value in VENUE_FETCH_FAILURES or re.fullmatch(r"publisher_http_[1-5][0-9]{2}", value):
            code = value
    if isinstance(error, (requests.RequestException, OSError)):
        code = "network_error"
    print("venue_resolution_diagnostic", {"phase": phase, "code": code})
    return code


def run_batch(*, database=None, resolver=None, clock=None, deadline_seconds=15,
              oidc_token=None, trigger_claims=None) -> dict:
    stats = {"claimed": 0, "resolved": 0, "review": 0, "errors": 0}
    if os.environ.get("FORWARD_GEOCODER_ENABLED") != "true" or os.environ.get("VERCEL_ENV") != "production":
        return stats
    database, resolver, clock = database or rpc, resolver or resolve, clock or monotonic
    from roomquest import venue_research, nyc_official_venue
    research_config = venue_research.configured(oidc_token=oidc_token)
    start = clock()
    # Keep ordinary work at its existing 15-second budget. A scheduled
    # research claim is eligible only when the route has the full research
    # allowance plus its separate completion headroom.
    research_ready = bool(research_config and deadline_seconds >= venue_research.RESEARCH_WORK_SECONDS)
    ordinary_deadline = start + min(15 if research_ready else 18, max(1, deadline_seconds))
    research_deadline = start + venue_research.RESEARCH_WORK_SECONDS if research_ready else ordinary_deadline
    if trigger_claims is not None:
        if not research_ready:
            return {**stats, "stop_reason": "research_unconfigured"}
        claims = trigger_claims
    else:
        # The periodic geocoder may still do ordinary deterministic venue
        # work and hand off a clean miss. It must never claim paid research.
        claims = database("claim", {"limit": 1}) or []
    for claim in claims[:1]:
        stats["claimed"] += 1
        identity = {k: claim[k] for k in ("venue_key", "lease_id")}
        step = "venue"
        try:
            outcome = (venue_research.handle_claim(database, claim, identity, research_config,
                                                   fetch=fetch_page, deadline=research_deadline, clock=clock)
                       if trigger_claims is not None else None)
            if outcome is not None:
                counter = "research_deferred" if outcome == "deferred" else outcome
                stats[counter] = stats.get(counter, 0) + 1
                continue
            official = (claim.get("research_scope") or {}).get("scope_version") == nyc_official_venue.VERSION
            if official:
                try:
                    answer = nyc_official_venue.resolve_official(
                        claim, fetch=fetch_publisher, deadline_at=ordinary_deadline)
                except nyc_official_venue.DirectoryConflict as exc:
                    log_resolution_failure(exc, "directory")
                    database("fail", {**identity, "reason": "needs_review", "detail": "conflicting_evidence"})
                    stats["review"] += 1
                    print("venue_resolution_outcome", "conflicting_evidence")
                    continue
                except PreviewError as exc:
                    log_resolution_failure(exc, "directory")
                    if str(exc) in {"robots_denied", "publisher_http_401", "publisher_http_403",
                                    "publisher_wait_requires_review", "publisher_rate_limited",
                                    "publisher_http_429"}:
                        database("fail", {**identity, "reason": "needs_review", "detail": "directory_access_denied"})
                        stats["review"] += 1
                        print("venue_resolution_outcome", "directory_access_denied")
                        continue
                    # A failed directory fetch is not negative venue evidence.
                    # Keep the existing retry state, without paid fallback.
                    print("venue_resolution_outcome", "directory_unavailable")
                    database("fail", {**identity, "reason": "page_unavailable",
                                      "detail": "directory_unavailable"})
                    stats["errors"] += 1
                    continue
                except (ValueError, requests.RequestException, OSError) as exc:
                    log_resolution_failure(exc, "directory")
                    print("venue_resolution_outcome", "directory_unavailable")
                    database("fail", {**identity, "reason": "page_unavailable",
                                      "detail": "directory_unavailable"})
                    stats["errors"] += 1
                    continue
            else:
                answer = resolver(claim, deadline=ordinary_deadline)
            if answer and answer.get("method") == "room_building_continue":
                receipt = database("room_continue", {**identity, **answer})
                if not isinstance(receipt, dict) or receipt.get("recorded") is not True:
                    raise ValueError("room_checkpoint_not_recorded")
                stats["continued"] = stats.get("continued", 0) + 1
                continue
            if answer:
                step = "submit"
                receipt = database("submit", {**identity, **answer})
                if not isinstance(receipt, dict) or receipt.get("recorded") is not True:
                    raise ValueError("invalid_submit")
                stats["resolved"] += 1
            elif venue_research.defer_miss(database, claim, identity, research_config):
                stats["research_deferred"] = stats.get("research_deferred", 0) + 1
            else:
                database("fail", {**identity, "reason": "needs_review", "detail": "clean_miss"})
                stats["review"] += 1
                print("venue_resolution_outcome", "clean_miss")
        except (PreviewError, requests.RequestException, ValueError, OSError) as exc:
            detail = log_resolution_failure(exc, step)
            if step == "submit":
                detail = "invalid_submit" if str(exc) == "invalid_submit" else "submit_not_confirmed"
            elif str(exc) == "database_unavailable":
                detail = "database_unavailable"
            blocked = detail in {"robots_denied", "publisher_http_401", "publisher_http_403"}
            if blocked:
                detail = "publisher_access_denied"
            payload = {**identity, "reason": "needs_review" if blocked else "page_unavailable",
                       "detail": detail}
            if detail == "publisher_pacing_deferred":
                wait_ms = getattr(exc, "pacing_detail", {}).get("p_wait_ms")
                if type(wait_ms) is int and 0 < wait_ms <= 86_400_000:
                    payload["wait_ms"] = wait_ms
            database("fail", payload)
            print("venue_resolution_outcome", detail)
            counter = "deferred" if detail == "publisher_pacing_deferred" else "review" if blocked else "errors"
            stats[counter] = stats.get(counter, 0) + 1
    return stats


def run_triggered(ticket, *, oidc_token, database=None):
    """Process one database-ticketed venue lease, then notify completion.

    No cron phase, global environment mutation or duplicate worker loop.
    A rejected ticket cannot release a different active dispatch.
    """
    from roomquest import venue_research
    config = venue_research.configured(oidc_token=oidc_token)
    if (os.environ.get("VERCEL_ENV") != "production"
            or os.environ.get("FORWARD_GEOCODER_ENABLED") != "true"
            or not config):
        print("venue_research_configured", False)
        return {"stop_reason": "research_unconfigured"}
    database = database or rpc
    print("venue_research_configured", True)
    receipt = database("trigger_claim", {"ticket": ticket, "research_model": config["model"]})
    # Only the successful single-use claim receives a separate completion
    # nonce. A duplicate delivery cannot finish an in-flight original.
    completion = receipt.get("completion_id") if isinstance(receipt, dict) else None
    if not isinstance(completion, str) or not re.fullmatch(r"[0-9a-f-]{36}", completion):
        return {"claimed": 0, "stop_reason": "dispatch_not_claimed"}
    try:
        claims = receipt.get("claims")
        if not isinstance(claims, list) or len(claims) > 1:
            raise ValueError("invalid_dispatch_claim")
        result = run_batch(database=database, deadline_seconds=venue_research.RESEARCH_WORK_SECONDS,
                           oidc_token=oidc_token, trigger_claims=claims)
        print("venue_research_dispatch", {k: result[k] for k in ("claimed", "resolved", "review", "errors", "deferred", "research_deferred") if k in result})
        return result
    finally:
        database("trigger_finish", {"ticket": ticket, "completion_id": completion})


def run_pipeline(*, oidc_token=None) -> dict:
    """Run geocoding first; optional venue/photo stages cannot block it."""
    from roomquest.forward_geocoder import run_batch as geocode_batch
    from datetime import datetime, timezone

    start = monotonic()
    # The HTTP route has a 60-second cap. Budget optional work against 55s to
    # allow response headroom; existing I/O deadlines remain cooperative. A slow
    # geocoder must not start a fresh venue/photo budget near the request's end.
    deadline = start + 55
    phase = int(datetime.now(timezone.utc).timestamp() // 60) % 3
    result = {"phase": ("photos" if phase == 2 else "venues" if phase == 1 else "geocoder")}

    def optional_stage(worker, work_seconds, completion_seconds):
        remaining = deadline - monotonic() - completion_seconds
        # Keep the full existing work allowance. Shrinking it after a claim
        # could turn an unfinished lookup into needs_review/no_event_image.
        if remaining < work_seconds:
            return {"stop_reason": "deadline"}
        return worker(deadline_seconds=min(work_seconds, remaining))

    # Geocoding is the critical path. Keep it first and isolate failures so an
    # optional worker cannot turn the entire cron request into a 503.
    try:
        remaining = max(1, int(45 - (monotonic() - start)))
        result["geocoder"] = geocode_batch(deadline_seconds=remaining)
    except Exception as exc:
        print("geocoder_stage_failed", type(exc).__name__, str(exc)[:120])
        result["geocoder"] = {"stop_reason": "stage_failed"}

    if phase == 2:
        result["photos"] = {"stop_reason": "image_discovery_retired"}
    # Every cron tick can use its remaining budget for one deterministic lease.
    # Geocoding stays first; retired image discovery performs no RPC or fetch.
    try:
        def run_venue(*, deadline_seconds):
            return run_batch(deadline_seconds=deadline_seconds, oidc_token=oidc_token)
        result["venues"] = optional_stage(run_venue, 15, 11)
    except Exception:
        result["venues"] = {"stop_reason": "stage_failed"}

    return result

