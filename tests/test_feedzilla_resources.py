"""No live credits: shared admission, charging, and consumer failure boundaries."""
from decimal import Decimal
from datetime import datetime
import io
import json
from time import monotonic
from unittest.mock import Mock

import pytest

from roomquest import feedzilla_resources as resources
from roomquest import rover, venue_research
from roomquest.things_to_do_search import run_search

RESERVATION = "398adf59-2255-4351-8972-8f507a10b305"
MODEL = "google/gemini-2.5-flash-lite"
PRICING = {"input": "0.0000001", "output": "0.0000004",
           "input_cache_read": "0.00000001",
           "service_tiers": {"priority": {"input": "0.00000018", "output": "0.00000072"}}}
CATALOG = {"data": [{"id": MODEL, "pricing": PRICING}]}


def account(**patch):
    return {"key": {"usage": 1, "limit": 1000}, "account": {
        "current_plan": "Researcher", "plan_usage": 250, "plan_limit": 1000,
        "paygo_usage": 0, "paygo_limit": None, **patch}}


def model_answer(**patch):
    return {"id": "gen_fixture", "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "{}"}],
            "usage": {"input_tokens": 1000, "output_tokens": 20}, **patch}


def snapshot(usage=None, key="secret"):
    usage = usage or account()
    return resources.TavilySnapshot(resources._tavily_key_fingerprint(key), usage,
                                    resources.tavily_observation(usage))


def usage_receipt(payload):
    a = payload["account"]
    return {"recorded": True, "status": "cached", "key_fingerprint": payload["key_fingerprint"],
            "usage": {"account": a}, "observation": {
                "observed_used": a["plan_usage"], "observed_limit": a["plan_limit"],
                "observed_at": payload["observed_at"],
                "observed_period": datetime.fromisoformat(payload["observed_at"]).strftime("%Y-%m")}}


@pytest.fixture
def transport(monkeypatch):
    calls = []
    def read(url, **kw):
        calls.append(("get", url))
        if url.endswith("/usage"):
            return account()
        if url.endswith("/models"):
            assert not kw.get("api_key")
            return CATALOG
        if url.endswith("/credits"):
            return {"balance": "4.8", "total_used": "0.2"}
        if "/generation?" in url:
            raise resources.ResourceDeferred()
        raise AssertionError("unexpected read")
    def database(action, payload):
        calls.append((action, payload))
        if action == "tavily_preflight":
            return {"status": "refresh", "refresh_id": RESERVATION}
        if action == "tavily_observe" and payload["outcome"] == "observed":
            return usage_receipt(payload)
        return {"reserved": True, "reservation_id": RESERVATION, "recorded": True}
    monkeypatch.setattr(resources, "read_json", read)
    monkeypatch.setattr(resources, "resource_database", database)
    return calls


@pytest.mark.parametrize("patch", [
    {"plan_usage": None}, {"plan_usage": float("nan")}, {"plan_usage": True},
    {"plan_limit": 1001}, {"plan_limit": 0}, {"paygo_limit": 1},
    {"paygo_usage": 1}, {"current_plan": "paid"}, {"paygo_limit": "missing"},
])
def test_unknown_or_paid_tavily_usage_stops_before_reservation(patch, monkeypatch):
    database = Mock(side_effect=[{"status": "refresh", "refresh_id": RESERVATION}, {"recorded": True}])
    monkeypatch.setattr(resources, "read_json", Mock(return_value=account(**patch)))
    with pytest.raises(resources.ResourceDeferred, match="resource_account_unconfirmed"):
        resources.search_reservation("secret", "venue_address", database=database)
    assert [c.args[0] for c in database.call_args_list] == ["tavily_preflight", "tavily_observe"]
    assert database.call_args.args[1]["outcome"] == "account_unconfirmed"


def test_account_usage_includes_other_keys_and_full_1000_is_available(transport):
    reservation = resources.search_reservation("secret", "venue_address",
        snapshot=snapshot(account(plan_usage=999)))
    assert reservation.id == RESERVATION
    payload = transport[-1][1]
    assert payload["observed_used"] == 999  # key.usage is deliberately only 1
    assert payload["observed_limit"] == 1000
    assert payload["amount"] == 1
    with pytest.raises(resources.ResourceDeferred, match="resource_exhausted"):
        resources.search_reservation("secret", "things_to_do", snapshot=snapshot(account(plan_usage=1000)))
    assert len(transport) == 1


def test_search_reads_account_reserves_sends_once_and_records_actual(transport, monkeypatch):
    def send(endpoint, headers, payload, **kw):
        transport.append(("post", payload))
        assert endpoint == "https://api.tavily.com/search"
        assert payload["search_depth"] == "basic"
        assert payload["auto_parameters"] is False
        assert payload["include_usage"] is True
        return {"usage": {"credits": 1}, "request_id": "search-receipt",
                "results": [{"url": "https://venue.example/contact"}]}
    monkeypatch.setattr(venue_research, "bounded_json", send)
    assert venue_research.search_urls("Venue", ["venue.example"], api_key="secret",
                                      deadline_at=30, clock=lambda: 0) == ["https://venue.example/contact"]
    assert [call[0] for call in transport] == ["tavily_preflight", "get", "tavily_observe", "reserve", "post", "complete"]
    reserve, complete = transport[3][1], transport[-1][1]
    assert reserve["resource"] == "tavily" and reserve["capability"] == "venue_address"
    assert complete["actual_amount"] == 1 and complete["cost_source"] == "provider"
    assert "secret" not in json.dumps([reserve, complete])


@pytest.mark.parametrize("reason,expected", [("busy", "resource_busy"),
    ("budget_exhausted", "resource_exhausted"), ("unknown", "resource_unavailable")])
def test_denied_shared_reservation_never_sends(reason, expected, transport, monkeypatch):
    monkeypatch.setattr(resources, "tavily_snapshot", Mock(return_value=snapshot()))
    monkeypatch.setattr(resources, "resource_database", Mock(return_value={"reserved": False, "reason": reason}))
    send = Mock()
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(resources.ResourceDeferred, match=expected):
        venue_research.search_urls("Venue", ["venue.example"], api_key="secret", deadline_at=30, clock=lambda: 0)
    send.assert_not_called()


def test_search_timeout_keeps_unknown_charge_without_retry(transport, monkeypatch):
    send = Mock(side_effect=TimeoutError("secret provider content"))
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(TimeoutError):
        venue_research.search_urls("Venue", ["venue.example"], api_key="secret", deadline_at=30, clock=lambda: 0)
    send.assert_called_once()
    assert transport[-1][1]["actual_amount"] is None
    assert transport[-1][1]["outcome"] == "unknown"


def test_search_response_contract_failure_still_accounts_actual_usage(transport, monkeypatch):
    monkeypatch.setattr(venue_research, "bounded_json", Mock(return_value={"usage": {"credits": 1}, "results": None}))
    with pytest.raises(ValueError, match="search_contract"):
        venue_research.search_urls("Venue", ["venue.example"], api_key="secret", deadline_at=30, clock=lambda: 0)
    assert transport[-1][1]["actual_amount"] == 1


def test_model_reserves_live_maximum_rates_and_settles_actual_usage_before_parse(transport, monkeypatch):
    def send(*args, **kwargs):
        transport.append(("post", args[2]))
        return model_answer(stop_reason="max_tokens")
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(ValueError, match="incomplete_response"):
        venue_research.gateway_messages({}, api_key="secret", model=MODEL, system="extract",
            max_tokens=512, deadline_at=30, clock=lambda: 0, capability="venue_address")
    kinds = [item[0] for item in transport]
    assert kinds == ["get", "get", "reserve", "post", "get", "complete"]
    reserve, complete = transport[2][1], transport[-1][1]
    assert reserve["amount"] == pytest.approx(16384 * 0.00000018 + 512 * 0.00000072)
    assert reserve["observed_used"] == pytest.approx(.2)
    assert reserve["observed_limit"] == 5
    assert complete["actual_amount"] == pytest.approx(1000 * 0.0000001 + 20 * 0.0000004)
    assert complete["cost_source"] == "catalog"
    assert complete["provider_request_id"] == "gen_fixture"


def test_provider_generation_cost_overrides_catalog_estimate(transport, monkeypatch):
    read = resources.read_json
    def generation(url, **kw):
        if "/generation?" in url:
            return {"data": {"id": "gen_fixture", "model": MODEL, "is_byok": False, "total_cost": .000091}}
        return read(url, **kw)
    monkeypatch.setattr(resources, "read_json", generation)
    monkeypatch.setattr(venue_research, "bounded_json", Mock(return_value=model_answer()))
    assert venue_research.anthropic_extract({}, api_key="secret", model=MODEL, provider="vercel_gateway",
                                           deadline_at=30, clock=lambda: 0) == "{}"
    assert transport[-1][1]["actual_amount"] == .000091
    assert transport[-1][1]["cost_source"] == "provider"


@pytest.mark.parametrize("usage", [None, {}, {"input_tokens": 0, "output_tokens": 0},
    {"input_tokens": True, "output_tokens": 2}, {"input_tokens": 100, "output_tokens": -1}])
def test_missing_or_malformed_model_usage_never_becomes_free(usage, transport, monkeypatch):
    monkeypatch.setattr(venue_research, "bounded_json", Mock(return_value=model_answer(usage=usage)))
    venue_research.gateway_messages({}, api_key="secret", model=MODEL, system="extract", max_tokens=128,
                                    deadline_at=1, clock=lambda: -10)
    assert transport[-1][1]["actual_amount"] is None
    assert transport[-1][1]["cost_source"] == "upper_bound"


@pytest.mark.parametrize("credits", [None, {}, {"balance": "NaN", "total_used": "0"},
    {"balance": True, "total_used": "0"}, {"balance": "4", "total_used": None}])
def test_unknown_gateway_balance_cannot_authorize_spend(credits):
    with pytest.raises(resources.ResourceDeferred, match="resource_account_unconfirmed"):
        resources.gateway_observation(credits)


def test_preflight_failure_never_reaches_inference(transport, monkeypatch):
    monkeypatch.setattr(resources, "read_json", Mock(side_effect=resources.ResourceDeferred()))
    send = Mock()
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(resources.ResourceDeferred):
        venue_research.gateway_messages({}, api_key="secret", model=MODEL, system="extract", max_tokens=128,
                                        deadline_at=30, clock=lambda: 0)
    assert transport == []
    send.assert_not_called()


def test_empty_gateway_balance_defers_without_waiting_for_calendar_reset(transport, monkeypatch):
    read = resources.read_json
    def balance(url, **kw):
        if url.endswith("/credits"):
            return {"balance": "0", "total_used": "5"}
        return read(url, **kw)
    monkeypatch.setattr(resources, "read_json", balance)
    send = Mock()
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(resources.ResourceDeferred, match="resource_unavailable"):
        venue_research.gateway_messages({}, api_key="secret", model=MODEL, system="extract", max_tokens=128,
                                        deadline_at=30, clock=lambda: 0)
    assert not any(action == "reserve" for action, _ in transport)
    send.assert_not_called()


def test_provider_read_never_redirects_credentials_and_rejects_oversized_body(monkeypatch):
    class Response:
        status_code = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def iter_content(self, size): yield b"x" * 9
    get = Mock(return_value=Response())
    monkeypatch.setattr(resources.requests, "get", get)
    with pytest.raises(resources.ResourceDeferred):
        resources.read_json("https://api.tavily.com/usage", api_key="secret", max_body=8)
    assert get.call_args.kwargs["allow_redirects"] is False
    assert get.call_args.kwargs["stream"] is True
    assert get.call_args.kwargs["headers"] == {"Authorization": "Bearer secret"}
    get.reset_mock()
    with pytest.raises(resources.ResourceDeferred):
        resources.read_json("https://other.example/usage", api_key="secret")
    get.assert_not_called()


def test_expiry_after_reservation_returns_capacity_without_inference(transport, monkeypatch):
    expired = [False]
    database = resources.resource_database
    def reserve_then_expire(action, payload):
        result = database(action, payload)
        if action == "reserve":
            expired[0] = True
        return result
    monkeypatch.setattr(resources, "resource_database", reserve_then_expire)
    send = Mock()
    monkeypatch.setattr(venue_research, "bounded_json", send)
    with pytest.raises(resources.ResourceDeferred):
        venue_research.gateway_messages({}, api_key="secret", model=MODEL, system="extract", max_tokens=128,
            deadline_at=30, clock=lambda: 30 if expired[0] else 0)
    send.assert_not_called()
    assert transport[-1][1]["actual_amount"] == 0
    assert transport[-1][1]["outcome"] == "failed"


def test_rover_uses_shared_ai_budget_without_tavily_or_wider_task_rights(transport, monkeypatch):
    monkeypatch.setattr(venue_research, "bounded_json", Mock(return_value=model_answer()))
    rover.model_completion({"model": MODEL, "model_key": "secret"}, RESERVATION,
                           rover.MODEL_SYSTEM, {"venue": "Fixture", "links": []}, monotonic() + 20)
    assert transport[2][1]["resource"] == "ai_gateway"
    assert transport[2][1]["capability"] == "rover"
    assert all("tavily" not in url for action, url in transport if action == "get")
    transport.clear()
    with pytest.raises(ValueError):
        rover.model_completion({"model": MODEL, "model_key": "secret"}, "not-a-permit",
                               rover.MODEL_SYSTEM, {}, monotonic() + 20)
    assert transport == []


def test_resource_pressure_requeues_venue_instead_of_needs_review(monkeypatch):
    scope = {"permit_id": RESERVATION, "venue": "Wave Hill", "locality": "Bronx",
             "region": "NY", "country": "US", "hosts": ["www.nyc.gov"]}
    identity = {"venue_key": "fixture", "lease_id": "lease"}
    claim = {**identity, "venue_name": "Wave Hill", "research_permit": scope}
    config = {"model": MODEL, "model_key": "secret", "search_key": "secret", "provider": "vercel_gateway"}
    monkeypatch.setattr(venue_research, "research", Mock(side_effect=resources.ResourceDeferred("resource_busy")))
    database = Mock(return_value={"deferred": True})
    assert venue_research.handle_claim(database, claim, identity, config,
        fetch=Mock(), deadline=30, clock=lambda: 0) == "deferred"
    database.assert_called_once_with("research_retry", {**identity, "permit_id": RESERVATION, "detail": "resource_busy"})


@pytest.mark.parametrize("reason", sorted(resources.REASONS))
def test_ticket_worker_returns_200_and_finishes_on_resource_pressure(reason, monkeypatch):
    """Exercise the real HTTP route, ticket runner, batch, and research handler."""
    from types import SimpleNamespace
    from api import geocode
    from roomquest import venue_resolver
    ticket = "57f7ca57-46a6-4ada-93e2-87c757924c02"
    completion = "8fcfd992-3f7d-47aa-a5b1-a0a54ed4114f"
    scope = {"permit_id": RESERVATION, "venue": "Wave Hill", "locality": "Bronx",
             "region": "NY", "country": "US", "hosts": ["www.nyc.gov"]}
    identity = {"venue_key": "fixture", "lease_id": "lease"}
    claim = {**identity, "venue_name": "Wave Hill", "research_permit": scope}
    for key, value in {"FORWARD_GEOCODER_ENABLED": "true", "VERCEL_ENV": "production",
                       "VENUE_RESEARCH_ENABLED": "true", "VENUE_RESEARCH_MODEL_PROVIDER": "vercel_gateway",
                       "VENUE_RESEARCH_MODEL": MODEL, "VENUE_RESEARCH_TAVILY_API_KEY": "fixture-search"}.items():
        monkeypatch.setenv(key, value)
    calls = []
    def database(action, payload):
        calls.append((action, payload))
        if action == "trigger_claim":
            return {"claims": [claim], "completion_id": completion}
        if action == "research_retry":
            return {"deferred": True}
        if action == "trigger_finish":
            return {"recorded": True}
        raise AssertionError("resource pressure must not fail or submit venue evidence")
    monkeypatch.setattr(venue_resolver, "rpc", database)
    admission = Mock(side_effect=resources.ResourceDeferred(reason))
    monkeypatch.setattr(resources, "search_reservation", admission)
    provider = Mock()
    fetch = Mock()
    monkeypatch.setattr(venue_research, "bounded_json", provider)
    monkeypatch.setattr(venue_resolver, "fetch_page", fetch)
    raw = json.dumps({"ticket": ticket}).encode()
    request = SimpleNamespace(headers={"Content-Length": str(len(raw)),
                                       "x-vercel-oidc-token": "fixture-request-token"},
                              rfile=io.BytesIO(raw), reply=Mock())
    geocode.handler.invoke_venue_research(request)
    request.reply.assert_called_once_with(200, {"claimed": 1, "resolved": 0,
        "review": 0, "errors": 0, "research_deferred": 1})
    assert calls == [
        ("trigger_claim", {"ticket": ticket, "research_model": MODEL}),
        ("research_retry", {**identity, "permit_id": RESERVATION, "detail": reason}),
        ("trigger_finish", {"ticket": ticket, "completion_id": completion}),
    ]
    admission.assert_called_once()
    provider.assert_not_called()
    fetch.assert_not_called()


@pytest.mark.parametrize("error", [
    resources.requests.ConnectionError("secret transport detail"),
    OSError("secret socket detail"), ValueError("secret invalid response"),
])
def test_directory_failure_is_transient_without_paid_fallback(error, monkeypatch):
    from roomquest import venue_resolver, nyc_official_venue
    from roomquest.preview_worker import PreviewError
    # Include the real transport's fixed PreviewError as well as the fallback
    # exception classes; none are evidence that a venue address is absent.
    for failure in (error, PreviewError("source_network_error")):
        monkeypatch.setenv("FORWARD_GEOCODER_ENABLED", "true")
        monkeypatch.setenv("VERCEL_ENV", "production")
        monkeypatch.setattr(venue_research, "configured", lambda **_: {"model": MODEL})
        monkeypatch.setattr(nyc_official_venue, "resolve_official", Mock(side_effect=failure))
        defer = Mock(side_effect=AssertionError("directory failure must not initiate paid research"))
        monkeypatch.setattr(venue_research, "defer_miss", defer)
        database = Mock(return_value={"recorded": True})
        identity = {"venue_key": "fixture", "lease_id": "lease"}
        claim = {**identity, "venue_name": "Venue", "research_eligible": True,
                 "research_scope": {"scope_version": nyc_official_venue.VERSION}}
        result = venue_resolver.run_batch(database=database, clock=lambda: 0,
                                          deadline_seconds=28, trigger_claims=[claim])
        assert result == {"claimed": 1, "resolved": 0, "review": 0, "errors": 1}
        database.assert_called_once_with("fail", {**identity, "reason": "page_unavailable",
                                                  "detail": "directory_unavailable"})
        defer.assert_not_called()


@pytest.mark.parametrize("endpoint,stage,status,body,expected", [
    ("https://api.tavily.com/usage", "tavily_usage", 429, b"SECRET", "http_error"),
    ("https://ai-gateway.vercel.sh/v1/credits", "gateway_credits", 401, b"SECRET", "http_error"),
    ("https://ai-gateway.vercel.sh/v1/models", "gateway_catalog", 200, b"SECRET not JSON", "invalid_json"),
    ("https://api.tavily.com/usage", "tavily_usage", 200, b"[]", "invalid_schema"),
])
def test_preflight_diagnostics_expose_only_endpoint_kind_code_and_status(endpoint, stage, status, body,
                                                                        expected, monkeypatch, capsys):
    class Response:
        status_code = status
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def iter_content(self, size): yield body
    monkeypatch.setattr(resources.requests, "get", Mock(return_value=Response()))
    with pytest.raises(resources.ResourceDeferred):
        resources.read_json(endpoint, api_key="SECRET credential")
    output = capsys.readouterr().out
    assert output == "feedzilla_resource_diagnostic " + json.dumps({
        "stage": stage, "code": expected, "http_status": status if expected == "http_error" else 0,
    }, sort_keys=True, separators=(",", ":")) + "\n"
    assert "SECRET" not in output and "https://" not in output


@pytest.mark.parametrize("error,expected", [
    (resources.requests.Timeout("SECRET URL credential"), "timeout"),
    (resources.requests.ConnectionError("SECRET URL credential"), "network_error"),
])
def test_preflight_network_diagnostics_never_log_exception_text(error, expected, monkeypatch, capsys):
    monkeypatch.setattr(resources.requests, "get", Mock(side_effect=error))
    with pytest.raises(resources.ResourceDeferred):
        resources.read_json("https://api.tavily.com/usage", api_key="SECRET")
    output = capsys.readouterr().out
    assert json.loads(output.split(" ", 1)[1]) == {"stage": "tavily_usage", "code": expected, "http_status": 0}
    assert "SECRET" not in output


def test_preflight_rpc_diagnostic_is_distinct_from_provider_http_failure(capsys):
    database = Mock(side_effect=OSError("SECRET credentials"))
    with pytest.raises(resources.ResourceDeferred):
        resources.reserve("tavily", "venue_address", "search_basic", 1,
                          resources.tavily_observation(account()), database=database)
    output = capsys.readouterr().out
    assert json.loads(output.split(" ", 1)[1]) == {"stage": "tavily_reserve", "code": "rpc_error", "http_status": 0}
    assert "SECRET" not in output


def test_rover_resource_pressure_is_retryable_and_permit_not_reissued(monkeypatch):
    complete = Mock(side_effect=resources.ResourceDeferred("resource_busy"))
    admit = Mock(return_value={"permit_id": RESERVATION})
    fetch = Mock()
    result = rover.research_clean_miss({"name": "Venue"}, "https://venue.example/",
        '<a href="/calendar">Calendar</a>', ticket="ticket", admit=admit,
        complete=complete, fetch=fetch, deadline=monotonic() + 20)
    assert result == {"status": "retry", "reason": "rover_model_unavailable"}
    admit.assert_called_once()
    complete.assert_called_once()
    fetch.assert_not_called()


def test_crawler_shared_denial_precedes_legacy_task_reservation(monkeypatch):
    database = Mock(return_value={})
    request = Mock(return_value=account())
    resource_db = Mock(return_value={"status": "deferred", "reason": "resource_busy"})
    result = run_search(key="secret", job={"id": "query", "query": "parks"},
                        request=request, database=database, resource_database=resource_db)
    assert result == {"status": "resource_deferred", "reason": "resource_busy"}
    request.assert_not_called()
    assert [c.args[0] for c in database.call_args_list] == ["record_search_preflight"]


def test_crawler_task_gate_refunds_shared_reservation_before_send(transport):
    database = Mock(side_effect=lambda action, payload: {"status": "pilot_expired"})
    request = Mock(return_value=account())
    result = run_search(key="secret", job={"id": "query", "query": "parks"}, request=request, database=database)
    assert result == {"status": "pilot_expired"}
    request.assert_called_once_with("secret", "usage")
    assert next(p for action, p in transport if action == "reserve")["capability"] == "things_to_do"
    assert transport[-1][1]["actual_amount"] == 0
    assert transport[-1][1]["outcome"] == "failed"


def test_model_cache_usage_uses_cache_rates_and_missing_rates_stay_unknown():
    response = model_answer(usage={"input_tokens": 100, "output_tokens": 10,
                                 "cache_read_input_tokens": 900})
    assert resources.model_usage_cost(response, PRICING) == Decimal("0.000023")
    assert resources.model_usage_cost(response, {"input": "1", "output": "1"}) is None


def test_completion_is_once_only_and_failed_receipt_never_erases_reservation():
    database = Mock(side_effect=TimeoutError("secret"))
    reservation = resources.Reservation(RESERVATION, 1, database)
    reservation.complete(1, outcome="completed", cost_source="provider")
    assert not reservation.settled
    database.side_effect = None
    database.return_value = {"recorded": True}
    reservation.complete(1, outcome="completed", cost_source="provider")
    assert reservation.settled
    reservation.complete(0, outcome="failed")
    assert database.call_count == 2


def test_shared_rpc_uses_existing_scoped_collector_auth(monkeypatch):
    from roomquest.preview_worker import ROOMQUEST_DB
    import urllib.request
    monkeypatch.setenv("SUPABASE_URL", ROOMQUEST_DB)
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "publishable-fixture")
    monkeypatch.setenv("ROOMQUEST_COLLECTOR_TOKEN", "a" * 64)
    def send(request, timeout):
        assert request.full_url == ROOMQUEST_DB + "/rest/v1/rpc/community_collector_resources"
        assert json.loads(request.data) == {"p_token": "a" * 64, "p_action": "complete", "p_payload": {"reservation_id": RESERVATION}}
        assert request.get_header("Apikey") == "publishable-fixture"
        assert timeout == 3
        return io.BytesIO(b'{"completed":true}')
    monkeypatch.setattr(urllib.request, "urlopen", send)
    assert resources.resource_database("complete", {"reservation_id": RESERVATION}) == {"completed": True}
