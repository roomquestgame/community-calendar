"""Retain bounded physical street evidence from a registered calendar occurrence."""

import re
from collections import defaultdict

from scripts.combine_ics import US_STATES

_STATE_NAMES = (
    'Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|'
    'Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|'
    'Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|'
    'New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|'
    'Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|'
    'West Virginia|Wisconsin|Wyoming|District of Columbia'
)
_STATE_CODES = dict(zip(_STATE_NAMES.lower().split('|'), US_STATES.split('|'), strict=True))
_STATES = set(_STATE_CODES.values())
_SUFFIX = r'(?:street|st|avenue|ave|road|rd|drive|dr|boulevard|blvd|lane|ln|court|ct|circle|cir|highway|hwy|parkway|pkwy|place|pl|way|terrace|ter|loop|trail|trl)'
_CITY = r"[A-Za-z][A-Za-z .'’\-]{0,55}?"
_ZIP = r'\d{5}(?:-\d{4})?'
_SEPARATOR = r'(?:\s*,\s*|\s+)'
_UNIT = r'(?:suite|ste\.?|unit|apt\.?|\#)\s*[\w-]+'
_STREET = r"\d{1,7}[A-Za-z]?\s+[\w .'’\-]{1,72}?"
_ADDRESS = re.compile(
    rf'(?P<street>{_STREET}(?:\s*,\s*{_UNIT})?)\s*,\s*'
    rf'(?P<city>{_CITY}){_SEPARATOR}(?P<state>[A-Za-z]{{2}})?\s*,?\s*(?P<zip>{_ZIP})?$',
    re.I)
_JOINED = re.compile(
    rf'(?P<street>{_STREET}\b{_SUFFIX}\.?(?:\s+(?:NE|NW|SE|SW|N|S|E|W))?'
    rf'(?:{_SEPARATOR}{_UNIT})?){_SEPARATOR}(?P<city>{_CITY})'
    rf'{_SEPARATOR}(?P<state>[A-Za-z]{{2}})?\s*,?\s*(?P<zip>{_ZIP})?$', re.I)
_STATE_NAME_END = re.compile(r'\b(?:' + '|'.join(sorted(_STATE_CODES, key=len, reverse=True))
                             + rf')(?=,?\s*(?:{_ZIP})?$)', re.I)
_UNUSABLE = re.compile(r'[<>;|@]|https?://|\b(?:online|virtual|zoom|webinar|P\.?\s*O\.?\s+box)\b', re.I)
_NUMBER = re.compile(r"(?<![\w-])\d{1,7}[A-Za-z]?\s+(?=[A-Za-z]|[0-9]+(?:st|nd|rd|th)\b)", re.I)
_REPEAT_LOCALITY = re.compile(rf'\b(?P<local>{_CITY}\s+(?:{US_STATES})\s+{_ZIP})\s+(?P=local)$', re.I)
_GB_COUNTRY = re.compile(r'(?:United Kingdom|Great Britain|UK|GB)', re.I)
_GB_STREET = re.compile(
    r"\d{1,6}[A-Za-z]?(?:\s?[-–—]\s?\d{1,6}[A-Za-z]?)?\s+"
    r"[A-Za-z][A-Za-z0-9 .'’\-]{1,72}\b"
    r'(?:street|st|road|rd|avenue|ave|lane|ln|drive|dr|close|cl|court|ct|'
    r'place|pl|terrace|ter|way|crescent|square|gardens|mews|row|walk|hill|green)\.?',
    re.I)
_GB_LOCALITY = re.compile(r"[A-Za-z][A-Za-z .'’\-]{1,55}")


def _gb_address(raw):
    """An explicit UK postal address is evidence, not a verified map point.

    Keep the source's exact LOCATION in venue_name for default-venue binding.
    A parsed address never supplies coordinates or resolves an unknown venue.
    Reject truncated names and require country, postcode, one numbered street,
    and locality in the publisher's own comma/newline-separated text.
    """
    if not raw or len(raw) >= 160 or _UNUSABLE.search(raw):
        return None
    text = re.sub(r'\s+', ' ', raw.replace('\n', ', ')).strip(' ,')
    if re.search(r'[\x00-\x1f\x7f/]|\b(?:unknown|tbd|tba)\b|to be (?:announced|confirmed)', text, re.I):
        return None
    parts = [part.strip() for part in text.split(',')]
    if len(parts) < 4 or any(not part for part in parts) or not _GB_COUNTRY.fullmatch(parts[-1]):
        return None
    # Reuse the reviewed GB geocoder's postcode-shape validator. This function
    # does not invoke transport or convert a native suffix into a reviewed query.
    from roomquest.forward_geocoder import GB_POSTCODE, normalize_gb_postcode
    postcode = normalize_gb_postcode(parts[-2])
    if not postcode:
        return None
    body = parts[:-2]
    streets = [index for index, part in enumerate(body) if _GB_STREET.fullmatch(part)]
    if len(streets) != 1:
        return None
    street = streets[0]
    # Do not discard another address merely because its street spelling/layout
    # is outside our grammar. Numbered prefixes and additional postcode evidence
    # are ambiguous; the text-only venue prefixes in a normal LOCATION are safe.
    if (any(re.search(r'\b\d', part) for part in body[:street])
            or any(GB_POSTCODE.search(re.sub(r'\s+', '', part).upper()) for part in body)):
        return None
    localities = body[street + 1:]
    if (not 1 <= len(localities) <= 4
            or any(not _GB_LOCALITY.fullmatch(part) for part in localities)
            or re.search(r'\b(?:or|and)\s+\d', body[street], re.I)):
        return None
    return ', '.join([*body[street:], postcode, parts[-1]])


def _parts(raw):
    # Raw LOCATION is retained in venue_name, including non-address information.
    if not raw or len(raw) >= 160 or _UNUSABLE.search(raw):
        return None
    text = re.sub(r'\s+', ' ', raw.replace('\n', ', ')).strip(' ,-')
    text = re.sub(r',\s*(?:USA|US|United States(?: of America)?)$', '', text, flags=re.I)
    text = _STATE_NAME_END.sub(lambda m: _STATE_CODES[m.group().lower()], text)
    # Some calendar exporters render a complete locality as "City ZIP ST".
    # Reorder only an explicit terminal postal code and valid US state; the
    # existing full street/locality and conflict checks still decide admission.
    text = re.sub(rf'\b(?P<zip>{_ZIP})\s+(?P<state>{US_STATES})$',
                  r'\g<state> \g<zip>', text, flags=re.I)
    text = _REPEAT_LOCALITY.sub(r'\g<local>', text)
    number = _NUMBER.search(text)
    if not number:
        return None
    venue = text[:number.start()].strip(' ,-')
    body = text[number.start():]
    # An explicit comma after the street takes precedence over a street
    # suffix embedded in a name such as "West End Ave". A lone "SD 57501"
    # after a comma is state/ZIP, not a full city and state.
    explicit = _ADDRESS.fullmatch(body)
    match = explicit if explicit and explicit['state'] else _JOINED.fullmatch(body) or explicit
    if not match:
        return None
    street, city, state, postal = match.group('street', 'city', 'state', 'zip')
    state = (state or '').upper()
    return venue, street.strip(), city.strip(), state, postal or ''


# Require a complete publisher street/locality. Other numbers in a description
# (dates, prices, phone numbers) are not location evidence.
_PROSE_ADDRESS = re.compile(
    rf"(?<![\w-])(?P<street>{_STREET}\b{_SUFFIX}\.?)\s*,\s*"
    rf"(?P<city>{_CITY})\s*,\s*(?P<state>{US_STATES})\b(?:\s+(?P<zip>{_ZIP}))?", re.I)
_VENUE_INTRO = re.compile(r"(?:\bat\s+|\b(?:venue|location)\s*:\s*)([^,;:\n]{2,160})\s*,\s*$", re.I)


def complete_us_street(line, *, allow_venue_prefix=False):
    """Parse one complete US street and locality without inferring a state."""
    parts = _parts(line)
    if not parts:
        return None
    prefix, street, city, state, postal = parts
    if (prefix and not allow_venue_prefix) or state not in _STATES:
        return None
    return f'{street}, {city}, {state}' + (f' {postal}' if postal else '')


def occurrence_street(venue, narrative):
    """Match a street explicitly introduced by the occurrence's named venue."""
    from roomquest.venue_resolver import words

    if not venue or _UNUSABLE.search(venue) or not isinstance(narrative, str) or not narrative:
        return None
    matches = list(_PROSE_ADDRESS.finditer(narrative))
    if not matches or len({words(match.group()) for match in matches}) != 1:
        return None
    expected = words(venue)
    if not expected:
        return None
    for match in matches:
        city, state = match['city'].strip(), match['state'].upper()
        prefix = narrative[max(0, match.start() - 200):match.start()]
        intro = _VENUE_INTRO.search(prefix)
        if not intro:
            continue
        if re.search(r'\b(?:park(?:ing)?|tickets?|register|mail|pick[ -]?up)\s*$', prefix[:intro.start()], re.I):
            continue
        name = words(intro[1])
        # The publisher may append the town to the venue name in LOCATION
        # while spelling it separately in this street address.
        if name != expected and not (len(name.split()) >= 2 and name + ' ' + words(city) == expected):
            continue
        address = f"{match['street'].strip()}, {city}, {state}"
        return address + (f" {match['zip']}" if match['zip'] else ''), city
    return None


def meeting_location_block(raw):
    """Read one complete, labeled physical location before the display-field limit."""
    if (not isinstance(raw, str) or len(raw) > 4096 or '<' not in raw
            or not re.search(r'\b(?:meeting location|event location|venue)\s*:', raw, re.I)):
        return None
    from bs4 import BeautifulSoup
    from roomquest.venue_resolver import words

    soup = BeautifulSoup(raw, 'html.parser')
    allowed = {'br', 'p', 'div', 'strong', 'b', 'span', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
    if any(tag.name not in allowed for tag in soup.find_all(True)):
        return None
    lines = list(soup.stripped_strings)
    if len(lines) not in (4, 5) or words(lines[0]) not in {'meeting location', 'event location', 'venue'}:
        return None
    name, street_line, locality = lines[1:4]
    # CivicPlus may repeat this entire block after a dash in plain text.
    if len(lines) == 5 and (not lines[4].startswith('-')
                           or words(lines[4]) != words(' '.join(lines[1:4]))):
        return None
    if not 3 <= len(name) <= 120 or len(street_line) > 130 or _UNUSABLE.search(' '.join(lines[1:4])):
        return None
    room = re.fullmatch(r'(.+?),\s*((?:room|suite|unit)\s+[A-Za-z0-9-]{1,10})', street_line, re.I)
    street = room[1] if room else street_line
    if not re.fullmatch(rf'{_STREET}\b{_SUFFIX}\.?', street, re.I):
        return None
    city_state = re.fullmatch(rf'({_CITY}),\s*({US_STATES})\s+({_ZIP})', locality, re.I)
    if not city_state:
        return None
    city, state, postal = city_state.groups()
    venue = f'{name}, {room[2]}' if room else name
    return venue, f'{street}, {city}, {state.upper()} {postal}', city


def civicplus_location_block(raw):
    """Read a complete postal suffix before CivicPlus HTML hits display limits."""
    if not isinstance(raw, str) or len(raw) > 4096 or '<' not in raw:
        return None
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(raw, 'html.parser')
    if any(tag.name not in {'p', 'img', 'br'} for tag in soup.find_all(True)):
        return None
    # Images carry no location facts. Never read their alt/src as an address.
    for image in soup.find_all('img'):
        image.decompose()
    text = ' '.join(soup.stripped_strings)
    venue, separator, address = text.rpartition(' - ')
    name = venue.strip().removeprefix('@').strip()
    if (not separator or not 3 <= len(name) <= 120 or _UNUSABLE.search(name)
            or _NUMBER.search(name) or ' - ' in venue):
        return None
    parts = _parts(address)
    if not parts:
        return None
    prefix, street, city, state, postal = parts
    if prefix or state not in _STATES or not postal or _NUMBER.search(street.split(' ', 1)[1]):
        return None
    return name, f'{street}, {city}, {state} {postal}', city


def extract_civicplus_venue_addresses(rows):
    """Extract the postal suffix from CivicPlus's combined venue and address."""
    from roomquest.mapsee_adapter import plain

    for row in rows:
        raw = row.get('venue_name') or ''
        if row.get('venue_address') not in (None, '', raw) or len(raw) >= 160:
            continue
        venue, separator, address = plain(raw).rpartition(' - ')
        if (not separator or not venue.strip(' >') or _NUMBER.search(venue)
                or _UNUSABLE.search(venue.replace('>', ' '))):
            continue
        parts = _parts(address)
        if not parts:
            continue
        prefix, street, city, state, postal = parts
        if prefix or state not in _STATES or not postal or _NUMBER.search(street.split(' ', 1)[1]):
            continue
        row['venue_address'] = f'{street}, {city}, {state} {postal}'
        row['venue_city'] = row.get('venue_city') or city



def labeled_location_details(narrative):
    """Recover one explicit postal location when ICS LOCATION is absent.

    Trumba's published descriptions can place the complete street in a
    standalone Location Details field. Do not infer a venue name, state, map
    point or timezone, and reject multiple fields or ambiguous suffixes.
    """
    if not isinstance(narrative, str) or len(narrative) > 20000:
        return None
    fields = re.findall(r'^\s*Location Details:[ \t]*([^\r\n]+)$',
                        narrative, flags=re.I | re.M)
    if len(fields) != 1:
        return None
    raw = fields[0].strip()
    # Only the provider's trailing phone separator is disposable. A second
    # address, URL, directions or other slash suffix must not be truncated.
    raw = re.sub(r'\s+/\s+(?:\+1[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}$', '', raw)
    if '/' in raw or _UNUSABLE.search(raw):
        return None
    raw = re.sub(r'\s+-\s+', ', ', raw)
    parts = _parts(raw)
    if not parts:
        return None
    prefix, street, city, state, postal = parts
    if (prefix or state not in _STATES or not postal
            or not re.search(rf'\b{_SUFFIX}\.?$', street, re.I)
            or _NUMBER.search(street.split(' ', 1)[1])):
        return None
    return f'{street}, {city}, {state} {postal}', city


def extract_venue_addresses(rows):
    """A damaged state needs a unique complete match within this same snapshot."""
    for row in rows:
        raw = row.get('venue_name') or ''
        if row.get('venue_address') in (None, '', raw):
            address = _gb_address(raw)
            if address:
                row['venue_address'] = address
                # Keep locality components in the address rather than guessing
                # which neighbourhood/county is the publisher's postal town.
    for row in rows:
        if (not row.get('venue_name') and not row.get('venue_address')
                and row.get('lat') is None and row.get('lng') is None
                and row.get('attendance_mode') in (None, 'in_person')
                and not re.search(r'\b(?:online|virtual|zoom|webinar)\b', row.get('title') or '', re.I)):
            result = labeled_location_details(row.get('description'))
            if result and (not row.get('venue_city') or row['venue_city'].casefold() == result[1].casefold()):
                row['venue_address'], row['venue_city'] = result
    parsed = {}
    states = defaultdict(set)
    for row in rows:
        raw = row.get('venue_name') or ''
        if row.get('venue_address') not in (None, '', raw) or raw in parsed:
            continue
        parts = _parts(raw)
        if not parts:
            parsed[raw] = None
            continue
        venue, street, city, state, postal = parts
        identity = (venue.casefold(), street.casefold(), city.casefold(), postal)
        parsed[raw] = (street, city, state, postal, identity)
        if state in _STATES:
            states[identity].add(state)

    for row in rows:
        raw = row.get('venue_name') or ''
        if row.get('venue_address') not in (None, '', raw):
            continue
        if not parsed.get(raw):
            if (row.get('lat') is None and row.get('lng') is None
                    and row.get('attendance_mode') in (None, 'in_person')
                    and not _UNUSABLE.search(row.get('title') or '')):
                result = occurrence_street(raw, row.get('description'))
                if result and (not row.get('venue_city') or row['venue_city'].casefold() == result[1].casefold()):
                    row['venue_address'], row['venue_city'] = result
            continue
        street, city, state, postal, identity = parsed[raw]
        if state not in _STATES:
            alternatives = states[identity]
            if not (postal and identity[0] and len(alternatives) == 1):
                continue
            state = next(iter(alternatives))
        row['venue_address'] = f'{street}, {city}, {state}' + (f' {postal}' if postal else '')
        row['venue_city'] = row.get('venue_city') or city
