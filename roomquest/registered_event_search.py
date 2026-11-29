"""Publisher event-search collections with an explicit HTML Show All contract.

The same parser serves discovery, registration and checkpointed collection.
It follows only the publisher's advertised form/GET contract and verifies the
entire declared inventory before reading details. A venue default requires the
calendar to say whose hosted events it lists, one agreeing named venue/address,
and each detail's backlink. An ordinary organization footer is insufficient.
No network, source table, lease, model request or publication lives here.
"""
from collections import Counter
from datetime import datetime
import re
from urllib.parse import parse_qs, parse_qsl, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from roomquest.mapsee_adapter import plain, record, timestamp

MAX_EVENTS = 500
FIELDS = ('range', 'time', 'genre', 'attrib', 'date', 'search')
HOSTED = re.compile(
    r'\bEach year (?:the )?(.{3,100}?) hosts (?:upwards of |over |more than )?'
    r'[0-9,]+ events\.[ ]+Our Event Search page\b', re.I)
ADDRESS = re.compile(r'^(\d{1,6}\s+[^,]{2,100}),\s*([^,]{2,70}),\s*'
                     r'([A-Z]{2})\s+(\d{5}(?:-\d{4})?)$')
# California's explicit postal region supplies one unambiguous IANA zone.
# Other regions remain unresolved until their own evidence is supported.
REGION_ZONES = {'CA': 'America/Los_Angeles'}
STAMP = re.compile(r'20\d\d-[01]\d-[0-3]\dT[0-2]\d:[0-5]\d:00')
VISIBLE_TIME = re.compile(r'^(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), '
                          r'([A-Za-z]+) (\d{1,2})(?:, (20\d\d))? at '
                          r'(\d{1,2}:[0-5]\d [AP]M)$')


def _fail(reason):
    raise ValueError('html_event_search_' + reason)


def _key(value):
    return re.sub(r'[^a-z0-9]+', ' ', plain(value).casefold()).strip()


def _url(value, base):
    from roomquest.registered_html_calendar import _public_url
    return _public_url(value, base)


def _identity(value, fetched):
    """Normalize only an exact same-document HTTP identity; never fetch it."""
    if not isinstance(value, str):
        return False
    candidate = urlsplit(urljoin(fetched, value))
    actual = urlsplit(fetched)
    return (candidate.scheme in ('http', 'https') and actual.scheme == 'https'
            and candidate.netloc == actual.netloc
            and candidate.path.rstrip('/') == actual.path.rstrip('/')
            and candidate.query == actual.query and not candidate.fragment)


def _cards(root, url):
    cards = root.select('.event-flex-wrap > .listing-box._event')
    if not cards or len(cards) > MAX_EVENTS:
        _fail('cards_missing')
    result = {}
    for card in cards:
        headings = card.select('h3.primary-text > a[href]')
        clocks = card.select('p > strong')
        if len(headings) != 1 or len(clocks) != 1 or not clocks[0].get_text(' ', strip=True):
            _fail('card_invalid')
        link = _url(headings[0].get('href'), url)
        title = plain(headings[0].get_text(' ', strip=True))
        links = {_url(a.get('href'), url) for a in card.select('a[href]')}
        if (not link or link == url or not 1 <= len(title) <= 240
                or links != {link} or link in result):
            _fail('card_identity_conflict')
        images = card.select('.img-wrap img[src]')
        result[link] = {'title': title,
                        'image': _url(images[0]['src'], url) if len(images) == 1 else None}
    return result


def _footer_venue(soup, url, name):
    sections = soup.select('footer .address-container')
    if len(sections) != 1:
        _fail('venue_evidence_missing')
    section = sections[0]
    logos = section.select('img.footer-logo[alt]')
    links = section.select('a[title="Address Link"][href]')
    if len(logos) != 1 or _key(logos[0]['alt']) != _key(name) or len(links) != 1:
        _fail('venue_evidence_conflict')
    label = plain(links[0].get_text(' ', strip=True))
    map_url = urlsplit(links[0]['href'])
    query = parse_qs(map_url.query)
    if (map_url.scheme != 'https' or map_url.hostname not in ('maps.google.com', 'www.google.com')
            or query.get('q') != [label]):
        _fail('venue_evidence_conflict')
    match = ADDRESS.fullmatch(label)
    if not match:
        _fail('venue_evidence_missing')
    zone = REGION_ZONES.get(match[3])
    if not zone:
        _fail('timezone_unresolved')
    return {'name': name, 'address': label, 'city': match[2], 'region': match[3],
            'postal': match[4], 'zone': zone, 'evidence_url': url}


def _venue(soup, url):
    descriptions = soup.select('meta[name="description"][content]')
    if len(descriptions) != 1:
        _fail('venue_scope_unverified')
    match = HOSTED.search(plain(descriptions[0]['content']))
    if not match:
        _fail('venue_scope_unverified')
    return _footer_venue(soup, url, plain(match[1]))


def listing(url, payload):
    """Return the exact rendered card inventory and declared continuation."""
    from roomquest.registered_html_calendar import _html
    soup = _html(payload)
    if any(not _identity(node.get('href'), url) for node in soup.select('link[rel="canonical"]')):
        _fail('detail_identity_conflict')
    roots = soup.select('main #events_root')
    if not roots and not soup.select_one('main #_results'):
        return None
    if len(roots) > 1 or len(soup.select('h1')) != 1 \
            or soup.select_one('h1').get_text(' ', strip=True) != 'Search Events':
        _fail('scope_unverified')
    forms = soup.select('form#search_form')
    counts = soup.select('.events-filter-count')
    if len(forms) != 1 or len(counts) != 1:
        _fail('scope_unverified')
    count = re.search(r'\b([0-9]+) events? found\.', counts[0].get_text(' ', strip=True))
    if not count or not 0 <= int(count[1]) <= MAX_EVENTS:
        _fail('inventory_invalid')
    total = int(count[1])
    if total:
        if len(roots) != 1:
            _fail('cards_missing')
        cards = _cards(roots[0], url)
    else:
        results = soup.select('main #_results')
        if (len(results) != 1 or soup.select('.listing-box._event')
                or 'No events were returned using the current filters.'
                not in results[0].get_text(' ', strip=True)):
            _fail('inventory_invalid')
        cards = {}
    form = forms[0]
    endpoint = _url(form.get('action'), url)
    base = urlsplit(url)
    if (form.get('method', '').casefold() != 'get' or not endpoint
            or urlsplit(endpoint)._replace(query='', fragment='') != base._replace(query='', fragment='')
            or urlsplit(endpoint).query or base.fragment):
        _fail('pagination_scope_conflict')
    fields = form.select('input[name]')
    if len(fields) != len(FIELDS) or {n['name'] for n in fields} != set(FIELDS) \
            or any(n.get('type') != 'hidden' for n in fields):
        _fail('pagination_scope_conflict')
    selected = [(n['name'], n.get('value', '')) for n in fields if n.get('value')]
    declared = dict(selected)
    initial = parse_qsl(base.query, keep_blank_values=True)
    if (len(initial) != len(dict(initial))
            or any(key not in FIELDS or declared.get(key, '') != value for key, value in initial)
            or any((key, value) not in initial and (key, value) != ('range', 'all')
                   for key, value in selected)):
        _fail('pagination_scope_conflict')
    more = soup.select('#show_more_button')
    all_buttons = soup.select('#show_all_button')
    if total == len(cards):
        if more or all_buttons:
            _fail('pagination_conflict')
        continuation = None
    else:
        if total < len(cards) or len(more) != 1 or len(all_buttons) != 1 \
                or more[0].get('value') != '1' or all_buttons[0].get('value') != '1':
            _fail('pagination_needed')
        scripts = '\n'.join(s.string or '' for s in soup.select('script:not([src])'))
        handler = re.search(r'\$\(["\']#show_all_button["\']\)[.]on\(["\']click["\'],\s*'
                            r'function\s*\(e\)\s*\{(.*?)\n\s*\}\);', scripts, re.S)
        if not handler:
            _fail('pagination_needed')
        body = handler[1]
        declaration = re.search(r'var requestData\s*=\s*\{\s*"pageSize"\s*:\s*([1-9][0-9]{0,2}),\s*'
                                r'"page"\s*:\s*parseInt\(this[.]value\)\s*\+\s*1,\s*'
                                r'"showAll"\s*:\s*"1"\s*\}', body)
        targets = re.findall(r'\$[.]get\("([^"]+)",\s*requestData\)', body)
        if (not declaration or int(declaration[1]) != len(cards) or len(targets) != 1
                or _url(targets[0], url) != endpoint
                or 'document.getElementById("search_form")' not in body
                or 'requestData[formElement.name] = formElement.value;' not in body
                or '$("#events_root").append(parsedData);' not in body):
            _fail('pagination_needed')
        continuation = endpoint + '?' + urlencode([
            ('pageSize', declaration[1]), ('page', '2'), ('showAll', '1'), *selected])
    return {'cards': cards, 'total': total, 'continuation': continuation,
            'venue': _venue(soup, url)}


def supports_listing(url, payload):
    try:
        return listing(url, payload) is not None
    except (ValueError, TypeError, KeyError):
        return False


def _narrative(soup, title):
    headings = soup.select('main .h-group > h1.headline')
    if len(headings) != 1 or _key(headings[0].get_text(' ', strip=True)) != _key(title):
        _fail('detail_identity_conflict')
    parent = headings[0].parent
    parts = []
    for node in parent.next_siblings:
        if not getattr(node, 'name', None):
            continue
        if 'tab-wrap' in (node.get('class') or []):
            break
        if node.name == 'a' and 'jump-to-button' in (node.get('class') or []):
            continue
        if node.name == 'span' and node.find(['p', 'div']):
            parts.append(str(node))
        else:
            _fail('narrative_shape_unverified')
    if len(parts) != 1:
        _fail('narrative_shape_unverified')
    return BeautifulSoup(parts[0], 'html.parser')


def _package(title, text, subheading='', program_headings=()):
    if (re.fullmatch(r'(?:season|series) tickets|season subscriptions?', subheading, re.I)
            and re.search(r'\b(?:season|subscriptions?|productions|performances)\b', text, re.I)):
        return True
    # A bare season title is insufficient: require an explicit announcement of
    # multiple shows and separate dated, named programs in the narrative.
    if (re.fullmatch(r'20\d\d\s*[-–/]\s*(?:20)?\d\d\s+season', title, re.I)
            and re.search(r'\bseason featuring the following (?:shows|concerts|productions)\s*:', text, re.I)):
        programs = set()
        for heading in program_headings:
            match = re.fullmatch(
                r'(?:January|February|March|April|May|June|July|August|September|October|November|December)'
                r'\s+[0-3]?\d(?:\s*&\s*[0-3]?\d)?\s*[-–—]\s*(\S.+)', heading, re.I)
            if match:
                programs.add(_key(match[1]))
        if len(programs) >= 2:
            return True
    heading = re.search(r'\bseason (?:tickets?|subscription)\b|\bannouncing\b.{0,30}\bseason\b', title, re.I)
    proof = re.search(r'\b(?:season (?:tickets?|subscriptions?)|renew your subscription|'
                      r'(?:three|four|five|six|all) (?:exciting )?(?:productions|shows|concerts))\b', text, re.I)
    return bool(heading and proof)


def detail(source, payload, url, card, venue):
    """Read corroborated occurrences; never turn package dates into events."""
    from roomquest.registered_html_calendar import _html, _document, _event
    from roomquest.registered_native_content import attach, retain_html_schedule
    soup = _html(payload)
    if any(not _identity(node.get('href'), url) for node in soup.select('link[rel="canonical"]')):
        _fail('detail_identity_conflict')
    breadcrumbs = soup.select('main .crumbs a[href]')
    if len(breadcrumbs) != 1 or _url(breadcrumbs[0]['href'], url) != source['feed_url']:
        _fail('detail_scope_conflict')
    if _footer_venue(soup, url, venue['name'])['address'] != venue['address']:
        _fail('venue_evidence_conflict')
    narrative = _narrative(soup, card['title'])
    text = plain(narrative.get_text(' ', strip=True))
    main_text = plain(soup.select_one('main').get_text(' ', strip=True))
    subheadings = soup.select('main .h-group .subhead')
    subheading = subheadings[0].get_text(' ', strip=True) if len(subheadings) == 1 else ''
    if _package(card['title'], main_text, subheading,
                (plain(node.get_text(' ', strip=True)) for node in narrative.select('strong'))):
        return []
    # Explicit detail location/attendance evidence always takes precedence over
    # a venue-hosted calendar. Do not replace conflicting evidence with default.
    if re.search(r'\b(?:off[- ]site|off[- ]campus|online[- ]only|virtual event|'
                 r'live[- ]?stream(?:ed|ing)?)\b|\b(?:location|venue)\s*:', main_text, re.I):
        _fail('event_location_requires_review')
    addresses = re.findall(r'\b\d{1,6} [A-Za-z][^,.]{1,80},\s*[^,.]{2,60},\s*'
                           r'[A-Z]{2}\s+\d{5}(?:-\d{4})?', main_text)
    if addresses and any(_key(address) != _key(venue['address']) for address in addresses):
        _fail('event_location_requires_review')
    places = re.findall(r'\b(?:this (?:event|performance|show|concert) (?:takes place|will be held)|'
                        r'join us)\s+at\s+(.{2,100})', main_text, re.I)
    if any(not re.match(r'(?:the )?' + re.escape(venue['name']) + r'\b', place, re.I)
           for place in places):
        _fail('event_location_requires_review')
    nodes = [n for n in _document(payload) if _event(n)]
    if not nodes:
        status = soup.select('main #eventTimes')
        if len(status) == 1 and 'There are no upcoming dates scheduled for this event.' in status[0].get_text(' ', strip=True):
            return []
        _fail('event_jsonld_missing')
    if len(nodes) > MAX_EVENTS:
        _fail('event_limit')
    starts = {}
    cancelled = set()
    for node in nodes:
        if (not _identity(node.get('url') or node.get('@id'), url)
                or _key(node.get('name')) != _key(card['title'])):
            _fail('detail_identity_conflict')
        if node.get('location') or node.get('eventAttendanceMode') or node.get('endDate'):
            # This format's current contract publishes local starts and no
            # event-local place. A richer or contradictory format needs its
            # own evidence interpretation, not silent default substitution.
            _fail('event_location_requires_review')
        raw = node.get('startDate')
        if not isinstance(raw, str) or not STAMP.fullmatch(raw):
            _fail('clock_unverified')
        at = datetime.fromisoformat(raw)
        if raw in starts:
            _fail('clock_conflict')
        starts[raw] = at
        if str(node.get('eventStatus') or '').rsplit('/', 1)[-1] in ('EventCancelled', 'EventPostponed'):
            cancelled.add(raw)
    if len(cancelled) == len(starts):
        return []
    schedules = soup.select('main #eventTimesList')
    if len(schedules) != 1:
        _fail('clock_unverified')
    visible = schedules[0].select('.time[aria-label]')
    if len(visible) != len(starts):
        _fail('clock_conflict')
    matched = []
    for time in visible:
        label = VISIBLE_TIME.fullmatch(plain(time['aria-label']))
        if not label or plain(time.get_text(' ', strip=True)) != label[5]:
            _fail('clock_conflict')
        matches = [raw for raw, at in starts.items()
                   if at.strftime('%A') == label[1] and at.strftime('%B') == label[2]
                   and at.day == int(label[3]) and (not label[4] or at.year == int(label[4]))
                   and at.strftime('%I:%M %p').lstrip('0') == label[5]]
        if len(matches) != 1:
            _fail('clock_conflict')
        matched.extend(matches)
    if Counter(matched) != Counter(starts.keys()):
        _fail('clock_conflict')
    image = card.get('image')
    if image not in {_url(img.get('src'), url) for img in narrative.select('img[src]')}:
        image = None
    rows = []
    for raw, local in starts.items():
        if raw in cancelled:
            continue
        starts_at = timestamp(raw, venue['zone'])
        row = record(card['title'], starts_at.isoformat(), None, venue['name'], venue['address'],
                     venue['city'], url, url + '#' + raw)
        if row is None:
            continue
        row['timezone'] = venue['zone']
        row['location_provenance'] = 'publisher_hosted_calendar_street_pending_geocode'
        row['publisher_details'] = {'venue_address_evidence_url': venue['evidence_url'],
                                    'venue_scope_evidence_url': source['feed_url']}
        retain_html_schedule(row, card['title'], local, None, local_clock=True,
                             venue_name=venue['name'], venue_address=venue['address'],
                             venue_city=venue['city'], venue_region=venue['region'],
                             venue_postal_code=venue['postal'])
        attach(row, source, description_value=str(narrative), image_value=image, evidence_url=url)
        rows.append(row)
    return rows


def stream(source, url, payload, *, deadline_at, detail_limit, total_limit=None):
    from roomquest.registered_html_calendar import _html, _deadline_check
    _deadline_check(deadline_at)
    config = listing(url, payload)
    if config is None:
        _fail('scope_unverified')
    cards = dict(config['cards'])
    if config['total'] > detail_limit:
        raise ValueError('html_calendar_detail_limit')
    pages = 1 + bool(config['continuation'])
    if total_limit is not None and config['total'] + pages > total_limit:
        raise ValueError('html_calendar_request_limit')
    if config['continuation']:
        remainder = yield (config['continuation'], 'text/html,application/xhtml+xml')
        _deadline_check(deadline_at)
        soup = _html(remainder)
        # The publisher advertises a card-only append response. A full page,
        # another pager or duplicate prefix cannot certify a complete snapshot.
        if soup.find(['html', 'head', 'body', 'main', 'script', 'form', 'button']):
            _fail('pagination_response_invalid')
        extra = _cards(soup, url)
        if set(cards).intersection(extra) or len(cards) + len(extra) != config['total']:
            _fail('pagination_incomplete')
        cards.update(extra)
    if len(cards) != config['total']:
        _fail('pagination_incomplete')
    rows = []
    for target, card in cards.items():
        _deadline_check(deadline_at)
        body = yield (target, 'text/html,application/ld+json')
        _deadline_check(deadline_at)
        rows.extend(detail(source, body, target, card, config['venue']))
        if len(rows) > MAX_EVENTS:
            _fail('event_limit')
    return sorted(rows, key=lambda row: (row['starts_at'], row['id']))
