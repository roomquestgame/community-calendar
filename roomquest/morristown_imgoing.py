"""Exact tourism widget contract; explicit native occurrences, no inferred recurrence."""
from datetime import datetime
import json
import math
import re
from time import monotonic
from urllib.parse import urlencode
from bs4 import BeautifulSoup
from roomquest.collection_window import collection_window
from roomquest.ical_venue_address import complete_us_street
from roomquest.mapsee_adapter import record
from roomquest.registered_native_content import attach, retain_html_schedule
from roomquest.registration_formats import source_key

SOURCE = 'https://visitmorristowntn.com/events/'
KEY = source_key(SOURCE)
API = 'https://api.imgoingcalendar.com/api/visitors/MorristownTN/events'
SCRIPT = 'https://imgoingcalendar.com/imgoingscript.js'


def fail(reason):
    raise ValueError('morristown_imgoing_' + reason)


def supports_listing(url, body):
    if url != SOURCE:
        return False
    soup = BeautifulSoup(body, 'html.parser')
    wrappers = soup.select('div#imgoingcalendar-wrapper')
    return (len(wrappers) == 1 and wrappers[0].get('route') == '/MorristownTN/events'
            and wrappers[0].get('url-change') == 'true'
            and len(wrappers[0].select('app-root')) == 1
            and any(tag.get('src') == SCRIPT for tag in wrappers[0].select('script[src]')))


def verified_api_host(url, body, target):
    return ('api.imgoingcalendar.com' if target == API and supports_listing(url, body) else None)


def transport_hosts(source, target):
    if (source.get('feed_url') == SOURCE and source.get('source_key') == KEY
            and target == API):
        return ('api.imgoingcalendar.com',)
    return ()


def instant(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z', value):
        fail('time_unverified')
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def parse(source, payload):
    if source.get('feed_url', source.get('url')) != SOURCE or source.get('source_key') != KEY:
        fail('source_mismatch')
    inventory = json.loads(payload)
    if not isinstance(inventory, list) or len(inventory) >= 1000:
        fail('inventory_incomplete')
    output, seen_events, seen_occurrences = [], set(), set()
    window = collection_window()
    for item in inventory:
        if not isinstance(item, dict):
            fail('record_invalid')
        identity = item.get('_id')
        if not isinstance(identity, str) or not re.fullmatch(r'[a-f0-9]{24}', identity) or identity in seen_events:
            fail('identity_conflict')
        seen_events.add(identity)
        if (item.get('isApproved') is not True
                or any(item.get(key) is not False for key in (
                    'isRemoved', 'isBlocked', 'isCancelled', 'isOnlineEvent', 'isHybridEvent'))):
            continue
        slug = item.get('nameId')
        if not isinstance(slug, str) or not re.fullmatch(r'[a-z0-9-]{1,180}-' + identity, slug):
            fail('detail_identity_unverified')
        occurrences = item.get('eventTimes')
        if not isinstance(occurrences, list) or not occurrences or len(occurrences) > 500:
            fail('occurrences_unverified')
        address = item.get('address')
        if not isinstance(address, dict):
            continue
        street = complete_us_street(address.get('address', ''))
        if not street:
            continue
        cities = {part.get('long_name') for part in address.get('addressComponents', [])
                  if isinstance(part, dict) and 'locality' in part.get('types', [])}
        if len(cities) != 1 or not next(iter(cities)):
            continue
        city = next(iter(cities))
        if ', ' + city + ',' not in street:
            continue
        # Physical point is publisher evidence only when paired with its complete street.
        lat, lng = address.get('lat'), address.get('lng')
        if (type(lat) not in (float, int) or type(lng) not in (float, int)
                or not math.isfinite(lat) or not math.isfinite(lng)
                or not -90 <= lat <= 90 or not -180 <= lng <= 180):
            lat = lng = None
        link = SOURCE + '?' + urlencode({'imgoing-event': slug})
        for occurrence in occurrences:
            if not isinstance(occurrence, dict):
                fail('occurrence_invalid')
            oid = occurrence.get('_id')
            if not isinstance(oid, str) or not re.fullmatch(r'[a-f0-9]{24}', oid) or oid in seen_occurrences:
                fail('occurrence_identity_conflict')
            seen_occurrences.add(oid)
            if occurrence.get('isAllDay') is not False or occurrence.get('isEndAllDay') is not False:
                continue
            start = instant(occurrence.get('startTime'))
            end = instant(occurrence['endTime']) if occurrence.get('endTime') else None
            if end is not None and end < start:
                fail('end_before_start')
            if end == start:
                end = None
            if not window.start <= start <= window.end:
                continue
            native_id = identity + ':' + oid
            row = record(item.get('name'), start.isoformat(), end.isoformat() if end else None,
                         item.get('venue'), street, city, link, native_id, lat=lat, lng=lng)
            if row:
                retain_html_schedule(row, item['name'], start, end, local_clock=False,
                                     venue_name=item.get('venue'), venue_address=street, venue_city=city,
                                     lat=lat, lng=lng)
                cover = item.get('cover') or {}
                attach(row, source, description_value=item.get('description'),
                       image_value=cover.get('source'), evidence_url=link)
                output.append(row)
    if len(output) > 5000:
        fail('occurrence_limit')
    return sorted(output, key=lambda row: (row['starts_at'], row['id']))


def stream(source, url, body, *, deadline_at=None, detail_limit=120, total_limit=None):
    if not supports_listing(url, body) or (total_limit is not None and total_limit < 2):
        fail('scope_unverified')
    if deadline_at is not None and monotonic() >= deadline_at:
        raise ValueError('collection_deadline')
    # The public widget requests this array without page/limit. Its calendar view
    # explicitly removes pagination. Never use isForUpcoming: that is a detail-only filter.
    payload = yield (API, 'application/json')
    return parse(source, payload)
