"""Bounded official Camino Real manifest and exact Eventbrite detail facts.

No transport or publication permission is granted by this module. The HTML
checkpoint and native-evidence contracts must independently permit the links.
"""
from datetime import datetime
import json
import re
from urllib.parse import urlsplit
from bs4 import BeautifulSoup, NavigableString
from roomquest.collection_window import collection_window
from roomquest import jsonld_adapter

SOURCE = 'https://caminorealcs.org/mental-health-first-aid'
ORGANIZER = '109894758901'
SOURCE_KEY = 'municipal_66c069a2d3c9cdff8713a69b'
REVIEWED_IDS = frozenset(['1997781530336', '1997781582492', '1997781628630', '1997782171253', '2003375177084', '2003375378687', '2003376590311', '2003376828022', '2003376983487', '2003377025613', '2003377226213', '2003377444867', '2003377663521', '2003377700632', '2003377785887', '2003377806950', '2003377987490', '2003378026607', '2003378067730', '2003378301429', '2003378373645', '2003378408750', '2003378457897', '2003407645197', '2003414298096', '2003419504669', '2003419580897', '2003419655119', '2003426490564', '2003426715236', '2003426828575', '2003427530675', '2003427676110', '2003427721245', '2003427769389', '2003427844614', '2003428194661', '2003428608900', '2003428669080', '2003428734275'])
DATE = re.compile(r'\b([A-Z][a-z]+\.? \d{1,2}, \d{4})\b')

def fail(reason):
    raise ValueError('camino_eventbrite_' + reason)

def event_id(url):
    if not isinstance(url, str):
        return None
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'www.eventbrite.com' or p.fragment:
        return None
    m = re.fullmatch(r'/e/(?:[a-z0-9-]+-)?([0-9]{10,16})', p.path)
    return m.group(1) if m else None

def manifest(url, body):
    if url != SOURCE:
        return None
    soup = BeautifulSoup(body, 'html.parser')
    rows = {}
    for a in soup.select('a[href]'):
        href = a['href']
        if 'eventbrite.com/e/' not in href:
            continue
        identity = event_id(href)
        if not identity:
            fail('link_invalid')
        if identity not in REVIEWED_IDS:
            fail('unreviewed_event_id')
        container = a.find_parent('li') or a.find_parent('strong')
        if container is None:
            fail('date_unverified')
        before = []
        for node in container.descendants:
            if node is a:
                break
            if isinstance(node, NavigableString):
                before.append(str(node))
        prefix = ' '.join(before)
        matches = list(DATE.finditer(prefix))
        if not matches:
            fail('date_unverified')
        match = matches[-1]
        raw = match.group(1).replace('.', '')
        try:
            day = datetime.strptime(raw, '%B %d, %Y').date()
        except ValueError:
            day = datetime.strptime(raw, '%b %d, %Y').date()
        label = prefix[match.end():] + ' ' + a.get_text(' ', strip=True)
        cities = [c for c in ('Eagle Pass', 'Lytle') if c in label]
        if len(cities) != 1:
            fail('city_unverified')
        row = {'id': identity, 'date': day, 'city': cities[0],
               'url': 'https://www.eventbrite.com/e/' + identity}
        if identity in rows and rows[identity] != row:
            fail('manifest_conflict')
        rows[identity] = row
    if not rows or len(rows) > 120:
        fail('manifest_limit')
    return rows

def selected(url, body):
    rows = manifest(url, body)
    if rows is None:
        return None
    window = collection_window()
    # Inclusive date margins retain boundary-day events for precise UTC filtering.
    return [r for r in rows.values() if window.start.date() <= r['date'] <= window.end.date()]

def parse_detail(row, body):
    soup = BeautifulSoup(body, 'html.parser')
    nodes = []
    for tag in soup.select('script[type="application/ld+json"]'):
        obj = json.loads(tag.string or tag.get_text())
        nodes.extend(obj if isinstance(obj, list) else [obj])
    events = [n for n in nodes if isinstance(n, dict) and any(
        t == 'Event' or t.endswith('Event') for t in jsonld_adapter.types(n))]
    matches = [n for n in events if event_id(n.get('url')) == row['id']]
    if len(matches) != 1:
        fail('detail_identity_unverified')
    event = matches[0]
    organizer = event.get('organizer', {})
    op = urlsplit(organizer.get('url', ''))
    if (op.scheme != 'https' or op.netloc != 'www.eventbrite.com'
            or not re.fullmatch(r'/o/(?:[a-z0-9-]+-)?' + ORGANIZER, op.path)):
        fail('organizer_unverified')
    start = datetime.fromisoformat(event.get('startDate', '').replace('Z', '+00:00'))
    end = datetime.fromisoformat(event.get('endDate', '').replace('Z', '+00:00'))
    if start.tzinfo is None or end.tzinfo is None or end <= start or start.date() != row['date']:
        fail('schedule_conflict')
    address = event.get('location', {}).get('address', {})
    if (address.get('addressLocality') != row['city'] or address.get('addressRegion') != 'TX'
            or address.get('addressCountry') != 'US' or not address.get('streetAddress')):
        fail('venue_unverified')
    # The canonical URL is accepted only after its final numeric event ID matches
    # the official manifest. No short-ID page or organizer listing is an event.
    return jsonld_adapter.parse(json.dumps(event), event['url'], retain_original=True)


def event_url_allowed(source, url):
    return (source.get('feed_url') == SOURCE and source.get('source_key') == SOURCE_KEY
            and event_id(url) in REVIEWED_IDS and not urlsplit(url).query)

def supports_listing(url, body):
    return url == SOURCE and manifest(url, body) is not None

def verified_detail_host(url, body, target):
    if url != SOURCE:
        return None
    rows = manifest(url, body)
    identity = event_id(target)
    return ('www.eventbrite.com' if identity in rows
            and rows[identity]['url'] == target else None)

def compact_capture(source, target, body):
    if not event_url_allowed(source, target):
        return body
    soup = BeautifulSoup(body, 'html.parser')
    # These exact script texts are the complete input to parse_detail. Retain
    # every JSON-LD block, including conflicting nodes, so replay cannot hide it.
    return '<html><head>' + ''.join(str(n) for n in soup.select(
        'script[type="application/ld+json"]')) + '</head></html>'

def stream(source, url, body, *, deadline_at=None, detail_limit=120, total_limit=None):
    from time import monotonic
    from roomquest.registered_native_content import attach
    rows = selected(url, body)
    if rows is None or len(rows) > detail_limit or (total_limit is not None and len(rows)+1 > total_limit):
        fail('detail_limit')
    records = []
    for row in rows:
        if deadline_at is not None and monotonic() >= deadline_at:
            raise ValueError('collection_deadline')
        detail = yield (row['url'], 'text/html,application/ld+json')
        for record in parse_detail(row, detail):
            attach(record, source, description_value=record.get('description'),
                   image_value=record.get('image_url'), evidence_url=record['event_url'])
            records.append(record)
    return records
