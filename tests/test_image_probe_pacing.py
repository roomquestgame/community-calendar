"""Real publisher pacing stays inside the unchanged worker/probe budgets."""
from unittest.mock import MagicMock

import pytest

from roomquest import event_media as media
from roomquest import media_worker as worker
from roomquest import preview_worker as publisher
from roomquest.publisher_pacing import observe_crawl_delay
from test_media_demand import Database, TICKET


HOST = 'calendar.example.org'
EVENT = 'https://' + HOST + '/event/workshop'
PHOTO = 'https://' + HOST + '/uploads/workshop.jpg'
TITLE = 'Community workshop'
JPEG = b'\xff\xd8\xff\xe0jpeg'
PAGE = ('<h1>' + TITLE + '</h1><div class="tribe-events-event-image">'
        '<img src="' + PHOTO + '" width="1200" height="800"></div>')


def detail_claim():
    return {'media_key': 'detail:pacing', 'lease_id': 'leased-pacing',
            'source_key': 'approved-native-source', 'event_url': EVENT,
            'title': TITLE, 'candidate_url': None, 'candidate_only': False,
            'extraction_url': EVENT, 'event_detail_image_version': 1}


class Clock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds


def response(status=200, body=JPEG, content_type='image/jpeg', **headers):
    item = MagicMock(status_code=status, encoding='utf-8')
    item.headers = {'Content-Type': content_type, **headers}
    item.iter_content.side_effect = lambda *args, **kwargs: iter([body])
    item.__enter__.return_value = item
    return item


@pytest.fixture(autouse=True)
def no_live_requests(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('No publisher network calls in pacing fixtures')
    monkeypatch.setattr('requests.sessions.Session.request', forbidden)
    monkeypatch.setattr('socket.getaddrinfo', forbidden)
    monkeypatch.setenv('VERCEL_ENV', 'production')


def transport(monkeypatch, clock, delay, replies, *, next_at=None, robots_seconds=0):
    """Fake only transport/policy lookup; exercise the real shared pace function."""
    real_pace = publisher.pace_publisher
    monkeypatch.setattr(publisher, 'monotonic', clock)
    monkeypatch.setattr(media, 'monotonic', clock)
    monkeypatch.setattr(publisher, 'sleep', clock.advance)
    monkeypatch.setattr(publisher, '_publisher_next', {} if next_at is None else {HOST: next_at})
    monkeypatch.setattr(publisher, '_publisher_retry_after', {})
    monkeypatch.setattr(publisher, '_robots_delays', {HOST: delay})
    monkeypatch.setattr(publisher, 'pace_publisher', real_pace)
    monkeypatch.setattr(media, 'pace_publisher', real_pace)

    def permitted(*args, **kwargs):
        # A cached permission result with its advertised delay. No real robots
        # fetch occurs; its elapsed admission work is controlled separately.
        clock.advance(robots_seconds)
        observe_crawl_delay(delay)
        return True

    monkeypatch.setattr(publisher, 'robots_allowed', permitted)
    monkeypatch.setattr(media, 'robots_allowed', permitted)
    monkeypatch.setattr(publisher, 'validate_public_dns', lambda host: None)
    monkeypatch.setattr(media, 'validate_public_dns', lambda host: None)
    monkeypatch.setattr(publisher, 'activity_before_request', lambda *args, **kwargs: None)
    pending = iter(replies)
    calls = []

    def get(url, **kwargs):
        expected, item, seconds = next(pending)
        assert url == expected
        calls.append((url, clock(), kwargs))
        clock.advance(seconds)
        return item

    session = MagicMock()
    session.get.side_effect = get
    session.__enter__.return_value = session
    monkeypatch.setattr(media.requests, 'Session', lambda: session)
    return calls


@pytest.mark.parametrize('delay', [10, 15, 27])
def test_same_host_wait_over_eight_seconds_fits_existing_worker_budget(monkeypatch, delay):
    clock = Clock()
    calls = transport(monkeypatch, clock, delay, [
        (EVENT, response(body=PAGE.encode(), content_type='text/html'), 1),
        (PHOTO, response(), 7),
    ])
    database = Database(count=0, concurrency=1)
    database.pending = [detail_claim()]
    stats = worker.collect_media(TICKET, database=database, clock=clock)

    assert stats['ready'] == 1 and stats['errors'] == 0
    assert [(url, at) for url, at, _ in calls] == [(EVENT, 0), (PHOTO, delay)]
    assert clock() == delay + 7
    # Admission reserves once. A second reservation would delay or reject the
    # image and move this next publisher slot beyond exactly two crawl delays.
    assert publisher._publisher_next[HOST] == 2 * delay
    assert clock() + worker.RESULT_TIMEOUT + 1 < worker.RUN_SECONDS
    submitted = [(payload, timeout) for action, payload, timeout in database.calls if action == 'submit']
    assert len(submitted) == 1
    assert submitted[0][0]['image_url'] == PHOTO
    assert submitted[0][0]['evidence_url'] == EVENT
    assert submitted[0][1] == worker.RESULT_TIMEOUT


def test_wait_that_cannot_fit_defers_without_refunding_completed_page_get(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 30, [
        (EVENT, response(body=PAGE.encode(), content_type='text/html'), 1),
    ])
    database = Database(count=0, concurrency=1)
    database.pending = [detail_claim()]
    stats = worker.collect_media(TICKET, database=database, clock=clock)

    assert stats['deferred'] == 1 and stats['errors'] == 0
    assert [url for url, _, _ in calls] == [EVENT]
    deferred = [payload for action, payload, _ in database.calls if action == 'defer']
    assert len(deferred) == 1
    assert deferred[0]['reason'] == 'host_busy'
    assert deferred[0]['attempted'] is True
    assert deferred[0]['retry_after_seconds'] >= 30
    assert clock() == 1


def test_pre_page_pacing_deferral_has_no_publisher_attempt(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [], next_at=50)
    with pytest.raises(media.MediaDeferred) as caught:
        media.resolve_photo(detail_claim(), clock=clock, deadline=36, strict_deadline=True)
    assert caught.value.reason == 'host_busy'
    assert caught.value.attempted is False
    assert calls == []


def test_initial_robots_work_and_wait_leave_a_full_image_probe(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [(PHOTO, response(), 7)],
                      next_at=10, robots_seconds=3)
    assert media.probe_image(PHOTO, clock=clock, deadline=20, respect_robots=True,
                             initial_pacing=True) == (PHOTO, 'image/jpeg')
    assert calls[0][1] == 10
    assert clock() == 17


def test_initial_robots_work_cannot_consume_reserved_probe_time(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [], robots_seconds=13)
    with pytest.raises(media.MediaDeferred) as caught:
        media.probe_image(PHOTO, clock=clock, deadline=20, respect_robots=True, initial_pacing=True)
    assert caught.value.reason == 'deadline'
    assert caught.value.attempted is False
    assert calls == []


def test_redirect_pacing_cannot_restart_the_eight_second_image_clock(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [
        (PHOTO, response(302, Location='/uploads/final.jpg'), 6),
    ], next_at=10)
    with pytest.raises(media.MediaDeferred) as caught:
        media.probe_image(PHOTO, clock=clock, deadline=36, respect_robots=True, initial_pacing=True)
    assert caught.value.reason == 'host_busy'
    assert caught.value.attempted is True
    assert [(url, at) for url, at, _ in calls] == [(PHOTO, 10)]
    assert clock() == 16
    assert publisher._publisher_next[HOST] == 20


def test_network_still_has_eight_seconds_after_initial_admission(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [(PHOTO, response(), 8.1)], next_at=10)
    with pytest.raises(media.MediaDeferred) as caught:
        media.probe_image(PHOTO, clock=clock, deadline=36, respect_robots=True, initial_pacing=True)
    assert caught.value.reason == 'deadline'
    assert caught.value.attempted is True
    assert calls[0][1] == 10


def test_post_extraction_deadline_keeps_completed_page_attempt(monkeypatch):
    clock = Clock()

    def fetch(url):
        assert url == EVENT
        clock.advance(23)
        return PAGE

    probe = MagicMock()
    with pytest.raises(media.MediaDeferred) as caught:
        media.resolve_photo(detail_claim(), fetcher=fetch, probe=probe,
                            clock=clock, deadline=30, strict_deadline=True)
    assert caught.value.reason == 'deadline'
    assert caught.value.attempted is True
    probe.assert_not_called()


def test_call_without_enclosing_deadline_retains_legacy_eight_second_budget(monkeypatch):
    clock = Clock()
    calls = transport(monkeypatch, clock, 10, [], next_at=10)
    with pytest.raises(media.MediaDeferred) as caught:
        media.probe_image(PHOTO, clock=clock, respect_robots=True, initial_pacing=True)
    assert caught.value.reason == 'host_busy'
    assert caught.value.attempted is False
    assert calls == []
