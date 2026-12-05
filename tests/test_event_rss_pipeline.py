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


def test_registration_resumes_then_refreshes_using_same_rows(monkeypatch):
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
        assert options['respect_robots']
        if url == FEED:
            assert 'rss+xml' in accept
        return pages[url]

    monkeypatch.setattr(feed_registration, 'supabase_rpc', rpc)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', fetch)
    assert feed_registration.register('first-ticket') == {'outcome': 'retry'}
    assert results[0]['p_reason'] == capture.PENDING
    claims['html_capture_pending'] = True
    assert feed_registration.register('resumed-ticket') == {'outcome': 'verified'}
    assert results[1]['p_endpoint'] == FEED and results[1]['p_reason'] == calendar.VERSION
    assert requested == [FEED, *URLS]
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
