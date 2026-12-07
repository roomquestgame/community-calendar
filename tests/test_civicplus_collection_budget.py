"""Exercise real CivicPlus enrichment and publisher pacing with a virtual clock."""
import copy
import json

import pytest
from roomquest import iowa_civicplus as cp, preview_worker as publisher


FEED = 'https://city.example.org/common/modules/iCalendar/iCalendar.aspx?catID=14'
SOURCE = {'source_key': 'municipal_' + '1'*24, 'feed_url': FEED}


def row(i=1):
    return {'id': str(i), 'title': 'Workshop', 'starts_at': '2027-01-18T22:00:00+00:00',
            'event_url': f'https://city.example.org/calendar.aspx?EID={i}',
            'description': 'Open workshop. ' + f'https://city.example.org/calendar.aspx?EID={i}'}


@pytest.fixture
def transport(monkeypatch):
    clock = [100.0]
    sleeps, calls = [], []
    monkeypatch.setattr(cp, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(cp, '_detail_cache', lambda *args: {})
    monkeypatch.setattr(publisher, 'monotonic', lambda: clock[0])
    def sleep(seconds):
        sleeps.append(seconds)
        clock[0] += seconds
    monkeypatch.setattr(publisher, 'sleep', sleep)
    monkeypatch.setattr(publisher, '_publisher_next', {'city.example.org': 110.0})
    monkeypatch.setattr(publisher, '_publisher_retry_after', {})
    monkeypatch.setattr(publisher, '_robots_delays', {'city.example.org': 10})
    def fetch(url, accept, **options):
        assert accept == 'text/html' and options['respect_robots'] is True
        publisher.pace_publisher('city.example.org', options['deadline_at'])
        calls.append(url)
        clock[0] += .02
        return ('<div itemscope itemtype="https://schema.org/Event">'
                '<span itemprop="name"><h2>Workshop</h2></span>'
                '<time itemprop="startDate">2027-01-18T22:00:00Z</time>'
                '<div itemprop="description">Build a birdhouse with the community.</div></div>')
    return clock, sleeps, calls, fetch


def test_optional_detail_no_longer_spends_twenty_seconds_waiting(transport):
    clock, sleeps, calls, fetch = transport
    original = [row(i) for i in range(35)]
    baseline = copy.deepcopy(original)
    # The retained implementation is the original algorithm, with its former
    # enclosing deadline. This reproduces two real ten-second pacing waits.
    cp._enrich_missing_descriptions(baseline, SOURCE, fetch, 125)
    assert clock[0] == pytest.approx(120.02)
    assert len(calls) == 2 and sum(sleeps) == pytest.approx(19.98)
    clock[0] = 100
    publisher._publisher_next['city.example.org'] = 110
    sleeps.clear(); calls.clear()
    current = copy.deepcopy(original)
    cp.enrich_missing_descriptions(current, SOURCE, fetch, 125)
    assert current == original and len(current) == 35
    assert calls == sleeps == [] and clock[0] == 100
    assert publisher._publisher_next['city.example.org'] == 110


def test_required_narrative_calendars_keep_paced_retry(transport):
    clock, sleeps, calls, fetch = transport
    required = {**SOURCE, 'source_key': next(iter(cp.PACED_DETAIL_SOURCES))}
    with pytest.raises(publisher.PreviewError, match='publisher_pacing_deferred'):
        cp.enrich_missing_descriptions([row(i) for i in range(3)], required, fetch, 125)
    assert len(calls) == 2 and sum(sleeps) == pytest.approx(19.98)


def test_short_available_detail_is_still_collected(transport):
    clock, sleeps, calls, fetch = transport
    publisher._publisher_next['city.example.org'] = 100
    rows = [row()]
    cp.enrich_missing_descriptions(rows, SOURCE, fetch, 125)
    assert len(calls) == 1 and not sleeps
    assert 'Build a birdhouse' in rows[0]['description']


def test_enclosing_deadline_is_never_extended(transport):
    clock, sleeps, calls, fetch = transport
    publisher._publisher_next['city.example.org'] = 103
    rows = [row()]; original = copy.deepcopy(rows)
    cp.enrich_missing_descriptions(rows, SOURCE, fetch, 101)
    assert rows == original and calls == sleeps == []


def test_cached_matched_detail_survives_pacing_without_new_fetch(transport, monkeypatch):
    import hashlib
    clock, sleeps, calls, fetch = transport
    item = row()
    identity = [item['event_url'], item['title'], item['starts_at'], None]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    monkeypatch.setattr(cp, 'time', lambda: 1000)
    monkeypatch.setattr(cp, '_detail_cache', lambda *args: {key: [2000, 'Cached publisher narrative.']})
    monkeypatch.setattr(publisher, 'robots_allowed', lambda *args, **kw: True)
    cp.enrich_missing_descriptions([item], SOURCE, fetch, 125)
    assert 'Cached publisher narrative.' in item['description']
    assert calls == sleeps == []


def test_timing_does_not_expose_publisher_text(transport, caplog):
    _, _, _, fetch = transport
    with caplog.at_level('INFO', logger=cp.__name__):
        cp.enrich_missing_descriptions([row()], SOURCE, fetch, 125)
    data = [json.loads(r.message) for r in caplog.records if r.message.startswith('{')]
    assert data[-1]['event'] == 'civicplus_detail_timing'
    assert set(data[-1]) == {'event', 'source_key', 'mandatory', 'members', 'elapsed_ms'}


def test_collection_timing_accumulates_repeated_staging_and_emits_once(monkeypatch, caplog):
    from roomquest import category_worker as worker
    clock = [0.0]
    monkeypatch.setattr(worker, 'monotonic', lambda: clock[0])
    diagnostic = worker._Diagnostics('ical')
    diagnostic.source({'source_id': 7363, 'action': 'collect'})
    with caplog.at_level('INFO', logger=worker.__name__):
        diagnostic.observe('claim', operation='community_collector_claim_category')
        clock[0] = 1; diagnostic.observe('fetch')
        clock[0] = 12; diagnostic.observe('stage', operation='community_collector_stage_incremental')
        clock[0] = 12.25; diagnostic.observe('stage', operation='community_collector_stage_incremental')
        clock[0] = 12.5; diagnostic.observe('record', operation='community_collector_complete_incremental')
        clock[0] = 13; diagnostic.observe('publish', operation='community_collector_publish_category')
        clock[0] = 17; diagnostic.observe('finish')
        diagnostic.observe('finish')
    data = [json.loads(r.message) for r in caplog.records if r.message.startswith('{')]
    assert len(data) == 1
    assert data[0]['phase_ms']['fetch'] == 11000
    assert data[0]['phase_ms']['stage'] == 500
    assert data[0]['rpc_ms']['community_collector_stage_incremental'] == 500
    assert data[0]['elapsed_ms'] == 17000
    assert 'ticket' not in json.dumps(data)


def test_timing_logger_failure_cannot_interrupt_collection(monkeypatch):
    from roomquest import category_worker as worker
    diagnostic = worker._Diagnostics('ical')
    diagnostic.source({'source_id': 7363, 'action': 'collect'})
    def broken(*_):
        raise RuntimeError('logger unavailable')
    monkeypatch.setattr(worker._LOGGER, 'info', broken)
    diagnostic.observe('finish')
    assert diagnostic.phase == 'finish'
