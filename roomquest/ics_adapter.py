"""Shared bounded ICS validation; existing recurrence/VEVENT normalizer retained.

Legacy output fields and media stay intact to preserve venue-cache identity.
Missing event links use a proven publisher identity, then the validated feed URL.
Venue-address fallback stays on its existing normalization path.
"""
from collections import Counter, defaultdict
from roomquest.event_description import calendar_description_input, MAX_EVENT_DESCRIPTION_CHARACTERS
from copy import deepcopy
from datetime import date, datetime, time, timedelta, timezone
import logging
import re
from urllib.parse import urlsplit, parse_qs
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

MAX_RAW_ICS_COMPONENTS = 5000
NORMALIZER_COMPONENT_BATCH = 1000
_RECURRENCE_FIELDS = ('RRULE', 'RDATE', 'EXDATE', 'EXRULE', 'RECURRENCE-ID')

ELIZABETH_RIVER_TRAIL_KEY = 'municipal_72638c5f3fc856f8aea5fa1f'
ELIZABETH_RIVER_TRAIL_FEED = 'https://tockify.com/api/feeds/ics/ertpublic'
_ELIZABETH_RIVER_TRAIL_LOCATION = re.compile(
    r'(?P<name>.+?),\s*(?P<address>[0-9]{1,6}\s+[A-Za-z][^,]+,\s*'
    r'Norfolk,\s*VA\s+[0-9]{5})(?:,\s*USA)?',
    re.IGNORECASE,
)

PORTSMOUTH_MUSEUM = 'municipal_d2112082bcec59bdf9eec167'
OLDE_TOWNE = 'municipal_98ea6e452d539ab43648eb93'
PORTSMOUTH_VENUE_FEEDS = {
    PORTSMOUTH_MUSEUM: 'https://portsvaevents.com/venue/childrens-museum-of-virginia/?hide_subsequent_recurrences=1&ical=1',
    OLDE_TOWNE: 'https://portsvaevents.com/venue/olde-towne-portsmouth/?hide_subsequent_recurrences=1&ical=1',
}
# Use event-specific landmarks for city listings that name the entire district.
OLDE_TOWNE_LANDMARKS = {
    'tree-lighting-party-kick-off-to-the-holidays': (
        'Portsmouth Art & Cultural Center Courtyard', '400 High Street'),
    'holiday-market-on-high-street': (
        'High Street in Olde Towne (reference point)', '400 High Street'),
    'olde-towne-holiday-music-festival-2': (
        'Middle Street Mall near Portsmouth Welcome Center', '206 High Street'),
}


def _portsmouth_venue(event, source_key):
    link = urlsplit(event.get('event_url') or '')
    location = (event.get('venue_name') or '').strip()
    if link.scheme != 'https' or link.netloc != 'portsvaevents.com':
        return
    if source_key == PORTSMOUTH_MUSEUM and re.match(
            r"Children['’]s Museum of Virginia,\s*221 High Street,\s*Portsmouth,\s*VA,?\s*23704\b",
            location, re.I):
        event.update(venue_name='Children’s Museum of Virginia',
                     venue_address='221 High Street, Portsmouth, VA 23704', venue_city='Portsmouth')
    elif source_key == OLDE_TOWNE and location.casefold().startswith('olde towne portsmouth,'):
        parts = link.path.strip('/').split('/')
        landmark = OLDE_TOWNE_LANDMARKS.get(parts[1]) if len(parts) >= 2 and parts[0] == 'event' else None
        if landmark:
            venue, street = landmark
            event.update(venue_name=venue, venue_address=f'{street}, Portsmouth, VA 23704',
                         venue_city='Portsmouth')
            if street == '206 High Street':
                # Geocodio matched the reviewed festival reference point in Portsmouth.
                event.update(lat=36.835822, lng=-76.299047)


MECKLENBURG_LIBRARY_KEY = 'mecklenburg_va_libraries'
MECKLENBURG_LIBRARY_FEED = 'https://calendar.google.com/calendar/ical/mecklib.org%40gmail.com/public/basic.ics'
MECKLENBURG_LIBRARY_CALENDAR = 'https://www.youseemore.com/mecklib/calendar.asp'
MECKLENBURG_LIBRARY_DIRECTORY = 'https://www.youseemore.com/mecklib/directory.asp'
_MECKLENBURG_TIMEZONE = ZoneInfo('America/New_York')

# Reviewed 2026-11-06 against the official directory. These are per-event branch
# identities, never a publisher/headquarters default or a substitute map point.
_MECKLENBURG_BRANCHES = {
    'boydton': {
        'name': 'Boydton Public Library',
        'address': '1294 Jefferson Street, Boydton, VA 23917',
        'city': 'Boydton',
        'aliases': ('Boydton Public Library and Mecklenburg County Public Library Headquarters',),
    },
    'clarksville': {
        'name': 'Burnett Library & Learning Center',
        'address': '914 Virginia Avenue, Clarksville, VA 23927',
        'city': 'Clarksville',
        'aliases': ('Burnett Library & Learning Center, 914 Virginia Ave, Clarksville, VA 23927, USA',),
    },
    'south_hill': {
        'name': 'R. T. Arnold Public Library',
        'address': '110 East Danville Street, South Hill, VA 23970',
        'city': 'South Hill',
        'aliases': (),
    },
    'chase_city': {
        'name': 'Butler Memorial Library',
        'address': '515 Marshall Street, Chase City, VA 23924',
        'city': 'Chase City',
        'aliases': (),
    },
}
# An omitted LOCATION is resolved only for an observed series identity AND its
# unchanged title, supported by the official shared calendar plus directory.
# An occurrence override with a different title must supply its own location.
_MECKLENBURG_SERIES = {
    '2vuprkgguf4ea6u7mljhjcbgsv@google.com': ('Clarksville Book Club', 'clarksville'),
    '43j08mloeosfkc6fm3j3o1bq36@google.com': ('Clarksville Storytime', 'clarksville'),
    'dnqendor8l3s7i44vquu5mbqln@google.com': ('South Hill Story Time', 'south_hill'),
    '54gq15h3o25rhbnss876dj7s81_R20260716T143000@google.com': ('Boydton Storytime', 'boydton'),
}


def _split_elizabeth_river_trail_location(event):
    location = str(event.get('venue_name') or '').strip()
    match = _ELIZABETH_RIVER_TRAIL_LOCATION.fullmatch(location)
    if match:
        event['venue_name'] = match['name'].strip()
        event['venue_address'] = match['address']


def _mecklenburg_source(source):
    if source.get('source_key') != MECKLENBURG_LIBRARY_KEY:
        return False
    if source.get('url') != MECKLENBURG_LIBRARY_FEED:
        raise ValueError('unregistered_mecklenburg_library_source')
    return True


def _aware(value):
    return isinstance(value, datetime) and value.tzinfo is not None


def _repair_archived_until(event, uid_counts, window_start):
    """Supply a valid UTC cutoff only when every possible interpretation is past.

    A naive UNTIL on a zoned DTSTART can be either a local time or missing Z.
    Do not choose between them for a series that could enter the requested
    window. Keep exceptions, competing masters and unknown durations strict.
    """
    rule = event['RRULE']
    untils = rule.get('UNTIL', ())
    if len(untils) != 1 or not isinstance(untils[0], datetime) or _aware(untils[0]):
        return False
    uid = str(event.get('UID', ''))
    if (not uid or uid_counts[uid] != 1 or
            any(key in event for key in ('RECURRENCE-ID', 'RDATE', 'EXRULE', 'DURATION'))):
        return False
    start, end = event.decoded('DTSTART'), event.decoded('DTEND', None)
    if not _aware(start) or not _aware(end):
        return False
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if end < start or end >= window_start:
        return False
    # UTC offsets are less than a day. Reserve a second day for the expander's
    # local midnight boundary before the requested instant. With DTEND, RFC
    # 5545 uses the master event's exact duration on each occurrence.
    utc_candidate = untils[0].replace(tzinfo=timezone.utc)
    if window_start - utc_candidate <= (end - start) + timedelta(days=2):
        return False
    rule['UNTIL'] = [utc_candidate]
    return True


def _short_series_end(event):
    """Find the final occurrence for small DAILY or WEEKLY COUNT archives."""
    from dateutil.rrule import rrulestr
    rule = event['RRULE']
    counts = rule.get('COUNT', [])
    intervals = rule.get('INTERVAL', [1])
    if (set(rule) - {'FREQ', 'INTERVAL', 'COUNT', 'WKST', 'BYDAY'}
            or rule.get('FREQ') not in (['DAILY'], ['WEEKLY'])
            or len(counts) != 1 or not 1 <= counts[0] <= 32
            or len(intervals) != 1 or not 1 <= intervals[0] <= 8
            or any(day not in {'MO','TU','WE','TH','FR','SA','SU'} for day in rule.get('BYDAY', []))
            or (rule.get('FREQ') == ['DAILY'] and 'BYDAY' in rule)):
        return None
    start = event.decoded('DTSTART', None)
    if not _aware(start):
        return None
    try:
        return rrulestr(rule.to_ical().decode(), dtstart=start)[counts[0] - 1]
    except (ValueError, TypeError, OverflowError, IndexError):
        return None


def _prune_expired_until_groups(calendar, now, *, google_archive=False):
    """Drop only provably ended, timed UID groups after raw ICS validation.

    Keep COUNT-only/all-day rules, RDATE/EXRULE, RANGE exceptions, ambiguous
    masters, unresolved times and any override moved into the future. The
    cutoff precedes the collection-day boundary in every IANA timezone.
    Including the final occurrence's duration preserves ongoing occurrences.
    Google archives can also contain old standalone events and date-only UNTILs.
    """
    groups = defaultdict(list)
    for event in calendar.walk('VEVENT'):
        groups[str(event.get('UID', ''))].append(event)
    cutoff = datetime.combine(now.date(), time(), timezone.utc) - timedelta(days=1)
    expired = set()
    for uid, group in groups.items():
        if not uid:
            continue
        masters = [event for event in group if not event.get('RECURRENCE-ID')]
        if google_archive and len(group) == 1:
            event = group[0]
            if not event.errors and not any(key in event for key in _RECURRENCE_FIELDS):
                start, end = event.decoded('DTSTART', None), event.decoded('DTEND', None)
                expired_date = (type(start) is date and type(end) is date
                                and start <= end < cutoff.date())
                if expired_date or (_aware(start) and _aware(end) and start <= end < cutoff):
                    expired.add(uid)
                    continue
        if len(masters) != 1 or not masters[0].get('RRULE'):
            continue
        if any(event.get('RDATE') or event.get('EXRULE') or
               (event.get('RECURRENCE-ID') and event['RECURRENCE-ID'].params.get('RANGE'))
               for event in group):
            continue
        master = masters[0]
        if any(event.errors for event in group) or isinstance(master['RRULE'], list):
            continue
        if google_archive and any(event is not master and 'RRULE' in event for event in group):
            continue
        untils = master['RRULE'].get('UNTIL') or []
        if len(untils) == 1:
            until = untils[0]
        elif google_archive and not untils:
            until = _short_series_end(master)
            if until is None:
                continue
        else:
            continue
        start, end = master.decoded('DTSTART', None), master.decoded('DTEND', None)
        if google_archive and type(start) is date and type(end) is date and type(until) is date:
            # RFC DATE ends are exclusive. Keep any moved or ambiguous exception.
            if (end >= start and until < cutoff.date() and end < cutoff.date()
                    and cutoff.date() - until > end - start
                    and all(type(event.decoded('DTSTART', None)) is date
                            and type(event.decoded('DTEND', None)) is date
                            and event.decoded('DTSTART') <= event.decoded('DTEND') < cutoff.date()
                            for event in group)):
                expired.add(uid)
            continue
        if google_archive and type(until) is date:
            # Upper bound across calendar time zones. Never use it to generate occurrences.
            until = datetime.combine(until, time.max, timezone.utc) + timedelta(days=1)
        if not all(_aware(value) for value in (until, start, end)) or end < start:
            continue
        if until >= cutoff or end >= cutoff or until + (end - start) >= cutoff:
            continue
        if any(not _aware(event.decoded('DTSTART', None)) or
               not _aware(event.decoded('DTEND', None)) or
               event.decoded('DTEND') < event.decoded('DTSTART') or
               max(event.decoded('DTSTART'), event.decoded('DTEND')) >= cutoff
               for event in group):
            continue
        expired.add(uid)
    if not expired:
        return calendar
    trimmed = deepcopy(calendar)
    trimmed.subcomponents = [component for component in trimmed.subcomponents
                             if component.name != 'VEVENT' or
                             str(component.get('UID', '')) not in expired]
    logger.info('ics_expired_groups_pruned groups=%s', len(expired))
    return trimmed


def _location_key(value):
    return re.sub(r'\s+', ' ', str(value or '').strip()).casefold()


def _mecklenburg_branch(location):
    key = _location_key(location)
    if not key:
        return None
    for branch, profile in _MECKLENBURG_BRANCHES.items():
        aliases = (profile['name'], profile['address'],
                   profile['name'] + ', ' + profile['address'],
                   profile['name'] + ', ' + profile['address'] + ', USA',
                   *profile['aliases'])
        if key in {_location_key(alias) for alias in aliases}:
            return branch
    return None


def _mecklenburg_closures(calendar, expanded):
    from icalendar import Calendar
    if expanded is None:
        components = calendar.walk('VEVENT')
    else:
        components = []
        for content in expanded:
            item = Calendar.from_ical('BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\n' +
                                      content + '\nEND:VEVENT\nEND:VCALENDAR')
            components.extend(item.walk('VEVENT'))
    result = []
    for event in components:
        if (str(event.get('SUMMARY', '')).strip().casefold() != 'closed' or
                str(event.get('STATUS', '')).upper() in {'CANCELLED', 'CANCELED'}):
            continue
        start, end = event.decoded('DTSTART'), event.decoded('DTEND', None)
        if isinstance(start, datetime):
            if not _aware(start) or not _aware(end):
                raise ValueError('library_closure_time_unresolved')
        else:
            # RFC DATE end is exclusive. A missing DATE end means one day;
            # these are closure intervals, never invented public event times.
            end = end or start + timedelta(days=1)
            if not isinstance(end, date) or isinstance(end, datetime):
                raise ValueError('library_closure_time_unresolved')
            start = datetime.combine(start, time(), _MECKLENBURG_TIMEZONE)
            end = datetime.combine(end, time(), _MECKLENBURG_TIMEZONE)
        if end <= start:
            raise ValueError('library_closure_time_unresolved')
        location = str(event.get('LOCATION', '')).strip()
        result.append((start.astimezone(timezone.utc), end.astimezone(timezone.utc),
                       location, _mecklenburg_branch(location)))
    return result


def _enrich_mecklenburg(records, calendar, expanded):
    declared_timezone = str(calendar.get('X-WR-TIMEZONE', '')).strip()
    if declared_timezone and declared_timezone != 'America/New_York':
        raise ValueError('publisher_timezone_conflict')
    closures = _mecklenburg_closures(calendar, expanded)
    result = []
    for record in records:
        if record['title'].strip().casefold() == 'closed':
            logger.warning('ics_record_withheld source=%s uid=%s reason=publisher_closure_record',
                           MECKLENBURG_LIBRARY_KEY, record['id'])
            continue
        supplied_location = str(record.get('venue_name') or '').strip()
        branch = _mecklenburg_branch(supplied_location)
        basis = 'event_location'
        if not supplied_location:
            profile = _MECKLENBURG_SERIES.get(record['id'].split('__', 1)[0])
            if profile and record['title'] == profile[0]:
                branch, basis = profile[1], 'exact_series_and_title'
        if branch:
            profile = _MECKLENBURG_BRANCHES[branch]
            record.update(venue_name=profile['name'], venue_address=profile['address'], venue_city=profile['city'])
            logger.info('ics_branch_evidence source=%s uid=%s branch=%s basis=%s directory=%s',
                        MECKLENBURG_LIBRARY_KEY, record['id'], branch, basis, MECKLENBURG_LIBRARY_DIRECTORY)
        elif not supplied_location:
            # Preserve the factual event unlocated for the existing review
            # and publication gates; do not silently drop a new unknown series.
            logger.warning('ics_location_unresolved source=%s uid=%s reason=publisher_branch_unresolved',
                           MECKLENBURG_LIBRARY_KEY, record['id'])
        # Explicit off-site locations and supplied coordinates remain intact.
        start = datetime.fromisoformat(record['starts_at'])
        end = datetime.fromisoformat(record['ends_at']) if record.get('ends_at') else None
        conflict = False
        for closed_start, closed_end, closed_location, closed_branch in closures:
            overlap = (start < closed_end and end > closed_start) if end else closed_start <= start < closed_end
            same_scope = (not closed_location or
                          (closed_branch is not None and closed_branch == branch) or
                          _location_key(closed_location) == _location_key(supplied_location))
            if overlap and same_scope:
                conflict = True
                break
        if conflict:
            # An unspecified/system closure conflicts with the occurrence.
            # Withhold for review; never infer cancellation or change an ID.
            logger.warning('ics_record_withheld source=%s uid=%s reason=publisher_closure_overlap',
                           MECKLENBURG_LIBRARY_KEY, record['id'])
            continue
        if record.get('event_url') in (None, '', MECKLENBURG_LIBRARY_FEED):
            record['event_url'] = MECKLENBURG_LIBRARY_CALENDAR
        if record.get('description') is not None:
            record['description'] = record['description'][:MAX_EVENT_DESCRIPTION_CHARACTERS]
        result.append(record)
    return result


def civicplus_detail_url(description, identity, source_url):
    """Use an explicit same-publisher EID link; never synthesize from the UID."""
    origin = urlsplit(source_url)
    matches = []
    for candidate in re.findall(r'https://[^\s<>"\']+', description):
        candidate = candidate.rstrip('.,;)')
        parsed = urlsplit(candidate)
        if (parsed.scheme == 'https' and parsed.netloc.lower() == origin.netloc.lower()
                and not parsed.username and not parsed.password
                and parsed.path.lower() == '/calendar.aspx'
                and parse_qs(parsed.query) == {'EID': [identity]}):
            matches.append(candidate)
    return matches[0] if len(set(matches)) == 1 else None


_VA_CIVIC_VENUES = {
    'Sports Arena - 1328 Zion Hill Road Farmville VA 23901':
        ('Sports Arena', '1328 Zion Hill Road, Farmville, VA 23901', 'Farmville'),
    'Board of Supervisors Meeting Room - 1050 Mary Bethune Street P.O. Box 699 Halifax VA 24558':
        ('Board of Supervisors Meeting Room', '1050 Mary Bethune Street, Halifax, VA 24558', 'Halifax'),
    'Finance Conference Room - Halifax County Administration Building 1050 Mary Bethune Streeet Halifax VA 24558':
        ('Finance Conference Room', '1050 Mary Bethune Street, Halifax, VA 24558', 'Halifax'),
    'Voter Registration Office - 1030 Mary Bethune Street, LL3 Halifax VA 24558':
        ('Voter Registration Office', '1030 Mary Bethune Street, Halifax, VA 24558', 'Halifax'),
}


def normalize_virginia_civic(records, source_url):
    """Use verified named facilities and the VEVENT's published detail link."""
    for item in records:
        if item.get('civic_notice') is True:
            continue
        location = _VA_CIVIC_VENUES.get(' '.join(item['venue_name'].split()))
        if not location:
            raise ValueError('civic_venue_requires_review')
        item['venue_name'], item['venue_address'], item['venue_city'] = location
        item['event_url'] = (civicplus_detail_url(item.get('description', ''), item['id'].split('__', 1)[0],
                                                source_url) or item['event_url'])
        item['description'] = item.get('description', '')[:MAX_EVENT_DESCRIPTION_CHARACTERS]
    return records


def _civic_enabled(source):
    return (type(source.get('civic_contract_version')) is int
            and source.get('civic_contract_version') == 1
            and all(isinstance(source.get(key), str) and source[key].strip()
                    for key in ('civic_jurisdiction_id', 'civic_jurisdiction_name', 'timezone')))


def _civic_topic(title):
    """Conservative factual type routing within an explicitly enrolled source."""
    if re.search(r'\b(?:private|members?[ -]only|invitation[ -]only|workshop|class|festival|concert|fundraiser|party)\b', title, re.I):
        return None
    if re.search(r'\b(?:garbage|trash|recycling|bulky(?: items?| waste)?|leaf|brush)\b.{0,60}\b(?:collection|pick[ -]?up|service delay)\b', title, re.I):
        return 'service', 'waste'
    if re.search(r'\b(?:election|early voting|voter registration|absentee ballot|ballot deadline)\b', title, re.I):
        return ('deadline' if re.search(r'\b(?:deadline|last day)\b', title, re.I) else 'window'), 'voting'
    if re.search(r'\b(?:town hall|city hall|county offices?|town offices?|city offices?|government offices?)\b.*\b(?:closed|closure)\b', title, re.I):
        return 'service', 'public_services'
    if re.search(r'\b(?:town council|city council|board of supervisors|planning commission|public hearing)\b', title, re.I):
        return 'meeting', 'government'
    return None


def _civic_dates(calendar, source):
    """Preserve explicit RFC DATE notices; unknown activity times remain held.

Recurring DATE series need a separate reviewed rule/exception contract. This
finite-date path deliberately does not silently inherit a generic expander's
UID rewriting or invent household route applicability.
"""
    if not _civic_enabled(source):
        return []
    from roomquest.civic_notices import date_notice
    from roomquest.mapsee_adapter import plain
    current = datetime.now(timezone.utc)
    result, seen = [], {}
    for event in calendar.walk('VEVENT'):
        start = event.decoded('DTSTART', None)
        if not isinstance(start, date) or isinstance(start, datetime):
            continue
        title = plain(event.get('SUMMARY'))
        profile = _civic_topic(title)
        if profile is None:
            continue
        if profile[0] == 'meeting':
            logger.warning('ics_record_withheld source=%s uid=%s reason=civic_meeting_time_unresolved',
                           source.get('source_key', ''), str(event.get('UID', ''))[:180])
            continue
        if any(event.get(key) for key in ('RRULE', 'RDATE', 'EXDATE', 'EXRULE', 'RECURRENCE-ID')):
            logger.warning('ics_record_withheld source=%s uid=%s reason=civic_date_recurrence_requires_review',
                           source.get('source_key', ''), str(event.get('UID', ''))[:180])
            continue
        uid = str(event.get('UID', '')).strip()
        if not uid or len(uid) > 300:
            raise ValueError('civic_event_identity_missing')
        serialized = event.to_ical()
        if uid in seen:
            if seen[uid] != serialized:
                raise ValueError('conflicting_civic_identity')
            continue
        seen[uid] = serialized
        end = event.decoded('DTEND', None)
        duration = event.decoded('DURATION', None)
        if duration is not None:
            if (end is not None or not isinstance(duration, timedelta)
                    or duration.seconds or duration.microseconds or not 0 < duration.days <= 60):
                raise ValueError('invalid_civic_date_range')
            end = start + duration
        kind, topic = profile
        status = str(event.get('STATUS', '')).upper()
        if status not in ('', 'CONFIRMED', 'TENTATIVE', 'CANCELLED', 'CANCELED'):
            raise ValueError('invalid_civic_status')
        # An exact feed URL is a real official reference, even if the publisher
        # omits a per-event link. No synthetic calendar.aspx/EID is constructed.
        source_url = source['url']
        candidate = str(event.get('URL', ''))
        if candidate and urlsplit(candidate).scheme == 'https' and urlsplit(candidate).netloc == urlsplit(source_url).netloc:
            source_url = candidate
        row = date_notice(identity=uid, title=title, starts_on=start, ends_on=end,
                          description=plain(calendar_description_input(event)), now=current,
                          kind=kind, topic=topic,
                          jurisdiction_id=source['civic_jurisdiction_id'],
                          jurisdiction_name=source['civic_jurisdiction_name'],
                          source_url=source_url, tz=source['timezone'],
                          applicability='address' if topic == 'waste' else 'jurisdiction',
                          status='cancelled' if status in ('CANCELLED', 'CANCELED') else None)
        if row is not None:
            result.append(row)
    return result

MAYMONT = 'https://maymont.org/event-calendar/?ical=1'
RICHMOND_SPCA = 'https://richmondspca.org/upcoming-events/?ical=1'
ST_STEPHENS = 'https://ststephensrva.org/events/?ical=1'


PLEASANT_GROVE = 'https://www.pgbclifehanover.com/gencal.cfm?event_category=All&target=apple'
WEST_BROAD = 'https://www.wbchurchofchrist.org/gencal.cfm?event_category=All&target=apple'


PLEASANT_GROVE_CHURCH = ('Pleasant Grove Baptist Church', '8175 Pleasant Grove Rd, Mechanicsville, VA 23116',
                         'Mechanicsville', 37.630327451970, -77.381843277107)
WEST_BROAD_CHURCH = ('West Broad Church of Christ', '813 W Broad St, Richmond, VA 23220',
                     'Richmond', 37.550036737947, -77.449541976307)
BROWN_GROVE_CHURCH = ('Brown Grove Baptist Church', '9328 Ashcake Rd, Ashland, VA 23005',
                      'Ashland', 37.716238339440, -77.427344058446)
RICHMOND_RACEWAY = ('Richmond Raceway', '600 E Laburnum Ave, Richmond, VA 23222',
                    'Richmond', 37.585632441517, -77.420727121270)


def richmond_church_events(records, url):
    result = []
    for row in records:
        title = row['title']
        address = row['venue_address'] or ''
        if url == PLEASANT_GROVE:
            if (title == 'Operation Harvest' and row['starts_at'] == '2026-11-19T14:30:00+00:00'
                    and address.casefold() == 'richmond international raceway'):
                address = ''
                venue = RICHMOND_RACEWAY
                row.update(title='Operation Harvest Community Thanksgiving Food Distribution',
                           starts_at='2026-11-19T20:00:00+00:00', ends_at='2026-11-19T23:00:00+00:00',
                           event_url='https://myspbc.events/events/thanksgiving-outreach')
            elif (title == 'Givemme Pound Cake: Christmas Festival'
                    and row['starts_at'] == '2026-12-19T17:00:00+00:00'):
                venue = PLEASANT_GROVE_CHURCH
                row.update(title='Gimme Pound Christmas Town',
                           starts_at='2026-12-19T17:30:00+00:00', ends_at='2026-12-19T21:30:00+00:00',
                           event_url='https://www.gimmepound.com/gimme-pound-christmas-town')
            elif title == 'Thanksgiving Service at Brown Grove Baptist Church' and '9328 Ashcake' in address:
                venue = BROWN_GROVE_CHURCH
            elif title == 'American Red Cross CPR Training' and '8175 Pleasant Grove' in address:
                venue = PLEASANT_GROVE_CHURCH
            else:
                continue
        else:
            if (title == 'Onsite Sunday Morning Bible Study'
                    or title.startswith('Worship assembly, In-Person and Online')
                    or title.endswith('Day of Encouragement')):
                venue = WEST_BROAD_CHURCH
            else:
                continue
        if address and not any(part in address.casefold() for part in (
                venue[1].split(',')[0].casefold(),
                venue[0].casefold())):
            continue
        name, street, city, lat, lng = venue
        row.update(venue_name=name, venue_address=street, venue_city=city, lat=lat, lng=lng)
        result.append(row)
    return result


def richmond_venues(records, url):
    if url == RICHMOND_SPCA:
        records = [row for row in records if not re.search(r'\bclosures?\b', row['title'], re.I)]
    elif url == ST_STEPHENS:
        records = [row for row in records if row['title'] == 'Farmers Market']

    for row in records:
        location = row['venue_address']
        title = row['title']
        venue = None
        if url == RICHMOND_SPCA and location.startswith('Richmond SPCA, 2519 Hermitage Rd,'):
            venue = ('Richmond SPCA', '2519 Hermitage Rd, Richmond, VA 23220',
                     37.565705055366, -77.460401697427)
        elif url == ST_STEPHENS and '6000 Grove Ave' in location:
            venue = ('St. Stephen’s Farmers Market', '6000 Grove Ave, Richmond, VA 23226',
                     37.572961432557, -77.521848836314)
        elif url == MAYMONT:
            if (location == 'The Robins Nature Center' or
                    (not location and title in {'Adult Night Hike', 'Toddler Time',
                      'Trail Trek: Virginia Wildlife Trail Guided Tour',
                      '"In Our Nature" Film Screening', 'A Very Merry Wild Night'})):
                venue = ('Robins Nature Center' if location or title == 'Adult Night Hike'
                         else 'Robins Nature Center (likely entrance)',
                         '2201 Shields Lake Dr, Richmond, VA 23220',
                         37.538512146818, -77.475005122112)
            elif (location.startswith('Maymont Mansion, 1700 Hampton Street,') or
                    location == 'Carriage House Lawn' or (not location and title == 'Wreath Workshop')):
                venue = ('Maymont Hampton Street Entrance' if location
                         else 'Maymont Hampton Street Entrance (likely entrance)',
                         '1700 Hampton St, Richmond, VA 23220',
                         37.534071811395, -77.474335631903)
        if venue:
            name, street, lat, lng = venue
            row.update(venue_name=name, venue_address=street, venue_city='Richmond', lat=lat, lng=lng)
    return records


def apply_declared_calendar_timezone(calendar, source=None):
    """Use the publisher's IANA default for finite floating event timestamps.

    Explicit TZIDs/offsets and DATE values retain their existing meaning.
    Floating recurrence rules require a separate recurrence contract.
    """
    floating = [(event, key, event.get(key)) for event in calendar.walk('VEVENT')
                for key in ('DTSTART', 'DTEND')
                if isinstance(getattr(event.get(key), 'dt', None), datetime)
                and event.get(key).dt.tzinfo is None and not event.get(key).params.get('TZID')]
    if not floating:
        return False
    declared = calendar.get('X-WR-TIMEZONE')
    if source:
        from roomquest.apptegy_calendar import declared_timezone as apptegy_timezone
        provider_zone = apptegy_timezone(calendar, source)
        if provider_zone:
            if declared is not None and str(declared).strip() != provider_zone:
                raise ValueError('calendar_timezone_conflict')
            declared = provider_zone
    if declared is None and source:
        # PlaceCal exports finite local timestamps without TZID. Its published
        # application clock is Europe/London (config/application.rb in
        # geeksforsocialchange/PlaceCal). Bind this contract to the registered
        # public partner subscription; never infer a clock from a town name.
        from roomquest.registration_formats import source_key
        url = source.get('feed_url') or source.get('url') or ''
        if (re.fullmatch(r'https://placecal[.]org/partners/[a-z0-9-]+[.]ics', url)
                and source.get('source_key') == source_key(url)
                and str(calendar.get('PRODID', '')) == 'icalendar-ruby'):
            declared = 'Europe/London'
    if declared is None:
        return False
    if isinstance(declared, list):
        raise ValueError('calendar_timezone_conflict')
    try:
        zone = ZoneInfo(str(declared).strip())
    except (ValueError, KeyError) as exc:
        raise ValueError('calendar_timezone_unresolved') from exc
    from roomquest.mapsee_adapter import timestamp
    changed = False
    for event, key, value in floating:
        if any(event.get(k) for k in ('RRULE', 'RDATE', 'EXDATE', 'RECURRENCE-ID', 'EXRULE')):
            continue  # Preserve the existing unresolved recurrence behavior.
        value.dt = timestamp(value.dt.isoformat(), zone.key)
        value.params['TZID'] = zone.key
        changed = True
    return changed


def _finite_calendar_subscription(source, calendar, events):
    """Admit only the exact registered finite-feed contract, not a type hint.

    Recurrence fields on any VEVENT, including cancellations and history,
    retain the existing recurrence bounds. VTIMEZONE rules define clocks;
    they do not amplify the number of event records.
    """
    if type(source.get('calendar_subscription_version')) is not int or source['calendar_subscription_version'] != 1:
        return False
    from roomquest.calendar_subscription import is_calendar_subscription_url
    from roomquest.registration_formats import source_key
    url = source.get('url')
    return (is_calendar_subscription_url(url) and source.get('source_key') == source_key(url)
            and not any(key in event for event in events for key in _RECURRENCE_FIELDS)
            # Do not duplicate or flatten malformed nested VEVENT components
            # while separating the complete top-level collection into batches.
            and sum(component.name == 'VEVENT' for component in calendar.subcomponents) == len(events))


def _explicit_google_occurrences(calendar, events):
    """Check whether batching can split the feed without separating a series."""
    if sum(component.name == 'VEVENT' for component in calendar.subcomponents) != len(events):
        return False
    anchors = set()
    singles = set()
    series = set()
    for event in events:
        uid = str(event.get('UID', ''))
        if not uid or any(key in event for key in ('RRULE', 'EXRULE', 'RDATE', 'EXDATE')):
            return False
        if 'RECURRENCE-ID' not in event:
            if uid in singles:
                return False
            singles.add(uid)
            continue
        anchor = event.decoded('RECURRENCE-ID')
        if not _aware(anchor) or event['RECURRENCE-ID'].params.get('RANGE'):
            return False
        identity = (uid, anchor.astimezone(timezone.utc))
        if identity in anchors:
            return False
        anchors.add(identity)
        series.add(uid)
    return singles.isdisjoint(series)


def _finite_subscription_payloads(calendar, events):
    """Keep publisher headers/timezones and normalize every validated component.

    The caller already validated the complete <=5000-component snapshot. The
    old normalizer can safely consume each <=1000-component batch because this
    path has no recurrence or exception expansion. Nothing is pruned by date.
    """
    header = deepcopy(calendar)
    header.subcomponents = [component for component in header.subcomponents
                            if component.name != 'VEVENT']
    for offset in range(0, len(events), NORMALIZER_COMPONENT_BATCH):
        chunk = deepcopy(header)
        chunk.subcomponents.extend(events[offset:offset + NORMALIZER_COMPONENT_BATCH])
        yield chunk.to_ical().decode()


def parse(payload, source, *, legacy=False, include_description=False):
    from icalendar import Calendar
    from roomquest import odu_campusgroups
    from roomquest.preview_worker import parse_ics_preview, public_source_url
    mecklenburg = _mecklenburg_source(source)
    odu = source.get('source_key') == odu_campusgroups.KEY
    include_description = include_description or mecklenburg or odu
    if not payload.lstrip("\ufeff \r\n").upper().startswith("BEGIN:VCALENDAR") or "END:VCALENDAR" not in payload.upper():
        raise ValueError("invalid_calendar_payload")
    elizabeth_river_trail = (
        source.get('source_key') == ELIZABETH_RIVER_TRAIL_KEY
        and source.get('feed_url', source.get('url')) == ELIZABETH_RIVER_TRAIL_FEED
    )
    if elizabeth_river_trail:
        # Tockify uses a missing time designator in this calendar's refresh
        # metadata. Only normalize the calendar header, leaving VEVENTs intact.
        header, separator, body = payload.partition('BEGIN:VEVENT')
        header = re.sub(r'(?m)^(REFRESH-INTERVAL|X-PUBLISHED-TTL):P15M(?=\r?$)', r'\1:PT15M', header)
        payload = header + separator + body
    cal=Calendar.from_ical(payload)
    from roomquest.civicplus_subscription import prepare_locations
    locations_changed = prepare_locations(cal, source)
    if apply_declared_calendar_timezone(cal, source) or locations_changed:
        payload = cal.to_ical().decode()
    odu_addresses = odu_campusgroups.filter_snapshot(cal, source) if odu else {}
    if odu:
        payload = cal.to_ical().decode()
    events=cal.walk("VEVENT")
    original_event_count = len(events)
    if len(events)>MAX_RAW_ICS_COMPONENTS:raise ValueError("source_record_limit")
    archive_url = source.get('feed_url') or source.get('url') or ''
    google_archive = archive_url != MECKLENBURG_LIBRARY_FEED and bool(re.fullmatch(
        r'https://calendar[.]google[.]com/calendar/ical/[^/?#]+/public/basic[.]ics',
        archive_url,
    ))
    if google_archive:
        trimmed = _prune_expired_until_groups(cal, datetime.now(timezone.utc), google_archive=True)
        if trimmed is not cal:
            cal = trimmed
            payload = cal.to_ical().decode()
            events = cal.walk('VEVENT')
    from roomquest.collection_window import collection_window
    window_start = collection_window().start
    uid_counts = Counter(str(event.get('UID', '')) for event in events)
    repaired_archive = False
    unsupported=[]
    for e in events:
        if str(e.get("STATUS","")).upper() in {"CANCELLED","CANCELED"}:continue
        if e.errors:
            if any(str(error[0]).upper() in {"RRULE","RDATE","EXDATE","RECURRENCE-ID"} for error in e.errors):
                raise ValueError("recurrence_invalid")
            raise ValueError("invalid_ical_component")
        start=e.decoded("DTSTART") if e.get("DTSTART") else None
        if start is None:raise ValueError("invalid_ical_missing_start")
        # Date-only events have no advertised time; the existing collector does
        # not invent one. Distinguish that unsupported shape from valid empty.
        if not isinstance(start,datetime):
            if mecklenburg and e.get('RRULE'):
                rule = e['RRULE']
                frequency = str((rule.get('FREQ') or [''])[0]).upper()
                density = 1
                for field in ('BYSECOND', 'BYMINUTE', 'BYHOUR', 'BYDAY'):
                    density *= max(1, len(rule.get(field) or []))
                if frequency not in {'DAILY', 'WEEKLY', 'MONTHLY', 'YEARLY'} or density > 24:
                    raise ValueError('unsupported_dense_recurrence')
            end = e.decoded('DTEND') if e.get('DTEND') else start
            if not isinstance(end, date) or isinstance(end, datetime):
                raise ValueError('invalid_civic_date_range')
            if max(start, end) >= datetime.now(timezone.utc).date():
                closure = mecklenburg and str(e.get('SUMMARY', '')).strip().casefold() == 'closed'
                civic_profile = _civic_topic(str(e.get('SUMMARY', ''))) if _civic_enabled(source) else None
                civic_date = (civic_profile is not None and civic_profile[0] != 'meeting'
                              and not any(e.get(key) for key in ('RRULE', 'RDATE', 'EXDATE', 'EXRULE', 'RECURRENCE-ID')))
                if not closure and not civic_date:
                    unsupported.append("unsupported_all_day_time")
                if not civic_date:
                    logger.warning('ics_record_withheld source=%s uid=%s reason=%s',
                                   source.get('source_key', ''), str(e.get('UID', ''))[:180],
                                   'publisher_closure_record' if closure else 'unsupported_all_day_time')
            continue
        if start.tzinfo is None:
            if start.date()>=datetime.now(timezone.utc).date():unsupported.append("timezone_unresolved")
            continue
        if e.get("RRULE"):
            rule=e["RRULE"]
            frequency=str((rule.get("FREQ") or [""])[0]).upper()
            density=1
            for field in ("BYSECOND","BYMINUTE","BYHOUR","BYDAY"):
                density*=max(1,len(rule.get(field) or []))
            if frequency not in {"DAILY","WEEKLY","MONTHLY","YEARLY"} or density>24:
                raise ValueError("unsupported_dense_recurrence")
            if _repair_archived_until(e, uid_counts, window_start):
                repaired_archive = True
            try:
                from dateutil.rrule import rrulestr
                rrulestr(e["RRULE"].to_ical().decode(),dtstart=start)
            except (ValueError,TypeError,OverflowError) as exc:raise ValueError("recurrence_invalid") from exc
    if repaired_archive:
        payload = cal.to_ical().decode()
    from roomquest.sugar_calendar_archive import normalize as normalize_sugar_archive
    sugar_calendar = normalize_sugar_archive(cal, source, min(datetime.now(timezone.utc), window_start))
    if sugar_calendar is not cal:
        cal = sugar_calendar
        events = cal.walk('VEVENT')
        payload = cal.to_ical().decode()
    finite_subscription = _finite_calendar_subscription(source, cal, events)
    if mecklenburg:
        # Do not let pruning evade the original raw-component ceiling. All
        # component/recurrence validation above still sees the full payload.
        if original_event_count > 1000:
            raise ValueError('source_record_limit')
        cal = _prune_expired_until_groups(cal, datetime.now(timezone.utc))
        events = cal.walk('VEVENT')
        payload = cal.to_ical().decode()
    # Udell's recurrence expander intentionally returns None on a malformed
    # recurrence. For new catalog sources that must be reported as a failure.
    if sum(bool(e.get("RRULE")) for e in events)>50:
        raise ValueError("recurrence_record_limit")
    expanded = None
    if any(e.get("RRULE") for e in events):
        from scripts.combine_ics import expand_rrules
        from roomquest.collection_window import recurrence_start
        expanded = expand_rrules(payload,window_days=60,window_start=recurrence_start())
        if expanded is None:
            raise ValueError("recurrence_expansion_failed")
        if (mecklenburg or google_archive) and len(expanded) > NORMALIZER_COMPONENT_BATCH:
            # The unchanged normalizer reads at most 1000 components. Never
            # call a truncated Mecklenburg snapshot complete.
            raise ValueError('source_record_limit')
    # Feed histories can precede the future records. Keep the existing 1000-item
    # parser bound honest instead of silently calling a truncated feed empty.
    batch_explicit = (google_archive and len(events) > NORMALIZER_COMPONENT_BATCH
                      and _explicit_google_occurrences(cal, events))
    if len(events)>NORMALIZER_COMPONENT_BATCH and not (finite_subscription or batch_explicit):
        raise ValueError("source_record_limit")
    date_notices = _civic_dates(cal, source)
    # Keep the occurrence's own native image on every ICS path. The shared
    # normalizer reads already-fetched VEVENT fields after recurrence expansion;
    # image retention must not depend on the legacy venue/description switch.
    payloads = (_finite_subscription_payloads(cal, events)
                if batch_explicit or (finite_subscription and original_event_count > NORMALIZER_COMPONENT_BATCH) else (payload,))
    result = []
    for normalized_payload in payloads:
        result.extend(parse_ics_preview(normalized_payload,allow_ongoing=True,include_images=True, include_description=True,
                                       sanitize_description=not include_description,
                                       civicplus_locations=urlsplit(source.get('url') or '').path.lower() == '/common/modules/icalendar/icalendar.aspx',
                                       include_source_semantics=source.get('ical_optimization_enabled') is True))
    if batch_explicit and len({(row['id'], row['starts_at']) for row in result}) != len(result):
        raise ValueError('recurrence_identity_conflict')
    if not result and not date_notices and unsupported:raise ValueError(unsupported[0])
    # Known native publisher identities may supply an event page when URL is
    # absent. Otherwise retain the validated actual feed fallback. Never guess a
    # detail URL from a title/date or alter venue, description or image facts.
    # Retain the actual publisher labels separately from the legacy single text
    # category. VEVENT CATEGORIES can be a multi-valued vCategory or repeated.
    # Bound the labels before they enter our JSON staging contract.
    source_url = source.get('url') or ''
    civicplus_feed = urlsplit(source_url).path.lower() == '/common/modules/icalendar/icalendar.aspx'
    direct_civicplus = bool(re.fullmatch(r'municipal_[0-9a-f]{24}', source.get('source_key') or '')
                            and civicplus_feed)
    if direct_civicplus:
        # Some CivicPlus calendars announce an explicit cancellation in the title.
        result = [row for row in result if not re.search(r'\s[-–—]\s*cancell?ed\s*$', row['title'], re.I)]
    categories = {}
    detail_urls = {}
    communico_urls = {}
    from roomquest.communico_links import detail_url as communico_detail_url
    for event in events:
        labels = []
        raw = event.get("CATEGORIES")
        for value in (raw if isinstance(raw, list) else [raw]):
            if value is None:
                continue
            for label in getattr(value, "cats", []):
                cleaned = str(label).strip()
                if cleaned and cleaned not in labels:
                    labels.append(cleaned[:100])
                if len(labels) >= 20:
                    break
        categories[str(event.get("UID", ""))] = labels
        uid = str(event.get('UID', ''))
        if candidate := communico_detail_url(source_url, uid):
            communico_urls[uid] = candidate
        if civicplus_feed or (include_description and source.get('source_key') == 'independence_ia_library_family'):
            uid = str(event.get('UID', ''))
            detail_urls[uid] = civicplus_detail_url(str(event.get('DESCRIPTION', '')), uid, source['url'])

    for e in result:
        # A successful native parse also records absence, so a removed publisher
        # image cannot remain cached as though it were present in this snapshot.
        e.setdefault('image_url', None)
        from roomquest.reviewed_venue_addresses import complete_address
        complete_address(e, source)
        source_key = source.get('source_key')
        if source_key in PORTSMOUTH_VENUE_FEEDS and source.get('url') == PORTSMOUTH_VENUE_FEEDS[source_key]:
            _portsmouth_venue(e, source_key)
        if odu:
            e['venue_address'] = odu_addresses[e['id']]
        if elizabeth_river_trail:
            _split_elizabeth_river_trail_location(e)
        if include_description and source.get('source_key') == 'independence_ia_library_family':
            uid = e['id'].split('__', 1)[0]
            if not detail_urls.get(uid):
                raise ValueError('publisher_detail_link_missing')
            e['event_url'] = detail_urls[uid]
        if civicplus_feed and (not e.get('event_url') or
                              urlsplit(e['event_url']).path.casefold() == urlsplit(source_url).path.casefold()):
            detail = detail_urls.get(e['id'].split('__', 1)[0])
            if detail:
                e['event_url'] = detail
        uid = e['id'].split('__', 1)[0]
        if uid in communico_urls and communico_detail_url(source_url, uid, e.get('event_url')):
            e['event_url'] = communico_urls[uid]
        if not e.get("event_url"):
            feed_url = source.get("url")
            if not isinstance(feed_url, str) or not public_source_url(feed_url):
                raise ValueError("invalid_source_url")
            e["event_url"] = feed_url
        if legacy and not include_description:
            e['publisher_categories'] = categories.get(e['id'].split('__', 1)[0], [])
            continue
        e["publisher_categories"]=categories.get(e["id"].split("__",1)[0], [])
        e["category"]=", ".join(e["publisher_categories"])[:80]
        if not e.get("venue_address") and e.get("venue_name"):e["venue_address"]=e["venue_name"]
    if mecklenburg:
        if len({event['id'] for event in result}) != len(result):
            raise ValueError('recurrence_identity_conflict')
        result = _enrich_mecklenburg(result, cal, expanded)
    if source.get("url") in (MAYMONT, RICHMOND_SPCA, ST_STEPHENS):
        result = richmond_venues(result, source["url"])
    if source.get("url") in (PLEASANT_GROVE, WEST_BROAD):
        result = richmond_church_events(result, source["url"])
    if civicplus_feed:
        from roomquest.ical_venue_address import extract_civicplus_venue_addresses
        extract_civicplus_venue_addresses(result)
    result.extend(date_notices)
    # Finite subscriptions cannot emit more records than the already bounded
    # raw components. The worker retains its existing small staging batches;
    # snapshots above the incremental-manifest bound use its full-staging path.
    if len(result)>(MAX_RAW_ICS_COMPONENTS if finite_subscription else 500):raise ValueError("source_record_limit")
    from roomquest.thrillshare_ical import without_closure_notices
    return without_closure_notices(result, source)

