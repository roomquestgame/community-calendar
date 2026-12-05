"""Source scope, live evidence and terminal replay for the finite Virginia pilot."""
from datetime import date, datetime, timezone
import json

import pytest

from roomquest import event_rss, reviewed_rss_items as pilot
from roomquest import registered_html_calendar as calendar, registered_html_checkpoint as checkpoint
from roomquest.collection_window import collection_scope
from test_event_rss_pipeline import rss, source

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
CLAIM = dict(source(pilot.FEED), registered_html_checkpoint_version=1, event_rss_previous_items_v1=[],
             collection_window={'version': 1, 'start': '2026-12-05T12:00:00Z', 'end': '2027-02-03T12:00:00Z'})


def page(item, item_id, **changes):
    pub = dict(item['publisher'], **changes)
    place = {'@type': 'Place', 'name': pub['venue'], 'address': {
        '@type': 'PostalAddress', 'streetAddress': pub['street'], 'addressLocality': pub['city'],
        'addressRegion': pub['region'], 'postalCode': pub['postal']}}
    lat, lng = item['place'].get('publisher_point', [37.09024, -95.712891])
    place['geo'] = {'@type': 'GeoCoordinates', 'latitude': lat, 'longitude': lng}
    event = {'@type': 'Event', 'url': item['url'], 'name': pub['title'],
             'location': place, 'startDate': pub['start'], 'endDate': pub['end']}
    data = {'recid': item_id, 'title': pub['title'], 'description': item.get('required_text', ''),
            'recurrence': pub['recurrence']}
    return (f'<script type="application/ld+json">{json.dumps(event)}</script>'
            f'<script>var data = {json.dumps(data)}; var time = {json.dumps(pub["time"])}; '
            f'var dates = {json.dumps(pub["dates"])};</script>')


def test_reviewed_inventory_is_registered_expiring_and_exact():
    ids = {url.rstrip('/').split('/')[-1] for url in pilot.discovery(CLAIM, NOW.date())}
    assert ids == set('41753 40073 39391 43177 37919 3117 42854 43020 42648 43168 21831 2812 '
                      '41346 43143 43179 42397'.split())
    assert pilot.discovery(dict(CLAIM, source_key='other'), NOW.date()) == []
    assert pilot.discovery(source(pilot.FEED), NOW.date()) == []
    assert pilot.discovery(CLAIM, date(2027, 2, 3)) == []


def test_older_capture_rotates_and_current_feed_has_priority(monkeypatch):
    fresh, extra = (pilot.catalog()[i] for i in ('39391', '43168'))
    pages = {pilot.FEED: rss([fresh['url']]), fresh['url']: page(fresh, '39391'),
             extra['url']: page(extra, '43168')}
    requests = []
    def fetch(url, accept):
        requests.append(url)
        return pages[url]
    with collection_scope(CLAIM):
        monkeypatch.setattr(pilot, 'catalog', lambda: {})
        previous = checkpoint.collect_chunk(CLAIM, fetch, at=NOW)
        requests.clear()
        monkeypatch.setattr(pilot, 'catalog', lambda: {'39391': fresh, '43168': extra})
        with pytest.raises(ValueError, match='capture_context_changed'):
            checkpoint.collect_chunk(CLAIM, fetch, checkpoint=previous['checkpoint'], at=NOW)
        assert not requests
        first = checkpoint.collect_chunk(CLAIM, fetch, max_requests=2, at=NOW)
        complete = checkpoint.collect_chunk(CLAIM, fetch, checkpoint=first['checkpoint'], at=NOW)
        assert requests == [pilot.FEED, fresh['url'], extra['url']]
        assert complete['events'] == calendar.collect(CLAIM, fetch)
        assert checkpoint.collect_chunk(CLAIM, lambda *_: pytest.fail('Unexpected GET'),
                                       checkpoint=complete['checkpoint'], at=NOW)['events'] == complete['events']


def test_dated_facts_require_matching_live_evidence():
    with collection_scope(CLAIM):
        for item_id, item in pilot.catalog().items():
            if not item['sessions']:
                continue
            rows = event_rss.parse_detail(CLAIM, page(item, item_id), item['url'])
            assert len(rows) == sum(len(s['dates']) for s in item['sessions'])
            assert all(row['collector_event_content_v1']['facts']['publisher_details']['organizer_url']
                       == item['organizer'] for row in rows)
            assert not event_rss.parse_detail(CLAIM, page(item, item_id, time='9:30 AM'), item['url'])
            if not item['place'].get('publisher_point'):
                assert all(row['lat'] is None and row['lng'] is None for row in rows)
        trivia = pilot.catalog()['21831']
        changed = page(trivia, '21831').replace('threenotchdrva', 'another-brewery')
        assert not event_rss.parse_detail(CLAIM, changed, trivia['url'])
        row, *_ = event_rss.parse_detail(CLAIM, page(trivia, '21831'), trivia['url'])
        assert row['starts_at'] == '2026-12-09T23:00:00+00:00'
        for item_id, finish in [('43168', '2027-01-01T05:00:00+00:00'), ('43143', '2027-01-01T07:00:00+00:00')]:
            item = pilot.catalog()[item_id]
            row, = event_rss.parse_detail(CLAIM, page(item, item_id), item['url'])
            assert row['ends_at'] == finish
        with pytest.raises(ValueError, match='detail_unverified'):
            event_rss.parse_detail(CLAIM, '<html>Maintenance</html>', trivia['url'])


def test_suppress_only_an_exact_canonical_start():
    sunday = '2026-12-06T18:30:00+00:00'
    baxter = '2026-12-19T19:00:00+00:00'
    future = '2027-03-07T18:30:00+00:00'
    raw = [('3117', sunday), ('39979', sunday), ('39979', future), ('3117', future), ('3115', sunday),
           ('37919', baxter), ('42119', baxter), ('38259', baxter), ('42094', baxter)]
    records = {(i, t): {'id': i, 'starts_at': t} for i, t in raw}
    assert set(pilot.remove_duplicate_aliases(CLAIM, records)) == set(raw) - {('39979', sunday), ('42119', baxter)}


def test_expired_supplement_cannot_restore_same_disproven_edition():
    future = dict(CLAIM, collection_window={'version': 1, 'start': '2027-02-10T12:00:00Z',
                                           'end': '2027-04-11T12:00:00Z'})
    item = pilot.catalog()['21831']
    with collection_scope(future):
        assert pilot.discovery(future, date(2027, 2, 10)) == []
        assert event_rss.parse_detail(future, page(item, '21831'), item['url']) == []
        assert pilot.new_edition(item, {'startDate': '2027-03-03'})
        cancelled = page(item, '21831').replace('"@type": "Event"',
                        '"@type": "Event", "eventStatus": "https://schema.org/EventCancelled"')
        assert event_rss.parse_detail(future, cancelled, item['url']) == []
