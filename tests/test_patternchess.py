import json
from unittest.mock import Mock

import pytest

from roomquest import feed_registration, patternchess as provider, preview_worker
from roomquest.collection_window import collection_scope
from roomquest.registered_native_content import validate_record

START = '2026-12-04T00:00:00Z'
END = '2027-02-02T00:00:00Z'
SOURCE = {**provider.registration_source(),
          'collection_window': {'version': 1, 'start': START, 'end': END}}


def item(event_id=88, **changes):
    return {'id': event_id, 'title': 'Winter Open', 'club_country': 'US',
            'club_name': 'Statewide Chess Association', 'club_state': 'CA', 'club_city': None,
            'club_lat': 35.0, 'club_lng': -120.0, 'club_address': '222 Elsewhere St',
            'start_time': '16:00', 'status': 'scheduled', 'is_deleted': 0,
            'description': 'Location: Library, 100 Main Street, Town, CA 90000, USA. Swiss tournament.',
            'occurrences': [{'date': '2026-12-19', 'is_series': False, 'round': None}], **changes}


def calendar(*events):
    components = []
    for event_id, clock, round_number in events:
        uid = str(event_id) + (f'-r{round_number}' if round_number else '')
        components.extend(['BEGIN:VEVENT', f'UID:{uid}@{provider.HOST}',
                           f'DTSTART{clock}', 'SUMMARY:Winter Open',
                           'LOCATION:Statewide Chess Association\\, CA',
                           f'URL:{provider.BASE}/events/{event_id}', 'END:VEVENT'])
    return '\r\n'.join(['BEGIN:VCALENDAR', 'VERSION:2.0', *components, 'END:VCALENDAR'])


def page(records, page_number=1, total=None, pages=1, size=500):
    return json.dumps({'data': records, 'meta': {'total':len(records) if total is None else total,
                       'page':page_number, 'per_page':size, 'pages':pages, 'count':len(records)}})


CLOCK = ';TZID=America/Los_Angeles:20261219T160000'


def test_pagination_round_identity_native_date_and_location(monkeypatch):
    monkeypatch.setattr(provider, 'PAGE_SIZE', 1)
    # The first date of this series is already past. Its later dated round is in the window.
    series = item(99, occurrences=[{'date':'2026-11-19','is_series':True,'round':1},
                                  {'date':'2026-12-19','is_series':True,'round':2}])
    fetch = Mock(side_effect=[page([item()], 1, 2, 2, 1), page([series], 2, 2, 2, 1),
                              calendar((88, CLOCK, None), (99, CLOCK, 2))])
    with collection_scope(SOURCE):
        rows = provider.collect(SOURCE, fetch)
    assert [row['id'] for row in rows] == ['88@events.patternchess.com', '99-r2@events.patternchess.com']
    for row in rows:
        validate_record(row, SOURCE)
        assert row['venue_name'] == 'Library'
        assert row['venue_address'] == '100 Main Street, Town, CA 90000'
        assert 'Library, 100 Main Street, Town, CA 90000, USA' in row['description']
        assert row['lat'] is None and row['lng'] is None
        assert row['starts_at'] == '2026-12-20T00:00:00+00:00' and row['ends_at'] is None
        assert row['publisher_categories'] == ['Chess']
        assert row['collector_event_content_v1']['facts']['publisher_details'] == {'organizer_name':'Statewide Chess Association'}
    assert 'from=' not in fetch.call_args_list[0].args[0]
    assert 'page=2' in fetch.call_args_list[1].args[0]


@pytest.mark.parametrize('change,clock', [
    ({'start_time':None}, ';VALUE=DATE:20261219'), ({'start_time':'16:30'}, CLOCK),
    ({'description':'Venue: Zoom. This class meets monthly.'}, CLOCK), ({'is_deleted':1}, CLOCK), ({'status':'canceled'}, CLOCK), ({'title':'Online blitz'}, CLOCK),
    ({}, ';TZID=America/Los_Angeles:20261218T160000')])
def test_without_verified_occurrence_no_publication(change, clock):
    with collection_scope(SOURCE):
        assert not provider.collect(SOURCE, Mock(side_effect=[page([item(**change)]), calendar((88, clock, None))]))


def test_no_partial_capture_on_changing_pages(monkeypatch):
    monkeypatch.setattr(provider, 'PAGE_SIZE', 1)
    fetch = Mock(side_effect=[page([item()], 1, 2, 2, 1), page([item(89)], 2, 3, 3, 1)])
    with collection_scope(SOURCE), pytest.raises(ValueError, match='incomplete_collection'):
        provider.collect(SOURCE, fetch)


def test_admin_and_refresh_use_same_guarded_fetch(monkeypatch):
    def fetch(url, accept, **options):
        assert options['respect_robots'] and options['allowed_hosts'] == (provider.HOST,)
        if url.startswith(provider.URL + '&to='):
            assert accept == 'application/json'
            return page([item()])
        assert url == provider.ICAL and accept == 'text/calendar'
        return calendar((88, CLOCK, None))

    database = Mock(side_effect=[{'url': provider.URL}, True])
    monkeypatch.setattr(feed_registration, 'supabase_rpc', database)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', fetch)
    monkeypatch.setattr(preview_worker, 'fetch_publisher', fetch)
    with collection_scope(SOURCE):
        assert feed_registration.register('ticket')['outcome'] == 'verified'
        output = preview_worker.preview_source(SOURCE)
    assert database.call_args.args[1]['p_reason'] == provider.VERSION
    assert output['p_future_count'] == 1
    validate_record(output['p_events'][0], SOURCE)


def test_event_city_prevails_over_club_address_and_coordinates():
    event = item(event_city='New York', club_city='Morristown', club_address='12 Elm Street',
                 description='Register online to play in person.')
    venue, address, city = provider._place(event, {'LOCATION':'Club, 12 Elm Street, Morristown, NJ'},
                                           event['description'])
    assert (venue, address, city) == ('', '', 'New York')


def test_identical_club_location_and_publisher_price_survive_native_projection():
    office = 'Boylston Chess Foundation, 35 Kingston St. Unit 1, Boston, MA'
    event = item(club_name='Boylston Chess Foundation', club_city='Boston',
                 club_address='35 Kingston St. Unit 1', club_state='MA',
                 description='Free entry for GMs and IMs.',
                 entry_fee='$20 for members, $35 for nonmembers.')
    ics = calendar((88, CLOCK, None)).replace('Statewide Chess Association\\, CA', office.replace(',', '\\,'))
    with collection_scope(SOURCE):
        rows = provider.collect(SOURCE, Mock(side_effect=[page([event]), ics]))
    row, = rows
    assert row['venue_name'] == office
    assert row['venue_address'] == '35 Kingston St. Unit 1, Boston, MA'
    assert row['id'] == '88@events.patternchess.com'
    assert row['description'].startswith('Entry fee: $20 for members, $35 for nonmembers.')
    assert 'Free entry for GMs and IMs.' in row['description']
    assert row['collector_event_content_v1']['facts']['cost_text'] == event['entry_fee']
    validate_record(row, SOURCE)


@pytest.mark.parametrize('club,street,city,state,expected', [
    ('Marshall Chess Club', '23 West 10th Street, New York, NY 10011',
     'New York', 'NY', '23 West 10th Street, New York, NY 10011'),
    ('JP Chess Foundation', '659 Centre St, Boston, MA 02130',
     'Boston', 'MA', '659 Centre St, Boston, MA 02130'),
    ('Chittenden County Chess Club', 'South Burlington Public Library, 180 Market St, South Burlington, VT',
     'South Burlington', 'VT', '180 Market St, South Burlington, VT'),
])
def test_club_location_keeps_literal_venue_and_extracts_corroborated_street(club, street, city, state, expected):
    event = item(club_address=street, club_city=city, club_state=state)
    advertised = f'{club}, {street}, {city}, {state}'
    venue, address, _ = provider._place(event, {'LOCATION': advertised}, '')
    assert venue == advertised
    assert provider._publisher_street(venue, address, event) == expected


def test_independent_event_street_supersedes_home_and_preserves_raw_clock_evidence():
    event = item(club_city='Philadelphia', club_state='PA', event_city='Exton')
    raw = 'Tri – Bridges Chess Club, 666 Exton Commons, Exton, PA, 19341, United States'
    venue, address, city = provider._place(event, {'LOCATION': 'Club, Philadelphia, PA'},
                                           f'Location: {raw}. Register in advance.')
    assert (venue, address, city) == ('Tri – Bridges Chess Club', raw, 'Exton')
    assert provider._publisher_street(venue, address, event) == '666 Exton Commons, Exton, PA 19341'


def test_distinct_publisher_localities_are_never_collapsed():
    event = item(club_city='Boston', club_state='MA', club_address='23 Main St, Cambridge, MA 02139')
    raw = 'Club, 23 Main St, Cambridge, MA 02139, Boston, MA'
    assert provider._publisher_street(raw, raw, event) == raw
