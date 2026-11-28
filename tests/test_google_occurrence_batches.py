from datetime import datetime, timedelta, timezone

from icalendar import Calendar, Event

from roomquest.ics_adapter import _explicit_google_occurrences


def test_batch_only_independent_google_occurrences():
    calendar = Calendar()
    start = datetime(2027, 1, 1, tzinfo=timezone.utc)
    for days in (0, 1):
        event = Event()
        event.add('uid', 'shared')
        anchor = start + timedelta(days=days)
        event.add('dtstart', anchor + timedelta(hours=2))
        event.add('recurrence-id', anchor)
        calendar.add_component(event)
    events = calendar.walk('VEVENT')
    assert _explicit_google_occurrences(calendar, events)
    events[1]['RECURRENCE-ID'] = events[0]['RECURRENCE-ID']
    assert not _explicit_google_occurrences(calendar, events)
    del events[1]['RECURRENCE-ID']
    assert not _explicit_google_occurrences(calendar, events)
    events[1]['UID'] = 'separate'
    assert _explicit_google_occurrences(calendar, events)
    events[0]['RECURRENCE-ID'].params['RANGE'] = 'THISANDFUTURE'
    assert not _explicit_google_occurrences(calendar, events)
    del events[0]['RECURRENCE-ID'].params['RANGE']
    events[1].add('rrule', {'freq': 'daily'})
    assert not _explicit_google_occurrences(calendar, events)


def test_expired_date_and_short_count_archives_keep_future_exceptions():
    from datetime import date
    from roomquest.ics_adapter import _prune_expired_until_groups
    calendar = Calendar()
    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    now = datetime(2026, 11, 1, tzinfo=timezone.utc)
    def add(uid, start, **fields):
        event = Event()
        event.add('uid', uid)
        event.add('dtstart', start)
        event.add('dtend', start + timedelta(days=1))
        for key, value in fields.items():
            event.add(key, value)
        calendar.add_component(event)
    add('old-date', old.date())
    add('old-date-series', old.date(), rrule={'freq': 'daily', 'until': date(2020, 3, 1)})
    weekly = {'freq': 'weekly', 'interval': 2, 'count': 3, 'byday': ['WE']}
    add('old-count', old, rrule=weekly)
    add('moved', old, rrule=weekly)
    add('moved', now + timedelta(days=2), **{'recurrence-id': old})
    add('future', now.date() + timedelta(days=1))
    result = _prune_expired_until_groups(Calendar.from_ical(calendar.to_ical()), now, google_archive=True)
    assert [str(event['UID']) for event in result.walk('VEVENT')] == ['moved', 'moved', 'future']
