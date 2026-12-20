"""Exact Yavapai Arts public list contract, using the existing HTML checkpoint.

The publisher stores a UTC *date container* and a separate Arizona wall clock.
Untimed exhibitions/academic dates are not fabricated timed occurrences.
"""
from datetime import datetime
import json
import re
from time import monotonic
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from roomquest.collection_window import collection_window
from roomquest.mapsee_adapter import record
from roomquest.registered_native_content import attach, retain_html_schedule

SOURCE = 'https://ycarts.org/events'
API = 'https://ycarts.org/api/events?limit=2000'
ZONE = ZoneInfo('America/Phoenix')
# Conflicting official college announcement: 7PM vs calendar 7:30PM.
HELD_IDS = {'7b0ec8c1-00c7-4c22-9f8f-0e617eed9a40'}


def fail(reason):
    raise ValueError('yavapai_arts_' + reason)


def page_script(url, body):
    if url != SOURCE:
        return None
    soup = BeautifulSoup(body, 'html.parser')
    scripts = [s['src'] for s in soup.select('script[src]') if re.fullmatch(
        r'/_next/static/chunks/app/events/page-[a-zA-Z0-9]+\.js', s['src'])]
    if len(scripts) != 1 or 'Yavapai College Arts' not in soup.get_text(' ', strip=True):
        return None
    return 'https://ycarts.org' + scripts[0]


def supports_listing(url, body):
    return page_script(url, body) is not None


def clock(value):
    match = re.fullmatch(r'(\d{1,2})(?::(\d{2}))?\s*(am|pm)', value.strip(), re.I)
    if not match:
        fail('clock_unverified')
    hour, minute = int(match[1]), int(match[2] or 0)
    if not 1 <= hour <= 12 or minute > 59:
        fail('clock_unverified')
    return hour % 12 + (12 if match[3].lower() == 'pm' else 0), minute


def venue(location, body):
    text = ' '.join(BeautifulSoup(body, 'html.parser').stripped_strings)
    if location == 'YC Prescott Art Gallery' or location == 'Jim & Linda Lee Performing Arts Center' or re.fullmatch(
            r'Jim & Linda Lee Performing Arts Center[, |]+1100 E\.? Sheldon St(?:reet)?\.?[ ,]+Prescott[ ,]+AZ(?: 86301)?', location):
        street, city = '1100 E. Sheldon Street, Prescott, AZ 86301', 'Prescott'
        if street not in text or 'Building 16' not in text:
            fail('venue_evidence_missing')
        return street, city
    if location == 'Patty McMullen-Mikles Art Gallery, Verde Valley Campus':
        street, city = '601 Black Hills Drive, Clarkdale, AZ', 'Clarkdale'
        if street not in text or 'Patty McMullen-Mikles Art Gallery' not in text:
            fail('venue_evidence_missing')
        return street, city
    return None


def parse(source, body, payload):
    rows = json.loads(payload)
    if not isinstance(rows, list) or len(rows) >= 2000:
        fail('inventory_incomplete')
    seen, output = set(), []
    window = collection_window()
    for row in rows:
        if not isinstance(row, dict):
            fail('row_invalid')
        identity = row.get('id')
        if not isinstance(identity, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,180}', identity) or identity in seen:
            fail('identity_conflict')
        seen.add(identity)
        if row.get('hidden') is not False or row.get('eventType') not in ('performance', 'concert', 'gallery'):
            continue
        if identity in HELD_IDS or not row.get('time') or row.get('isRecurring') is not False:
            continue
        raw_date = row.get('date', '')
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.000Z', raw_date):
            fail('date_unverified')
        day = datetime.fromisoformat(raw_date[:10])
        # Skip distant dates before interpreting their optional clock/venue.
        if not window.start.date() <= day.date() <= window.end.date():
            continue
        clocks = re.split(r'\s*[-–—]\s*', row['time'])
        if len(clocks) not in (1, 2):
            fail('clock_unverified')
        start = day.replace(hour=clock(clocks[0])[0], minute=clock(clocks[0])[1], tzinfo=ZONE)
        end = None
        if len(clocks) == 2:
            end = day.replace(hour=clock(clocks[1])[0], minute=clock(clocks[1])[1], tzinfo=ZONE)
            if end <= start:
                fail('end_unverified')
        if row.get('endDate') and row['endDate'][:10] != raw_date[:10]:
            continue
        location = row.get('location', '')
        address = venue(location, body)
        if not address:
            continue
        url = SOURCE + '?' + urlencode({'event': identity})
        result = record(row.get('title'), start.isoformat(), end.isoformat() if end else None,
                        location, address[0], address[1], url, identity, row['eventType'])
        if result:
            retain_html_schedule(result, row['title'], start, end, local_clock=True,
                                 source_timezone='America/Phoenix', venue_name=location,
                                 venue_address=address[0], venue_city=address[1])
            attach(result, source, description_value=row.get('description'),
                   image_value=row.get('flyerUrl') if row.get('flyerIsPublic') is True and row.get('noImage') is False else None,
                   evidence_url=url)
            output.append(result)
    return sorted(output, key=lambda r: (r['starts_at'], r['id']))


def stream(source, url, body, *, deadline_at=None, detail_limit=120, total_limit=None):
    script_url = page_script(url, body)
    if not script_url or (total_limit is not None and total_limit < 3):
        fail('request_limit')
    script = yield (script_url, 'application/javascript,text/javascript')
    # Both the native listing and event deep-link contract must remain published.
    if 'fetch("/api/events?limit=2000",{cache:"no-store"})' not in script or '.get("event")' not in script or '.find(t=>t.id===e)' not in script:
        fail('api_contract_changed')
    if deadline_at is not None and monotonic() >= deadline_at:
        raise ValueError('collection_deadline')
    payload = yield (API, 'application/json')
    return parse(source, body, payload)
