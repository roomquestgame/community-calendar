"""Cold robots admission precedes bounded page/image network work."""
from collections import OrderedDict
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from roomquest import event_media as media
from roomquest import media_worker as worker
from roomquest import preview_worker as publisher
from test_image_probe_pacing import Clock, EVENT, HOST, PAGE, PHOTO, detail_claim, response
from test_media_demand import Database, TICKET


CDN_HOST = 'cdn.example.org'
CDN_PHOTO = 'https://' + CDN_HOST + '/workshop.jpg'


@pytest.fixture(autouse=True)
def no_live_requests(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('No publisher network calls in cold admission fixtures')
    monkeypatch.setattr('requests.sessions.Session.request', forbidden)
    monkeypatch.setattr('socket.getaddrinfo', forbidden)
    monkeypatch.setenv('VERCEL_ENV', 'production')


def cold_transport(monkeypatch, clock, delay, replies):
    """Use real robots parsing, caching and pacing with deterministic origins."""
    monkeypatch.setattr(publisher, 'monotonic', clock)
    monkeypatch.setattr(media, 'monotonic', clock)
    monkeypatch.setattr(publisher, 'sleep', clock.advance)
    monkeypatch.setattr(publisher, '_robots_cache', OrderedDict())
    monkeypatch.setattr(publisher, '_robots_delays', {})
    monkeypatch.setattr(publisher, '_publisher_next', {})
    monkeypatch.setattr(publisher, '_publisher_retry_after', {})
    monkeypatch.setattr(publisher, 'validate_public_dns', lambda host: None)
    monkeypatch.setattr(media, 'validate_public_dns', lambda host: None)
    monkeypatch.setattr(publisher, 'activity_before_request', lambda *args, **kwargs: None)
    calls = []

    def robots(request, timeout):
        host = request.host
        assert host in (HOST, CDN_HOST)
        calls.append((request.full_url, clock()))
        policy = ('User-agent: *\nAllow: /\nCrawl-delay: '
                  + str(delay if host == HOST else 1) + '\n').encode()
        item = MagicMock(status=200, headers={})
        item.__enter__.return_value = item

        def read(limit):
            assert timeout >= 1
            clock.advance(1)
            return policy[:limit]

        item.read.side_effect = read
        return item

    monkeypatch.setattr(publisher, 'build_opener', lambda *_: SimpleNamespace(open=robots))
    pending = iter(replies)

    def get(url, **kwargs):
        expected, item, seconds = next(pending)
        assert url == expected
        calls.append((url, clock()))
        clock.advance(seconds)
        return item

    session = MagicMock()
    session.get.side_effect = get
    session.__enter__.return_value = session
    monkeypatch.setattr(media.requests, 'Session', lambda: session)
    return calls


def run_detail(clock):
    database = Database(count=0, concurrency=1)
    database.pending = [detail_claim()]
    return worker.collect_media(TICKET, database=database, clock=clock), database


def test_cold_ten_second_policy_allows_page_and_same_host_image_within_worker(monkeypatch):
    clock = Clock()
    calls = cold_transport(monkeypatch, clock, 10, [
        (EVENT, response(body=PAGE.encode(), content_type='text/html'), 1),
        (PHOTO, response(), 7),
    ])
    stats, database = run_detail(clock)
    assert stats['ready'] == 1 and stats['errors'] == 0
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 11), (PHOTO, 21)]
    assert clock() == 28
    assert publisher._publisher_next[HOST] == 31
    assert clock() + worker.RESULT_TIMEOUT + 1 < worker.RUN_SECONDS
    assert len([action for action, _, _ in database.calls if action == 'submit']) == 1


def test_cold_fifteen_second_policy_can_finish_with_short_delay_image_origin(monkeypatch):
    clock = Clock()
    calls = cold_transport(monkeypatch, clock, 15, [
        (EVENT, response(body=PAGE.replace(PHOTO, CDN_PHOTO).encode(), content_type='text/html'), 1),
        (CDN_PHOTO, response(), 7),
    ])
    stats, _ = run_detail(clock)
    assert stats['ready'] == 1 and stats['errors'] == 0
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 16),
                     ('https://' + CDN_HOST + '/robots.txt', 17), (CDN_PHOTO, 19)]
    assert clock() == 26
    assert clock() + worker.RESULT_TIMEOUT + 1 < worker.RUN_SECONDS


def test_cold_fifteen_second_same_host_policy_still_defers_image_that_cannot_fit(monkeypatch):
    clock = Clock()
    calls = cold_transport(monkeypatch, clock, 15, [
        (EVENT, response(body=PAGE.encode(), content_type='text/html'), 1),
    ])
    stats, database = run_detail(clock)
    assert stats['deferred'] == 1 and stats['errors'] == 0
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 16)]
    deferred = [payload for action, payload, _ in database.calls if action == 'defer']
    assert len(deferred) == 1
    assert deferred[0]['reason'] == 'host_busy' and deferred[0]['attempted'] is True
    assert clock() == 17


def test_initial_wait_that_exceeds_page_deadline_still_does_not_fetch_page(monkeypatch):
    clock = Clock()
    calls = cold_transport(monkeypatch, clock, 30, [])
    stats, database = run_detail(clock)
    assert stats['deferred'] == 1 and stats['errors'] == 0
    assert calls == [('https://' + HOST + '/robots.txt', 0)]
    deferred = [payload for action, payload, _ in database.calls if action == 'defer']
    assert deferred[0]['reason'] == 'host_busy'
    assert deferred[0]['attempted'] is False
    assert clock() == 1


def test_detail_page_network_remains_capped_at_ten_seconds_after_admission(monkeypatch):
    clock = Clock()
    item = response(body=PAGE.encode(), content_type='text/html')

    def chunks(**kwargs):
        clock.advance(6)
        yield b'<h1>'
        clock.advance(4.1)
        yield b'late page</h1>'

    item.iter_content.side_effect = chunks
    calls = cold_transport(monkeypatch, clock, 10, [(EVENT, item, 0)])
    with pytest.raises(media.MediaDeferred) as caught:
        media.fetch_detail_page(detail_claim(), deadline=28, clock=clock)
    assert caught.value.reason == 'deadline' and caught.value.attempted is True
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 11)]


def test_page_redirects_share_one_ten_second_network_cap(monkeypatch):
    clock = Clock()
    redirected = EVENT + '?continued=1'
    calls = cold_transport(monkeypatch, clock, 1, [
        (EVENT, response(302, Location=redirected), 6),
        (redirected, response(body=PAGE.encode(), content_type='text/html'), 5),
    ])
    with pytest.raises(media.MediaDeferred) as caught:
        media.fetch_detail_page(detail_claim(), deadline=28, clock=clock)
    assert caught.value.reason == 'deadline' and caught.value.attempted is True
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 2), (redirected, 8)]
    assert clock() == 13


def test_other_collectors_keep_the_default_eighteen_second_network_cap(monkeypatch):
    clock = Clock()
    item = response(content_type='text/html')

    def chunks(**kwargs):
        for seconds, body in [(6, b'<p>'), (6, b'public calendar'), (5, b'</p>')]:
            clock.advance(seconds)
            yield body

    item.iter_content.side_effect = chunks
    calls = cold_transport(monkeypatch, clock, 10, [(EVENT, item, 0)])
    assert publisher.fetch_publisher(EVENT, 'text/html', respect_robots=True,
                                     deadline_at=60) == '<p>public calendar</p>'
    assert calls == [('https://' + HOST + '/robots.txt', 0), (EVENT, 11)]
    assert clock() == 28


@pytest.mark.parametrize('budget', [0, -1, 19, float('nan'), float('inf'), True, None])
def test_invalid_network_budget_is_rejected_before_publisher_work(monkeypatch, budget):
    clock = Clock()
    calls = cold_transport(monkeypatch, clock, 10, [])
    with pytest.raises(publisher.PreviewError, match='^invalid_source_network_budget$'):
        publisher.fetch_publisher(EVENT, 'text/html', respect_robots=True,
                                  deadline_at=60, network_budget_seconds=budget)
    assert calls == []
