"""Fresh instances resume the authenticated publisher policy and its wait."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
import pytest

from roomquest import preview_worker as worker
from roomquest import publisher_robots_checkpoint as robots
from roomquest import registered_html_checkpoint as capture
from roomquest.publisher_pacing import capture_publisher_pacing
from test_bibliocommons_capture import URL, body, source

POLICY = b'User-agent: *\n\n  Crawl-delay: 120\n  Disallow: /private/\n  Allow: /*\n'


def test_cold_instances_progress_without_renewing_policy_age_or_shortening_wait(monkeypatch):
    clock = SimpleNamespace(seconds=0)
    start = datetime.now(timezone.utc)
    for field in ('_robots_cache', '_robots_delays', '_publisher_next', '_publisher_retry_after'):
        monkeypatch.setattr(worker, field, type(getattr(worker, field))())
    def cold():
        for field in ('_robots_cache', '_robots_delays', '_publisher_next', '_publisher_retry_after'):
            getattr(worker, field).clear()
    monkeypatch.setenv('ROOMQUEST_COLLECTOR_TOKEN', 'test-only-biblio-key'.ljust(64, 'x'))
    monkeypatch.setattr(worker, 'monotonic', lambda: clock.seconds)
    monkeypatch.setattr(worker, '_robots_utc_now', lambda: start + timedelta(seconds=clock.seconds))
    monkeypatch.setattr(worker, 'sleep', lambda _: pytest.fail('worker must yield, not sleep120s'))
    monkeypatch.setattr(worker, 'validate_public_dns', lambda _: None)
    calls = []
    def open_robots(request, timeout):
        calls.append(('robots', clock.seconds, request.full_url))
        reply = MagicMock(status=200, headers={})
        reply.__enter__.return_value = reply
        reply.read.return_value = POLICY
        return reply
    monkeypatch.setattr(worker, 'build_opener', lambda *_: SimpleNamespace(open=open_robots))
    session = MagicMock()
    session.__enter__.return_value = session
    def get(url, **kwargs):
        calls.append(('calendar', clock.seconds, url))
        payload = body('full-listing' if url == URL else 'full-page2')
        reply = MagicMock(status_code=200, headers={'Content-Type':'text/html; charset=utf-8'}, encoding='utf-8')
        reply.iter_content.return_value = [payload.encode()]
        return reply
    session.get.side_effect = get
    monkeypatch.setattr(worker.requests, 'Session', lambda: session)
    saved = {'revision':0, 'checkpoint':None}
    def rpc(method, args, **kwargs):
        if method == 'community_collector_read_fetch_checkpoint':
            return deepcopy(saved)
        assert method == 'community_collector_write_fetch_checkpoint'
        assert args['p_expected_revision'] == saved['revision']
        assert args['p_publisher_crawl_delay_seconds'] == 120
        saved.update(revision=saved['revision']+1, checkpoint=deepcopy(args['p_checkpoint']))
        return {'checkpoint_saved':True, 'revision':saved['revision']}
    def run():
        def fetch(url, accept):
            return worker.fetch_publisher(url, accept, respect_robots=True,
                allowed_hosts=('yumalibrary.bibliocommons.com',), deadline_at=clock.seconds+35)
        with capture_publisher_pacing() as pacing:
            return capture.collect_and_save(source(), fetch, rpc, pacing,
                category='registration', ticket='fixture-ticket', deadline_at=None)
    first = run()
    assert first['checkpoint']['cursor'] == 0 and not first['complete']
    receipt = first['checkpoint'][robots.FIELD]
    assert receipt['expires_at'] == (start+timedelta(seconds=300)).isoformat()
    assert receipt['not_before'] == (start+timedelta(seconds=120)).isoformat()
    assert calls == [('robots', 0, 'https://yumalibrary.bibliocommons.com/robots.txt')]
    cold()
    clock.seconds = 60
    early = run()
    assert early['checkpoint']['cursor'] == 0
    assert early['checkpoint'][robots.FIELD]['not_before'] == receipt['not_before']
    assert len(calls) == 1
    cold()
    clock.seconds = 120
    second = run()
    assert second['checkpoint']['cursor'] == 1
    assert second['checkpoint'][robots.FIELD]['expires_at'] == receipt['expires_at']
    assert calls[-1] == ('calendar', 120, URL)
    cold()
    clock.seconds = 240
    third = run()
    assert third['checkpoint']['cursor'] == 2
    assert third['checkpoint'][robots.FIELD]['expires_at'] == receipt['expires_at']
    assert calls[-1] == ('calendar', 240, URL+'?page=2')
    assert [c[0] for c in calls] == ['robots','calendar','calendar']
    # Expiry is original publisher fetch+300, never claim+300. An expired
    # receipt forces ordinary robots refresh and another full120s wait.
    cold()
    clock.seconds = 361
    fourth = run()
    assert fourth['checkpoint']['cursor'] == 2
    assert calls[-1] == ('robots',361,'https://yumalibrary.bibliocommons.com/robots.txt')
    assert fourth['checkpoint'][robots.FIELD]['not_before'] == (start+timedelta(seconds=481)).isoformat()


@pytest.mark.parametrize('change', [
    {'feed_url': URL+'?page=2'}, {'feed_url':'http://yumalibrary.bibliocommons.com/v2/events'},
    {'feed_url':'https://yumalibrary.bibliocommons.com.evil.example/v2/events'},
    {'source_key':'another_source'}, {'registered_html_checkpoint_version':True},
    {'kind':'json'}, {'platform_adapter':'json'},
])
def test_biblio_receipts_are_not_admitted_for_foreign_context(change):
    assert robots.profile(dict(source(), **change)) is None


def test_biblio_signature_age_and_source_binding_remain_required():
    import base64
    now = datetime.now(timezone.utc)
    secret = 'fixture-only-signing-key'.ljust(64, 'x')
    evidence = robots.response_evidence('yumalibrary.bibliocommons.com', POLICY, 200, now=now)
    receipt = robots.seal(source(), evidence, secret=secret, now=now,
        not_before=now+timedelta(seconds=120), retry_after_until=None)
    assert robots.restore(source(), receipt, secret=secret, now=now)['raw'] == POLICY
    forged = dict(receipt, body_b64=base64.b64encode(b'User-agent: *\nAllow: /').decode())
    assert robots.restore(source(), forged, secret=secret, now=now) is None
    assert robots.restore(source(), receipt, secret=secret, now=now+timedelta(seconds=300)) is None
    assert robots.restore(dict(source(), source_key='another_source'), receipt, secret=secret, now=now) is None
