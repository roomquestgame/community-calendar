"""Shared usage admission without live Tavily searches, model calls, or keys."""
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import Mock

import pytest

from roomquest import feedzilla_resources as resources
from roomquest import venue_research
from roomquest.things_to_do_search import run_search

NOW = datetime(2026, 11, 28, 17, 30, tzinfo=timezone.utc)
REFRESH = "398adf59-2255-4351-8972-8f507a10b305"


def freeze(monkeypatch, at=NOW):
    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return at if tz else at.replace(tzinfo=None)
    monkeypatch.setattr(resources, "datetime", FixedDateTime)


def usage(**patch):
    return {"account": {"current_plan": "researcher", "plan_usage": 88,
            "plan_limit": 1000, "paygo_usage": 0, "paygo_limit": None, **patch}}


def cached(key="fixture-key", at=NOW, **account_patch):
    a = usage(**account_patch)
    return {"status": "cached", "key_fingerprint": resources._tavily_key_fingerprint(key),
            "usage": a, "observation": {"observed_at": at.isoformat(),
             "observed_period": at.strftime("%Y-%m"), "observed_used": a["account"]["plan_usage"],
             "observed_limit": a["account"]["plan_limit"]}}


def test_cached_account_read_is_reused_without_refreshing_its_timestamp(monkeypatch):
    freeze(monkeypatch)
    hit = cached(at=NOW-timedelta(seconds=24))
    get = Mock()
    monkeypatch.setattr(resources.requests, "get", get)
    def database(action, payload):
        if action == "tavily_preflight":
            return hit
        assert action == "reserve"
        assert payload["observed_at"] == hit["observation"]["observed_at"]
        assert payload["observed_used"] == 88
        return {"reserved": True, "reservation_id": REFRESH}
    db = Mock(side_effect=database)
    resources.search_reservation("fixture-key", "venue_address", database=db)
    resources.search_reservation("fixture-key", "things_to_do", database=db)
    get.assert_not_called()
    assert [c.args[1]["capability"] for c in db.call_args_list if c.args[0] == "reserve"] == [
        "venue_address", "things_to_do"]


@pytest.mark.parametrize("age", [60, 61, -6])
def test_expired_or_future_cache_never_becomes_a_fresh_observation(age, monkeypatch):
    freeze(monkeypatch)
    db = Mock(return_value=cached(at=NOW-timedelta(seconds=age)))
    get = Mock()
    monkeypatch.setattr(resources.requests, "get", get)
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("fixture-key", "venue_address", database=db)
    assert [c.args[0] for c in db.call_args_list] == ["tavily_preflight"]
    get.assert_not_called()


def test_fresh_seconds_cannot_carry_a_snapshot_across_utc_month_rollover(monkeypatch):
    current = datetime(2026, 12, 1, 0, 0, 10, tzinfo=timezone.utc)
    freeze(monkeypatch, current)
    db = Mock(return_value=cached(at=current-timedelta(seconds=20)))
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("fixture-key", "venue_address", database=db)
    assert db.call_count == 1


def test_rotated_key_never_inherits_another_keys_account_confirmation(monkeypatch):
    freeze(monkeypatch)
    hit = cached()
    db = Mock(return_value=hit)
    get = Mock()
    monkeypatch.setattr(resources.requests, "get", get)
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("rotated-fixture-key", "venue_address", database=db)
    supplied = resources.TavilySnapshot(hit["key_fingerprint"], hit["usage"], hit["observation"])
    db.reset_mock()
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("rotated-fixture-key", "things_to_do", snapshot=supplied, database=db)
    db.assert_not_called()
    get.assert_not_called()


def test_a_free_snapshot_with_altered_usage_or_paid_account_is_rejected(monkeypatch):
    freeze(monkeypatch)
    for patch in ({"paygo_usage": 1}, {"paygo_limit": 1}, {"current_plan": "bootstrap"}):
        db = Mock(return_value=cached(**patch))
        with pytest.raises(resources.ResourceDeferred):
            resources.search_reservation("fixture-key", "venue_address", database=db)
        assert db.call_count == 1
    hit = cached()
    hit["observation"]["observed_used"] = 0
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("fixture-key", "venue_address", database=Mock(return_value=hit))


def test_refresh_receipt_preserves_account_total_and_original_timestamp(monkeypatch):
    freeze(monkeypatch)
    get = Mock(return_value=usage(plan_usage=999))
    monkeypatch.setattr(resources, "read_json", get)
    received = []
    def database(action, payload):
        received.append((action, payload))
        if action == "tavily_preflight":
            return {"status": "refresh", "refresh_id": REFRESH}
        if action == "tavily_observe":
            assert set(payload["account"]) == {"current_plan", "plan_usage", "plan_limit", "paygo_usage", "paygo_limit"}
            return {**cached(plan_usage=999), "recorded": True}
        return {"reserved": True, "reservation_id": REFRESH}
    resources.search_reservation("fixture-key", "venue_address", database=database)
    assert [kind for kind, _ in received] == ["tavily_preflight", "tavily_observe", "reserve"]
    assert received[-1][1]["observed_used"] == 999
    assert received[-1][1]["observed_at"] == received[1][1]["observed_at"]
    get.assert_called_once()


def test_429_sets_shared_cooldown_then_all_callers_defer_without_get_or_search(monkeypatch, capsys):
    freeze(monkeypatch)
    class RateLimited:
        status_code = 429
        headers = {"Retry-After": "900"}
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def iter_content(self, _): raise AssertionError("provider error body must not be read")
    get = Mock(return_value=RateLimited())
    post = Mock()
    monkeypatch.setattr(resources.requests, "get", get)
    monkeypatch.setattr(venue_research, "bounded_json", post)
    cooldown = False
    calls = []
    def database(action, payload):
        nonlocal cooldown
        calls.append((action, payload))
        if action == "tavily_preflight":
            return ({"status": "deferred", "reason": "resource_unavailable"} if cooldown
                    else {"status": "refresh", "refresh_id": REFRESH})
        if action == "tavily_observe":
            assert payload["outcome"] == "rate_limited"
            assert payload["retry_after_seconds"] == 900
            cooldown = True
            return {"recorded": True}
        raise AssertionError("no search reservation during cooldown")
    for key in ("fixture-key", "fixture-key", "rotated-fixture-key"):
        with pytest.raises(resources.ResourceDeferred):
            venue_research.search_urls("Fixture", ["venue.example"], api_key=key,
                                      deadline_at=30, clock=lambda: 0, resource_database=database)
    crawler = run_search(key="another-fixture-key", job={"id": "q", "query": "parks"},
                         database=Mock(return_value={}), resource_database=database)
    assert crawler == {"status": "resource_deferred", "reason": "resource_unavailable"}
    assert [kind for kind, _ in calls].count("tavily_observe") == 1
    get.assert_called_once()
    post.assert_not_called()
    output = capsys.readouterr().out
    assert '"http_status":429' in output
    assert "fixture-key" not in output and "Retry-After" not in output


@pytest.mark.parametrize("value,expected", [("900", 900), ("0", 0), (None, 600),
    ("unknown", 600), ("-1", 600), ("999999999999999999999999", 600),
    (format_datetime(NOW+timedelta(seconds=1234), usegmt=True), 1234)])
def test_retry_after_parsing_preserves_valid_seconds_and_http_dates(value, expected):
    assert resources._retry_after_seconds(value, now=NOW) == expected


@pytest.mark.parametrize("receipt", [None, {}, {"status": "refresh", "refresh_id": "bad"},
    {"status": "deferred", "reason": "resource_busy"}])
def test_no_refresh_without_atomic_database_admission(receipt, monkeypatch):
    get = Mock()
    monkeypatch.setattr(resources.requests, "get", get)
    with pytest.raises(resources.ResourceDeferred):
        resources.tavily_snapshot("fixture-key", database=Mock(return_value=receipt))
    get.assert_not_called()


def test_failed_snapshot_receipt_never_reserves_or_repeats_get(monkeypatch):
    freeze(monkeypatch)
    get = Mock(return_value=usage())
    monkeypatch.setattr(resources, "read_json", get)
    db = Mock(side_effect=[{"status": "refresh", "refresh_id": REFRESH}, OSError("fixture-secret")])
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("fixture-key", "venue_address", database=db)
    assert [c.args[0] for c in db.call_args_list] == ["tavily_preflight", "tavily_observe"]
    get.assert_called_once()


def test_network_failure_finishes_refresh_as_unavailable_without_paid_reservation(monkeypatch):
    get = Mock(side_effect=resources.requests.Timeout("fixture-secret"))
    monkeypatch.setattr(resources.requests, "get", get)
    db = Mock(side_effect=[{"status": "refresh", "refresh_id": REFRESH}, {"recorded": True}])
    with pytest.raises(resources.ResourceDeferred):
        resources.search_reservation("fixture-key", "venue_address", database=db)
    assert db.call_args.args[1]["outcome"] == "unavailable"
    assert [c.args[0] for c in db.call_args_list] == ["tavily_preflight", "tavily_observe"]
    get.assert_called_once()
