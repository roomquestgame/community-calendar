"""PatternChess's public US events API and its companion occurrence calendar."""
from datetime import date, datetime, timedelta
import json
from math import ceil
import re
from urllib.parse import urlencode

from icalendar import Calendar

from roomquest.collection_window import collection_window
from roomquest.event_content import original_event_content
from roomquest.event_description import description
from roomquest.ical_venue_address import complete_us_street
from roomquest.mapsee_adapter import plain, record, timestamp
from roomquest.registered_native_content import attach, enabled
from roomquest.registration_formats import source_key
from roomquest.reviewed_event_clock import confirmed_start

HOST = 'events.patternchess.com'
BASE = 'https://' + HOST
URL = BASE + '/api/events?country=US'
ICAL = BASE + '/ical/all.ics'
VERSION = 'registered_patternchess_api_v1'
PAGE_SIZE = 500  # Published maximum at /about.
MAX_PAGES = 8
LOCATION = re.compile(
    r'\bLocation:\s*(?P<place>[^\n]{1,340}?'
    r'(?:\bUSA\b|\bUnited States\b|\b[A-Z]{2},?\s+\d{5}(?:-\d{4})?))'
    r'(?=[.\s]*$|\.\s|\s*\n|\s*\(|\s+(?:Event|Venue):)', re.I)
STREET = re.compile(r'\b\d{1,6}\s+[A-Za-z]')
ONLINE = re.compile(r'\b(?:online|virtual|zoom)\b|(?:lichess\.org|chess\.com)', re.I)
REMOTE_VENUE = re.compile(r'\b(?:Location|Venue):\s*(?:Online|Virtual|Zoom|lichess\.org|chess\.com)\b', re.I)
UID = re.compile(r'([1-9]\d*)(?:-r([1-9]\d*))?@events\.patternchess\.com')


def registration_source():
    return {'feed_url': URL, 'source_key': source_key(URL), 'kind': 'json',
            'platform_adapter': 'jsonld', 'registered_native_content_version': 1}


def _events(fetch, end):
    # The API's "from" filters tournament start, losing future rounds of
    # ongoing series. "to" bounds the snapshot and occurrence dates below
    # supply the narrower per-event window.
    rows = {}
    page = 1
    expected_total = None
    while True:
        params = urlencode({'to': end.isoformat(), 'per_page': PAGE_SIZE, 'page': page})
        payload = json.loads(fetch(URL + '&' + params, 'application/json'))
        if not isinstance(payload, dict) or not isinstance(payload.get('meta'), dict):
            raise ValueError('patternchess_incomplete_collection')
        meta, items = payload['meta'], payload.get('data')
        total = meta.get('total')
        if (any(type(meta.get(k)) is not int for k in ('page', 'per_page', 'pages', 'count', 'total'))
                or total < 0 or meta['page'] != page or meta['per_page'] != PAGE_SIZE
                or not isinstance(items, list) or len(items) != meta['count']
                or len(items) != min(PAGE_SIZE, max(0, total - (page - 1) * PAGE_SIZE))
                or meta['pages'] not in ({0, 1} if total == 0 else {ceil(total / PAGE_SIZE)})
                or meta['pages'] > MAX_PAGES
                or (expected_total is not None and total != expected_total)):
            raise ValueError('patternchess_incomplete_collection')
        expected_total = total
        for item in items:
            key = item.get('id') if isinstance(item, dict) else None
            if type(key) is not int or key < 1 or key in rows or item.get('club_country') != 'US':
                raise ValueError('patternchess_event_identity_invalid')
            rows[key] = item
        if len(rows) == total:
            return rows
        page += 1


def _calendar(fetch):
    raw = fetch(ICAL, 'text/calendar')
    if not raw.strip().endswith('END:VCALENDAR'):
        raise ValueError('patternchess_incomplete_calendar')
    calendar = Calendar.from_ical(raw)
    if calendar.name != 'VCALENDAR' or str(calendar.get('VERSION')) != '2.0':
        raise ValueError('patternchess_invalid_calendar')
    items = {}
    for component in calendar.walk('VEVENT'):
        uid = str(component.get('UID', ''))
        match = UID.fullmatch(uid)
        if (not match or component.errors or uid in items or not component.get('DTSTART')
                or str(component.get('URL')) != f'{BASE}/events/{match[1]}'
                or any(component.get(k) for k in ('RRULE', 'RECURRENCE-ID', 'RDATE', 'EXDATE'))):
            raise ValueError('patternchess_calendar_identity_invalid')
        items[uid] = component
    return items


def _place(item, component, narrative):
    # Explicit event locations supersede the publisher's club-directory
    # location. Never use a club's coordinates as an event's physical pin.
    match = LOCATION.search(narrative)
    city = plain(item.get('event_city'))
    if match:
        address = match['place'].strip(' .,')
        street = STREET.search(address)
        name = address[:street.start()].strip(' ,-–') if street else address.split(',', 1)[0]
        return name, address, city
    advertised = plain(component.get('LOCATION'))
    if ONLINE.search(advertised) or not advertised:
        return '', '', city
    club_city = plain(item.get('club_city'))
    if city and city.casefold() != club_city.casefold():
        return '', '', city
    club_street = plain(item.get('club_address'))
    if club_street and STREET.search(club_street) and club_street in advertised:
        # The same publisher's club subscription uses its literal LOCATION
        # as the venue label. Preserve it so an overlapping national card
        # joins the existing occurrence through the normal display dedup.
        return advertised, advertised, city or club_city
    # A directory label followed only by a state (state association) is
    # insufficient to identify the actual playing site.
    if not club_city:
        return '', '', city
    return advertised, '', city or club_city


def _publisher_street(venue, address, item):
    # Some club calendars append their locality to an already complete address.
    # Strip that repetition only when the event's literal LOCATION, directory
    # street and both city/state pairs corroborate it. Keep LOCATION as the name.
    if address and address == venue:
        club_street = plain(item.get('club_address'))
        city, state = plain(item.get('club_city')), plain(item.get('club_state'))
        if city and state and address.endswith(f'{club_street}, {city}, {state}'):
            canonical = complete_us_street(club_street, allow_venue_prefix=True)
            if canonical:
                _, postal_city, postal_region = canonical.rsplit(', ', 2)
                if postal_city.casefold() == city.casefold() and postal_region.split()[0] == state.upper():
                    return canonical
    return complete_us_street(address, allow_venue_prefix=True) or address


def _occurrence(item, occurrence, calendar, source, window, narrative):
    day = date.fromisoformat(occurrence['date'])
    if not window.start.date() - timedelta(days=1) <= day <= window.end.date() + timedelta(days=1):
        return None
    is_series = occurrence['is_series']
    number = occurrence.get('round')
    if type(is_series) is not bool or (is_series and (type(number) is not int or number <= 0)):
        raise ValueError('patternchess_occurrence_invalid')
    uid = f"{item['id']}" + (f'-r{number}' if is_series else '') + '@' + HOST
    component = calendar.get(uid)
    if component is None or str(component.get('STATUS', '')).upper() in ('CANCELLED', 'CANCELED'):
        return None
    start = component.decoded('DTSTART')
    local_date = start.date() if isinstance(start, datetime) else start
    if day != local_date:
        return None  # Publisher snapshots temporarily disagree about this occurrence.
    venue, address, city = _place(item, component, narrative)
    title = plain(item['title'])
    if (ONLINE.search(title) or ONLINE.search(plain(component.get('LOCATION')))
            or ONLINE.search(venue) or REMOTE_VENUE.search(narrative)):
        return None
    url = f"{BASE}/events/{item['id']}"
    clock_url = None
    if isinstance(start, datetime):
        if (start.utcoffset() is None or not item.get('start_time')
                or start.strftime('%H:%M') != item['start_time']):
            return None
        tzid = component['DTSTART'].params.get('TZID')
        if not tzid:
            return None
        try:
            start = timestamp(start.replace(tzinfo=None).isoformat(), str(tzid))
        except ValueError:
            return None  # Ambiguous or nonexistent local wall time.
    else:
        if item.get('start_time') or is_series:
            return None
        evidence = confirmed_start(url, title, day, address, source_owner=item.get('club_slug'),
                                   status=item['status'], source_description=item.get('description'))
        if evidence is None:
            return None
        start, clock_url = evidence
    if not window.start <= start < window.end:
        return None
    label = plain(component.get('SUMMARY')) if is_series else title
    street = _publisher_street(venue, address, item)
    row = record(label, start, None, venue, street, city, url, uid, 'Chess')
    if row:
        row['timezone'] = str(start.tzinfo)
        row['publisher_categories'] = ['Chess']
        fee = plain(item.get('entry_fee'))
        text = ('Entry fee: ' + fee + ('\n\n' + narrative if narrative else '')) if fee else narrative
        attach(row, source, description_value=text)
        original = original_event_content(row, source)
        facts = original['facts']
        if fee:
            facts['cost_text'] = fee
        # SQL projects only the native vocabulary. Keep the organizer's
        # confirmed schedule reference in the persisted event fingerprint.
        facts['publisher_details'] = {
            'organizer_name': plain(item.get('club_name')),
            **({'organizer_url': clock_url} if clock_url else {})}
        row['collector_event_content_v1'] = original
    return row


def collect(source, fetch):
    if (source.get('feed_url') != URL or source.get('source_key') != source_key(URL)
            or source.get('platform_adapter') != 'jsonld' or source.get('kind') != 'json'
            or not enabled(source)):
        raise ValueError('unregistered_patternchess_source')
    window = collection_window()
    events = _events(fetch, window.end.date() + timedelta(days=1))
    calendar = _calendar(fetch)
    if events and not calendar:
        raise ValueError('patternchess_incomplete_calendar')
    records = {}
    for item in events.values():
        if item.get('status') != 'scheduled' or item.get('is_deleted') != 0:
            continue
        occurrences = item.get('occurrences')
        if not isinstance(occurrences, list) or not occurrences:
            raise ValueError('patternchess_occurrences_missing')
        narrative = description(item.get('description'))
        for occurrence in occurrences:
            row = _occurrence(item, occurrence, calendar, source, window, narrative)
            if row:
                if row['id'] in records:
                    raise ValueError('patternchess_occurrence_identity_conflict')
                records[row['id']] = row
    return sorted(records.values(), key=lambda row: (row['starts_at'], row['id']))
