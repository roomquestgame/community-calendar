"""Event RSS collections with publisher-owned schedules on their linked pages."""
from datetime import date, datetime, timedelta
from html import escape
import json
import re
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from roomquest.collection_window import collection_window
from roomquest.event_description import description
from roomquest.feedzilla_pagination_checkpoint import MAX_TASKS
from roomquest.mapsee_adapter import address, plain, record
from roomquest import registered_html_calendar as html_calendar
from roomquest import reviewed_rss_items
from roomquest.registered_native_content import attach, retain_html_schedule
from roomquest.reviewed_series_schedules import SCHEDULES
from roomquest.visit_atlantic_city import DAYS, _days, _hours, _schedule_hours

RSS_PATH = re.compile(r'/(?:events?/(?:rss|feed)|(?:events?|calendar)\.rss)/?$', re.I)
ITEM_PATH = re.compile(r'/event/[^/?#]+/([1-9]\d*)/?$', re.I)
ATOM = '{http://www.w3.org/2005/Atom}'
DATE = r'\d{1,2}/\d{1,2}/\d{4}'


def accept(url, fallback):
    if RSS_PATH.search(urlsplit(url).path):
        return 'application/rss+xml,application/xml,text/xml,' + fallback
    return fallback


def log_transport_error(url, phase, error):
    parts = urlsplit(url)
    code = str(error)
    print(json.dumps({
        'event': 'event_rss_transport_error',
        'phase': phase,
        'host': (parts.hostname or '')[:253],
        'path': parts.path[:300],
        'reason': code if re.fullmatch(r'[a-z][a-z0-9_]{1,70}', code) else 'source_fetch_failed',
    }, sort_keys=True), flush=True)


def listings(url, body):
    """Return the whole verified feed's links; None leaves other formats to intake."""
    parts = urlsplit(url)
    if (not RSS_PATH.search(parts.path) or parts.query or parts.fragment
            or not isinstance(body, str) or not re.search(r'<rss[\s>]', body[:4096])):
        return None
    if len(body.encode()) > html_calendar.MAX_HTML_BYTES:
        raise ValueError('html_calendar_payload_limit')
    try:
        root = ElementTree.fromstring(body.lstrip('\ufeff \r\n\t'))
    except ElementTree.ParseError:
        return None
    channel = root.find('channel')
    if root.tag != 'rss' or channel is None or len(root.findall('channel')) != 1:
        return None
    if not re.search(r'\bevents?\b', channel.findtext('title', ''), re.I):
        return None
    if any('next' in node.get('rel', '').casefold().split()
           for node in channel.findall(ATOM + 'link')):
        raise ValueError('html_calendar_pagination_needed')
    ids = {}
    entries = {}
    for item in channel.findall('item'):
        link = html_calendar._public_url(item.findtext('link'), url)
        if not link or not item.findtext('title', '').strip():
            return None
        match = ITEM_PATH.fullmatch(urlsplit(link).path)
        if not match or urlsplit(link).query:
            return None
        key = match[1]
        if key in ids and html_calendar._url_key(ids[key]) != html_calendar._url_key(link):
            raise ValueError('html_calendar_detail_identity_conflict')
        ids.setdefault(key, link)
        tags = entries.setdefault(ids[key], [])
        for category in item.findall('category'):
            label = plain(category.text)
            if label and label not in tags:
                tags.append(label)
        if len(entries) + 1 > MAX_TASKS:
            raise ValueError('html_calendar_detail_limit')
    return entries


def manifest(url, body):
    entries = listings(url, body)
    return list(entries) if entries is not None else None


def _variables(payload, name):
    decoder = json.JSONDecoder()
    for marker in re.finditer(r'\bvar\s+' + name + r'\s*=\s*', payload):
        try:
            value, _ = decoder.raw_decode(payload, marker.end())
        except ValueError:
            continue
        yield value


def _label(soup, name):
    # Simpleview lists these fields in the event facts, separate from prose.
    values = set()
    for node in soup.select('li, dt'):
        if node.find(['ul', 'ol']):
            continue
        label = ' '.join(node.stripped_strings)
        prefix = name.casefold() + ':'
        if label.casefold().startswith(prefix):
            value = label[len(prefix):].strip()
            if not value and node.name == 'dt' and (dd := node.find_next_sibling('dd')):
                value = dd.get_text(' ', strip=True)
            if value:
                values.add(value)
    return values


def _item_identity(link, url):
    if not isinstance(link, str) or not link:
        return None
    parsed = urlsplit(urljoin(url, link))
    if parsed.scheme not in ('http', 'https') or parsed.netloc.casefold() != urlsplit(url).netloc.casefold():
        return None
    path = ITEM_PATH.fullmatch(parsed.path)
    return path[1] if path else None


def _date_label(value):
    """Compare equivalent short/long dates without guessing a year."""
    if re.fullmatch(rf'{DATE}(?:,\s*{DATE})*', value):
        return sorted(datetime.strptime(day.strip(), '%m/%d/%Y').date()
                      for day in value.split(','))
    for fmt in ('%B %d, %Y', '%A, %B %d, %Y'):
        try:
            return [datetime.strptime(value, fmt).date()]
        except ValueError:
            continue
    return None


def _detail_facts(url, payload):
    """Keep the matching Event and Simpleview fields needed for verified replay."""
    soup = html_calendar._html(payload)
    item_id = _item_identity(url, url)
    if not item_id:
        raise ValueError('html_calendar_detail_identity_conflict')
    if any(_item_identity(n.get('href'), url) != item_id
           for n in soup.select('link[rel~="canonical"]')):
        raise ValueError('html_calendar_detail_identity_conflict')
    matched = [node for node in html_calendar._document(payload) if html_calendar._event(node)
               and _item_identity(node.get('url') or node.get('@id'), url) == item_id]
    if len(matched) != 1 or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(matched[0].get('startDate'))):
        return None
    event = matched[0]
    if not isinstance(event.get('location'), dict) or not event.get('name'):
        return None
    data = [v for v in _variables(payload, 'data') if isinstance(v, dict)
            and str(v.get('recid')) == item_id]
    if len(data) > 1 or (data and plain(data[0].get('title')) != plain(event.get('name'))):
        raise ValueError('html_calendar_detail_identity_conflict')
    data = data[0] if data else {}
    data = {k: data[k] for k in ('title', 'recid', 'description', 'recurrence', 'categories',
                                 'expired', 'past', 'timezone', 'location') if k in data}
    labels = {}
    for key, label in (('time', 'Time'), ('dates', 'Dates')):
        published = {v.strip() for v in _variables(payload, key) if isinstance(v, str) and v.strip()}
        displayed = _label(soup, label)
        # Simpleview may format the same date in words for its human display.
        # The visible field is also valid when the CMS omits JS template fields.
        values = published or displayed
        if len(values) > 1 or len(displayed) > 1:
            raise ValueError('event_rss_schedule_conflict')
        if published and displayed and published != displayed:
            interpret = _date_label if key == 'dates' else _hours
            internal, visible = interpret(next(iter(published))), interpret(next(iter(displayed)))
            if internal and visible and internal != visible:
                raise ValueError('event_rss_schedule_conflict')
        value = next(iter(values), '')
        if key == 'dates' and (days := _date_label(value)):
            value = ', '.join(day.strftime('%m/%d/%Y') for day in days)
        labels[key] = value
    return event, data, labels


def compact_detail(url, payload):
    """Strip destination-wide layout from large Simpleview pages for checkpoint replay."""
    facts = _detail_facts(url, payload)
    if facts is None:
        return payload
    event, data, labels = facts

    def encoded(value):
        return json.dumps(value, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    return (f'<link rel="canonical" href="{escape(url, quote=True)}">'
            f'<script type="application/ld+json">{encoded(event)}</script>'
            f'<script>var data = {encoded(data)}; var time = {encoded(labels["time"])}; '
            f'var dates = {encoded(labels["dates"])};</script>')


def _venue_postal(location):
    postal = location.get('address') or {}
    if not isinstance(postal, dict):
        return postal
    street = postal.get('streetAddress')
    if isinstance(street, str) and len(street) <= 400:
        # Collapse an exact twofold repeat of the entire numbered street line.
        # Unit designators, extra address lines and different spellings survive.
        repeated = re.fullmatch(
            r"([1-9]\d{0,5}[A-Za-z]? [\w.'’ -]+? "
            r"(?i:street|st|road|rd|avenue|ave|drive|dr|lane|ln|boulevard|blvd|"
            r"court|ct|place|pl|circle|cir|way|parkway|pkwy|highway|hwy|trail|trl)\.?) \1",
            street.strip())
        if repeated:
            return {**postal, 'streetAddress': repeated[1]}
    return postal


def _linked_venue_point(location, postal, geo, url):
    # A regionless address can retain the publisher's point when the matched
    # event identifies its own named venue, street, locality and postal code.
    if (location.get('@type') not in ('LocalBusiness', 'Place')
            or not isinstance(location.get('name'), str) or not location['name'].strip()
            or geo.get('@type') != 'GeoCoordinates'
            or not isinstance(postal, dict) or postal.get('@type') != 'PostalAddress'
            or not re.match(r'^[1-9]\d{0,5}[A-Za-z]?\s+[A-Za-z]', plain(postal.get('streetAddress')))
            or not isinstance(postal.get('addressLocality'), str) or not postal['addressLocality'].strip()
            or not re.fullmatch(r'[0-9]{5}(?:-[0-9]{4})?', plain(postal.get('postalCode')))):
        return False
    venue_url = html_calendar._public_url(location.get('@id'), url)
    return bool(venue_url and re.fullmatch(r'/(?:listings?|venues?|places?)/[^/]+(?:/[^/]+)*/?',
                                           urlsplit(venue_url).path, re.I))


def _venue_zone(data, location):
    postal = location.get('address') or {}
    if not isinstance(postal, dict):
        postal = {}
    country = postal.get('addressCountry')
    if isinstance(country, dict):
        country = country.get('name')
    # A state wholly within a single zone can establish the clock even for a
    # listing missing a map pin. Never assign a publisher-wide zone by default.
    if plain(postal.get('addressRegion')).casefold() in {'va', 'virginia'} and plain(country).casefold() in (
            '', 'us', 'usa', 'united states', 'united states of america'):
        return 'America/New_York'
    zone = data.get('timezone')
    if isinstance(zone, str) and '/' in zone:
        try:
            return ZoneInfo(zone).key
        except (ZoneInfoNotFoundError, ValueError):
            pass
    from roomquest.coordinate_timezone import resolve
    geo = location.get('geo')
    if isinstance(geo, dict):
        return resolve(geo.get('latitude'), geo.get('longitude'))
    return None


def _date_overrides(narrative, days):
    """A schedule line can override the generic Time field for a specific day."""
    # Example: "Friday, December 11: 5:00 PM to 8:00 PM". A standalone
    # date heading can introduce an opening time on the next line. Unrelated
    # times in the narrative cannot change other occurrences.
    months = r'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?'
    heading = re.compile(r'^(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,?\s+)?('
                         + months + r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?'
                         r'(?:,?\s+(20\d{2}))?\s*[:–—-]?\s*(.*)$', re.I)
    by_day = {(day.month, day.day): day for day in days}
    lines = narrative.splitlines()
    overrides = {}
    for i, line in enumerate(lines):
        match = heading.fullmatch(line.strip())
        if not match:
            continue
        month = datetime.strptime(match[1][:3], '%b').month
        day = by_day.get((month, int(match[2])))
        if not day or (match[3] and day.year != int(match[3])):
            continue
        value = match[4].strip() or (lines[i + 1].strip().lstrip(':').strip() if i + 1 < len(lines) else '')
        if re.match(r'^(?:closed|cancel(?:l)?ed|postponed)\b', value, re.I):
            overrides[day] = []
            continue
        # Ignore descriptions after the displayed opening or range.
        raw = re.split(r'\s+[-–—]\s+(?=[A-Za-z])', value, maxsplit=1)[0]
        clocks = _published_hours(re.sub(r'\s+until\s+', ' to ', raw.rstrip(' :'), flags=re.I))
        if clocks:
            if day not in overrides:
                overrides[day] = clocks
            elif overrides[day] != clocks:
                overrides[day] = []  # Contradictory date-specific hours.
    return overrides


def _weekday_group(label):
    group = set()
    for part in re.split(r'\s*(?:,\s*(?:and\s+)?|\band\b|&)\s*', label.casefold()):
        bounds = re.split(r'\s*(?:[-–—]|\bthrough\b|\bto\b)\s*', part.strip())
        if len(bounds) > 2 or any(bound not in DAYS for bound in bounds):
            return set()
        first, last = DAYS[bounds[0]], DAYS[bounds[-1]]
        group.update((first + i) % 7 for i in range((last - first) % 7 + 1))
    return group


def _published_hours(value):
    # A trailing meridiem may cover both ends of a range ("1–6 PM").
    # If it would reverse the interval, the opening meridiem is ambiguous.
    shared = re.fullmatch(r'(1[0-2]|[1-9])(:[0-5][0-9])?\s*[-–—]\s*'
                          r'(1[0-2]|[1-9])(:[0-5][0-9])?\s*([ap]\.?\s*m\.?)',
                          value, re.I)
    if shared:
        clocks = _hours(f'{shared[1]}{shared[2] or ""} {shared[5]} to '
                        f'{shared[3]}{shared[4] or ""} {shared[5]}')
        return clocks if clocks and clocks[0][0] < clocks[0][1] else []
    return _hours(value)


def _weekday_overrides(narrative):
    """Read explicitly labeled opening hours; unrelated programs may list their own times."""
    hours = {}
    in_hours = False
    for line in narrative.splitlines():
        line = line.strip()
        if re.fullmatch(r'(?:(?:opening|event|exhibition)\s+)?hours\s*:', line, re.I):
            in_hours = True
            continue
        if not in_hours or not line:
            continue
        closed = re.fullmatch(r'closed(?:\s+on)?\s+(.+)', line, re.I)
        label, separator, value = line.partition(':')
        weekdays = _weekday_group(closed[1] if closed else label) if closed or separator else set()
        if not weekdays:
            in_hours = False
            continue
        clocks = [] if closed else _published_hours(value.strip())
        for weekday in weekdays:
            hours[weekday] = clocks if hours.get(weekday, clocks) == clocks else []
    return hours


def _printed_daily_recurrence(narrative):
    # A timetable line or a statement about the event can corroborate the
    # repetition. Opening hours of a shop or venue are separate information.
    for line in narrative.splitlines():
        line = line.strip().casefold().strip('.')
        if line in ('daily', 'recurring daily', 'every day') or re.search(
                r'\b(?:this event (?:takes place|is held)|this (?:series|event) (?:recurs|runs)|'
                r'join us)\s+(?:daily|every day)\b', line):
            return True
    return False


def parse_detail(source, payload, url, *, categories=(), carried=False):
    item_id = _item_identity(url, url)
    pilot = reviewed_rss_items.item_for(source, item_id)
    facts = _detail_facts(url, payload)
    if facts is None:
        if carried or pilot is not None:
            explicit = [node for node in html_calendar._document(payload) if html_calendar._event(node)
                        and _item_identity(node.get('url') or node.get('@id'), url) == _item_identity(url, url)]
            if len(explicit) != 1:
                raise ValueError('reviewed_rss_detail_unverified' if pilot is not None else
                                 'event_rss_prior_detail_unverified')
            if str(explicit[0].get('eventStatus', '')).endswith(('EventCancelled', 'EventPostponed')):
                return []
            if pilot is not None:
                raise ValueError('reviewed_rss_detail_unverified')
        rows = html_calendar._detail(source, payload, url)
        if carried and not rows:
            # An unreadable page is not evidence of a withdrawn event.
            raise ValueError('event_rss_prior_detail_unverified')
        if categories:
            for row in rows:
                facts = row.get('collector_event_content_v1', {}).get('facts', {})
                tags = list(dict.fromkeys([*(facts.get('publisher_categories') or []), *categories]))
                row['publisher_categories'] = facts['publisher_categories'] = tags
                if not row.get('category'):
                    row['category'] = ', '.join(tags)[:80]
        return rows
    event, data, labels = facts
    if (data.get('expired') is True or data.get('past') is True
            or str(event.get('eventStatus', '')).endswith(('EventCancelled', 'EventPostponed'))
            or str(event.get('eventAttendanceMode', '')).endswith('OnlineEventAttendanceMode')):
        return []
    if pilot is not None and not reviewed_rss_items.new_edition(pilot, event):
        return reviewed_rss_items.project(pilot, source, event, data, labels, url, item_id, categories)
    location = event['location']
    zone = _venue_zone(data, location)
    if not zone:
        if carried:
            raise ValueError('event_rss_prior_detail_unverified')
        return []
    start = date.fromisoformat(event['startDate'])
    end = date.fromisoformat(event['endDate']) if event.get('endDate') else None
    if end and end < start:
        raise ValueError('event_rss_invalid_date_range')
    window = collection_window().start.astimezone(ZoneInfo(zone)).date()
    dates = labels['dates']
    recurrence = data.get('recurrence') or ''
    narrative = data.get('description') or event.get('description') or ''
    detail_text = description(narrative)
    if dates.casefold().startswith('recurring '):
        recurrence = dates
    if (plain(recurrence).casefold() == 'recurring daily' and not end and not dates
            and not _printed_daily_recurrence(detail_text)):
        # Simpleview can leave "Recurring daily" in its CMS data for a
        # one-time ceremony. Only the structured start is then corroborated.
        recurrence = ''
    if plain(recurrence).casefold() in ('recurring every week day', 'recurring every weekday'):
        recurrence = 'Recurring weekly on Monday, Tuesday, Wednesday, Thursday, Friday'
    item_id = ITEM_PATH.fullmatch(urlsplit(url).path)[1]
    venue = plain(location.get('name') or data.get('location'))
    title = plain(event['name'])
    reviewed = SCHEDULES.get((source.get('feed_url'), item_id, title, venue, start))
    published_end = end
    extension = reviewed.extension if reviewed else None
    if extension and end == extension.published_end and plain(recurrence).casefold() == 'recurring daily':
        # Extend only the reviewed range. New date lists, hours or bounds
        # are fresh publisher evidence, even if the series identity matches.
        published_range = f'{start:%B} {start.day}, {start.year} - {end:%B} {end.day}, {end.year}'
        if dates == published_range and _hours(labels['time']) == _hours(extension.published_clock):
            end = extension.verified_end
    days = _days(start, end, recurrence, window, dates)
    if not days:
        if carried and days is None and (not end or end >= window):
            raise ValueError('event_rss_prior_detail_unverified')
        return []
    postal = _venue_postal(location)
    city = plain(postal.get('addressLocality')) if isinstance(postal, dict) else ''
    street = address(postal)
    geo = location.get('geo') or {}
    geo = geo if isinstance(geo, dict) else {}
    lat, lng = geo.get('latitude'), geo.get('longitude')
    publisher_geo = _linked_venue_point(location, postal, geo, url)
    if publisher_geo:
        # Normalize numeric strings so the shared record's zero-pair guard
        # also covers text such as "0.000". Booleans are not coordinates.
        from roomquest.preview_worker import _location
        if isinstance(lat, bool) or isinstance(lng, bool):
            lat = lng = None
        _, lat, lng = _location(venue, lat, lng)
    cats = [plain(c.get('catName')) for c in data.get('categories') or []
            if isinstance(c, dict) and c.get('catName')]
    cats = list(dict.fromkeys([*cats, *categories]))
    overrides = _date_overrides(detail_text, days)
    weekday_hours = _weekday_overrides(detail_text)
    venue_closing = reviewed.venue_closing_time if reviewed else None
    venue_hours = []
    if venue_closing and end == venue_closing.published_end_date and labels['time'] == venue_closing.published_clock:
        venue_hours = _hours(venue_closing.published_clock)
    rows = []
    for day in days:
        if reviewed and day in reviewed.closed:
            continue
        session = reviewed.sessions.get(day) if reviewed else None
        day_title = session.title if session else title
        schedule_facts = {}
        if session:
            schedule_facts = {'audience': [session.audience],
                              'publisher_details': {'publisher_occurrence_url': session.evidence}}
        elif end != published_end and day > published_end:
            schedule_facts = {'publisher_details': {'organizer_url': extension.evidence}}
        hours = overrides.get(day, weekday_hours.get(day.weekday()))
        if hours is None:
            hours = _schedule_hours(day, labels['time'], detail_text,
                                    weekly=plain(recurrence).casefold().startswith('recurring weekly on '))
            if carried and not hours:
                raise ValueError('event_rss_prior_detail_unverified')
        if venue_hours and hours == venue_hours:
            hours = [(opens, None) for opens, _ in hours]
            schedule_facts.setdefault('publisher_details', {})['organizer_url'] = venue_closing.evidence
        for opens, closes in hours:
            starts = datetime.combine(day, opens)
            ends = datetime.combine(day, closes) if closes else None
            if ends and ends < starts:
                # A single explicitly bounded date cannot also certify a
                # next-day closing time. Keep the verified opening alone.
                ends = None if end == start else ends + timedelta(days=1)
            row = record(day_title, starts.isoformat(), ends.isoformat() if ends else None,
                         venue, street, city, url, item_id, ', '.join(cats),
                         lat, lng, zone, publisher_geo=publisher_geo, retain_until_end=True)
            if row:
                row['timezone'] = zone
                row['publisher_categories'] = cats
                retain_html_schedule(row, day_title, starts, ends, local_clock=True,
                                     venue_name=venue, venue_address=street, venue_city=city,
                                     source_timezone=zone, publisher_categories=cats,
                                     source_latitude=row.get('lat'), source_longitude=row.get('lng'),
                                     **schedule_facts)
                attach(row, source, description_value=narrative, image_value=event.get('image'),
                       evidence_url=url)
                rows.append(row)
    return rows
