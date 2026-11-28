"""Collect the public output of Tickera's standard WordPress calendar add-on."""
from ast import literal_eval
from datetime import datetime
import html
import json
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.mapsee_adapter import record
from roomquest.registration_formats import provider_calendar_destination

PLUGIN = '/wp-content/plugins/tickera-event-calendar/'
CORE = '/wp-content/plugins/tickera/'
_STRING = r"'(?:\\.|[^'\\])*'"


def _origin(url):
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname or parts.username or parts.password:
        raise ValueError('invalid_tickera_calendar')
    return urlunsplit((parts.scheme, parts.netloc, '/', '', ''))


def calendar_destination(url, page):
    """Follow one advertised calendar only when the page proves Tickera."""
    if CORE not in page and PLUGIN not in page:
        return None
    _origin(url)
    return provider_calendar_destination(url, page)


def _events_scripts(page):
    if PLUGIN not in page or 'id=\'tc_calendar\'' not in page and 'id="tc_calendar"' not in page:
        raise ValueError('tickera_calendar_missing')
    document = BeautifulSoup(page, 'html.parser')
    matches = [node.get_text() for node in document.find_all('script')
               if 'new FullCalendar.Calendar' in node.get_text() and re.search(r'\bevents\s*:\s*\[', node.get_text())]
    if not matches or len(matches) > 20:
        raise ValueError('tickera_calendar_missing')
    arrays = []
    for script in matches:
        match = re.search(
            r'\bevents\s*:\s*\[(.*?)\]\s*,?\s*(?:eventDidMount|eventClick|eventMouseEnter|\}\s*\))',
            script, re.S)
        if match is None or len(match[1]) > 2_000_000:
            raise ValueError('invalid_tickera_calendar')
        arrays.append(match[1])
    return arrays


def supports_listing(url, page):
    try:
        _origin(url)
        _events_scripts(page)
        return True
    except (ValueError, TypeError, AttributeError):
        return False


def _value(block, name, required=True):
    match = re.search(rf'\b{re.escape(name)}\s*:\s*({_STRING})', block)
    if match is None:
        if required:
            raise ValueError('invalid_tickera_event')
        return ''
    try:
        value = literal_eval(match[1])
    except (ValueError, SyntaxError) as exc:
        raise ValueError('invalid_tickera_event') from exc
    if not isinstance(value, str) or len(value) > 20_000:
        raise ValueError('invalid_tickera_event')
    return html.unescape(value).strip()


def timezone(page, fetch, url):
    payload = fetch(urljoin(_origin(url), 'wp-json/'), 'application/json')
    try:
        zone = json.loads(payload).get('timezone_string')
        ZoneInfo(zone)
    except (ValueError, TypeError, AttributeError, ZoneInfoNotFoundError) as exc:
        raise ValueError('source_timezone_required') from exc
    return zone


def parse(page, *, url, zone, retain_original=False):
    listing_host = urlsplit(url).hostname
    scripts = _events_scripts(page)
    if not any(script.strip() for script in scripts):
        return []  # Valid empty refresh; registration still requires events.
    blocks = [block for script in scripts
              for block in re.findall(r'\{([^{}]{1,100000})\}', script, re.S)]
    # Collect the configured calendar array (which may be category-filtered),
    # not an assumed publisher-wide archive. Normalization drops past events.
    if not blocks or len(blocks) > 1000:
        raise ValueError('invalid_tickera_calendar')
    rows = []
    identities = {}
    for block in blocks:
        title = _value(block, 'title')
        start = _value(block, 'start')
        end = _value(block, 'end', False) or None
        event_url = _value(block, 'url')
        image = _value(block, 'backgroundImage', False)
        parts = urlsplit(event_url)
        if parts.scheme != 'https' or parts.hostname != listing_host or parts.username or parts.password:
            raise ValueError('invalid_tickera_event')
        # Reject timestamps outside the documented local wall-time shape.
        for stamp in (start, end):
            if stamp is not None:
                datetime.strptime(stamp, '%Y-%m-%d %H:%M')
        item = record(title, start, end, '', '', '', event_url, event_url, tz=zone)
        if item is not None:
            if image:
                image_parts = urlsplit(image)
                if image_parts.scheme == 'https' and image_parts.hostname and not image_parts.username and not image_parts.password:
                    item['image_url'] = image
            signature = (title, start, end, event_url, item.get('image_url'))
            previous = identities.get(event_url)
            if previous is not None and previous != signature:
                raise ValueError('conflicting_tickera_event')
            if previous is None:
                identities[event_url] = signature
                if retain_original:
                    item['collector_event_content_v1'] = {
                        'version': 1, 'event_id': item['id'],
                        'facts': {
                            'title': item['title'], 'is_all_day': False,
                            'publisher_status': 'scheduled',
                            'starts_at_local': start.replace(' ', 'T') + ':00',
                            'ends_at_local': end.replace(' ', 'T') + ':00' if end else None,
                            'event_url': item['event_url'], 'source_image_url': item.get('image_url'),
                        },
                    }
                rows.append(item)
    return rows


def collect(source, fetch, *, body=None, deadline_at=None, retain_original=False):
    listing = source.get('feed_url')
    if source.get('platform_adapter') != 'tickera' or source.get('kind') != 'json':
        raise ValueError('unregistered_tickera_source')
    page = body if body is not None else fetch(listing, 'text/html,application/xhtml+xml')
    zone = timezone(page, fetch, listing)
    rows = parse(page, url=listing, zone=zone, retain_original=retain_original)
    if retain_original and listing == 'https://motorcomusic.com/calendar/':
        # The registered single-venue calendar supplies its street in its footer.
        # The reviewed profile and current publisher page must corroborate it.
        street = '723 Rigsbee Avenue, Durham, NC 27701'
        if (source.get('publisher_default_venue') == 'Motorco Music Hall'
                and source.get('publisher_default_evidence') ==
                'Verified registration website https://motorcomusic.com/ matched reviewed venue address ' + street
                and any(node.get_text(' ', strip=True).splitlines()[0].strip() == '723 Rigsbee Avenue, Durham NC 27701'
                        for node in BeautifulSoup(page, 'html.parser').select('.ast-builder-html-element')
                        if node.get_text(' ', strip=True))):
            for row in rows:
                row.update(venue_name='Motorco Music Hall', venue_address=street)
                row['collector_event_content_v1']['facts'].update(venue_name=row['venue_name'], venue_address=street)
        from functools import partial
        from roomquest.publisher_detail_cache import enrich_occurrences
        enrich_occurrences(rows, source, fetch, deadline_at,
                           extract=partial(_detail_body, zone=zone),
                           namespace='tickera-detail-body-v1', apply=_attach_detail)
    return rows

def _detail_body(raw, row, *, zone):
    from roomquest.event_description import description
    from roomquest.mapsee_adapter import plain
    document = BeautifulSoup(raw, 'lxml')
    canonical = document.select('link[rel="canonical"]')
    title = document.select('article.type-tc_events h1')
    contents = document.select('article.type-tc_events .entry-content')
    if (len(canonical) != 1 or canonical[0].get('href') != row['event_url']
            or len(title) != 1 or len(contents) != 1):
        return None
    def normalized(value):
        return plain(value).replace('’', "'").casefold()
    if normalized(title[0].get_text(' ', strip=True)) != normalized(row['title']):
        return None
    start = datetime.fromisoformat(row['starts_at']).astimezone(ZoneInfo(zone))
    expected = start.strftime('%a %b %d, %Y %I:%M %p').casefold().replace(' 0', ' ')
    clocks = [h for h in contents[0].find_all('h3', recursive=False)
              if h.get_text(' ', strip=True).casefold().replace(' 0', ' ') == expected]
    if len(clocks) != 1:
        return None
    pieces = []
    for tag in clocks[0].find_next_siblings():
        if 'tickera' in tag.get('class', []) or tag.get_text(' ', strip=True).startswith('Our policies are'):
            break
        if tag.name == 'p':
            pieces.append(str(tag))
    return description(''.join(pieces))


def _attach_detail(row, text):
    row['description'] = text
    facts = row['collector_event_content_v1']['facts']
    facts['description'] = text
    facts.setdefault('publisher_details', {})['description_evidence_url'] = row['event_url']
