from copy import deepcopy
import json
import pytest

from roomquest.tec_detail_descriptions import enrich, matched_body
from roomquest.registered_native_content import attach, validate_record
from roomquest.registration_formats import source_key
from roomquest.preview_worker import PreviewError

FEED = 'https://peabodyheightsbrewery.com/wp-json/tribe/events/v1/events'
SOURCE = {'feed_url': FEED, 'source_key': source_key(FEED), 'kind': 'json',
          'platform_adapter': 'wordpress', 'registered_native_content_version': 1}


def row(i):
    value = {'id': str(i), 'title': 'Taproom reading', 'starts_at': f'2026-12-0{i}T18:00:00+00:00',
             'event_url': f'https://peabodyheightsbrewery.com/event/reading/2026-12-0{i}/'}
    attach(value, SOURCE, description_value='')
    value['collector_event_content_v1'] = {'version': 1, 'event_id': str(i), 'facts': {'description': ''}}
    return value


def page(r, text):
    schema = {'@type': 'Event', 'name': r['title'], 'startDate': r['starts_at'], 'url': r['event_url']}
    return (f'<link rel="canonical" href="{r["event_url"]}">'
            f'<script type="application/ld+json">{json.dumps(schema)}</script>'
            f'<main id="tribe-events-content"><div class="tribe-events-single-event-description">'
            f'{text}</div></main><p>Next show</p>')


def test_binds_publisher_body_to_the_same_occurrence_and_real_evidence():
    r = row(1)
    assert matched_body(page(row(2), 'Other date.'), r) is None
    assert matched_body(page(r, ''), r) == ''
    enrich([r], SOURCE, lambda *_: page(r, '<p>Bring a book.</p>'), None, memo=lambda *args: {})
    validate_record(r, SOURCE)
    assert r['description'] == r['collector_event_content_v1']['facts']['description'] == 'Bring a book.'
    assert r['collector_event_content_v1']['facts'] == {'description': 'Bring a book.'}
    assert r['registered_native_content']['description_evidence_url'] == r['event_url']
    r['registered_native_content']['description_evidence_url'] = row(2)['event_url']
    with pytest.raises(ValueError):
        validate_record(r, SOURCE)


def test_incomplete_run_resumes_without_certifying_or_zeroing_partial_snapshot(monkeypatch):
    rows = [row(1), row(2)]
    entries = {}
    def cache(key, value=None):
        if value is not None:
            entries.update(value)
        return deepcopy(entries)
    def fetch(url, _):
        if url == rows[1]['event_url']:
            raise PreviewError('publisher_pacing_deferred')
        return page(rows[0], 'Bring a book.')
    with pytest.raises(PreviewError, match='publisher_pacing_deferred'):
        enrich(rows, SOURCE, fetch, None, memo=cache)
    assert not any(r['description'] for r in rows)
    monkeypatch.setattr('roomquest.preview_worker.robots_allowed', lambda *a, **kw: True)
    def resume(url, _):
        assert url == rows[1]['event_url']
        return page(rows[1], 'Meet the author.')
    enrich(rows, SOURCE, resume, None, memo=cache)
    assert [r['description'] for r in rows] == ['Bring a book.', 'Meet the author.']
