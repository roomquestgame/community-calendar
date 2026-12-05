from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from icalendar import Calendar, Event

from roomquest.collection_window import collection_scope
from roomquest.ics_adapter import parse
from roomquest.registration_formats import probe

ZONE = ZoneInfo('America/New_York')
ANCHOR = datetime(2026, 12, 5, tzinfo=timezone.utc)
SOURCE = {'url': 'https://example.org/calendar.ics', 'source_key': 'unrelated_fixture'}


def scope(anchor=ANCHOR):
    return collection_scope({'collection_window': {
        'version': 1, 'start': anchor.isoformat(),
        'end': (anchor + timedelta(days=60)).isoformat(),
    }})


def event(uid, start, end):
    item = Event()
    for name, value in [('uid', uid), ('summary', uid), ('dtstart', start),
                        ('dtend', end), ('url', 'https://example.org/events')]:
        item.add(name, value)
    return item


def archive():
    # Timed monthly calendar with naive UNTIL and EXDATE, as emitted by
    # Clarksville Presbyterian. EXDATE can only subtract occurrences.
    start = datetime(2025, 6, 17, 11, tzinfo=ZONE)
    item = event('old-series', start, start + timedelta(hours=1))
    item.add('rrule', {'freq': 'monthly', 'byday': '3TU',
                       'until': datetime(2026, 9, 7, 23, 59, 59)})
    item.add('exdate', start + timedelta(days=28))
    return item


def feed(*items):
    cal = Calendar()
    cal.add('version', '2.0')
    for item in items:
        cal.add_component(item)
    return cal.to_ical().decode()


def test_expired_local_until_allows_registration_and_preserves_unrelated_occurrences():
    start = datetime(2026, 12, 7, 10, tzinfo=ZONE)
    meeting = event('meeting', start, start + timedelta(hours=1))
    meeting.add('rrule', {'freq': 'weekly', 'count': 3})
    meeting.add('exdate', start + timedelta(days=7))
    single = event('single', start, start + timedelta(minutes=30))
    healthy = feed(single, meeting)
    with_archive = feed(archive(), single, meeting)
    with scope():
        expected = parse(healthy, SOURCE, legacy=True)
        assert len(expected) == 3
        assert probe(SOURCE['url'], with_archive, 'ical')
        assert parse(with_archive, SOURCE, legacy=True) == expected
        assert parse(with_archive, SOURCE) == parse(healthy, SOURCE)


@pytest.mark.parametrize('variant', ['active', 'near_cutoff', 'ongoing', 'no_end',
                                     'rdate', 'override', 'competing_master', 'historical_window'])
def test_potentially_relevant_invalid_until_retains_existing_error(variant):
    old = archive()
    items = [old]
    anchor = ANCHOR
    if variant == 'active':
        old['RRULE']['UNTIL'] = [datetime(2027, 1, 10)]
    elif variant == 'near_cutoff':
        old['RRULE']['UNTIL'] = [datetime(2026, 12, 4, 23)]
    elif variant == 'ongoing':
        del old['DTEND']
        old.add('dtend', old.decoded('DTSTART') + timedelta(days=96))
    elif variant == 'no_end':
        del old['DTEND']
    elif variant == 'rdate':
        old.add('rdate', ANCHOR + timedelta(days=3))
    elif variant in ('override', 'competing_master'):
        other = event('old-series', ANCHOR + timedelta(days=1), ANCHOR + timedelta(days=2))
        if variant == 'override':
            other.add('recurrence-id', old.decoded('DTSTART'))
        items.append(other)
    else:
        anchor = datetime(2026, 8, 15, tzinfo=timezone.utc)
    with scope(anchor), pytest.raises(ValueError, match='^recurrence_invalid$'):
        parse(feed(*items), SOURCE)


def test_another_invalid_rule_field_is_still_rejected():
    old = archive()
    old['RRULE']['BYSETPOS'] = [0]
    with scope(), pytest.raises(ValueError, match='^recurrence_invalid$'):
        parse(feed(old), SOURCE)


def test_invalid_archived_series_still_obeys_recurrence_limits():
    old = archive()
    old['RRULE']['FREQ'] = ['MINUTELY']
    with scope(), pytest.raises(ValueError, match='^unsupported_dense_recurrence$'):
        parse(feed(old), SOURCE)
    items = [archive() for _ in range(51)]
    for index, item in enumerate(items):
        item['UID'] = str(index)
    with scope(), pytest.raises(ValueError, match='^recurrence_record_limit$'):
        parse(feed(*items), SOURCE)
