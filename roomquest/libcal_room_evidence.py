"""Bind a LibCal event's room to its building and physical address on the library's own site."""
from __future__ import annotations

import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from roomquest.ical_venue_address import complete_us_street
from roomquest.preview_worker import public_source_url
from roomquest.venue_resolver import json_nodes, words

ROOM = re.compile(r'\b(?:hall|room|auditorium|theater|theatre)\b', re.I)
TENANT = re.compile(r'[a-z0-9-]+\.libcal\.com\Z')
ROOM_LABELS = {'reserve a meeting room', 'meeting rooms', 'meeting spaces', 'room reservations'}
DIRECTION_LABELS = ({'hours location', 'hours and location', 'directions', 'visit us'},
                    {'contact', 'contact us'})
BRANCHES = {'branches', 'our branches', 'our locations', 'locations', 'all locations'}


def same_site(page, candidate):
    p = urlsplit(candidate)
    return (public_source_url(candidate) and p.scheme == 'https' and not p.query and not p.fragment
            and not p.username and not p.password and p.netloc == urlsplit(page).netloc)


def eligible(claim):
    event = urlsplit(claim.get('event_url') or '')
    return bool(event.scheme == 'https' and TENANT.fullmatch(event.netloc)
                and urlsplit(claim.get('publisher_url') or '').netloc == event.netloc
                and re.fullmatch(r'/(?:event/\d+|calendar/[^/]+/[^/?#]+)', event.path)
                and not claim.get('raw_address') and ROOM.search(claim.get('venue_name') or '')
                and claim.get('provider') is None)


def library_from_event(soup, claim):
    event_host = urlsplit(claim['event_url']).netloc
    bindings = []
    for tag in soup.select('script[type="application/ld+json"]')[:20]:
        try:
            for node in json_nodes(json.loads(tag.get_text())):
                if node.get('@type') != 'Event' or words(node.get('name')) != words(claim['event_title']):
                    continue
                place = node.get('location')
                if (not isinstance(place, dict) or place.get('@type') != 'Place' or place.get('address')
                        or words(place.get('name')) != words(claim['venue_name'])
                        or node.get('eventAttendanceMode', '').rsplit('/', 1)[-1]
                        not in ('OfflineEventAttendanceMode', 'MixedEventAttendanceMode')
                        or urlsplit(node.get('url') or '').netloc != event_host):
                    return None
                bindings.append(place)
        except (TypeError, ValueError, RecursionError):
            continue
    if len(bindings) != 1:
        return None
    candidates = set()
    for a in soup.select('.breadcrumb a[href], #s-lc-public-bc a[href]'):
        label = a.get_text(' ', strip=True)
        target = a['href']
        u = urlsplit(target)
        if (words(label).endswith('library') and u.path in ('', '/') and not u.query and not u.fragment
                and u.scheme == 'https' and not u.username and not u.password
                and u.netloc != event_host and public_source_url(target)):
            candidates.add((label, target))
    return candidates.pop() if len(candidates) == 1 else None


def page_links(soup, page, labels):
    return {urljoin(page, a['href']) for a in soup.select('a[href]')[:900]
            if words(a.get_text(' ', strip=True)) in labels and same_site(page, urljoin(page, a['href']))}


def room_in_building(soup, room):
    floor = r'(?:located|situated) on (?:the )?(?:top|upper|lower|ground|main|first|second|third|[1-9](?:st|nd|rd|th)) (?:floor|level)(?: \(\w+ floor\))?(?: of the library)?[.!]'
    for p in soup.select('p')[:400]:
        if re.match(r'^(?:The )?' + re.escape(room) + r' is ' + floor, p.get_text(' ', strip=True), re.I):
            return True
    for tag in soup.select('h1,h2,h3,h4,h5,strong,b'):
        if words(tag.get_text(' ', strip=True)) == words(room):
            p = tag.find_next(['h1','h2','h3','h4','h5','p'])
            if p and p.name == 'p' and re.match('^' + floor, p.get_text(' ',strip=True), re.I):
                return True
    return False


def physical_address(soup, building):
    # Require a named map link or a declarative, physical street/location sentence.
    # A mailing/parking address or site footer cannot establish the building's street.
    for tag in soup.select('footer,header,nav,script,style'):
        tag.decompose()
    candidates = set()
    for a in soup.select('a[href], iframe[title], img[alt]')[:700]:
        label = a.get('title') or a.get('alt') or a.get_text(' ', strip=True)
        match = re.fullmatch(r'(?:Google map of|Map of|Directions to)\s+(.{2,100}?),\s*(.+)',label,re.I)
        if match and words(match[1]) == words(building):
            address = complete_us_street(match[2])
            if address: candidates.add(address)
    for heading in soup.select('h1,h2,h3,h4'):
        if words(heading.get_text(' ',strip=True)) not in {'getting there','street address','physical address'}:
            continue
        block = heading.find_next_sibling('p')
        if block is None: continue
        lines = [line.strip() for line in block.stripped_strings if not re.match(r'^P\.?\s*O\.?\s+Box\b',line,re.I)]
        if len(lines) == 2:
            street = re.sub(r'\s*\([A-Z]{2}-\d+\)$','',lines[0])
            address = complete_us_street(street + ', ' + lines[1])
            if address: candidates.add(address)
    for p in soup.select('p')[:230]:
        for m in re.finditer(r'(?:We are located at|The library is located at)\s+(\d[^.!?]{5,90}?)\s+in\s+([A-Za-z .\'-]{2,40}?),\s*([A-Za-z ]{2,22})(?=[.!?]|$)',p.get_text(' ',strip=True),re.I):
            address = complete_us_street(', '.join(m.groups()))
            if address: candidates.add(address)
    return candidates.pop() if len(candidates) == 1 else None


def resolve_step(claim, html):
    """One verified page per existing worker lease. Persist only the newly proven facts."""
    state = claim.get('room_checkpoint') or {}
    step = state.get('step', 0)
    soup = BeautifulSoup(html, 'html.parser')
    if step == 0:
        binding = library_from_event(soup, claim)
        if not binding:
            return None
        building, home = binding
        return {'method':'room_building_continue','step':1,'evidence_name':claim['venue_name'],
                'event_url':claim['event_url'],'building':building,'publisher_site':home}
    home, building = state['publisher_site'], state['building']
    if step == 1:
        if (not soup.title or words(soup.title.get_text(' ', strip=True)) != words(building)
                or any(words(a.get_text(' ',strip=True)) in BRANCHES for a in soup.select('a[href]'))
                or not any(urlsplit(urljoin(home,a['href'])).netloc == urlsplit(claim['event_url']).netloc
                           for a in soup.select('a[href]'))):
            return None
        rooms = page_links(soup, home, ROOM_LABELS)
        for labels in DIRECTION_LABELS:
            addresses = page_links(soup, home, labels)
            if addresses: break
        if len(rooms) != 1 or len(addresses) != 1:
            return None
        return {'method':'room_building_continue','step':2,'event_url':claim['event_url'],
                'room_url':rooms.pop(),'address_url':addresses.pop()}
    if step == 2 and room_in_building(soup, claim['venue_name']):
        return {'method':'room_building_continue','step':3,'event_url':claim['event_url']}
    if step == 3:
        address = physical_address(soup, building)
        if address:
            return {'method':'room_building_v1','step':4,'event_url':claim['event_url'],'address':address}
    return None
