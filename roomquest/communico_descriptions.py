"""Match a registered Communico feed to its public calendar's bulk event bodies.

Called on ordinary collection for an eligible source using its existing policy.
ICS owns membership, times and expiry. A listing never introduces a new event.
"""
import json
import re
from datetime import datetime, timedelta
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.communico_links import feed_settings
from roomquest.event_description import MAX_EVENT_DESCRIPTION_CHARACTERS

MAX_DAYS = 90
MAX_ROWS = 1000
RECOVERY_GROUP = 64
# Some Communico ICS exports encode Windows-1252 punctuation as C1 controls.
# Use this solely to compare the two publisher fields; output uses the JSON text.
C1_PUNCTUATION = {n: bytes([n]).decode('cp1252') for n in range(128, 160)
                  if n not in (129, 141, 143, 144, 157)}
BLOCKS = ('p', 'div', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote')


def paragraphs(markup):
    if not isinstance(markup, str) or not markup.strip():
        return ''
    soup = BeautifulSoup(markup, 'html.parser')
    for tag in soup.select('script, style, template, noscript, nav, .navigation'):
        tag.decompose()
    for tag in soup.find_all('br'):
        tag.replace_with('\n\n')
    for tag in soup.find_all(BLOCKS):
        tag.insert_after('\n\n')
    pieces = (' '.join(part.split()) for part in re.split(r'\n\s*\n', soup.get_text()))
    return '\n\n'.join(part for part in pieces if part)[:MAX_EVENT_DESCRIPTION_CHARACTERS]


def _zone(calendar, fallback):
    # The listing returns local wall clocks and its ts field treats them as UTC.
    # Use the publisher's ICS VTIMEZONE instead of assuming the server timezone.
    zones = {match.group(1).strip() for block in re.findall(
        r'(?ms)^BEGIN:VTIMEZONE\r?$\n(.*?)^END:VTIMEZONE\r?$', calendar)
        for match in re.finditer(r'(?m)^TZID:([^\r\n]+)', block)}
    if len(zones) > 1 or (fallback and zones and fallback not in zones):
        return None
    value = next(iter(zones), fallback)
    if not value:
        return None
    try:
        return ZoneInfo(value)
    except (ValueError, ZoneInfoNotFoundError):
        return None


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value)
        return instant if instant.utcoffset() is not None else None
    except ValueError:
        return None


def _options(filters):
    # The public calendar supports search but has no corresponding tag filter.
    if filters.get('tags') or set(filters) - {'location', 'ages', 'types', 'days', 'term', 'tags'}:
        return None
    options = {'private': False}
    term = filters.get('term', '')
    if not isinstance(term, str) or (term and not 3 <= len(term) <= 100):
        return None
    if term:
        options['search'] = term
    for key, param in [('location', 'locations'), ('ages', 'ages'), ('types', 'types')]:
        values = filters.get(key)
        if not isinstance(values, list) or not 0 < len(values) <= 100:
            return None
        if values == ['all']:
            continue
        if not all(isinstance(v, str) and 0 < len(v) <= 100 and v != 'all' for v in values):
            return None
        # The publisher UI encodes labels inside the request JSON.
        options[param] = values if key == 'location' else [quote(v, safe="~()*!.'-") for v in values]
    return options


def _attach(row, body):
    if body:
        row['ical_detail_description_v1'] = {'source_text': row.get('description') or ''}
        row['description'] = body


def _restore(eligible, unresolved, read_evidence):
    from roomquest.preview_worker import PreviewError

    if not read_evidence:
        return  # Standalone previews have no lease and cannot replace stored events.
    ordered = sorted(unresolved)
    for start in range(0, len(ordered), RECOVERY_GROUP):
        group = ordered[start:start + RECOVERY_GROUP]
        keys = [{'id': uid, 'starts_at': eligible[uid][0]['starts_at']} for uid in group]
        offset = 0
        while offset < len(keys):
            response = read_evidence(keys, offset)
            if not isinstance(response, dict) or not isinstance(response.get('events'), list):
                raise PreviewError('incomplete_communico_recovery')
            events = response['events']
            if len(events) > len(keys):
                raise PreviewError('incomplete_communico_recovery')
            for event in events:
                if not isinstance(event, dict) or event.get('id') not in group:
                    raise PreviewError('invalid_communico_recovery')
                row = eligible[event['id']][0]
                # The RPC only returns accepted, authorized, marked source rows.
                # A new/different occurrence is allowed to keep its native text.
                if (event.get('source_text') == (row.get('description') or '')
                        and event.get('event_url') == row['event_url'] and event.get('title') == row['title']
                        and _instant(event.get('starts_at')) == _instant(row['starts_at'])
                        and _instant(event.get('ends_at')) == _instant(row['ends_at'])
                        and event.get('venue_name') == row.get('venue_name')
                        and isinstance(event.get('description'), str)
                        and 0 < len(event['description']) <= MAX_EVENT_DESCRIPTION_CHARACTERS):
                    _attach(row, event['description'])
            next_offset = response.get('next_offset')
            if next_offset is None and response.get('truncated') is False:
                break
            if (type(next_offset) is not int or not offset < next_offset < len(keys)
                    or response.get('truncated') is not True):
                raise PreviewError('incomplete_communico_recovery')
            offset = next_offset


def enrich(source, rows, calendar, fetch, deadline, *, read_evidence=None):
    settings = feed_settings(source.get('feed_url'))
    if (source.get('ical_detail_recovery_enabled') is not True or source.get('ical_content_reuse_enabled') is not True
            or source.get('ical_detail_enrichment_enabled') is not True or not settings or not rows
            or source.get('kind') != 'ical' or source.get('platform_adapter') != 'ical'):
        return
    if (source.get('incremental_snapshot') or {}).get('ical_detail_evidence_exists') is False:
        read_evidence = None
    origin, filters = settings
    options = _options(filters)
    zone = _zone(calendar, source.get('timezone'))
    eligible, ambiguous = {}, set()
    for row in rows:
        uid = row.get('id')
        start, end = _instant(row.get('starts_at')), _instant(row.get('ends_at'))
        if not (isinstance(uid, str) and re.fullmatch(r'[1-9][0-9]{4,9}', uid)
                and row.get('event_url') == f'{origin}/event/{uid}' and start and end
                and len(row.get('description') or '') <= 200):
            continue
        if zone:
            start = start.astimezone(zone).replace(tzinfo=None)
            end = end.astimezone(zone).replace(tzinfo=None)
        if uid in eligible:
            ambiguous.add(uid)
        eligible[uid] = (row, start, end)
    for uid in ambiguous:
        eligible.pop(uid)
    if not eligible:
        return
    if not zone or options is None:
        _restore(eligible, eligible, read_evidence)
        return
    first = min(start.date() for _, start, _ in eligible.values())
    last = min(max(start.date() for _, start, _ in eligible.values()), first + timedelta(days=MAX_DAYS - 1))
    selected = {uid for uid, (_, start, _) in eligible.items() if start.date() <= last}
    options.update(date=first.isoformat(), days=(last - first).days + 1)
    url = origin + '/eeventcaldata?' + urlencode({
        'event_type': 0, 'req': json.dumps(options, separators=(',', ':'))})
    try:
        payload = fetch(url, 'application/json', respect_robots=True,
                        allowed_hosts=(urlsplit(origin).hostname,), deadline_at=deadline)
        items = json.loads(payload)
        if not isinstance(items, list) or len(items) > MAX_ROWS:
            raise ValueError('invalid_communico_listing')
    except (OSError, ValueError) as exc:
        if str(exc) not in ('robots_denied', 'publisher_http_401', 'publisher_http_403'):
            _restore(eligible, eligible, read_evidence)
        return

    accepted = {}
    seen = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        uid = str(item.get('id', ''))
        if uid not in selected:
            continue
        if uid in seen:
            accepted.pop(uid, None)
            continue
        seen.add(uid)
        row, start, end = eligible[uid]
        if (item.get('private_event') not in (0, '0') or item.get('changed') not in (None, 0, '0')):
            # A privacy or cancellation signal must not restore cached prose.
            accepted[uid] = ''
            continue
        if (('locations' in options and str(item.get('location_id')) not in options['locations'])
                or item.get('url') != row['event_url'] or not isinstance(item.get('title'), str)
                or item['title'].strip() != row['title'].strip()
                or item.get('raw_start_time') != start.isoformat(sep=' ')
                or item.get('raw_end_time') != end.isoformat(sep=' ')
                or 'description' not in item or 'long_description' not in item):
            continue
        short = paragraphs(item['description'])
        original = ' '.join((row.get('description') or '').translate(C1_PUNCTUATION).split())
        if original != ' '.join(short.split()):
            # If the primary already extends the actual teaser, keep the richer
            # native field. A conflicting or stale secondary record is inconclusive.
            if short and ' '.join(short.split()) in original:
                accepted[uid] = ''
            continue
        raw_body = item['long_description']
        if raw_body is not None and not isinstance(raw_body, str):
            continue
        body = paragraphs(raw_body)
        # A matched record with an explicit empty native field is a real removal.
        if not body or body == short:
            accepted[uid] = ''
            continue
        full = body if not short or body.casefold().startswith(short.casefold()) else short + '\n\n' + body
        accepted[uid] = full[:MAX_EVENT_DESCRIPTION_CHARACTERS]

    _restore(eligible, eligible.keys() - accepted.keys(), read_evidence)
    for uid, text in accepted.items():
        _attach(eligible[uid][0], text)
