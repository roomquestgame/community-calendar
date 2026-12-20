"""Full publisher HTML through the real collector; only transport is mocked."""
import base64
import json
from pathlib import Path
from time import monotonic
from unittest.mock import patch
import zlib

from bs4 import BeautifulSoup
import pytest

from roomquest import registered_html_checkpoint as capture
from roomquest import national_feed_checkpoint as codec
from roomquest import registered_native_content as native
from roomquest import bibliocommons
from roomquest.registration_formats import source_key

URL = 'https://yumalibrary.bibliocommons.com/v2/events'
FIXTURES = Path(__file__).parent / 'fixtures' / 'bibliocommons'


def body(name):
    return zlib.decompress(base64.b64decode((FIXTURES / (name + '.html.zlib.b64')).read_text())).decode()


def source():
    return {'source_key': source_key(URL), 'feed_url': URL, 'kind': 'html',
            'platform_adapter': 'html', native.CAPABILITY: 1, native.HTML_CAPABILITY: 1,
            capture.CAPABILITY: 1}


def paced(url, accept):
    raise ValueError('publisher_pacing_deferred')


def test_full_publisher_first_boundary_and_resume_keep_exact_next_task():
    raw = body('full-listing')
    compact = capture.collect_chunk(source(), paced, listing=raw, deadline_at=monotonic()+30)
    with patch.object(bibliocommons, 'compact_capture', side_effect=lambda u, b: b):
        unchanged = capture.collect_chunk(source(), paced, listing=raw, deadline_at=monotonic()+30)
    for result in (compact, unchanged):
        checkpoint = result['checkpoint']
        state = codec.decode(source(), checkpoint)
        assert not result['complete'] and result['requests'] == checkpoint['cursor'] == 1
        assert state['progress']['tasks'] == [URL, URL+'?page=2']
        assert not state['progress']['terminal_verified']
        assert len(json.dumps(checkpoint).encode()) < codec.MAX_BYTES
    assert compact['checkpoint']['uncompressed_bytes'] < unchanged['checkpoint']['uncompressed_bytes']
    calls = []
    def fetch(url, accept):
        calls.append(url)
        if url == URL+'?page=2':
            return body('full-page2')
        return paced(url, accept)
    resumed = capture.collect_chunk(source(), fetch, checkpoint=compact['checkpoint'], deadline_at=monotonic()+30)
    state = codec.decode(source(), resumed['checkpoint'])
    assert not resumed['complete'] and resumed['checkpoint']['cursor'] == 2
    assert calls[0] == URL+'?page=2'
    assert len(state['pages']) == 2
    assert state['progress']['tasks'][:2] == [URL, URL+'?page=2']
    assert len(state['progress']['tasks']) == 3


def test_full_detail_corroboration_unchanged_after_compaction():
    from roomquest.registered_html_calendar import _detail
    raw = body('full-detail')
    soup = BeautifulSoup(raw, 'html.parser')
    candidates = next(json.loads(n.string)['@graph'] for n in soup.select('script[type="application/ld+json"]')
                      if '@graph' in json.loads(n.string))
    url = candidates[0]['url']
    compact = bibliocommons.compact_capture(url, raw)
    assert bibliocommons.detail_candidates(soup, url, candidates) == bibliocommons.detail_candidates(
        BeautifulSoup(compact, 'html.parser'), url, candidates)
    assert len(compact.encode()) < len(raw.encode()) / 2
    original_rows = _detail(source(), raw, url)
    assert original_rows and _detail(source(), compact, url) == original_rows


@pytest.mark.parametrize('boundary', ['MAX_EXPANDED', 'MAX_BYTES'])
def test_size_rejection_keeps_reason_and_logs_only_counts(boundary, caplog):
    state = {'started_at': codec.now().isoformat(), 'events': [], 'pages': [],
             'secret_test_body': 'must never appear in logs'}
    with patch.object(codec, boundary, 1), pytest.raises(ValueError, match='^national_feed_checkpoint_size_limit$'):
        codec.encode(source(), state, phase='fetch', cursor=0, count=1)
    assert 'must never appear in logs' not in caplog.text
    assert 'pages=0' in caplog.text and 'cursor=0' in caplog.text
    assert 'expanded_bytes=' in caplog.text and 'envelope_bytes=' in caplog.text


def test_complete_23_response_cohort_fits_and_replays_identical_records():
    # Actual full two-page publisher listing (21 event IDs) and a full real
    # detail shell. Clone only its ID for each listed URL: this is deliberately
    # synthetic regression data, not a claim that all live events are alike.
    pages = {URL: body('full-listing'), URL+'?page=2': body('full-page2')}
    raw_detail = body('full-detail')
    detail_soup = BeautifulSoup(raw_detail, 'html.parser')
    event = next(json.loads(n.string)['@graph'][0] for n in detail_soup.select('script[type="application/ld+json"]')
                 if '@graph' in json.loads(n.string))
    old_id = event['@id']
    for listing in list(pages.values()):
        state = json.loads(BeautifulSoup(listing, 'html.parser').select_one('script[data-iso-key="_0"]').string)
        for identity in state['events']['eventsSearch']['results']:
            pages[URL+'/'+identity] = raw_detail.replace(old_id, identity)
    assert len(pages) == 23
    calls = []
    def fetch(url, accept):
        calls.append(url)
        return pages[url]
    checkpoint = None
    for _ in range(3):
        result = capture.collect_chunk(source(), fetch, checkpoint=checkpoint, deadline_at=monotonic()+60)
        checkpoint = result['checkpoint']
    assert result['complete'] and checkpoint['cursor'] == 23 and checkpoint['phase'] == 'stage'
    assert len(result['events']) == 21
    assert len(calls) == len(set(calls)) == 23
    assert len(json.dumps(checkpoint).encode()) < codec.MAX_BYTES
    assert checkpoint['uncompressed_bytes'] < codec.MAX_EXPANDED
    # Full terminal replay must require no network and preserve normalized rows.
    def forbidden(*args):
        raise AssertionError('terminal replay fetched again')
    replayed = capture.collect_chunk(source(), forbidden, checkpoint=checkpoint, deadline_at=monotonic()+60)
    assert replayed['complete'] and replayed['events'] == result['events']
    assert replayed['checkpoint'] == checkpoint
