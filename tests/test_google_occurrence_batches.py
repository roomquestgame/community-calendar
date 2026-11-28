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
