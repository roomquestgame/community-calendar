"""Exact Museum of the Coastal Bend Sitefinity calendar.

Only publisher-labelled dates/times and the verified museum venue are used.
All selected detail pages must complete; no guessed URL dates, APIs or schedules.
"""
from datetime import datetime, timedelta
import re
from time import monotonic
from urllib.parse import urljoin, urlsplit
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from roomquest.collection_window import calendar_anchor
from roomquest.event_description import description
from roomquest.mapsee_adapter import record
from roomquest.registration_formats import source_key

URLS = (
    'https://museumofthecoastalbend.org/visit-mcb/events',
    'https://www.museumofthecoastalbend.org/visit-mcb/events',
)
HOSTS = ('museumofthecoastalbend.org', 'www.museumofthecoastalbend.org')
TYPE = 'Telerik.Sitefinity.Events.Model.Event'
VENUE = 'Museum of the Coastal Bend'
ADDRESS = '2200 E Red River Street, Victoria, TX 77901'
ZONE = ZoneInfo('America/Chicago')
DAY = r'[A-Za-z]+ [0-9]{1,2}, [0-9]{4}'
CLOCK = r'(?:1[0-2]|0?[1-9])(?::[0-5][0-9])?'
PERIOD = r'[ap]\.?m\.?'
TIME = re.compile(r'^(' + CLOCK + r')\s*(' + PERIOD + r')?'
                  r'(?:\s*[-–]\s*(' + CLOCK + r')\s*(' + PERIOD + r'))?'
                  r'(?=\s|$)', re.I)


def allowed_hosts(url):
    if url not in URLS:
        raise ValueError('unregistered_html_source')
    return HOSTS


def text(node, selector=None):
    element = node.select_one(selector) if selector else node
    return element.get_text(' ', strip=True) if element else ''


def page(payload):
    if not isinstance(payload, str) or len(payload.encode('utf-8')) > 3_000_000:
        raise ValueError('victoria_calendar_payload_invalid')
    soup = BeautifulSoup(payload, 'html.parser')
    # This is the publisher's Windows timezone identity, not its current UTC
    # offset (which would be wrong for summer events).
    if not re.search(r'"timeZoneId"\s*:\s*"Central Standard Time"', payload):
        raise ValueError('victoria_calendar_timezone_changed')
    visible = soup.get_text(' ', strip=True)
    if (not soup.select_one('img[alt="Museum of the Coastal Bend header logo"]') or
            not re.search(r'2200 E\.? Red River Street\s+Victoria,\s*TX 77901', visible)):
        raise ValueError('victoria_calendar_venue_changed')
    return soup


def dates(label):
    match = re.fullmatch(r'Date\(s\):\s*(' + DAY + r')(?:\s*[-–]\s*(' + DAY + r'))?', label)
    if not match:
        raise ValueError('victoria_calendar_date_changed')
    start = datetime.strptime(match[1], '%B %d, %Y').date()
    end = datetime.strptime(match[2], '%B %d, %Y').date() if match[2] else start
    if end != start:
        raise ValueError('victoria_calendar_occurrence_schedule_missing')
    return start


def clock(value, period):
    if not period:
        raise ValueError('victoria_calendar_meridiem_missing')
    value = value + period.replace('.', '').upper()
    return datetime.strptime(value, '%I:%M%p' if ':' in value else '%I%p').time()


def times(summary, day):
    match = TIME.match(summary)
    if not match or (not match[2] and not match[4]):
        raise ValueError('victoria_calendar_time_changed')
    start = datetime.combine(day, clock(match[1], match[2] or match[4]))
    end = datetime.combine(day, clock(match[3], match[4])) if match[3] else None
    # A shared trailing meridiem cannot infer crossing noon or midnight.
    if end is not None and not timedelta(0) < end - start <= timedelta(hours=12):
        raise ValueError('victoria_calendar_time_range_ambiguous')
    return start, end


def detail_url(value, base):
    url = urljoin(base, value)
    parts = urlsplit(url)
    if (parts.scheme != 'https' or parts.hostname not in HOSTS
            or parts.username or parts.password or parts.port or parts.query or parts.fragment
            or not re.fullmatch(r'/visit-mcb/events/event/[0-9]{4}/[0-9]{2}/[0-9]{2}/default-calendar/[a-z0-9-]+', parts.path)):
        raise ValueError('victoria_calendar_link_changed')
    return url


def collect(source, fetch, *, deadline_at=None, listing=None):
    url = source['feed_url']
    if url not in URLS or source.get('source_key') != source_key(url):
        raise ValueError('unregistered_html_source')
    soup = page(listing if listing is not None else fetch(url, 'text/html'))
    # New pagination means the observed page is no longer a complete inventory.
    if soup.select('.sf_pager, .sfPager, [class*="Pager"], [class*="pager"], a[rel="next"]'):
        raise ValueError('victoria_calendar_pagination_changed')
    cards = soup.select('li.sfeventListItem[data-sf-id][data-sf-type="' + TYPE + '"]')
    if not cards or len(cards) > 40:
        raise ValueError('victoria_calendar_inventory_changed')
    today = calendar_anchor(datetime.now(ZONE)).date()
    output = []
    seen = set()
    for card in cards:
        title = text(card, '.sfeventTitle')
        identity = card.get('data-sf-id', '')
        link = card.select_one('.sfeventTitle a[href]')
        if not title or not re.fullmatch(r'[0-9a-f-]{36}', identity) or link is None or identity in seen:
            raise ValueError('victoria_calendar_identity_changed')
        seen.add(identity)
        # A facility closure or cancellation is not an attendance opportunity.
        if re.search(r'^(?:closed\b|cancelled\b|canceled\b)', title, re.I):
            continue
        day = dates(text(card, '.sfeventMetaInfo'))
        start, end = times(text(card, '.sfeventContent'), day)
        href = detail_url(link['href'], url)
        if not today <= day <= today + timedelta(days=60):
            continue
        if deadline_at is not None and monotonic() + 5 >= deadline_at:
            raise ValueError('collection_deadline')
        detail = page(fetch(href, 'text/html'))
        nodes = detail.select('[data-sf-type="' + TYPE + '"][data-sf-id="' + identity + '"]')
        if len(nodes) != 1 or text(nodes[0], '.sfeventTitle') != title:
            raise ValueError('victoria_calendar_detail_identity_changed')
        node = nodes[0]
        if dates(text(node, '.sfeventDatesLocationContacts')) != day:
            raise ValueError('victoria_calendar_detail_date_changed')
        body = node.select_one('[data-sf-field="Content"]')
        if body is None:
            raise ValueError('victoria_calendar_description_missing')
        # Scope is museum programs at the publisher's verified premises. An
        # explicit alternate location is a new evidence contract, not a default.
        if (node.select('[data-sf-field="Street"], [data-sf-field="City"]') or
                re.search(r'\b(?:off[- ]site|online event|virtual event|via zoom)\b',
                          title + ' ' + text(body), re.I)):
            raise ValueError('victoria_calendar_location_changed')
        row = record(title, start, end, VENUE, ADDRESS, 'Victoria', href,
                     identity, tz=ZONE.key)
        if row:
            row['description'] = description(text(card, '.sfeventContent') + '\n' + str(body))
            output.append(row)
    if not output:
        raise ValueError('no_extractable_events')
    return sorted(output, key=lambda row: (row['starts_at'], row['id']))

