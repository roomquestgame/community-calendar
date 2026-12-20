"""Replay actual guarded Merced listing/detail captures from 2026-12-20 UTC."""
import json
from pathlib import Path
from unittest.mock import patch

from roomquest import registered_html_calendar as calendar
from roomquest import registered_html_checkpoint as checkpoint
from roomquest import registered_native_content as native
from roomquest.collection_window import collection_scope
from roomquest.event_content import attach_original_event_content
from roomquest.registration_formats import source_key
from roomquest.reviewed_metro_venues import MERCED

SOURCE = {'source_key': source_key(MERCED), 'feed_url': MERCED, 'kind': 'html',
          'platform_adapter': 'html', native.HTML_CAPABILITY: 1, native.CAPABILITY: 1,
          'registered_html_checkpoint_version': 1,
          'collection_window': {'version': 1, 'start': '2026-12-19T00:00:00Z',
                                'end': '2027-02-17T00:00:00Z'}}
PAGES = json.loads((Path(__file__).parent/'fixtures/merced_registered_html.json').read_text())['pages']
EXPECTED = {
    'roger-t-s-new-year-s-eve-clean-comedy-show-tina-turner-tribute':
        ('Italo Lodge', '1351 W 18th Street, Merced, CA 95340', '2027-01-01T04:00:00+00:00'),
    'the-canine-stars-stunt-dog-show':
        ('Merced Theatre', '301 W Main St, Merced, CA 95340', '2027-01-24T23:00:00+00:00'),
    'world-ballet-company-swan-lake-at-merced-theatre':
        ('Merced Theatre', '301 W Main St, Merced, CA 95340', '2027-02-12T03:00:00+00:00'),
}


def collect():
    with collection_scope(SOURCE):
        return calendar.collect(SOURCE, lambda url, accept: PAGES[url])


def test_actual_three_details_get_reviewed_streets_without_changing_original_facts():
    with patch('roomquest.reviewed_metro_venues.complete_address'):
        original = {row['id']: row for row in collect()}
    completed = collect()
    assert len(original) == len(completed) == 3
    assert {row['event_url'].rsplit('/',1)[1] for row in completed} == set(EXPECTED)
    for row in completed:
        venue, street, start = EXPECTED[row['event_url'].rsplit('/',1)[1]]
        before = original[row['id']]
        assert before['venue_address'] == venue + ', Merced, CA'
        assert row['venue_address'] == street
        assert row['venue_city'] == 'Merced'
        assert row['starts_at'] == before['starts_at'] == start
        assert row['ends_at'] == before['ends_at'] is None
        assert row['id'] == row['event_url']
        assert row['lat'] is None and row['lng'] is None
        assert row['collector_event_content_v1'] == before['collector_event_content_v1']
        assert row['collector_event_content_v1']['facts']['venue_address'] == venue
        native.validate_record(row, SOURCE)
    # Shared collector boundary must keep the publisher envelope, not hash the
    # reviewed geocoding address as if the publisher changed its event.
    snapshot = json.dumps([r['collector_event_content_v1'] for r in completed], sort_keys=True)
    attach_original_event_content(completed, SOURCE)
    assert json.dumps([r['collector_event_content_v1'] for r in completed], sort_keys=True) == snapshot
    assert completed == collect()


def test_actual_capture_resumes_and_replay_does_not_refetch():
    calls = []
    def fetch(url, accept):
        calls.append(url)
        return PAGES[url]
    with collection_scope(SOURCE):
        chunk = checkpoint.collect_chunk(SOURCE, fetch, max_requests=2)
        assert not chunk['complete']
        for _ in range(5):
            if chunk['complete']:
                break
            chunk = checkpoint.collect_chunk(SOURCE, fetch, checkpoint=chunk['checkpoint'], max_requests=2)
        assert chunk['complete']
        def unexpected(*args):
            raise AssertionError('completed replay fetched publisher')
        replay = checkpoint.collect_chunk(SOURCE, unexpected, checkpoint=chunk['checkpoint'])
    assert replay['events'] == chunk['events'] == collect()
    assert len(calls) == len(set(calls)) == 9
