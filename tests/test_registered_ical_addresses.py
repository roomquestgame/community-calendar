from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from roomquest.ical_venue_address import extract_venue_addresses
from roomquest.preview_worker import preview_source


def extract(*locations):
    rows = [dict(venue_name=raw, venue_address='') for raw in locations]
    extract_venue_addresses(rows)
    assert [row['venue_name'] for row in rows] == list(locations)
    return [row['venue_address'] for row in rows]


def test_same_building_variants_are_order_independent_and_offsite_is_separate():
    valid = 'Science Center,805 W Sioux Ave Pierre, SD 57501'
    missing = valid.replace('SD ', '')
    malformed = valid.replace('SD ', 'So ')
    park = 'Park,1301 Farm Island Rd Pierre, SD 57501'
    assert extract(missing, malformed, park, valid) == [
        '805 W Sioux Ave, Pierre, SD 57501', '805 W Sioux Ave, Pierre, SD 57501',
        '1301 Farm Island Rd, Pierre, SD 57501', '805 W Sioux Ave, Pierre, SD 57501']
    assert extract(missing)[0] == ''
    assert extract(missing, valid, valid.replace('SD ', 'ND '))[0] == ''
    assert extract(missing, valid.replace('Science Center', 'Other venue'))[0] == ''
    assert extract(missing, valid.replace('57501', '57502'))[0] == ''


@pytest.mark.parametrize(('location', 'expected'), [
    ('Library 1000 E. Church St., Pierre SD  57501 Pierre SD 57501', '1000 E. Church St., Pierre, SD 57501'),
    ('Hall, 11 Main St, Charleston, West Virginia 25301', '11 Main St, Charleston, WV 25301'),
    ('55 Broadway, New York, NY', '55 Broadway, New York, NY'),
    ('Main Hall, 44 Park Ave, Suite 21, Auburn, WA 98001', '44 Park Ave, Suite 21, Auburn, WA 98001'),
    ('Main Hall\n44 Park Ave\nAuburn, WA 98001', '44 Park Ave, Auburn, WA 98001'),
    ('Main Hall, 44 Park Ave, Auburn, WA 98001, USA', '44 Park Ave, Auburn, WA 98001'),
    ('City and County Government Center - 520 3rd Street  Brookings SD 57006', '520 3rd Street, Brookings, SD 57006'),
    ('- 520 3rd St Suite 300  Brookings SD 57006', '520 3rd St Suite 300, Brookings, SD 57006'),
    ('-   Brookings SD 57006', ''),
    ('Online at 44 Park Ave, Auburn, WA 98001', ''), ('Pierre SD 57501', ''),
    ('102 Main St / 42 New St, Raleigh, NC', ''), ('Main Hall', ''),
    ('', ''), ('<style>12 Main St, Raleigh, NC', ''),
    ('Hall, 12 Main St, Ottawa, ON', ''), ('P.O. Box 27, Raleigh, NC', ''),
])
def test_location_shapes(location, expected):
    assert extract(location) == [expected]


def test_preserves_specific_adapter_address_and_coordinates():
    row = dict(venue_name='Museum 22 Main St, Raleigh, NC', venue_address='10 Side St, Raleigh, NC',
               venue_city='Raleigh', lat=35.7, lng=-78.6)
    expected = dict(row)
    extract_venue_addresses([row])
    assert row == expected


def test_registered_ical_worker_emits_usable_address_without_changing_identity():
    future = (datetime.now(timezone.utc) + timedelta(days=2)).strftime('%Y%m%dT%H%M%SZ')
    raw = '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','BEGIN:VEVENT','UID:original',
                       'SUMMARY:Class','DTSTART:' + future,
                       'LOCATION:Science Center\\,805 W Sioux Ave Pierre\\, SD 57501',
                       'END:VEVENT','END:VCALENDAR'])
    source = dict(source_key='municipal_6bdd691c0b40e4a6200412d9', kind='ical', platform_adapter='ical',
                  feed_url='https://mms.sd-discovery.org/members/calendar/events_ical.php?org_id=SDDC')
    with patch('roomquest.preview_worker.fetch_publisher', return_value=raw) as fetch:
        first = preview_source(source)
        assert first == preview_source(source)
        assert all(call.kwargs['respect_robots'] for call in fetch.call_args_list)
    assert len(first['p_events']) == 1
    record = first['p_events'][0]
    assert record['id'] == 'original'
    assert record['venue_address'] == '805 W Sioux Ave, Pierre, SD 57501'
    assert record['venue_city'] == 'Pierre'
    assert record['lat'] is None
    assert first['p_samples'] == [record]


def test_civicplus_recovers_only_the_publishers_own_event_link_and_skips_cancelled_meeting():
    future = (datetime.now(timezone.utc) + timedelta(days=2)).strftime('%Y%m%dT%H%M%SZ')
    url = 'https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=14&feed=calendar'
    source = dict(source_key='municipal_' + 'b' * 24, kind='ical', platform_adapter='ical', feed_url=url)
    events = []
    for uid, title in [('123', 'City Council Meeting'), ('124', 'City Council Meeting - CANCELLED')]:
        events.extend(['BEGIN:VEVENT', 'UID:' + uid, 'SUMMARY:' + title, 'DTSTART:' + future,
                       'DESCRIPTION:https://city.example.org/calendar.aspx?EID=' + uid,
                       'LOCATION:Government Center - 520 3rd Street  Brookings SD 57006', 'END:VEVENT'])
    raw = '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', *events, 'END:VCALENDAR'])
    with patch('roomquest.preview_worker.fetch_publisher', return_value=raw):
        result = preview_source(source)
    assert [row['id'] for row in result['p_events']] == ['123']
    assert result['p_events'][0]['event_url'] == 'https://city.example.org/calendar.aspx?EID=123'


def test_occurrence_prose_uses_only_the_matching_venue_and_street():
    native = dict(venue_name='Beacon Studio Eastville', venue_address='',
                  description='Join us at Beacon Studio, 194 Second Street, Eastville, VA 24521, rain or shine.')
    positive = native.copy()
    negative = [
        {**native, 'venue_name': 'Beacon Study Eastville'},
        {**native, 'venue_name': ''},
        {**native, 'venue_city': 'Westville'},
        {**native, 'description': native['description'] + ' Parking at 901 Court Street, Westville, VA.'},
        {**native, 'description': native['description'].replace('Join us at', 'Buy tickets at')},
        {**native, 'description': native['description'].replace('at Beacon Studio,', 'near Beacon Studio,')},
        {**native, 'attendance_mode': 'online'},
        {**native, 'lat': 37.1, 'lng': -79.0},
    ]
    extract_venue_addresses([positive, *negative])
    assert positive['venue_name'] == native['venue_name']
    assert positive['venue_address'] == '194 Second Street, Eastville, VA 24521'
    assert positive['venue_city'] == 'Eastville'
    assert all(row['venue_address'] == '' for row in negative)
