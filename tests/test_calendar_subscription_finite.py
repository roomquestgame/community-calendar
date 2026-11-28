"""Finite subscriptions use the existing parser without a partial snapshot.

Synthetic calendars exercise the real adapter and VEVENT normalizer offline.
The transport/source-registration policy is tested separately.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json

from icalendar import Calendar
import pytest

from roomquest import ics_adapter, incremental_snapshot, preview_worker
from roomquest.collection_window import collection_scope
from roomquest.registration_formats import source_key


URL = 'https://publisher.example/calendar.ics'
NOW = datetime.now(timezone.utc).replace(microsecond=0)
START = NOW + timedelta(days=2)
PAST = NOW - timedelta(days=3)
SOURCE = {'url': URL, 'source_key': source_key(URL), 'calendar_subscription_version': 1}


def event(identity, start=START, *, extra='', start_line=None, end_line=None):
    starts = start_line or 'DTSTART:' + start.strftime('%Y%m%dT%H%M%SZ')
    ends = end_line or 'DTEND:' + (start + timedelta(hours=1)).strftime('%Y%m%dT%H%M%SZ')
    return ('BEGIN:VEVENT\r\nUID:' + str(identity) + '\r\n'
            'SUMMARY:Published community program\r\n' + starts + '\r\n' + ends + '\r\n'
            'LOCATION:Actual Hall\\, 12 Main Street\r\n'
            'DESCRIPTION:Publisher narrative retained.\r\n'
            'CATEGORIES:Arts,Community\r\n'
            'URL:https://publisher.example/program/' + str(identity) + '\r\n' + extra +
            'END:VEVENT\r\n')


def calendar(*events, header=''):
    return ('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Finite fixture//EN\r\n'
            'METHOD:PUBLISH\r\nX-WR-CALNAME:Publisher calendar\r\n' + header +
            ''.join(events) + 'END:VCALENDAR\r\n')


@pytest.fixture(autouse=True)
def offline_window(monkeypatch):
    def forbidden(*_args, **_kwargs):
        raise AssertionError('Finite-calendar regression attempted network access')

    monkeypatch.setattr('socket.getaddrinfo', forbidden)
    monkeypatch.setattr('urllib.request.urlopen', forbidden)
    monkeypatch.setattr('requests.sessions.Session.request', forbidden)
    with collection_scope({'collection_window': {
        'version': 1, 'start': NOW.isoformat(), 'end': (NOW + timedelta(days=60)).isoformat(),
    }}):
        yield


@pytest.mark.parametrize('legacy', [False, True])
def test_history_before_component_1001_cannot_hide_the_future_event(legacy):
    upcoming = event('last')
    payload = calendar(*[event(i, PAST) for i in range(1000)], upcoming)
    actual = ics_adapter.parse(payload, SOURCE, legacy=legacy)
    expected = ics_adapter.parse(calendar(upcoming), SOURCE, legacy=legacy)
    assert actual == expected
    assert actual[0]['id'] == 'last'
    assert actual[0]['starts_at'] == START.isoformat()
    assert actual[0]['venue_name'] == 'Actual Hall, 12 Main Street'
    assert actual[0]['publisher_categories'] == ['Arts', 'Community']


@pytest.mark.parametrize('legacy', [False, True])
def test_501_finite_events_are_all_retained_without_a_partial_success(legacy):
    rows = ics_adapter.parse(calendar(*[event(i) for i in range(501)]), SOURCE, legacy=legacy)
    assert [row['id'] for row in rows] == [str(i) for i in range(501)]
    assert all(row['description'] == 'Publisher narrative retained.' for row in rows)
    assert all(row['lat'] is None and row['lng'] is None for row in rows)


def test_existing_5000_raw_bound_uses_five_bounded_normalizer_calls(monkeypatch):
    normalizer = preview_worker.parse_ics_preview
    counts = []

    def record(payload, **kwargs):
        cal = Calendar.from_ical(payload)
        counts.append(len(cal.walk('VEVENT')))
        assert str(cal['PRODID']) == '-//Finite fixture//EN'
        assert str(cal['METHOD']) == 'PUBLISH'
        assert str(cal['X-WR-CALNAME']) == 'Publisher calendar'
        return normalizer(payload, **kwargs)

    monkeypatch.setattr(preview_worker, 'parse_ics_preview', record)
    payload = calendar(*[event(i, PAST) for i in range(4999)], event('tail'))
    rows = ics_adapter.parse(payload, SOURCE)
    assert counts == [1000, 1000, 1000, 1000, 1000]
    assert [row['id'] for row in rows] == ['tail']


def test_component_5001_fails_before_any_normalization(monkeypatch):
    calls = []
    monkeypatch.setattr(preview_worker, 'parse_ics_preview', lambda *a, **k: calls.append(a))
    with pytest.raises(ValueError, match='^source_record_limit$'):
        ics_adapter.parse(calendar(*[event(i, PAST) for i in range(5001)]), SOURCE)
    assert calls == []


def test_invalid_component_after_first_chunk_fails_before_any_normalization(monkeypatch):
    calls = []
    monkeypatch.setattr(preview_worker, 'parse_ics_preview', lambda *a, **k: calls.append(a))
    invalid = event('invalid').replace('DTSTART:' + START.strftime('%Y%m%dT%H%M%SZ') + '\r\n', '')
    with pytest.raises(ValueError, match='^invalid_ical_missing_start$'):
        ics_adapter.parse(calendar(*[event(i, PAST) for i in range(1000)], invalid), SOURCE)
    assert calls == []


@pytest.mark.parametrize('extra', [
    'RRULE:FREQ=WEEKLY;COUNT=2\r\n',
    'RDATE:' + (START + timedelta(days=7)).strftime('%Y%m%dT%H%M%SZ') + '\r\n',
    'EXDATE:' + START.strftime('%Y%m%dT%H%M%SZ') + '\r\n',
    'EXRULE:FREQ=WEEKLY;COUNT=2\r\n',
    'RECURRENCE-ID:' + START.strftime('%Y%m%dT%H%M%SZ') + '\r\n',
])
def test_any_recurrence_field_keeps_the_original_1000_component_guard(extra):
    payload = calendar(*[event(i, PAST) for i in range(1000)], event('series', extra=extra))
    with pytest.raises(ValueError, match='^source_record_limit$'):
        ics_adapter.parse(payload, SOURCE)


def test_recurring_calendar_keeps_the_original_500_output_guard():
    payload = calendar(*[event(i) for i in range(501)],
                       event('series', extra='RRULE:FREQ=WEEKLY;COUNT=2\r\n'))
    with pytest.raises(ValueError, match='^source_record_limit$'):
        ics_adapter.parse(payload, SOURCE)


@pytest.mark.parametrize('overrides', [
    {'calendar_subscription_version': None},
    {'calendar_subscription_version': True},
    {'calendar_subscription_version': '1'},
    {'calendar_subscription_version': 1.0},
    {'calendar_subscription_version': 2},
    {'source_key': 'municipal_' + '0' * 24},
    {'source_key': 'legacy_calendar'},
    {'url': 'https://publisher.example/events', 'source_key': source_key('https://publisher.example/events')},
    {'url': 'https://publisher.example/private/calendar.ics',
     'source_key': source_key('https://publisher.example/private/calendar.ics')},
])
def test_missing_or_inexact_subscription_contract_keeps_the_old_guard(overrides):
    payload = calendar(*[event(i, PAST) for i in range(1000)], event('tail'))
    with pytest.raises(ValueError, match='^source_record_limit$'):
        ics_adapter.parse(payload, {**SOURCE, **overrides})


def test_timezone_header_and_vtimezone_survive_the_tail_chunk(monkeypatch):
    custom_zone = ('BEGIN:VTIMEZONE\r\nTZID:Custom/FiniteFixture\r\n'
                   'BEGIN:STANDARD\r\nDTSTART:19700101T000000\r\n'
                   'RRULE:FREQ=YEARLY;BYMONTH=1;BYMONTHDAY=1\r\n'
                   'TZOFFSETFROM:+0530\r\nTZOFFSETTO:+0530\r\nTZNAME:Fixture\r\n'
                   'END:STANDARD\r\nEND:VTIMEZONE\r\n')
    start_text = START.replace(tzinfo=None).strftime('%Y%m%dT%H%M%S')
    end_text = (START + timedelta(hours=1)).replace(tzinfo=None).strftime('%Y%m%dT%H%M%S')
    tail = event('custom-zone', start_line='DTSTART;TZID=Custom/FiniteFixture:' + start_text,
                 end_line='DTEND;TZID=Custom/FiniteFixture:' + end_text)
    header = 'X-WR-TIMEZONE:America/New_York\r\n' + custom_zone
    seen = []
    normalizer = preview_worker.parse_ics_preview

    def record(payload, **kwargs):
        cal = Calendar.from_ical(payload)
        seen.append((str(cal.get('X-WR-TIMEZONE')), [str(c['TZID']) for c in cal.walk('VTIMEZONE')]))
        return normalizer(payload, **kwargs)

    monkeypatch.setattr(preview_worker, 'parse_ics_preview', record)
    row, = ics_adapter.parse(calendar(*[event(i, PAST) for i in range(1000)], tail, header=header), SOURCE)
    expected = START.replace(tzinfo=timezone(timedelta(hours=5, minutes=30))).astimezone(timezone.utc)
    assert row['starts_at'] == expected.isoformat()
    assert seen == [('America/New_York', ['Custom/FiniteFixture'])] * 2


def test_declared_timezone_is_applied_before_chunking_floating_timestamps():
    start_text = START.replace(tzinfo=None).strftime('%Y%m%dT%H%M%S')
    end_text = (START + timedelta(hours=1)).replace(tzinfo=None).strftime('%Y%m%dT%H%M%S')
    tail = event('floating', start_line='DTSTART:' + start_text, end_line='DTEND:' + end_text)
    payload = calendar(*[event(i, PAST) for i in range(1000)], tail, header='X-WR-TIMEZONE:Europe/London\r\n')
    row, = ics_adapter.parse(payload, SOURCE)
    expected, = ics_adapter.parse(calendar(tail, header='X-WR-TIMEZONE:Europe/London\r\n'), SOURCE)
    assert row == expected
    assert row['timezone'] == 'Europe/London'


def test_date_only_time_remains_uninvented_in_a_large_finite_calendar(caplog):
    caplog.set_level('ERROR', logger='roomquest.ics_adapter')
    day = START.date().strftime('%Y%m%d')
    next_day = (START.date() + timedelta(days=1)).strftime('%Y%m%d')
    date_event = event('date-only', start_line='DTSTART;VALUE=DATE:' + day,
                       end_line='DTEND;VALUE=DATE:' + next_day)
    rows = ics_adapter.parse(calendar(*[event(i, PAST) for i in range(1000)], date_event, event('timed')), SOURCE)
    assert [row['id'] for row in rows] == ['timed']
    with pytest.raises(ValueError, match='^unsupported_all_day_time$'):
        ics_adapter.parse(calendar(*[event(i, PAST) for i in range(1000)], date_event), SOURCE)


def _process_finite_claim(monkeypatch, *, fail_batch=None):
    """Exercise the real worker; only publisher HTTP and database RPC are fake."""
    payload = calendar(*[event(i) for i in range(580)])
    source = {
        'source_id': 123, 'source_key': source_key(URL), 'feed_url': URL,
        'kind': 'ical', 'platform_adapter': 'ical',
        'calendar_subscription_version': 1,
        'collection_window': {
            'version': 1, 'start': NOW.isoformat(), 'end': (NOW + timedelta(days=60)).isoformat(),
        },
        'incremental_snapshot': {
            'version': 1, 'policy_context': 'a' * 64, 'baseline_id': None,
            'events': [], 'requests': [],
        },
    }
    calls, plans = [], []
    plan = incremental_snapshot.Snapshot.plan

    def observe_plan(self, events, output):
        result = plan(self, events, output)
        plans.append((len(events), result))
        return result

    def rpc(name, args, **_kwargs):
        calls.append((name, deepcopy(args)))
        if name == 'community_collector_record_staged_events':
            number = sum(call[0] == name for call in calls)
            if number == fail_batch:
                raise preview_worker.PreviewError('database_unavailable')
            return len(args['p_events'])
        if name == 'community_collector_record_preview_v2':
            return True
        raise AssertionError('Unexpected RPC: ' + name)

    monkeypatch.setattr(preview_worker, 'fetch_publisher', lambda *_args, **_kwargs: payload)
    monkeypatch.setattr(preview_worker, 'supabase_rpc', rpc)
    monkeypatch.setattr(incremental_snapshot.Snapshot, 'plan', observe_plan)
    result = preview_worker._process_claimed_source(
        source, collection_context={'p_category': 'ical', 'p_ticket': 'private-fixture-ticket'})
    return result, calls, plans


def test_over_500_uses_existing_full_staging_batches_before_success(monkeypatch):
    result, calls, plans = _process_finite_claim(monkeypatch)
    assert result == {'complete': 1, 'failed': 0, 'staged': 580}
    assert plans == [(580, None)]
    batches = [args['p_events'] for name, args in calls
               if name == 'community_collector_record_staged_events']
    assert [len(batch) for batch in batches] == [20] * 29
    assert [row['id'] for batch in batches for row in batch] == [str(i) for i in range(580)]
    assert all(len(json.dumps(batch, ensure_ascii=False).encode()) <= 150_000 for batch in batches)
    assert calls[-1][0] == 'community_collector_record_preview_v2'
    assert calls[-1][1]['p_error'] is None
    assert calls[-1][1]['p_future_count'] == 580
    assert calls[-1][1]['p_venue_count'] == 0


def test_failed_full_staging_batch_cannot_record_partial_success(monkeypatch):
    result, calls, plans = _process_finite_claim(monkeypatch, fail_batch=2)
    assert result['complete'] == 0 and result['failed'] == 1 and result['staged'] == 0
    assert result['error_code'] == 'database_unavailable'
    assert plans == [(580, None)]
    assert [name for name, _args in calls] == [
        'community_collector_record_staged_events',
        'community_collector_record_staged_events',
        'community_collector_record_preview_v2',
    ]
    failure = calls[-1][1]
    assert failure['p_error'] == 'database_unavailable'
    assert failure['p_future_count'] == 0 and failure['p_samples'] == []
