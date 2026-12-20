"""Follow an advertised CivicPlus subscription index without losing category scope."""
from html.parser import HTMLParser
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


def subscription_index(url, body):
    """Return only a linked first-party index for an exact category listing."""
    parts = urlsplit(url)
    selectors = parse_qsl(parts.query, keep_blank_values=True)
    if (parts.scheme != 'https' or parts.username or parts.password or parts.fragment
            or parts.port is not None or parts.path.lower() != '/calendar.aspx'
            or len(selectors) != 1 or selectors[0][0].lower() != 'cid'
            or not re.fullmatch(r'[1-9][0-9]{0,8}', selectors[0][1])):
        return None
    links = {target for target in _Links(url, body).links
             if urlsplit(target).scheme == parts.scheme
             and urlsplit(target).netloc == parts.netloc
             and urlsplit(target).path.lower() == '/icalendar.aspx'
             and not urlsplit(target).query and not urlsplit(target).fragment}
    return (next(iter(links)), selectors[0][1]) if len(links) == 1 else None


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
    return subscription_endpoint(target, fetch(target, 'text/html'), category)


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
