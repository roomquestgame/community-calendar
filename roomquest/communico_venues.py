"""Retain physical addresses published separately from a Communico calendar."""

from collections import defaultdict
from datetime import date, datetime
from functools import lru_cache, partial
from html import unescape
import json
import math
from pathlib import Path
import re
from time import time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.communico_links import feed_origin
from roomquest.publisher_detail_cache import detail_cache
from roomquest.venue_resolver import structured_address

EVIDENCE_TTL = 30 * 86400
MAX_CACHE_ENTRIES = 200
REMOTE = re.compile(r'\b(?:virtual|online|off[- ]?site|outreach|bookmobile|zoom|webinar|tbd)\b', re.I)
# These describe where an occurrence takes place. A talk about a bookmobile
# or an in-library online safety class can still take place at the branch.
MOBILE_TITLE = re.compile(
    r'\b(?:bookmobile|mobile library|library(?: express)? van|outreach(?: van)?)\s+'
    r'(?:(?:community|school)\s+)?(?:stop|visit)\s*(?=[:–—-]|$|\bat\b|\bto\b)'
    r'|\b(?:on(?: board)?|aboard) (?:the )?(?:bookmobile|mobile library|library(?: express)? van)'
    r'(?=\s*(?:$|[(:–—-]))', re.I)
OFFSITE_TITLE = re.compile(MOBILE_TITLE.pattern +
    r'|(?:^|[(:|\[–—]\s*|\s+-\s+)(?:(?:online|virtual|remote) '
    r'(?:class|event|program|workshop|author talk|book club|meeting|session|storytime)'
    r'|(?:evento|clase|taller) (?:en l[ií]nea|virtual)|webinar|off[- ]?site)\b'
    r'|(?:^|[(:|\[–—]\s*|\s+-\s+)(?:online|virtual|zoom|en l[ií]nea)\s*(?:$|[):|\]–—-])'
    r'|\b(?:via|on) zoom\b', re.I)
EVENT_ID = re.compile(r'[1-9][0-9]{4,9}')


def normalize(value):
    return ' '.join(unescape(value).split()).casefold() if isinstance(value, str) else ''


def branch_label(value):
    # Communico sometimes spells the same library name with "and" in JSON-LD
    # and a standalone ampersand in its ICS.
    return re.sub(r'(?<!\S)&(?!\S)', 'and', normalize(value))


def building(row, uid):
    name = row.get('venue_name')
    if (not isinstance(name, str) or not name or REMOTE.search(name)
            or normalize(row.get('venue_address')) not in ('', normalize(name))
            or row.get('attendance_mode') not in (None, 'in_person')):
        return None
    facts = row.get('source_semantics_v1')
    if not isinstance(facts, dict) or facts.get('version') != 1 or facts.get('original_uid') != uid:
        return None
    try:
        lat, lng = float(facts['source_latitude']), float(facts['source_longitude'])
    except (TypeError, ValueError, KeyError, OverflowError):
        return None
    branch = branch_label(name.removesuffix(' -').partition(' - ')[0])
    if (len(branch) < 3 or not math.isfinite(lat) or not math.isfinite(lng)
            or abs(lat) > 90 or abs(lng) > 180 or (lat == 0 and lng == 0)
            or (lat, lng) != (row.get('lat'), row.get('lng'))):
        return None
    # Float repr preserves the publisher's point without merging nearby venues.
    return f'{lat},{lng}|{branch}'


def same_start(raw, row, fallback_zone):
    if not isinstance(raw, str):
        return False
    try:
        if 'T' not in raw:
            facts = row.get('source_semantics_v1') or {}
            return (facts.get('is_all_day') is True and date.fromisoformat(raw).isoformat() == raw
                    and facts.get('all_day_start_date') == raw)
        start = datetime.fromisoformat(raw)
        feed = datetime.fromisoformat(row['starts_at'])
        if feed.utcoffset() is None:
            return False
        if start.utcoffset() is not None:
            return start == feed
        # Communico often omits the offset in JSON-LD but supplies an ICS TZID.
        local = feed.astimezone(ZoneInfo(row.get('timezone') or fallback_zone))
        return local.replace(tzinfo=None) == start
    except (ValueError, TypeError, KeyError, OverflowError, ZoneInfoNotFoundError):
        return False


def address_parts(raw):
    address = structured_address(raw, allow_gb=True)
    if not address:
        return None
    city = raw.get('addressLocality')
    if not isinstance(city, str) or not 0 < len(city.strip()) <= 120:
        return None
    # Use customary US city, state ZIP formatting for the display address.
    country = raw.get('addressCountry', 'US')
    country = country.get('name') if isinstance(country, dict) else country
    if normalize(country) in ('us', 'usa', 'united states', 'united states of america') and raw.get('postalCode'):
        region_zip = ' '.join((str(raw['addressRegion']).strip(), str(raw['postalCode']).strip()))
        address = ', '.join((raw['streetAddress'].strip(), city.strip(), region_zip))
    return (address, city.strip()) if len(address) <= 400 else None


def publisher_address(html, row, branch, source_zone):
    from roomquest.occurrence_venue import _events, _place, MAX_HTML

    soup = BeautifulSoup(html[:MAX_HTML], 'html.parser')
    if not source_zone and not row.get('timezone'):
        from roomquest.communico_rooms import detail_zone
        source_zone = detail_zone(soup, {row['event_url']: row})
    matches = set()
    for event in _events(soup):
        if (event.get('url') != row['event_url'] or normalize(event.get('name')) != normalize(row.get('title'))
                or not same_start(event.get('startDate'), row, source_zone)):
            continue
        place = _place(event)
        if not place or branch_label(place[0]) != branch:
            return None
        address = address_parts(event['location'].get('address'))
        if not address:
            return None
        matches.add(address)
    return next(iter(matches)) if len(matches) == 1 else None


@lru_cache(maxsize=1)
def reviewed_locations():
    """Previously occurrence-matched publisher evidence, bound to a single source and point."""
    data = json.loads(Path(__file__).with_name('communico_branch_addresses.json').read_text())
    entries = defaultdict(dict)
    mixed = defaultdict(dict)
    for item in data['places']:
        key = f"{float(item['latitude'])},{float(item['longitude'])}|{branch_label(item['branch'])}"
        entries[item['source_key']][key] = (*address_parts(item), item['url'])
        if item.get('requires_occurrence_room'):
            mixed[item['source_key']][key] = item['reviewed_occurrence_rooms']
    return entries, mixed


def enrich_branches(source, rows, *, fetch, deadline, clock, allow_requests=True, memo=None, now=None):
    from roomquest.occurrence_venue import MAX_PAGES, MIN_REQUEST_BUDGET
    from roomquest.preview_worker import PreviewError

    if source.get('kind') != 'ical' or source.get('platform_adapter') != 'ical':
        return
    feed = source.get('feed_url') or source.get('url')
    origin = feed_origin(feed)
    if not origin:
        return
    from roomquest.communico_rooms import eligible_rows, listed_rooms
    addresses, mixed_sources = reviewed_locations()
    mixed = dict(mixed_sources.get(source.get('source_key'), {}))
    groups = defaultdict(list)
    for row in rows:
        uid = str(row.get('id') or '').split('__', 1)[0]
        if EVENT_ID.fullmatch(uid) and row.get('event_url') == origin + '/event/' + uid:
            key = building(row, uid)
            if key:
                title = normalize(row.get('title'))
                if MOBILE_TITLE.search(title):
                    # A mobile stop using this physical branch's own GEO proves
                    # the feed also uses the point as a default for other sites.
                    mixed.setdefault(key, {})
                if not OFFSITE_TITLE.search(title):
                    groups[key].append(row)
    if not groups:
        return

    evidence_url = re.compile(re.escape(origin) + '/event/' + EVENT_ID.pattern)
    known = {key: entry for key, entry in addresses.get(source.get('source_key'), {}).items()
             if evidence_url.fullmatch(entry[2])}
    cache = memo or partial(detail_cache, 'communico-branch-address-v1', ttl=EVIDENCE_TTL)
    stamp = int(time()) if now is None else now
    entries = {}
    if allow_requests and groups.keys() - known.keys() and clock() < deadline:
        old = cache(feed)
        entries = {key: val for key, val in (old.items() if isinstance(old, dict) else ())
                   if isinstance(val, list) and len(val) == 4 and type(val[0]) is int
                   and stamp < val[0] <= stamp + EVIDENCE_TTL
                   and all(isinstance(x, str) and 0 < len(x) <= 400 for x in val[1:])
                   and evidence_url.fullmatch(val[3])}
    added = False
    requests = 0
    for key, items in groups.items():
        place = known.get(key) or (entries[key][1:] if key in entries else None)
        page = None
        if not place:
            if not allow_requests or requests >= MAX_PAGES or clock() + MIN_REQUEST_BUDGET >= deadline:
                continue
            row = items[0]
            requests += 1
            try:
                page = fetch(row['event_url'], 'text/html,application/xhtml+xml', respect_robots=True,
                             allowed_hosts=(urlsplit(origin).hostname,), deadline_at=deadline)
            except (OSError, PreviewError):
                continue
            address = publisher_address(page, row, key.split('|', 1)[1], source.get('timezone'))
            if not address:
                continue
            place = (*address, row['event_url'])
            entries[key] = [stamp + EVIDENCE_TTL, *place]
            added = True
        address, city, url = place
        location_proof = {}
        if key in mixed:
            items, rooms, pending = eligible_rows(items, mixed[key])
            if pending and page is None and allow_requests and requests < MAX_PAGES and clock() + MIN_REQUEST_BUDGET < deadline:
                requests += 1
                try:
                    page = fetch(next(iter(pending)), 'text/html,application/xhtml+xml', respect_robots=True,
                                 allowed_hosts=(urlsplit(origin).hostname,), deadline_at=deadline)
                except (OSError, PreviewError):
                    pass
            if page and pending:
                location_proof = listed_rooms(page, pending, key.split('|', 1)[1], rooms, source.get('timezone'))
                items.extend(pending[event_url] for event_url in location_proof)
        for row in items:
            if row.get('venue_city') and normalize(row['venue_city']) != normalize(city):
                continue
            evidence = {'url': url, 'method': 'publisher_branch_address'}
            if row['event_url'] in location_proof:
                evidence.update(room=location_proof[row['event_url']], event_url=row['event_url'])
            row.update(venue_address=address, venue_city=city, occurrence_venue_evidence=evidence)
    if added:
        newest = sorted(entries.items(), key=lambda item: item[1][0], reverse=True)[:MAX_CACHE_ENTRIES]
        cache(feed, dict(newest))
