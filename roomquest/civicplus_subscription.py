"""Resolve a CivicPlus category through its actual public subscription page."""
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from bs4 import BeautifulSoup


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


def subscription(url, body, fetch):
    destination = subscription_page(url, body)
    if not destination:
        return None
    page, category = destination
    document = fetch(page, 'text/html')
    if not isinstance(document, str) or len(document) > 3_000_000:
        return None
    links = set()
    for a in BeautifulSoup(document, 'html.parser').select('a[href]'):
        target = urljoin(page, a['href'])
        p = urlsplit(target)
        pairs = parse_qsl(p.query, keep_blank_values=True)
        if (p.scheme == 'https' and p.netloc == urlsplit(page).netloc
                and p.path.lower() == '/common/modules/icalendar/icalendar.aspx'
                and not p.fragment and len(pairs) == 2
                and dict(pairs) == {'catID': category, 'feed': 'calendar'}):
            links.add(target)
    return next(iter(links)) if len(links) == 1 else None
