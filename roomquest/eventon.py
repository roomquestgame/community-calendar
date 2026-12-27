"""Read publisher-advertised EventON calendars through a bounded contract."""
from datetime import datetime
import json
import re
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

from roomquest.mapsee_adapter import address, record

HOST = 'jamesriverpark.org'
CALENDAR = f'https://{HOST}/events/'
ENDPOINT = f'https://{HOST}/?evo-ajax=eventon_init_load'
CALENDAR_ID = 'evcal_calendar_277'
REEDY_CREEK = '4001 Riverside Dr, Richmond, VA 23225'


def _calendar_id(document):
    ids = {node.get('id') for node in document.select('[id^="evcal_calendar_"]')
           if re.fullmatch(r'evcal_calendar_[1-9][0-9]{0,9}', node.get('id', ''))}
    if len(ids) != 1:
        raise ValueError('eventon_calendar_missing')
    return next(iter(ids))


def calendar_form(page, calendar_id=CALENDAR_ID):
    document = BeautifulSoup(page, 'html.parser')
    calendar = document.find(id=calendar_id)
    global_data = document.select_one('#evo_global_data[data-d]')
    nonce = re.search(r'var evo_general_params = (\{[^\n]+?\});', page)
    if calendar is None or global_data is None or nonce is None:
        raise ValueError('eventon_calendar_missing')
    settings = calendar.select_one('.evo_cal_data[data-sc]')
    if settings is None:
        raise ValueError('eventon_calendar_missing')
    token = json.loads(nonce[1]).get('n', '')
    if not re.fullmatch(r'[a-zA-Z0-9]{8,24}', token):
        raise ValueError('invalid_eventon_calendar_nonce')

    def fields(value, name):
        if isinstance(value, dict):
            for key, item in value.items():
                if not re.fullmatch(r'[a-zA-Z0-9_-]+', key):
                    raise ValueError('invalid_eventon_calendar_settings')
                yield from fields(item, f'{name}[{key}]')
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield from fields(item, f'{name}[{index}]')
        else:
            yield name, '' if value is None else str(value)

    return dict([('nonce', token), *fields(json.loads(global_data['data-d']), 'global'),
                 *fields(json.loads(settings['data-sc']), f'cals[{calendar_id}][sc]')])


def contract(url, page):
    """Return only an exact same-host public EventON request advertised by HTML."""
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
        raise ValueError('invalid_eventon_calendar')
    document = BeautifulSoup(page, 'html.parser')
    calendar_id = _calendar_id(document)
    match = re.search(r'var evo_general_params = (\{[^\n]+?\});', page)
    if match is None:
        raise ValueError('eventon_calendar_missing')
    try:
        params = json.loads(match[1])
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError('invalid_eventon_calendar') from exc
    origin = urlunsplit((parts.scheme, parts.netloc, '/', '', ''))
    if (not isinstance(params, dict)
            or params.get('evo_ajax_url') != '/?evo-ajax=%%endpoint%%'
            or params.get('ajaxurl') != origin + 'wp-admin/admin-ajax.php'):
        raise ValueError('invalid_eventon_calendar')
    return {
        'calendar_id': calendar_id,
        'endpoint': origin + '?evo-ajax=eventon_init_load',
        'form': calendar_form(page, calendar_id),
    }


def supports_listing(url, page):
    try:
        _listing_contract(url, page)
        return True
    except (ValueError, TypeError, KeyError, RecursionError):
        return False


def _static_list(url, page):
    """Recognize the publisher's already rendered, month-separated Event List.

    This is deliberately not a generic scrape of arbitrary EventON pages. The
    rolling list must contain its occurrence cards in the original response;
    we cannot collect AJAX placeholders or follow speculative detail URLs.
    """
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
        raise ValueError('invalid_eventon_calendar')
    document = BeautifulSoup(page, 'html.parser')
    calendars = document.find_all(id=_calendar_id(document))
    if len(calendars) != 1:
        raise ValueError('eventon_calendar_missing')
    calendar = calendars[0]
    if not {'list_cal', 'ajde_evcal_calendar'} <= set(calendar.get('class', [])):
        raise ValueError('eventon_calendar_missing')
    months = calendar.select('.sep_month_events')
    cards = calendar.select('.eventon_list_event[data-event_id][data-time]')
    if not months or not cards or len(cards) > 100:
        raise ValueError('incomplete_eventon_calendar')
    if any(card.find_parent(class_='sep_month_events') not in months for card in cards):
        raise ValueError('incomplete_eventon_calendar')
    if len(calendar.select('.eventon_list_event[data-event_id], .eventon_list_event[data-time]')) != len(cards):
        raise ValueError('incomplete_eventon_calendar')
    if calendar.select_one('.evo_load_more, .evcal_load_more, .evoloadmore, .evo_lm_btn') or any(
            re.fullmatch(r'(?:load|show|view) more(?: events)?|next month',
                         item.get_text(' ', strip=True), re.I)
            for item in calendar.select('a, button')):
        raise ValueError('incomplete_eventon_calendar')
    identities = [(card['data-event_id'], card['data-time']) for card in cards]
    if len(set(identities)) != len(identities) or any(
            not re.fullmatch(r'[1-9][0-9]{0,11}', identity)
            or not re.fullmatch(r'[0-9]{9,11}-[0-9]{9,11}', times)
            for identity, times in identities):
        raise ValueError('invalid_eventon_occurrence')
    return cards


def _listing_contract(url, page):
    # Preserve the existing complete AJAX contract whenever it is advertised.
    # Older server-rendered lists need no second request at all.
    try:
        return contract(url, page)
    except (ValueError, TypeError, KeyError, RecursionError):
        return {'cards': _static_list(url, page)}


def parse(payload, *, host=HOST, calendar=CALENDAR, calendar_id=CALENDAR_ID, city='Richmond'):
    document = json.loads(payload)
    if isinstance(document, dict) and document.get('status') == 'bad':
        message = str(document.get('msg', '')).casefold()
        if 'nonce' in message and ('fail' in message or 'invalid' in message):
            raise ValueError('eventon_nonce_unavailable')
        raise ValueError('invalid_eventon_calendar')
    data = document['cals'][calendar_id]
    if not isinstance(data['json'], list) or len(data['json']) > 100:
        raise ValueError('invalid_eventon_calendar')
    page = BeautifulSoup(data['html'], 'html.parser')
    cards = page.select('.eventon_list_event[data-event_id][data-time]')
    if len(cards) != len(data['json']):
        raise ValueError('incomplete_eventon_calendar')
    return _parse_cards(cards, host=host, city=city)


def _parse_cards(cards, *, host, city, static=False):
    result = []
    for card in cards:
        def value(name):
            node = card.select_one(f'[itemprop="{name}"]')
            if node is None:
                raise ValueError('invalid_eventon_occurrence')
            return node.get('content') or node.get('href') or node.get_text(' ', strip=True)

        status = value('eventStatus')
        if (static and status not in ('https://schema.org/EventScheduled', 'http://schema.org/EventScheduled')) or (
                not static and not status.endswith('/EventScheduled')):
            continue
        if static and card.select_one('[itemprop="eventAttendanceMode"]') and not value(
                'eventAttendanceMode').endswith('/OfflineEventAttendanceMode'):
            continue
        url = value('url')
        parsed = urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != host or parsed.username or parsed.password:
            raise ValueError('invalid_eventon_occurrence')
        dates = [value(field) for field in ('startDate', 'endDate')]
        # Date-only listings don't establish a timed occurrence. Do not infer
        # one from EventON's all-day placeholder epochs (or discard timed peers).
        if static and all(re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}', day) for day in dates):
            continue
        times = []
        for raw in dates:
            iso = re.sub(r'(?<=[T+-])(\d)(?=:)', r'0\1', raw)
            iso = re.sub(r'^(\d{4})-(\d{1,2})-(\d{1,2})T',
                         lambda m: f'{m[1]}-{int(m[2]):02}-{int(m[3]):02}T', iso)
            timestamp = datetime.fromisoformat(iso)
            if timestamp.utcoffset() is None:
                raise ValueError('invalid_eventon_occurrence')
            times.append(iso)
        if static and any(datetime.fromisoformat(iso).timestamp() != int(epoch)
                          for iso, epoch in zip(times, card['data-time'].split('-'))):
            raise ValueError('invalid_eventon_occurrence')
        title = card.select_one('.evcal_event_title')
        place = card.select_one('[itemprop="location"] [itemprop="name"]')
        if title is None:
            raise ValueError('invalid_eventon_occurrence')
        title_text = title.get_text(' ', strip=True)
        street = value('streetAddress') if card.select_one('[itemprop="streetAddress"]') else ''
        venue = place.get_text(' ', strip=True) if place else ''
        event_city = city
        if static:
            # Only the event's own Place can supply venue/address evidence;
            # organizer or unrelated addresses elsewhere in the card cannot.
            location = card.select_one('[itemprop="location"][itemtype$="/Place"]')
            def location_value(name):
                node = location.select_one(f'[itemprop="{name}"]') if location else None
                return (node.get('content') or node.get_text(' ', strip=True)) if node else ''
            venue = location_value('name')
            fields = {key: location_value(key) for key in ('streetAddress', 'addressLocality',
                                                          'addressRegion', 'postalCode', 'addressCountry')}
            street = address(fields)
            event_city = fields['addressLocality']
            if not venue and not street:
                continue
        lat = lng = None
        if host == HOST and (street.casefold() == '4001 riverside dr' or
                (not street and title_text == 'Invasive Plant Removal at Reedy Creek')):
            venue = venue or 'Reedy Creek Parking Lot'
            street, lat, lng = REEDY_CREEK, 37.523206968014, -77.470957654180
        event = record(title_text, *times, venue,
                       street, event_city, url, f'{card["data-event_id"]}:{times[0]}',
                       'Helping' if not static else '', lat, lng)
        if event:
            result.append(event)
    return result


def collect(source, fetch, *, body=None, deadline_at=None):
    """Collect the exact advertised EventON form or bounded rendered list."""
    listing = source.get('feed_url')
    parts = urlsplit(listing or '')
    if (source.get('platform_adapter') != 'eventon' or source.get('kind') != 'json'
            or parts.scheme != 'https' or not parts.hostname):
        raise ValueError('unregistered_eventon_source')
    page = body if body is not None else fetch(listing, 'text/html,application/xhtml+xml')
    spec = _listing_contract(listing, page)
    if 'cards' in spec:
        return _parse_cards(spec['cards'], host=parts.netloc, city='', static=True)
    payload = fetch(spec['endpoint'], 'application/json', calendar_form=spec['form'])
    return parse(payload, host=parts.netloc, calendar=listing,
                 calendar_id=spec['calendar_id'], city='')
