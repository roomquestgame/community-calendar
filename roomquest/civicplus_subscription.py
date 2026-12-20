"""Follow an advertised CivicPlus subscription index without losing category scope."""
from html.parser import HTMLParser
from bs4 import BeautifulSoup
import re
from urllib.parse import parse_qsl, urljoin, urlsplit


class _Links(HTMLParser):
    def __init__(self, url, body):
        super().__init__(convert_charrefs=True)
        self.url, self.links = url, set()
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        if tag == 'a':
            raw = dict(attrs).get('href')
            if raw:
                self.links.add(urljoin(self.url, raw))


def subscription_page(url, body):
    p = urlsplit(url)
    if (p.scheme != 'https' or p.username or p.password or p.fragment
            or p.path.lower() != '/calendar.aspx' or len(body) > 3_000_000):
        return None
    pairs = parse_qsl(p.query, keep_blank_values=True)
    if len(pairs) != 1 or pairs[0][0] != 'CID' or not re.fullmatch(r'[1-9][0-9]*', pairs[0][1]):
        return None
    category = pairs[0][1]
    soup = BeautifulSoup(body, 'html.parser')
    selected = soup.select('input[name="chkCalendarID"][checked]')
    if len(selected) != 1 or selected[0].get('value') != category:
        return None
    destinations = set()
    for a in soup.select('a[href]'):
        if not str(a.get('id', '')).endswith('_lnkiCal'):
            continue
        target = urljoin(url, a['href'])
        t = urlsplit(target)
        if (t.scheme == 'https' and t.netloc == p.netloc
                and t.path == '/iCalendar.aspx' and not t.query and not t.fragment):
            destinations.add(target)
    return (next(iter(destinations)), category) if len(destinations) == 1 else None



subscription_index = subscription_page


def subscription_endpoint(index_url, body, category):
    """Select the publisher's actual matching category feed, never derive one."""
    index = urlsplit(index_url)
    links = set()
    for target in _Links(index_url, body).links:
        parts = urlsplit(target)
        selectors = parse_qsl(parts.query, keep_blank_values=True)
        if (parts.scheme == 'https' and parts.netloc == index.netloc
                and not parts.username and not parts.password and not parts.fragment
                and parts.path.lower() == '/common/modules/icalendar/icalendar.aspx'
                and len(selectors) == 2
                and sorted(selectors) == sorted([('catID', category), ('feed', 'calendar')])):
            links.add(target)
    return next(iter(links)) if len(links) == 1 else None


def discover(url, body, fetch):
    """One additional ordinary guarded HTML request; child verifies the feed."""
    index = subscription_index(url, body)
    if not index:
        return None
    target, category = index
    document = fetch(target, 'text/html')
    if not isinstance(document, str) or len(document) > 3_000_000:
        return None
    return subscription_endpoint(target, document, category)


subscription = discover


LAWTON_LIBRARY_FEED = 'https://www.lawtonok.gov/common/modules/iCalendar/iCalendar.aspx?catID=25&feed=calendar'
LIMA_MAIN_FEED = 'https://limaohio.gov/common/modules/iCalendar/iCalendar.aspx?catID=14&feed=calendar'


def prepare_locations(calendar, source):
    """Remove reviewed flyer markup before LOCATION is truncated by the parser."""
    from hashlib import md5
    from bs4 import BeautifulSoup
    url = source.get('feed_url', source.get('url'))
    if url not in {LAWTON_LIBRARY_FEED, LIMA_MAIN_FEED}:
        return False
    source_key = 'municipal_' + md5(('feed_registration:' + url).encode()).hexdigest()[:24]
    if source.get('source_key') != source_key:
        return False
    changed = False
    for event in calendar.walk('VEVENT'):
        location = event.get('LOCATION')
        if not location or isinstance(location, list):
            continue
        raw = str(location)
        if '<' not in raw or len(raw) > 5000:
            continue
        soup = BeautifulSoup(raw, 'html.parser')
        if any(tag.name not in {'p', 'br', 'img'} for tag in soup.find_all()):
            continue
        text = ' '.join(soup.get_text(' ', strip=True).split())
        # This publisher prefixes a venue name with a standalone at-sign.
        text = re.sub(r'^@\s+', '', text)
        # These publisher-supplied Lima streets use "Square", outside the
        # joined-address grammar. Preserve their explicit locality with commas.
        if url == LIMA_MAIN_FEED:
            text = re.sub(r'(?<= - )((?:7|50) Town Square) Lima OH 45801$',
                          r'\1, Lima, OH 45801', text)
        if not text or '<' in text or '>' in text:
            continue
        event.pop('LOCATION')
        event.add('LOCATION', text)
        changed = True
    return changed
