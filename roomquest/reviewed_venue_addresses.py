"""Source-scoped address completion; coordinates remain owned by Geocodio.

Sweet Briar campus address: https://www.sbc.edu/about/our-campus-location/maps-directions/
Named buildings: https://www.sbc.edu/live/files/2783-280224-sbc-campus-map-with-keypdf
Mills Chapel address: https://www.christthesaviourorthodox.org/contact
Prothro/Upchurch: official athletics campus map and Sports Medicine Manual.
Reviewed 2026-11-21. Ben permits educated venue-to-street address matches.
The shared campus street address is not a claim of rooftop coordinates.
"""
from hashlib import md5

SWEET_BRIAR = 'https://sbc.libcal.com/ical_subscribe.php?src=p&cid=8406'
SWEET_BRIAR_KEY = 'municipal_' + md5(('feed_registration:' + SWEET_BRIAR).encode()).hexdigest()[:24]
SWEET_BRIAR_VENUES = {
    'mills chapel',
    'upchurch field house (all)',
    'upchurch field house',
    'prothro natatorium (all lanes)',
    'prothro natatorium',
}

# Exact branch/street pairs published at https://warrenpl.org/locations/,
# read 2026-12-19. Never use a default branch for this multi-venue calendar.
WARREN = 'https://warrenpl.org/events/ics/'
WARREN_VENUES = {
    '1225 state street': ('Lisa Rice Library', '1225 State Street', 'Bowling Green', '42101'),
    '175 iron skillet court': ('Bob Kirby Branch', '175 Iron Skillet Court', 'Bowling Green', '42104'),
    '9222 nashville road': ('Buchanon Park Branch', '9222 Nashville Road', 'Bowling Green', '42101'),
    '115 second street': ('Smiths Grove Branch', '115 Second Street', 'Smiths Grove', '42171'),
    '1005 boatlanding rd': ('HOTEL INC Satellite', '1005 Boatlanding Rd', 'Bowling Green', '42101'),
    '416 east main street': ('The Capitol', '416 East Main Avenue', 'Bowling Green', '42101'),
    '636 center st.': ('SOKY Center', '636 Center Street', 'Bowling Green', '42101'),
}

# Reviewed 2026-12-19 against the publisher's branch directory:
# https://www.tangilibrary.com/Contact-Your-Branch
# Exact event room labels retain their branch identity; no default headquarters.
TANGIPAHOA = 'https://tangilibrary.libcal.com/ical_subscribe.php?src=p&cid=20553'
TANGIPAHOA_BRANCHES = {
    'Amite': ('204 NE Central Ave.', '70422', (
        'Amite Branch Library', 'Teen Area, Amite Branch Library',
        'Amite Branch (Large) Meeting Room, Amite Branch Library',
        'Large Meeting Room, Amite Branch Library',
        "Children's Plaza, Amite Branch Library", "Children's Room, Amite Branch Library",
        'Computer Lab, Amite Branch Library')),
    'Hammond': ('314 East Thomas', '70401', (
        'Hammond Branch Children Room, Hammond Branch Library',
        'Hammond Branch Children Room', 'Teen Area, Hammond Branch Library',
        'Community Room, Hammond Branch Library')),
    'Independence': ('290 S. Pine Street', '70443', (
        'Independence Branch Storytime Area, Independence Branch Library',
        'Community Room, Independence Branch Library', 'Independence Branch Library')),
    'Kentwood': ('213 Avenue F', '70444', (
        'Kentwood Branch Storytime Area, Kentwood Branch Library', 'Kentwood Branch Library',
        'Kentwood Branch Library (Large) Meeting Room, Kentwood Branch Library')),
    'Loranger': ('54283 Hwy 1062', '70446', (
        'Loranger Branch Storytime Area, Loranger Branch Library',
        'Community Room, Loranger Branch Library', 'Loranger Branch Library',
        "Children's Room, Loranger Branch Library", 'Loranger Community Rm, Loranger Branch Library')),
    'Ponchatoula': ('380 North Fifth Street', '70454', (
        'Ponchatoula Branch (Large) Meeting Room, Ponchatoula Branch Library',
        'Meeting Room, Ponchatoula Branch Library', "Children's Room, Ponchatoula Branch Library",
        'Ponchatoula Branch Children Room',
        'Ponchatoula Branch Children Room, Ponchatoula Branch Library')),
}
TANGIPAHOA_VENUES = {
    label.casefold(): (f'{street}, {city}, LA {postal}', city)
    for city, (street, postal, labels) in TANGIPAHOA_BRANCHES.items() for label in labels
}


def complete_address(row, source):
    from roomquest.reviewed_metro_venues import complete_address as complete_metro_address
    complete_metro_address(row, source)
    from roomquest.thrillshare_ical import URL as GRAND_ISLAND, KEY as GRAND_ISLAND_KEY
    url = source.get('url', source.get('feed_url'))
    key = source.get('source_key')
    venue = ' '.join(str(row.get('venue_name') or '').split()).casefold()
    address = ' '.join(str(row.get('venue_address') or '').split()).casefold()
    profile = None
    if url == GRAND_ISLAND and key == GRAND_ISLAND_KEY:
        # Feed LOCATION reverses the state/postal order. Publisher confirms the
        # same street at https://www.grand-island.com/o/gipl/page/hours-and-contact-info
        if venue == 'grand island public library, 1124 w 2nd st., grand island 68801 ne':
            profile = ('1124 W 2nd St., Grand Island, NE 68801', 'Grand Island')
    elif url == TANGIPAHOA and key == 'municipal_' + md5(('feed_registration:' + TANGIPAHOA).encode()).hexdigest()[:24]:
        profile = TANGIPAHOA_VENUES.get(venue)
    if profile and address in ('', venue) and not row.get('venue_city') and row.get('lat') is None and row.get('lng') is None:
        row.update(venue_address=profile[0], venue_city=profile[1])
        return
    if (source.get('url', source.get('feed_url')) == WARREN
            and source.get('source_key') == 'municipal_' + md5(('feed_registration:' + WARREN).encode()).hexdigest()[:24]):
        venue = ' '.join(str(row.get('venue_name') or '').split()).casefold()
        address = ' '.join(str(row.get('venue_address') or '').split()).casefold()
        profile = WARREN_VENUES.get(venue)
        if (profile and address in ('', venue) and not row.get('venue_city')
                and row.get('lat') is None and row.get('lng') is None):
            name, street, city, postal = profile
            row.update(venue_name=name, venue_address=f'{street}, {city}, KY {postal}', venue_city=city)
        return
    # CSHC publishes the complete venue/street/town/postcode in LOCATION.
    # The legacy normalizer only recognizes numbered US addresses. Retain this
    # publisher street evidence without assigning a venue point or guessing one.
    hockey = 'https://cambridgesouthhockeyclub.co.uk/matches/cshc_matches.ics'
    if (source.get('url', source.get('feed_url')) == hockey
            and source.get('source_key') == 'municipal_' + md5(('feed_registration:' + hockey).encode()).hexdigest()[:24]
            and not row.get('venue_address')):
        import re
        location = str(row.get('venue_name') or '').strip()
        if location.count(',') >= 2 and re.search(r',\s*[A-Z]{1,2}[0-9][A-Z0-9]?\s+[0-9][A-Z]{2}$', location):
            row['venue_address'] = location
        return
    if (source.get('url', source.get('feed_url')) != SWEET_BRIAR
            or source.get('source_key') != SWEET_BRIAR_KEY):
        return
    venue = ' '.join(str(row.get('venue_name') or '').split()).casefold()
    address = ' '.join(str(row.get('venue_address') or '').split()).casefold()
    # Preserve a fuller publisher address, real GEO, unknown and off-campus sites.
    if venue not in SWEET_BRIAR_VENUES or address not in ('', venue):
        return
    if row.get('lat') is not None or row.get('lng') is not None:
        return
    row['venue_address'] = '134 Chapel Road, Sweet Briar, VA 24595'
    row['venue_city'] = 'Sweet Briar'


TEC_VENUES = {
    'https://thesuperradarcade.com/wp-json/tribe/events/v1/events':
        ('The Super Rad Arcade Bar', '58 9th St.', 'Lynchburg', 'VA', '24504'),
    'https://www.lucasoilstadium.com/wp-json/tribe/events/v1/events':
        ('Lucas Oil Stadium', '500 S. Capitol Avenue', 'Indianapolis', 'IN', '46225'),
}


def complete_tec_venues(payload, source):
    """Complete reviewed on-site calendars without altering an explicit venue.

    Super Rad's event description supplies the Where? block and full address.
    Lucas Oil's official homepage labels the feed Upcoming Stadium Events and
    publishes 500 S. Capitol Avenue, Indianapolis, IN 46225 in its footer.
    These source-scoped address inferences were reviewed 2026-11-21. No GEO.
    """
    import re
    from urllib.parse import urlsplit
    from roomquest.mapsee_adapter import plain
    url = source.get('url', source.get('feed_url'))
    profile = TEC_VENUES.get(url)
    expected = 'municipal_' + md5(('feed_registration:' + str(url)).encode()).hexdigest()[:24]
    if not profile or source.get('source_key') != expected:
        return payload
    name, street, city, state, postal = profile
    events = []
    for event in payload.get('events', []):
        if not isinstance(event, dict):
            events.append(event)
            continue
        text = plain(event.get('description'))
        event_url = urlsplit(event.get('url') or '')
        eligible = (not event.get('venue') and event_url.scheme == 'https'
                    and event_url.netloc == urlsplit(url).netloc
                    and event_url.path.startswith('/event/')
                    and not re.search(r'\b(?:off[- ]?site|off[- ]?campus|virtual event|online event|webinar)\b', text, re.I))
        if city == 'Lynchburg':
            eligible = eligible and bool(re.search(
                r'Where\?\s+The Super Rad Arcade Bar\s+58 9th St\.,\s+Lynchburg,\s+Virginia 24504', text))
        if eligible:
            event = {**event, 'venue': {'venue': name, 'address': street,
                                      'city': city, 'state': state, 'zip': postal}}
        events.append(event)
    return {**payload, 'events': events}

