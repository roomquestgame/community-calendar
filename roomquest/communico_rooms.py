"""Match a mixed-use library calendar's individual events to its on-site rooms."""
from datetime import datetime
from collections import Counter
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.occurrence_venue import MAX_HTML
from roomquest.communico_venues import normalize

ROOM = re.compile(r'\b(?:room|boardroom|lab|studio|auditorium|lobby|gallery)\b', re.I)
AWAY = re.compile(r'\b(?:off[ -]?site|virtual|online|en l[ií]nea|zoom|outreach|bookmobile|apartments?|museum)\b', re.I)
STREET = re.compile(r'^\d{1,7}\s|\b(?:street|avenue|drive|road|lane|boulevard)\b', re.I)


def named_room(row):
    _, sep, room = (row.get('venue_name') or '').partition(' - ')
    return normalize(room) if sep and usable_room(room) else ''


def usable_room(name):
    return bool(isinstance(name, str) and name.strip() and not AWAY.search(name) and not STREET.search(name))


def listing_time(raw, row, zone):
    try:
        local = datetime.fromisoformat(row['starts_at']).astimezone(ZoneInfo(row.get('timezone') or zone))
        day, sep, label = normalize(raw).rpartition(', ')
        if not sep or day != local.strftime('%a, %b %d').casefold():
            return False
        if label == 'all day':
            if row.get('source_semantics_v1', {}).get('is_all_day') is True:
                return True
            end = datetime.fromisoformat(row['ends_at']).astimezone(local.tzinfo)
            return (local.hour, local.minute) == (0, 0) and end.date() == local.date() and (end.hour, end.minute) == (23, 59)
        return label.split(' - ')[0] == local.strftime('%I:%M%p').lstrip('0').lower()
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        return False


def canonical_url(soup):
    urls = {tag.get('href') or tag.get('content') for tag in
            soup.select('link[rel="canonical"][href],meta[property="og:url"][content]')}
    return next(iter(urls)) if len(urls) == 1 else None


def event_field(event, name):
    tag = event.select_one('var.atc_' + name)
    return tag.get_text(' ', strip=True) if tag else ''


def detail_zone(soup, rows):
    from roomquest.communico_venues import same_start
    row = rows.get(canonical_url(soup))
    events = soup.select('var.atc_event')
    if row and len(events) == 1:
        event = events[0]
        zone = event_field(event, 'timezone')
        if (zone and normalize(event_field(event, 'title')) == normalize(row['title'])
                and same_start(event_field(event, 'date_start').replace(' ', 'T'), row, zone)):
            return zone
    return None


def listed_rooms(html, rows, branch, rooms, zone):
    """A conflicting subtitle, physical destination or duplicate listing fails closed."""
    from roomquest.communico_venues import same_start, branch_label
    soup = BeautifulSoup(html[:MAX_HTML], 'html.parser')
    zone = zone or detail_zone(soup, rows)
    matches = {}
    for listing in soup.select('.amev-event-data', limit=500):
        a = listing.select_one('.amev-event-title a[href]')
        row = rows.get(a.get('href')) if a else None
        if not row:
            continue
        title = normalize(' '.join(a.find_all(string=True, recursive=False)))
        clock = listing.select_one('.amev-event-time')
        if title != normalize(row['title']) or not clock or not listing_time(clock.get_text(' ', strip=True), row, zone):
            continue
        room_tag = listing.select_one('.eelistvenues')
        room = normalize(room_tag.get_text(' ', strip=True)) if room_tag else ''
        subtitle = listing.select_one('.amev-event-subtitle')
        if room not in rooms or (subtitle and AWAY.search(subtitle.get_text(' ', strip=True))):
            room = ''
        matches.setdefault(row['event_url'], set()).add(room)

    # Detail view can explicitly identify a room omitted or truncated in the
    # embedded upcoming calendar. Require the visible and calendar facts to agree.
    url = canonical_url(soup)
    row = rows.get(url)
    events = soup.select('var.atc_event')
    if row and len(events) == 1:
        def field(name):
            return event_field(events[0], name)
        if normalize(field('title')) == normalize(row['title']) and same_start(
                field('date_start').replace(' ', 'T'), row, field('timezone')):
            named, _, room = field('location').partition(' - ')
            room = normalize(room)
            visible = {(branch_label(p.get_text(' ', strip=True)), normalize(i.get_text(' ', strip=True)))
                       for p in soup.select('.amh-content > span > p')
                       if (i := p.find_next_sibling('i'))}
            offsite_subtitle = any(
                normalize(h.get_text(' ', strip=True)) == normalize(row['title'])
                and (sub := h.find_next_sibling('h3')) and AWAY.search(sub.get_text(' ', strip=True))
                for h in soup.select('.amh-content span > h2'))
            if (offsite_subtitle or branch_label(named) != branch or not usable_room(room) or not (room in rooms or ROOM.search(room))
                    or (branch, room) not in visible):
                room = ''
            matches.setdefault(url, set()).add(room)
    return {url: next(iter(hits)) for url,hits in matches.items() if len(hits) == 1 and '' not in hits}


def eligible_rows(items, proofs):
    from roomquest.communico_venues import same_start
    eligible = []
    pending = []
    rooms = {normalize(proof['room']) for proof in proofs.values()}
    for row in items:
        room = named_room(row)
        proof = proofs.get(row['event_url'])
        if room:
            rooms.add(room)
            eligible.append(row)
        elif (proof and normalize(row['title']) == normalize(proof['title'])
              and same_start(proof.get('starts_at'), row, None)):
            eligible.append(row)
        else:
            pending.append(row)
    urls = Counter(row['event_url'] for row in pending)
    return eligible, rooms, {row['event_url']: row for row in pending if urls[row['event_url']] == 1}
