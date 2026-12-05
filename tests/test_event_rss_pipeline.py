"""Run a publisher RSS listing through its normal registration and refresh paths."""
from copy import deepcopy

import pytest

from roomquest import feed_registration, registered_html_calendar as calendar
from roomquest import registered_html_checkpoint as capture
from roomquest.registered_native_content import validate_record
from test_registered_html_continuation import detail, source

ORIGIN = 'https://calendar.example.org'
FEED = ORIGIN + '/event/rss/'
URLS = [ORIGIN + f'/event/concert-{i}/{i}/' for i in range(1, 10)]


def rss(links):
    items = ''.join(f'<item><title>Concert</title><link>{url}</link><guid>{url}</guid>'
                    '<pubDate>Thu, 01 Jan 1970 00:00:00 GMT</pubDate></item>'
                    for url in links)
    return '<rss version="2.0"><channel><title>Events Calendar</title>' + items + '</channel></rss>'


@pytest.mark.parametrize('hint', [None, 'simpleview'])
def test_classification_requires_independent_collection_evidence(hint):
    assert feed_registration.classify(FEED, rss(URLS), hint)['p_reason'] == 'event_rss_detail_check_required'
    for ambiguous in (rss([]), rss(URLS[:1]), rss([URLS[0], URLS[0]])):
        assert not calendar.supports_listing(FEED, ambiguous)
    for url in (URLS[0], FEED + '?eventID=12'):
        assert feed_registration.classify(url, rss(URLS), hint)['p_reason'] == 'single_event_page'
    assert feed_registration.classify(FEED, detail(URLS[0]), hint)['p_reason'] == 'single_event_page'


@pytest.mark.parametrize('network_failure', [False, True])
def test_registration_resumes_then_refreshes_using_same_rows(monkeypatch, network_failure):
    pages = {FEED: rss(URLS), **{url: detail(url) for url in URLS}}
    claims = {'url': FEED, 'type_hint': 'simpleview', calendar.CAPABILITY: 1, capture.CAPABILITY: 1}
    saved = {'checkpoint': None, 'revision': 0}
    results = []
    requested = []

    def rpc(method, args, **kwargs):
        if method == 'community_collector_claim_registration':
            return deepcopy(claims)
        if method == 'community_collector_read_fetch_checkpoint':
            return deepcopy(saved)
        if method == 'community_collector_write_fetch_checkpoint':
            assert saved['revision'] == args['p_expected_revision']
            saved.update(checkpoint=args['p_checkpoint'], revision=saved['revision'] + 1)
            return {'checkpoint_saved': True, 'revision': saved['revision']}
        assert method == 'community_collector_finish_registration'
        results.append(args)
        return True

    def fetch(url, accept, **options):
        requested.append(url)
        if network_failure and url == URLS[6] and requested.count(url) <= 2:
            raise feed_registration.PreviewError('source_network_error')
        assert options['respect_robots']
        if url == FEED:
            assert 'rss+xml' in accept
        return pages[url]

    monkeypatch.setattr(feed_registration, 'supabase_rpc', rpc)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', fetch)
    assert feed_registration.register('first-ticket') == {'outcome': 'retry'}
    assert results[0]['p_reason'] == capture.PENDING
    claims['html_capture_pending'] = True
    if network_failure:
        assert feed_registration.register('blocked-ticket') == {'outcome': 'retry'}
        assert results[-1]['p_reason'] == 'source_network_error'
        assert saved['revision'] == 1  # No new verified response to commit.
    assert feed_registration.register('resumed-ticket') == {'outcome': 'verified'}
    assert results[-1]['p_endpoint'] == FEED and results[-1]['p_reason'] == calendar.VERSION
    expected = [FEED, *URLS]
    if network_failure:
        expected[7:7] = [URLS[6], URLS[6]]
    assert requested == expected
    src = dict(source(FEED), registered_html_checkpoint_version=1)
    replay = capture.collect_chunk(src, lambda *_: pytest.fail('replay requested publisher again'),
                                   checkpoint=saved['checkpoint'])
    fresh = calendar.collect(src, lambda url, accept: pages[url])
    assert replay['complete'] and replay['events'] == fresh
    assert len(fresh) == len(URLS) and {row['event_url'] for row in fresh} == set(URLS)
    for row in fresh:
        validate_record(row, src)
        assert row['venue_name'] == 'Publisher Hall'
    for remaining in (URLS[:1], []):
        pages[FEED] = rss(remaining)
        got = calendar.collect(src, lambda url, accept: pages[url])
        assert [r['event_url'] for r in got] == remaining


@pytest.mark.parametrize('reason', [
    'source_network_error', 'source_fetch_deadline', 'publisher_rate_limited', 'publisher_pacing_deferred',
])
def test_transport_error_saves_new_rss_progress_then_retries_exact_detail(reason, capsys):
    from roomquest.national_feed_checkpoint import decode
    from roomquest.preview_worker import PreviewError

    urls = URLS[:3]
    pages = {FEED: rss(urls), **{url: detail(url) for url in urls}}
    src = dict(source(FEED), registered_html_checkpoint_version=1)
    attempted = []

    def fail_second(url, accept):
        attempted.append(url)
        if url == urls[1]:
            raise PreviewError(reason)
        return pages[url]

    prefix = capture.collect_chunk(src, fail_second)
    assert not prefix['complete'] and prefix['events'] is None and prefix['requests'] == 2
    checked = decode(src, prefix['checkpoint'])
    assert [page['url'] for page in checked['pages']] == [FEED, urls[0]]
    assert checked['progress']['tasks'][-1] == urls[1]
    with pytest.raises(PreviewError, match=f'^{reason}$'):
        capture.collect_chunk(src, fail_second, checkpoint=prefix['checkpoint'])
    assert attempted == [FEED, urls[0], urls[1], urls[1]]
    assert capsys.readouterr().out.count('"phase": "detail"') == 2

    requested = []
    def recovered(url, accept):
        requested.append(url)
        return pages[url]

    final = capture.collect_chunk(src, recovered, checkpoint=prefix['checkpoint'])
    assert final['complete'] and requested == urls[1:]
    assert {row['event_url'] for row in final['events']} == set(urls)


@pytest.mark.parametrize('reason', ['publisher_http_403', 'robots_denied', 'invalid_source_encoding'])
def test_rss_denial_or_unreadable_body_never_commits_a_partial_capture(reason):
    from roomquest.preview_worker import PreviewError

    def denied(url, accept):
        if url == FEED:
            return rss(URLS)
        raise PreviewError(reason)

    with pytest.raises(PreviewError, match=f'^{reason}$'):
        capture.collect_chunk(dict(source(FEED), registered_html_checkpoint_version=1), denied)


def test_rss_index_network_error_stays_retry_and_logs_only_public_path(monkeypatch, capsys):
    from roomquest.preview_worker import PreviewError

    feed = FEED + '?filter=private-value'
    results = []
    def rpc(method, args, **kwargs):
        if method == 'community_collector_claim_registration':
            return {'url': feed, calendar.CAPABILITY: 1, capture.CAPABILITY: 1}
        assert method == 'community_collector_finish_registration'
        results.append(args)
        return True

    def offline(*args, **kwargs):
        raise PreviewError('source_network_error')

    monkeypatch.setattr(feed_registration, 'supabase_rpc', rpc)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', offline)
    assert feed_registration.register('index-ticket') == {'outcome': 'retry'}
    assert results[0]['p_reason'] == 'source_network_error'
    log = capsys.readouterr().out
    assert '"phase": "index"' in log and '"path": "/event/rss/"' in log and 'private-value' not in log


@pytest.fixture
def old_rss_prefix(monkeypatch):
    from roomquest import national_feed_checkpoint as codec

    src = dict(source(FEED), registered_html_checkpoint_version=1)
    pages = {FEED: rss(URLS[:4]), **{url: detail(url) for url in URLS[:4]}}
    monkeypatch.setattr(capture, 'context_hash', lambda _: 'a' * 64)
    saved = capture.collect_chunk(src, lambda url, accept: pages[url], max_requests=3)['checkpoint']
    assert [p['url'] for p in codec.decode(src, saved)['pages']] == [FEED, *URLS[:2]]
    monkeypatch.setattr(capture, 'context_hash', lambda _: 'b' * 64)
    return src, pages, saved


def test_compatible_rss_build_replays_every_stored_detail_before_fetch(old_rss_prefix, monkeypatch):
    from roomquest import event_rss, national_feed_checkpoint as codec

    src, pages, saved = old_rss_prefix
    trace = []
    parse = event_rss.parse_detail

    def parse_logged(source, body, url, **kwargs):
        trace.append(('parse', url))
        return parse(source, body, url, **kwargs)

    def fetch(url, accept):
        trace.append(('fetch', url))
        return pages[url]

    monkeypatch.setattr(event_rss, 'parse_detail', parse_logged)
    result = capture.collect_chunk(src, fetch, checkpoint=saved)
    assert trace == [('parse', URLS[0]), ('parse', URLS[1]),
                     ('fetch', URLS[2]), ('parse', URLS[2]),
                     ('fetch', URLS[3]), ('parse', URLS[3])]
    assert result['complete'] and {row['event_url'] for row in result['events']} == set(URLS[:4])
    assert codec.decode(src, result['checkpoint'])['context'] == 'b' * 64


@pytest.mark.parametrize('change', ['order', 'detail', 'checksum'])
def test_incompatible_rss_prefix_cannot_fetch(old_rss_prefix, monkeypatch, change):
    from roomquest import event_rss, national_feed_checkpoint as codec

    src, pages, saved = old_rss_prefix
    reason = 'html_calendar_capture_context_changed'
    if change == 'order':
        original = event_rss.listings
        monkeypatch.setattr(event_rss, 'listings',
                            lambda url, body: dict(reversed(original(url, body).items())))
    elif change == 'detail':
        def incompatible(*args, **kwargs):
            raise ValueError('html_event_detail_invalid')

        monkeypatch.setattr(event_rss, 'parse_detail', incompatible)
    else:
        state = codec.decode(src, saved)
        state['pages'][1]['body'] += 'changed'
        saved = codec.encode(src, state, phase='fetch', cursor=saved['cursor'], count=saved['manifest_count'])
        reason = 'html_calendar_capture_invalid'
    with pytest.raises(ValueError, match=f'^{reason}$'):
        capture.collect_chunk(src, lambda *_: pytest.fail('unexpected publisher request'), checkpoint=saved)
