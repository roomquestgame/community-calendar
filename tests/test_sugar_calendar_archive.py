from copy import deepcopy
from datetime import datetime, timedelta, timezone

from icalendar import Calendar, Event
import pytest

from roomquest.collection_window import collection_scope
from roomquest.ics_adapter import parse
from roomquest.registration_formats import probe, source_key
from roomquest.sugar_calendar_archive import normalize

URL = 'https://warrenpl.org/events/ics/'
SOURCE = {'url': URL, 'source_key': source_key(URL), 'collection_window': {
    'version': 1, 'start': '2027-01-01T00:00:00Z', 'end': '2027-03-02T00:00:00Z'}}
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def event(uid='copied', page='one', start=None, title='Event', recurring=False):
    row = Event()
    start = start or NOW + timedelta(days=6, hours=12)
    for key, value in {'uid': uid, 'url': f'https://warrenpl.org/events/{page}/',
                       'summary': title, 'dtstart': start, 'dtend': start + timedelta(hours=1),
                       'dtstamp': NOW, 'location': '1225 State Street'}.items():
        row.add(key, value)
    if recurring:
        row.add('rrule', {'freq': 'weekly', 'count': 2})
    return row


def calendar(*events):
    cal = Calendar()
    cal.add('version', '2.0')
    cal.add('prodid', '-//NONSGML WPForms//NONSGML Sugar Calendar Feeds v3.20.0//EN')
    for row in events:
        cal.add_component(row)
    return cal


def production(cal):
    with collection_scope(SOURCE):
        return parse(cal.to_ical().decode(), SOURCE, legacy=True)


def test_production_probe_and_normalizer_handle_large_copied_uid_archive():
    history = [event(page=f'old-{i}', start=NOW - timedelta(days=800 + i), recurring=True)
               for i in range(1050)]
    active = [event(page='rice', title='Rice', recurring=True),
              event(page='kirby', title='Kirby', start=NOW + timedelta(days=7, hours=12), recurring=True)]
    cal = calendar(*history, *active)
    rows = production(cal)
    assert len(rows) == 4
    assert len({row['id'] for row in rows}) == 4
    assert {row['title'] for row in rows} == {'Rice', 'Kirby'}
    with collection_scope(SOURCE):
        assert probe(URL, cal.to_ical().decode(), 'ical') is True
    assert {(row['id'], row['starts_at']) for row in rows} == {
        (row['id'], row['starts_at']) for row in production(calendar(*active))}


def test_same_page_distinct_publisher_uids_remain_distinct():
    rows = production(calendar(event(uid='a'), event(uid='b')))
    assert len(rows) == len({row['id'] for row in rows}) == 2


def test_revision_and_detached_exception_keep_exact_series_identity():
    master = event(recurring=True)
    exception = event(start=NOW + timedelta(days=13, hours=14), title='Edited occurrence')
    exception.add('recurrence-id', NOW + timedelta(days=13, hours=12))
    exception.add('sequence', 2)
    rows = production(calendar(master, exception, event(page='copy', title='Other event')))
    assert {row['title'] for row in rows} == {'Event', 'Edited occurrence', 'Other event'}
    edited = next(row for row in rows if row['title'] == 'Edited occurrence')
    assert edited['starts_at'] == '2027-01-14T14:00:00+00:00'


def test_does_not_invent_exception_parent_for_changed_page():
    exception = event(page='unknown')
    exception.add('recurrence-id', NOW + timedelta(days=6, hours=12))
    with pytest.raises(ValueError, match='sugar_recurrence_identity_unverified'):
        production(calendar(event(recurring=True), exception))


def test_higher_sequence_revision_stays_in_same_identity_group():
    old = event(recurring=True, title='Old title')
    old.add('sequence', 1)
    revised = deepcopy(old)
    revised['SUMMARY'] = 'New title'
    revised['SEQUENCE'] = 2
    revised['DTSTAMP'] = old['DTSTAMP']
    original = production(calendar(old))
    changed = production(calendar(old, revised))
    assert {row['title'] for row in changed} == {'New title'}
    assert {row['id'] for row in changed} == {row['id'] for row in original}


def test_raw_and_active_recurrence_limits_remain():
    with pytest.raises(ValueError, match='recurrence_record_limit'):
        production(calendar(*(event(uid=str(i), recurring=True) for i in range(51))))
    with pytest.raises(ValueError, match='source_record_limit'):
        production(calendar(*(event(uid=str(i)) for i in range(5001))))


@pytest.mark.parametrize('target', ['https://other.example/events/one/',
                                  'https://warrenpl.org/events/one/?private=1',
                                  'https://warrenpl.org/', ''])
def test_requires_explicit_same_origin_public_detail_identity(target):
    row = event()
    row['URL'] = target
    with pytest.raises(ValueError, match='sugar_event_identity_unverified'):
        production(calendar(row))


def test_non_sugar_calendar_and_nonmatching_source_are_unchanged():
    cal = calendar(event())
    assert normalize(cal, dict(SOURCE, source_key='wrong'), NOW) is cal
    cal['PRODID'] = 'Other Publisher'
    assert normalize(cal, SOURCE, NOW) is cal


def test_original_uid_and_input_components_are_preserved():
    cal = calendar(event(recurring=True))
    before = cal.to_ical()
    out = normalize(cal, SOURCE, NOW)
    assert cal.to_ical() == before
    assert str(out.walk('VEVENT')[0]['X-EVENTQUEST-ORIGINAL-UID']) == 'copied'


def test_normal_registration_verifies_after_real_production_probe():
    from unittest.mock import patch
    from roomquest.feed_registration import register
    cal = calendar(*(event(page=f'past-{i}', start=NOW - timedelta(days=900 + i), recurring=True)
                     for i in range(60)), event(page='future', recurring=True))
    with collection_scope(SOURCE), \
            patch('roomquest.feed_registration.supabase_rpc', side_effect=[{'url': URL}, True]) as rpc, \
            patch('roomquest.feed_registration.fetch_publisher', return_value=cal.to_ical().decode()) as fetch:
        assert register('fixture-ticket') == {'outcome': 'verified'}
    assert fetch.call_args.kwargs['respect_robots'] is True
    assert rpc.call_args.args[1]['p_type'] == 'ical'
    assert rpc.call_args.args[1]['p_endpoint'] == URL


@pytest.mark.parametrize('street,expected_city', [
    ('1225 State Street', 'Bowling Green'), ('175 Iron Skillet Court', 'Bowling Green'),
    ('9222 Nashville Road', 'Bowling Green'), ('115 Second Street', 'Smiths Grove'),
    ('1005 Boatlanding Rd', 'Bowling Green'), ('416 East Main Street', 'Bowling Green'),
    ('636 Center St.', 'Bowling Green'),
])
def test_verified_warren_branch_addresses(street, expected_city):
    from roomquest.reviewed_venue_addresses import complete_address, WARREN
    row = {'venue_name': street, 'venue_address': '', 'venue_city': '', 'lat': None, 'lng': None}
    complete_address(row, {'url': WARREN, 'source_key': source_key(WARREN)})
    assert row['venue_city'] == expected_city
    assert f', {expected_city}, KY ' in row['venue_address']
    assert row['lat'] is None and row['lng'] is None


@pytest.mark.parametrize('change', [
    {'venue_name': 'Unknown branch'}, {'venue_address': 'Different full publisher address'},
    {'venue_city': 'Another city'}, {'lat': 36.9, 'lng': -86.4},
])
def test_warren_mapping_preserves_unknown_or_existing_location(change):
    from roomquest.reviewed_venue_addresses import complete_address, WARREN
    row = {'venue_name': '1225 State Street', 'venue_address': '', 'venue_city': '', 'lat': None, 'lng': None, **change}
    before = dict(row)
    complete_address(row, {'url': WARREN, 'source_key': source_key(WARREN)})
    assert row == before


def test_capitol_uses_venue_official_avenue_address_for_library_street_label():
    from roomquest.reviewed_venue_addresses import complete_address, WARREN
    row = {'venue_name': '416 East Main Street', 'venue_address': '', 'venue_city': '', 'lat': None, 'lng': None}
    complete_address(row, {'url': WARREN, 'source_key': source_key(WARREN)})
    assert row['venue_name'] == 'The Capitol'
    assert row['venue_address'] == '416 East Main Avenue, Bowling Green, KY 42101'
    assert row['venue_city'] == 'Bowling Green'
    assert row['lat'] is None and row['lng'] is None


def test_registered_source_worker_uses_same_archive_and_branch_evidence():
    from unittest.mock import patch
    from roomquest.preview_worker import preview_source
    raw = calendar(*(event(page=f'past-{i}', start=NOW - timedelta(days=900 + i), recurring=True)
                     for i in range(60)), event(page='future', recurring=True)).to_ical().decode()
    source = dict(SOURCE, feed_url=URL, kind='ical', platform_adapter='ical')
    with collection_scope(SOURCE), patch('roomquest.preview_worker.fetch_publisher', return_value=raw):
        result = preview_source(source)
    assert result['p_future_count'] == len(result['p_events']) == 2
    assert len({row['id'] for row in result['p_events']}) == 2
    assert all(row['venue_city'] == 'Bowling Green' and row['lat'] is None for row in result['p_events'])


@pytest.mark.parametrize('title', ['CANCELLED: Self Defense', 'CANCELED: Power Flow Yoga',
                                  '  Cancelled: Workshop'])
@pytest.mark.parametrize('recurring', [False, True])
def test_explicit_publisher_cancelled_title_uses_standard_status(title, recurring):
    cancelled = event(title=title, recurring=recurring)
    cancelled.add('status', 'CONFIRMED')
    cal = calendar(cancelled, event(uid='keep', page='keep', title='Still scheduled'))
    normalized = normalize(cal, SOURCE, NOW)
    assert str(normalized.walk('VEVENT')[0]['STATUS']) == 'CANCELLED'
    assert str(cancelled['STATUS']) == 'CONFIRMED'
    assert [row['title'] for row in production(cal)] == ['Still scheduled']


@pytest.mark.parametrize('title', ['Not CANCELLED: Workshop', 'Workshop: CANCELLED registration',
                                  'Cancelled Culture Book Discussion', 'CANCELLED? Ask us',
                                  'Cancellation policy: class runs as scheduled'])
def test_cancellation_mentions_do_not_remove_scheduled_event(title):
    assert [row['title'] for row in production(calendar(event(title=title)))] == [title]


def test_title_cancellation_repair_does_not_apply_to_other_publishers():
    cal = calendar(event(title='CANCELLED: Workshop'))
    cal['PRODID'] = 'Different publisher'
    assert production(cal)[0]['title'] == 'CANCELLED: Workshop'
