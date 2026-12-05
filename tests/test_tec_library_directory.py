from copy import deepcopy
import json

import pytest

from roomquest import tec_library_directory as lib
from roomquest.preview_worker import PreviewError


SITE = 'https://library.example.org/town/'
SOURCE = {'feed_url': SITE + 'wp-json/tribe/events/v1/events', 'publisher_name': 'Example Library'}


def place(name='Riverside Library', street='17 W. 3rd St.'):
    return {'@type': 'Library', 'name': name, 'address': {'@type': 'PostalAddress',
            'streetAddress': street, 'addressLocality': 'Merton', 'addressRegion': 'VA',
            'postalCode': '24000', 'addressCountry': 'US'}}


def homepage(*places, site=SITE):
    data = {'@type': 'Library', 'url': site, 'department': list(places)}
    return '<script type="application/ld+json">' + json.dumps(data) + '</script>'


def occurrence(title='Drawing class', text='', **facts):
    return {'title': title, 'description': text, 'event_url': SITE + 'event/drawing',
            'id': '881', 'starts_at': '2027-01-20T12:00:00Z', 'lat': None, 'lng': None,
            'venue_name': facts.get('venue_name') or '', 'venue_address': facts.get('venue_address') or '',
            'collector_event_content_v1': {'facts': {'publisher_categories': ['Riverside'], **facts}}}


def run(rows, html):
    calls = []
    def fetch(url, accept):
        calls.append((url, accept))
        return html
    lib.enrich(rows, SOURCE, fetch)
    return calls


def test_original_street_and_event_location_match_same_first_party_directory_once():
    named = occurrence(venue_name='Riverside Library', venue_address='17 West Third Street')
    stated = occurrence(text='This class will be held at the Riverside Library.')
    facts = deepcopy(named['collector_event_content_v1'])
    assert run([named, stated], homepage(place())) == [(SITE, 'text/html')]
    for row in (named, stated):
        assert (row['venue_name'], row['venue_city'], row['venue_address']) == (
            'Riverside Library', 'Merton', '17 W. 3rd St., Merton, VA 24000')
        assert row['occurrence_venue_evidence']['url'] == SITE and row['lat'] is None
    assert named['collector_event_content_v1'] == facts


@pytest.mark.parametrize('row', [
    occurrence(text='Pick up tickets at the Riverside Library.'),
    occurrence(text='Join us at the Riverside Library for a virtual event.'),
    occurrence(text='Held at Riverside Library. This class was cancelled.'),
    occurrence(text='Join us at the Riverside Library.', venue_name='Community Center'),
    occurrence(venue_name='Riverside Library', venue_address='18 West Third Street'),
    occurrence(venue_name='Riverside Library', venue_region='NC'),
    occurrence(venue_name='Riverside Library', venue_country='Canada'),
    occurrence(venue_address='212 Pine Road'), occurrence(),
])
def test_undetermined_or_conflicting_evidence(row):
    before = deepcopy(row)
    run([row], homepage(place()))
    assert row == before


def test_conflicting_addresses_or_other_publisher_do_not_win_by_order():
    for html in (homepage(place(), place(street='299 North Ave')),
                 homepage(place(), site='https://elsewhere.example.org/')):
        row = occurrence(title='Drawing at the Riverside Library')
        run([row], html)
        assert not row['venue_name']


def test_transient_failure_retries_and_denied_homepage_leaves_native_rows():
    row = occurrence(venue_name='Riverside Library')
    def fail(reason):
        def fetch(*args):
            raise PreviewError(reason)
        return fetch
    lib.enrich([row], SOURCE, fail('robots_denied'))
    with pytest.raises(PreviewError, match='publisher_http_503'):
        lib.enrich([row], SOURCE, fail('publisher_http_503'))
    assert not row['venue_address']


def test_no_extra_fetch_for_complete_location_or_other_origin():
    row = occurrence(venue_name='Riverside Library', venue_address='17 West Third Street',
                     venue_city='Merton', venue_region='VA')
    other = occurrence()
    other['event_url'] = 'https://unrelated.example.org/event/123'
    assert run([row, other], '') == []


def test_registered_collection_preserves_original_facts_and_explicit_multi_venue_list():
    from datetime import datetime, timedelta, timezone
    from roomquest.registration_formats import source_key
    from roomquest.wordpress_adapter import collect

    source = {**SOURCE, 'kind': 'json', 'platform_adapter': 'wordpress',
              'source_key': source_key(SOURCE['feed_url']), 'registered_native_content_version': 1}
    start = (datetime.now(timezone.utc) + timedelta(days=2)).strftime('%Y-%m-%d %H:%M:%S')
    item = {'id': 1, 'status': 'publish', 'title': 'Art at the Riverside Library',
            'start_date': start, 'utc_start_date': start, 'timezone': 'Africa/Accra',
            'url': SITE + 'event/art', 'venue': []}
    other = {**item, 'id': 2, 'url': SITE + 'event/tour', 'venue': [{'venue': 'Museum'}, {'venue': 'Studio'}]}
    def fetch(url, accept):
        if accept == 'text/html':
            assert url == SITE
            return homepage(place())
        return json.dumps({'events': [item, other], 'total': 2, 'total_pages': 1})
    first, second = sorted(collect(source, fetch), key=lambda r: r['id'])
    assert first['venue_name'] == 'Riverside Library' and not second['venue_name']
    assert first['collector_event_content_v1']['facts']['venue_name'] is None


@pytest.mark.parametrize('title,text', [
    ('Riverside Library Book Club', 'We will meet at the City Museum.'),
    ('Riverside Library Book Club at City Museum', ''),
    ('Book Club', 'The gathering will not be held at the Riverside Library.'),
    ('Art at the Riverside Library', 'We have moved to an outdoor venue.'),
])
def test_current_location_or_relocation_overrides_host_branch(title, text):
    row = occurrence(title=title, text=text)
    run([row], homepage(place()))
    assert not row['venue_address']
