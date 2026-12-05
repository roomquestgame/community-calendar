from datetime import date, datetime, timedelta, timezone

import pytest

from roomquest import event_rss_continuity as continuity
from roomquest import national_feed_checkpoint as codec
from roomquest import registered_html_checkpoint as capture
from roomquest.preview_worker import MissingPublisherPage, PreviewError
from test_event_rss_pipeline import FEED, URLS, detail, rss, source


def hint(url, days=5):
    return {'url': url, 'through': (datetime.now(timezone.utc).date() + timedelta(days=days)).isoformat()}


def claim(*hints):
    return dict(source(FEED), registered_html_checkpoint_version=1, event_rss_previous_items_v1=list(hints))


def test_rotation_freezes_previous_items_and_checks_current_detail_once():
    feed, a, b, old, new = FEED, *URLS[:4]
    alias = a.replace('concert-1', 'old-slug')
    initial = claim(hint(alias), hint(old), hint(URLS[5], -1))
    # A later claim can change its suggestions while the current capture runs.
    changed = claim(hint(new))
    pages = {feed: rss([a,b]), a: detail(a), b: detail(b), old: detail(old)}
    calls = []
    def fetch(url, accept):
        calls.append(url)
        return pages[url]
    first = capture.collect_chunk(initial, fetch, max_requests=2)
    second = capture.collect_chunk(changed, fetch, checkpoint=first['checkpoint'])
    assert calls == [feed, a, b, old]
    assert {r['event_url'] for r in second['events']} == {a, b, old}
    again = capture.collect_chunk(initial, lambda *_: pytest.fail('repeat GET'), checkpoint=second['checkpoint'])
    assert again['events'] == second['events']
    # A new terminal claim with an additional unseen active item must get a fresh traversal.
    with pytest.raises(ValueError, match='capture_context_changed'):
        capture.collect_chunk(changed, fetch, checkpoint=second['checkpoint'])


@pytest.mark.parametrize('http_status', [404, 410])
def test_prior_item_direct_negative_is_replayable_and_index_item_error_is_not(http_status):
    current, prior = URLS[:2]
    src = claim(hint(prior))
    def negative(url, accept):
        if url == FEED:
            return rss([current])
        if url == current:
            return detail(current)
        raise MissingPublisherPage(url, http_status)
    got = capture.collect_chunk(src, negative)
    assert [r['event_url'] for r in got['events']] == [current]
    state = codec.decode(src, got['checkpoint'])
    assert state['pages'][-1] == {'url': prior, 'body': '', 'http_status': http_status}
    assert capture.collect_chunk(src, lambda *_: pytest.fail(), checkpoint=got['checkpoint'])['events'] == got['events']
    with pytest.raises(MissingPublisherPage):
        capture.collect_chunk(src, lambda url, a: rss([prior]) if url == FEED else negative(url,a))
    state['pages'][-1]['http_status'] = 410 if http_status == 404 else 404
    fake = codec.encode(src, state, phase='stage', cursor=3, count=3)
    with pytest.raises(ValueError, match='capture_invalid'):
        capture.collect_chunk(src, negative, checkpoint=fake)


@pytest.mark.parametrize('failure', ['publisher_http_403', 'publisher_http_500', 'publisher_http_404', 'shell'])
def test_denial_transport_redirect_or_shell_never_withdraws_carried_item(failure):
    current, prior = URLS[:2]
    def fetch(url, accept):
        if url == FEED:
            return rss([current])
        if url == current:
            return detail(current)
        if failure == 'shell':
            return '<html><title>Maintenance</title></html>'
        raise PreviewError(failure)
    with pytest.raises(ValueError, match=failure if failure != 'shell' else 'prior_detail_unverified'):
        capture.collect_chunk(claim(hint(prior)), fetch)


def test_claim_bounds_and_source_identity_reject_unverified_targets():
    good = hint(URLS[0])
    for bad in (URLS[0]+'?key=1', URLS[0]+'#section', URLS[0].replace('calendar.example.org','sibling.example.org'),
                URLS[0].replace('https:','http:'),URLS[0].replace('/event/concert-1/', '/event/%2e%2e/')):
        with pytest.raises(ValueError, match='prior_item_invalid'):
            continuity.previous_items(FEED, [dict(good,url=bad)], date.today())
    with pytest.raises(ValueError, match='limit'):
        continuity.previous_items(FEED, [good] * 121, date.today())
    with pytest.raises(ValueError, match='limit'):
        capture.collect_chunk(dict(claim(), event_rss_previous_items_overflow_v1=True), lambda *_: pytest.fail())
