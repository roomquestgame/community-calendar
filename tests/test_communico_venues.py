from base64 import b64encode
from datetime import datetime, timedelta
import json
from pathlib import Path
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from roomquest import communico_venues
from roomquest.ical_source_semantics import staging_scope
from roomquest.occurrence_venue import enrich
from roomquest.preview_worker import preview_source


ORIGIN = 'https://sample.libnet.info'
DATA = b64encode(b'{"feedType":"ical","filters":{"days":30}}').decode()
SOURCE = {'source_key': 'other-library', 'kind': 'ical', 'platform_adapter': 'ical',
          'feed_url': ORIGIN + '/feeds?data=' + DATA}
UID = '17324569'
BRANCH = 'North Branch'
POINT = (25.8325879, -80.2052459)
FEED_START = '2026-12-07T16:00:00+00:00'
POSTAL = {'@type': 'PostalAddress', 'streetAddress': '531 Northwest 62nd Street',
          'addressLocality': 'Miami', 'addressRegion': 'FL', 'postalCode': '33150'}
ADDRESS = '531 Northwest 62nd Street, Miami, FL 33150'


def item(uid=UID, name=BRANCH + ' - Main Room', point=POINT, origin=ORIGIN, **extra):
    return dict(id=uid, event_url=origin + '/event/' + uid, title='Stories & Games',
                starts_at=FEED_START, timezone='America/New_York', lat=point[0], lng=point[1],
                source_semantics_v1={'version': 1, 'original_uid': uid, 'source_latitude': str(point[0]),
                                     'source_longitude': str(point[1])},
                venue_name=name, venue_address=name, **extra)


def detail(**extra):
    return {'@type': 'Event', 'url': ORIGIN + '/event/' + UID, 'name': 'Stories &amp; Games',
            'startDate': '2026-12-07T11:00', 'location': {'@type': 'Place', 'name': BRANCH,
                                                         'address': POSTAL}, **extra}


def page(*items):
    return '<script type="application/ld+json">' + json.dumps(list(items)) + '</script>'


def apply(rows, fetch=None, source=SOURCE, **kwargs):
    communico_venues.enrich_branches(source, rows, fetch=fetch, clock=lambda: 10, deadline=50, now=100,
                                     **kwargs)


def test_live_address_is_reused_only_at_same_native_point_with_source_bound_cache():
    first, second = item(), item('17600001', BRANCH + ' - Kids Room')
    fetch = Mock(return_value=page(detail()))
    cache = Mock(return_value=None)
    apply([first, second], fetch, memo=cache)
    assert first['venue_address'] == second['venue_address'] == ADDRESS
    assert first['venue_name'].endswith('Main Room') and second['venue_name'].endswith('Kids Room')
    assert first['occurrence_venue_evidence'] == second['occurrence_venue_evidence'] == {
        'method': 'publisher_branch_address', 'url': first['event_url']}
    assert (second['lat'], second['lng']) == POINT
    fetch.assert_called_once_with(first['event_url'], 'text/html,application/xhtml+xml',
                                  respect_robots=True, allowed_hosts=('sample.libnet.info',), deadline_at=50)
    feed, entries = cache.call_args.args
    assert feed == SOURCE['feed_url']
    fresh = item('17600002')
    other = item('17600003', point=(POINT[0], POINT[1] + 0.000001))
    failed = Mock(side_effect=OSError)
    apply([fresh, other], failed, memo=Mock(return_value=entries))
    assert fresh['venue_address'] == ADDRESS
    assert other['venue_address'] == other['venue_name']
    assert failed.call_args.args[0] == other['event_url']


@pytest.mark.parametrize('change', [
    {'source_semantics_v1': {}}, {'lat': 10.0}, {'source_semantics_v1': {'version': 1, 'original_uid': '999999'}},
    {'event_url': 'https://sample.libnet.info/event/1234567'}, {'attendance_mode': 'online'},
    {'venue_name': 'North Branch - Virtual'}, {'venue_address': '11 Existing Street'},
])
def test_missing_native_evidence_wrong_url_and_supplied_street_do_not_request(change):
    row = item()
    row.update(change)
    before = row.copy()
    fetch = Mock(side_effect=AssertionError)
    apply([row], fetch)
    assert row == before
    fetch.assert_not_called()


@pytest.mark.parametrize('bad', [
    detail(name='Different Story'), detail(startDate='2026-12-07T11:30'), detail(startDate='2026-12-07'),
    detail(url=ORIGIN + '/event/999999'), detail(eventStatus='https://schema.org/EventCancelled'),
    detail(eventAttendanceMode='https://schema.org/OnlineEventAttendanceMode'),
    detail(location={'@type': 'Place', 'name': 'Other Branch', 'address': POSTAL}),
    detail(location={'@type': 'Place', 'name': BRANCH, 'address': {'streetAddress': 'VIRTUAL'}}),
    detail(location={'@type': 'Place', 'name': BRANCH, 'address': None}),
    detail(location={'@type': 'Place', 'name': BRANCH, 'address': '123 Main St'}),
])
def test_wrong_occurrence_or_place_is_never_published(bad):
    row = item()
    apply([row], Mock(return_value=page(bad)))
    assert row['venue_address'] == row['venue_name']
    assert 'occurrence_venue_evidence' not in row


def test_conflicting_postal_addresses_do_not_win_by_order_and_page_limit_is_shared():
    ambiguous = detail(location={'@type': 'Place', 'name': BRANCH, 'address': {**POSTAL, 'streetAddress': '90 High St'}})
    rows = [item(), item('17600001', 'South Branch -'), item('17600002', 'West Branch -')]
    fetch = Mock(return_value=page(detail(), ambiguous))
    apply(rows, fetch)
    assert fetch.call_count == 2
    assert all(r['venue_name'] == r['venue_address'] for r in rows)


def test_all_reviewed_buildings_require_their_origin_source_and_exact_point():
    places = json.loads((Path(communico_venues.__file__).with_name('communico_branch_addresses.json')).read_text())['places']
    assert len({(r['source_key'], r['branch']) for r in places}) == 16
    for entry in places:
        origin = entry['url'].split('/event/')[0]
        source = {**SOURCE, 'feed_url': origin + '/feeds?data=' + DATA, 'source_key': entry['source_key']}
        row = item(name=entry['branch']+' - Community Room', origin=origin, point=(entry['latitude'], entry['longitude']))
        wrong_key, wrong_origin = row.copy(), {**row, 'event_url': ORIGIN + '/event/' + UID}
        apply([wrong_key], source={**source, 'source_key': 'other'}, allow_requests=False)
        apply([wrong_origin], source={**source, 'feed_url': SOURCE['feed_url']}, allow_requests=False)
        assert wrong_key['venue_address'] == wrong_origin['venue_address'] == row['venue_name']
        apply([row], source=source, allow_requests=False)
        assert row['venue_address'] == f"{entry['streetAddress']}, {entry['addressLocality']}, {entry['addressRegion']} {entry['postalCode']}"
        assert row['occurrence_venue_evidence']['url'] == entry['url']


def test_production_mapsee_dispatch_retains_source_point_and_enriches_without_fetching_more():
    target = 'municipal_mapsee_659b6e1e51a250459e881942'
    sources = json.loads((Path(communico_venues.__file__).with_name('mapsee_sources.json')).read_text())
    stored = next(s for s in sources['sources'] if s['source_key'] == target)
    source = {'source_key': target, 'feed_url': stored['url'], 'kind': 'ical', 'platform_adapter': 'ical'}
    when = datetime.now(ZoneInfo('America/New_York')).replace(microsecond=0) + timedelta(days=2)
    fixture = '\r\n'.join(('BEGIN:VCALENDAR', 'VERSION:2.0', 'BEGIN:VEVENT', 'UID:' + UID,
                           'DTSTART;TZID=America/New_York:' + when.strftime('%Y%m%dT%H%M%S'),
                           'LOCATION:Edison Center Branch -', 'GEO:25.8325879;-80.2052459',
                           'SUMMARY:Test community event', 'END:VEVENT', 'END:VCALENDAR'))
    fetch = Mock(return_value=fixture)
    with staging_scope(source), patch('roomquest.preview_worker.fetch_publisher', fetch):
        result = preview_source(source)
    assert result['p_error'] is None
    rows = result['p_events']
    assert len(rows) == 1 and rows[0]['source_semantics_v1']['original_uid'] == UID
    enrich(source, rows, rpc=Mock(side_effect=AssertionError), fetch=Mock(side_effect=AssertionError),
           clock=lambda: 100, deadline=101)
    assert fetch.call_count == 1
    assert rows[0]['venue_address'] == ADDRESS

def test_publisher_branch_ampersand_alias_and_true_all_day_date():
    row = item(name='Library & Education Center - Training Room')
    row['source_semantics_v1'].update(is_all_day=True, all_day_start_date='2026-12-07')
    matched = detail(startDate='2026-12-07', location={'@type': 'Place', 'name': 'Library and Education Center',
                                                      'address': POSTAL})
    assert communico_venues.publisher_address(page(matched), row, 'library and education center', None) == (ADDRESS, 'Miami')
    assert not communico_venues.same_start('2026-12-08', row, None)
    wrong_title = {**matched, 'name': 'Stories and Games'}
    assert not communico_venues.publisher_address(page(wrong_title), row, 'library and education center', None)
    apply([row], Mock(return_value=page(matched)))
    assert row['venue_address'] == ADDRESS
