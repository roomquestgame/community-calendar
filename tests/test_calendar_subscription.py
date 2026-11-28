"""Explicit calendar subscriptions retain the ordinary guarded transport.

All publisher responses are synthetic. No test fetches or stores publisher
content, and future event dates are generated relative to the test clock.
"""
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from urllib.error import HTTPError

import pytest

from roomquest import feed_registration, preview_worker as worker
from roomquest.publisher_pacing import capture_publisher_pacing
from roomquest.registration_formats import source_key


HOST = "publisher.example"
URL = "https://" + HOST + "/api/calendar.ics"
ROBOTS = b"User-agent: *\nDisallow: /api\nCrawl-delay: 2\n"


@pytest.fixture
def calendar_body():
    start = (datetime.now(timezone.utc) + timedelta(days=14)).replace(
        hour=17, minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=1)
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Calendar subscription test//EN",
        "BEGIN:VEVENT", "UID:subscription-fixture@publisher.example",
        "DTSTAMP:" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"),
        "DTSTART:" + start.strftime("%Y%m%dT%H%M%SZ"),
        "DTEND:" + end.strftime("%Y%m%dT%H%M%SZ"),
        "SUMMARY:Community reading", "DESCRIPTION:A synthetic public reading.",
        "LOCATION:Fixture Library\\, 1 Main Street\\, New York\\, NY 10001",
        "GEO:40.75;-73.99", "URL:https://publisher.example/events/reading",
        "END:VEVENT", "END:VCALENDAR", "",
    ])


def response(body, *, status=200, headers=None, chunks=None):
    raw = body.encode("utf-8") if isinstance(body, str) else body
    result = MagicMock(status_code=status, encoding="utf-8", headers={
        "Content-Type": "text/calendar; charset=utf-8", **(headers or {}),
    })
    if chunks is None:
        result.iter_content.side_effect = lambda **_: iter([raw])
    else:
        result.iter_content.side_effect = lambda **_: chunks()
    return result


@pytest.fixture
def origin(monkeypatch, calendar_body):
    state = SimpleNamespace(now=100.0, sleeps=[], requests=[], robots=ROBOTS,
                            robots_status=200, robots_headers={}, responses=[])
    for name in ("_robots_delays", "_publisher_next", "_publisher_retry_after"):
        monkeypatch.setattr(worker, name, {})
    monkeypatch.setattr(worker, "_robots_cache", OrderedDict())
    monkeypatch.setattr(worker, "monotonic", lambda: state.now)

    def sleep(seconds):
        state.sleeps.append(seconds)
        state.now += seconds

    monkeypatch.setattr(worker, "sleep", sleep)
    monkeypatch.setattr(worker.socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (worker.socket.AF_INET, worker.socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443)),
    ])
    state.dns = Mock(wraps=worker.validate_public_dns)
    state.pace = Mock(wraps=worker.pace_publisher)
    monkeypatch.setattr(worker, "validate_public_dns", state.dns)
    monkeypatch.setattr(worker, "pace_publisher", state.pace)
    monkeypatch.setattr(worker, "activity_before_request", Mock())

    def open_robots(request, timeout):
        assert request.full_url == "https://" + HOST + "/robots.txt"
        state.requests.append(("robots", request.full_url, state.now))
        if state.robots_status != 200:
            raise HTTPError(request.full_url, state.robots_status, "fixture",
                            state.robots_headers, None)
        result = MagicMock(status=200, headers=state.robots_headers)
        result.__enter__.return_value = result
        result.read.side_effect = lambda limit: state.robots[:limit]
        return result

    monkeypatch.setattr(worker, "build_opener", lambda *_: SimpleNamespace(open=open_robots))
    state.session = MagicMock()
    state.session.__enter__.return_value = state.session

    def get(url, **_kwargs):
        state.requests.append(("calendar", url, state.now))
        return state.responses.pop(0) if state.responses else response(calendar_body)

    state.session.get.side_effect = get
    state.session.post.side_effect = AssertionError("Subscriptions must never issue a POST")
    monkeypatch.setattr(worker.requests, "Session", lambda: state.session)
    return state


def fetch_subscription(url=URL, **overrides):
    options = {"respect_robots": True, "calendar_subscription": True,
               "allowed_hosts": (HOST,), "deadline_at": 135}
    options.update(overrides)
    accept = options.pop("accept", "text/calendar")
    return worker.fetch_publisher(url, accept, **options)


@pytest.mark.parametrize("url", [
    "https://allcalendars.nyc/api/calendar.ics",
    URL,
    "https://publisher.example/events/?ical=1",
    "https://publisher.example/ical_subscribe.php?src=p&cid=123",
    "https://publisher.example/common/modules/iCalendar/iCalendar.aspx?catID=23&feed=calendar",
])
def test_recognizes_explicit_calendar_subscription_shapes(url):
    from roomquest.calendar_subscription import is_calendar_subscription_url
    assert is_calendar_subscription_url(url)


@pytest.mark.parametrize("url", [
    "https://publisher.example/events",
    "https://publisher.example/api/events",
    "https://publisher.example/events?format=json",
    "https://publisher.example/api/private?file=calendar.ics",
    "https://publisher.example/calendar.ics/login",
    "https://publisher.example/calendar.ics?eventID=123",
    "https://publisher.example/event/reading?ical=1",
    "https://publisher.example/events/?ical=0",
    "http://publisher.example/calendar.ics",
    "https://user:password@publisher.example/calendar.ics",
    "https://127.0.0.1/calendar.ics",
    "https://publisher.local/calendar.ics",
    "https://publisher.example:8443/calendar.ics",
])
def test_generic_urls_private_urls_and_single_event_exports_are_not_subscription_evidence(url):
    from roomquest.calendar_subscription import is_calendar_subscription_url
    assert not is_calendar_subscription_url(url)


def test_redirect_keeps_repeated_selectors_and_calendar_identity():
    from roomquest.calendar_subscription import valid_subscription_redirect
    original = URL + "?venue=East&tag=music&tag=family"
    assert valid_subscription_redirect(
        original, "https://publisher.example/feeds/calendar.ics?tag=family&venue=East&tag=music")
    for target in (
        "https://publisher.example/feeds/calendar.ics?venue=East&tag=music",
        "https://publisher.example/feeds/calendar.ics?venue=West&tag=music&tag=family",
        "https://publisher.example/feeds/calendar.ics?venue=East&venue=West&tag=music&tag=family",
        "https://publisher.example/events?venue=East&tag=music&tag=family",
        "https://other.example/calendar.ics?venue=East&tag=music&tag=family",
        "http://publisher.example/calendar.ics?venue=East&tag=music&tag=family",
    ):
        assert not valid_subscription_redirect(original, target)


def test_complete_calendar_is_valid_without_changing_event_content(calendar_body):
    from roomquest.calendar_subscription import validate_calendar_subscription
    assert validate_calendar_subscription(calendar_body) is None
    assert validate_calendar_subscription("\ufeff \n" + calendar_body) is None
    assert validate_calendar_subscription(calendar_body.replace(
        "VERSION:2.0", "VERSION:2.0\r\nMETHOD:PUBLISH")) is None


@pytest.mark.parametrize("body", [
    "<html><a href='/other.ics'>Subscribe</a></html>",
    '{"events": []}',
    "<rss><channel /></rss>",
    "",
])
def test_non_calendar_content_cannot_enter_a_subscription_path(body):
    from roomquest.calendar_subscription import validate_calendar_subscription
    with pytest.raises(ValueError, match="^calendar_subscription_content_required$"):
        validate_calendar_subscription(body)


@pytest.mark.parametrize("change", [
    lambda body: body.replace("VERSION:2.0", "VERSION:1.0"),
    lambda body: body.replace("VERSION:2.0\r\n", ""),
    lambda body: body.replace("END:VCALENDAR\r\n", ""),
    lambda body: body + "<html>login</html>",
    lambda body: body + body,
])
def test_malformed_partial_or_multiple_calendars_do_not_pass_validation(calendar_body, change):
    from roomquest.calendar_subscription import validate_calendar_subscription
    with pytest.raises(ValueError, match="^invalid_ical$"):
        validate_calendar_subscription(change(calendar_body))


@pytest.mark.parametrize("method", ["REQUEST", "REPLY", "CANCEL", "COUNTER", "DECLINECOUNTER"])
def test_invitation_or_event_action_is_not_a_reusable_subscription(calendar_body, method):
    from roomquest.calendar_subscription import validate_calendar_subscription
    body = calendar_body.replace("VERSION:2.0", "VERSION:2.0\r\nMETHOD:" + method)
    with pytest.raises(ValueError, match="^single_event_page$"):
        validate_calendar_subscription(body)


@pytest.mark.parametrize("methods", [("PUBLISH", "REQUEST"), ("REQUEST", "PUBLISH")])
def test_repeated_method_cannot_hide_an_invitation(calendar_body, methods):
    from roomquest.calendar_subscription import validate_calendar_subscription
    body = calendar_body.replace("VERSION:2.0", "VERSION:2.0\r\n" + "\r\n".join(
        "METHOD:" + method for method in methods))
    with pytest.raises(ValueError, match="^invalid_ical$"):
        validate_calendar_subscription(body)


def test_subscription_ignores_only_path_disallow_and_keeps_pacing_and_collector_identity(origin, calendar_body):
    with capture_publisher_pacing() as pacing:
        assert fetch_subscription() == calendar_body
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]
    assert origin.requests[1][2] - origin.requests[0][2] >= 2
    assert pacing["crawl_delay_seconds"] == 2
    assert origin.pace.call_count >= 2
    assert origin.dns.call_count >= 2
    call = origin.session.get.call_args
    assert call.args == (URL,)
    assert call.kwargs["headers"]["Accept"] == "text/calendar"
    assert call.kwargs["headers"]["User-Agent"].startswith("RoomQuestCommunityCalendar/")
    assert not {"cookie", "authorization"} & {key.lower() for key in call.kwargs["headers"]}
    assert call.kwargs["allow_redirects"] is False
    assert call.kwargs["timeout"] == (3, 7)
    origin.session.post.assert_not_called()
    assert not worker.robots_allowed(HOST, "/api/calendar.ics", deadline_at=135)


def test_same_url_still_obeys_path_disallow_without_subscription_mode(origin):
    with pytest.raises(worker.PreviewError, match="^robots_denied$"):
        worker.fetch_publisher(URL, "text/calendar", respect_robots=True,
                               deadline_at=135, allowed_hosts=(HOST,))
    origin.session.get.assert_not_called()


@pytest.mark.parametrize("overrides", [
    {"respect_robots": False},
    {"accept": "application/json"},
    {"allowed_hosts": None},
    {"allowed_hosts": ("other.example",)},
    {"url": "https://publisher.example/api/private"},
    {"calendar_form": {}},
    {"calendar_json": {}},
])
def test_subscription_mode_cannot_disable_transport_guards_or_authorize_other_operations(origin, overrides):
    with pytest.raises(ValueError):
        fetch_subscription(**overrides)
    assert origin.requests == []
    origin.session.post.assert_not_called()


@pytest.mark.parametrize("status", [401, 403])
def test_feed_access_denial_remains_a_denial(origin, status):
    origin.responses = [response("Access denied", status=status)]
    with pytest.raises(worker.PreviewError, match="^publisher_http_" + str(status) + "$"):
        fetch_subscription()
    assert origin.session.get.call_count == 1


@pytest.mark.parametrize("status", [401, 403])
def test_private_robots_file_does_not_prevent_public_subscription(origin, calendar_body, status):
    origin.robots_status = status
    origin.responses = [response(calendar_body)]
    assert fetch_subscription() == calendar_body
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]


def test_robots_rate_limit_still_prevents_feed_request(origin):
    origin.robots_status = 429
    with pytest.raises(worker.PreviewError, match="^publisher_rate_limited$"):
        fetch_subscription()
    origin.session.get.assert_not_called()


def test_feed_rate_limit_preserves_retry_after_and_prevents_an_early_retry(origin):
    origin.responses = [response("Rate limited", status=429, headers={"Retry-After": "60"})]
    with capture_publisher_pacing() as pacing:
        with pytest.raises(worker.PreviewError, match="^publisher_http_429$"):
            fetch_subscription()
    assert pacing["retry_after_seconds"] == 60
    with pytest.raises(worker.PreviewError, match="^publisher_pacing_deferred$"):
        fetch_subscription()
    assert origin.session.get.call_count == 1


@pytest.mark.parametrize("delay,reason", [(60, "publisher_pacing_deferred"),
                                        (86401, "publisher_wait_requires_review")])
def test_subscription_does_not_shorten_large_publisher_delays(origin, delay, reason):
    origin.robots = ("User-agent: *\nDisallow: /api\nCrawl-delay: " + str(delay) + "\n").encode()
    with pytest.raises(worker.PreviewError, match="^" + reason + "$"):
        fetch_subscription()
    origin.session.get.assert_not_called()


def test_expired_source_deadline_never_starts_a_request(origin):
    with pytest.raises(worker.PreviewError, match="^source_fetch_deadline$"):
        fetch_subscription(deadline_at=99)
    assert origin.requests == []


def test_stream_cannot_outlive_its_network_deadline(origin, calendar_body):
    def chunks():
        origin.now += 19
        yield calendar_body.encode()
    result = response(calendar_body, chunks=chunks)
    origin.responses = [result]
    with pytest.raises(worker.PreviewError, match="^source_fetch_deadline$"):
        fetch_subscription(deadline_at=200)
    assert origin.session.get.call_count == 1
    result.close.assert_called_once()


def test_advertised_body_size_is_bounded_before_reading(origin, calendar_body):
    result = response(calendar_body, headers={"Content-Length": str(worker.MAX_BODY + 1)})
    origin.responses = [result]
    with pytest.raises(worker.PreviewError, match="^source_unavailable_or_oversized$"):
        fetch_subscription()
    result.iter_content.assert_not_called()
    result.close.assert_called_once()


def test_chunked_body_is_bounded_without_content_length(origin):
    result = response(b"x" * (worker.MAX_BODY + 1))
    origin.responses = [result]
    with pytest.raises(worker.PreviewError, match="^source_too_large$"):
        fetch_subscription()
    result.close.assert_called_once()


@pytest.mark.parametrize("target", [
    "https://publisher.example/events", "https://publisher.example/api/private",
    "https://other.example/calendar.ics", "http://publisher.example/calendar.ics",
    "https://127.0.0.1/calendar.ics", "https://user:pass@publisher.example/calendar.ics",
    "https://publisher.example/other.ics?venue=West",
])
def test_invalid_subscription_redirect_is_rejected_before_the_destination_get(origin, target):
    origin.responses = [response("", status=302, headers={"Location": target})]
    with pytest.raises(ValueError):
        fetch_subscription(URL + "?venue=East")
    assert origin.session.get.call_count == 1
    assert origin.session.get.call_args.args[0] == URL + "?venue=East"


def test_valid_same_host_subscription_redirect_preserves_query_and_bounds(origin, calendar_body):
    original = URL + "?venue=East&tag=music&tag=family"
    target = "https://publisher.example/feeds/calendar.ics?tag=family&tag=music&venue=East"
    origin.responses = [response("", status=302, headers={"Location": target}), response(calendar_body)]
    assert fetch_subscription(original) == calendar_body
    assert [call.args[0] for call in origin.session.get.call_args_list] == [original, target]
    assert origin.dns.call_count >= 3
    assert all(call.kwargs["allow_redirects"] is False for call in origin.session.get.call_args_list)


def test_public_hostname_resolving_privately_is_denied_before_any_http(origin, monkeypatch):
    monkeypatch.setattr(worker.socket, "getaddrinfo", lambda *_args, **_kwargs: [
        (worker.socket.AF_INET, worker.socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
    ])
    with pytest.raises(worker.PreviewError, match="^non_public_dns$"):
        fetch_subscription()
    assert origin.requests == []


def test_same_host_redirect_rechecks_dns_before_a_second_get(origin, monkeypatch):
    def addresses(*_args, **_kwargs):
        address = "127.0.0.1" if origin.session.get.call_count else "8.8.8.8"
        return [(worker.socket.AF_INET, worker.socket.SOCK_STREAM, 6, "", (address, 443))]
    monkeypatch.setattr(worker.socket, "getaddrinfo", addresses)
    origin.responses = [response("", status=302, headers={"Location": "/other.ics"})]
    with pytest.raises(worker.PreviewError, match="^non_public_dns$"):
        fetch_subscription()
    assert origin.session.get.call_count == 1


@pytest.mark.parametrize("content_type,body", [
    ("text/html", "<html><a href='/another.ics'>Subscribe</a></html>"),
    ("text/calendar", "<html>Sign in</html>"),
    ("application/json", '{"events": []}'),
])
def test_calendar_response_cannot_turn_into_html_or_api_discovery(origin, content_type, body):
    origin.responses = [response(body, headers={"Content-Type": content_type})]
    with pytest.raises(ValueError, match="^calendar_subscription_content_required$"):
        fetch_subscription()
    assert origin.session.get.call_count == 1


def test_subscription_encoding_stays_strict(origin, calendar_body):
    origin.responses = [response(calendar_body.encode().replace(b"Community reading", b"Bad\xfftext"))]
    with pytest.raises(worker.PreviewError, match="^invalid_source_encoding$"):
        fetch_subscription()


def test_feed_304_without_body_cache_retries_full_get_without_reusing_detail_objects(
        origin, monkeypatch, calendar_body):
    from roomquest.incremental_snapshot import RevalidatedDetail
    snapshot = Mock()
    snapshot.conditional_headers.return_value = {"If-None-Match": '"generic-detail"'}
    snapshot.revalidated.return_value = RevalidatedDetail({"title": "Old unrelated detail"})
    snapshot.record_body.return_value = RevalidatedDetail({"title": "Old unrelated detail"})
    monkeypatch.setattr(worker, "current_snapshot", lambda: snapshot)
    monkeypatch.setattr(worker.ical_conditional_cache, "conditional_headers",
                        Mock(return_value={"If-None-Match": '"feed-validator"'}))
    monkeypatch.setattr(worker.ical_conditional_cache, "not_modified", Mock(return_value=None))
    record_cache = Mock()
    monkeypatch.setattr(worker.ical_conditional_cache, "record_body", record_cache)
    origin.responses = [response("", status=304), response(calendar_body)]

    assert fetch_subscription() == calendar_body
    assert origin.session.get.call_count == 2
    first, second = origin.session.get.call_args_list
    assert first.kwargs["headers"]["If-None-Match"] == '"feed-validator"'
    assert "If-None-Match" not in second.kwargs["headers"]
    snapshot.revalidated.assert_not_called()
    snapshot.record_body.assert_called_once()
    assert snapshot.record_body.call_args.args[:3] == (URL, "text/calendar", calendar_body.encode())
    assert snapshot.record_body.call_args.kwargs["errors"] == "strict"
    record_cache.assert_called_once()


def test_feed_304_reuses_only_a_complete_validated_calendar_body(origin, monkeypatch, calendar_body):
    snapshot = Mock()
    snapshot.conditional_headers.return_value = {}
    monkeypatch.setattr(worker, "current_snapshot", lambda: snapshot)
    monkeypatch.setattr(worker.ical_conditional_cache, "conditional_headers",
                        Mock(return_value={"If-None-Match": '"feed-validator"'}))
    monkeypatch.setattr(worker.ical_conditional_cache, "not_modified", Mock(return_value=calendar_body))
    origin.responses = [response("", status=304)]

    assert fetch_subscription() == calendar_body
    assert origin.session.get.call_count == 1
    snapshot.revalidated.assert_not_called()


def test_feed_304_cannot_return_html_from_body_cache(origin, monkeypatch):
    snapshot = Mock()
    snapshot.conditional_headers.return_value = {}
    monkeypatch.setattr(worker, "current_snapshot", lambda: snapshot)
    monkeypatch.setattr(worker.ical_conditional_cache, "conditional_headers",
                        Mock(return_value={"If-None-Match": '"feed-validator"'}))
    monkeypatch.setattr(worker.ical_conditional_cache, "not_modified",
                        Mock(return_value="<html><a href='/other.ics'>Subscribe</a></html>"))
    origin.responses = [response("", status=304)]

    with pytest.raises(ValueError, match="^calendar_subscription_content_required$"):
        fetch_subscription()
    assert origin.session.get.call_count == 1
    snapshot.revalidated.assert_not_called()


def test_registration_of_supplied_subscription_crosses_broad_path_disallow(origin, monkeypatch):
    rpc = Mock(side_effect=[{"url": URL}, True])
    monkeypatch.setattr(feed_registration, "supabase_rpc", rpc)
    assert feed_registration.register("fixture-ticket") == {"outcome": "verified"}
    payload = rpc.call_args.args[1]
    assert payload["p_outcome"] == "verified"
    assert payload["p_endpoint"] == URL
    assert payload["p_type"] == "ical"
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]


@pytest.mark.parametrize("url", ["https://publisher.example/api/events",
                                  "https://publisher.example/api/events?format=json"])
def test_ical_type_hint_cannot_authorize_a_generic_api_or_html_request(origin, monkeypatch, url):
    rpc = Mock(side_effect=[{"url": url, "type_hint": "ical"}, True])
    monkeypatch.setattr(feed_registration, "supabase_rpc", rpc)
    assert feed_registration.register("fixture-ticket") == {"outcome": "disabled"}
    assert rpc.call_args.args[1]["p_reason"] == "robots_denied"
    origin.session.get.assert_not_called()


@pytest.mark.parametrize("status", [401, 403])
def test_registration_records_real_feed_access_denial(origin, monkeypatch, status):
    origin.responses = [response("Denied", status=status)]
    rpc = Mock(side_effect=[{"url": URL}, True])
    monkeypatch.setattr(feed_registration, "supabase_rpc", rpc)
    assert feed_registration.register("fixture-ticket") == {"outcome": "disabled"}
    assert rpc.call_args.args[1]["p_reason"] == "publisher_http_" + str(status)
    assert origin.session.get.call_count == 1


def test_invalid_feed_never_enters_html_recovery_or_creates_a_source(origin, monkeypatch):
    origin.responses = [response("<html><a href='/other.ics'>Subscribe</a></html>",
                                 headers={"Content-Type": "text/html"})]
    rpc = Mock(side_effect=[{"url": URL}, True])
    recover = Mock(side_effect=AssertionError("A subscription cannot fall through to HTML discovery"))
    monkeypatch.setattr(feed_registration, "supabase_rpc", rpc)
    monkeypatch.setattr(feed_registration, "recover_html_feed", recover)
    outcome = feed_registration.register("fixture-ticket")
    assert outcome["outcome"] not in {"verified", "discovered"}
    assert rpc.call_args.args[1]["p_reason"] == "calendar_subscription_content_required"
    recover.assert_not_called()
    assert origin.session.get.call_count == 1


def test_empty_subscription_cannot_activate_without_a_normalized_event(origin, monkeypatch):
    origin.responses = [response("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
                                 "PRODID:-//Empty fixture//EN\r\nEND:VCALENDAR\r\n")]
    rpc = Mock(side_effect=[{"url": URL}, True])
    monkeypatch.setattr(feed_registration, "supabase_rpc", rpc)
    outcome = feed_registration.register("fixture-ticket")
    assert outcome["outcome"] not in {"verified", "discovered"}
    assert rpc.call_args.args[1]["p_reason"] == "no_extractable_events"


def test_unknown_registration_ticket_does_not_request_a_feed(origin, monkeypatch):
    monkeypatch.setattr(feed_registration, "supabase_rpc", Mock(return_value=None))
    assert feed_registration.register("used-or-unknown-ticket") == {"outcome": "idle"}
    assert origin.requests == []


def test_registered_municipal_subscription_uses_same_permission_and_real_normalizer(origin):
    source = {"source_key": source_key(URL), "feed_url": URL,
              "kind": "ical", "platform_adapter": "ical"}
    result = worker.preview_source(source, deadline_at=150)
    assert result["p_error"] is None
    assert result["p_future_count"] == 1
    assert result["p_events"][0]["title"] == "Community reading"
    assert result["p_events"][0]["event_url"] == "https://publisher.example/events/reading"
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]
    assert origin.session.get.call_args.kwargs["headers"]["Accept"] == "text/calendar"


@pytest.mark.parametrize("claim_version,expected_error", [
    (None, "source_record_limit"),
    (True, "source_record_limit"),
    ("1", "source_record_limit"),
    (1.0, "source_record_limit"),
    (1, None),
])
def test_larger_finite_source_requires_exact_trusted_claim_capability(
        origin, calendar_body, claim_version, expected_error):
    header, remainder = calendar_body.split("BEGIN:VEVENT", 1)
    component, footer = remainder.split("END:VEVENT", 1)
    payload = header + "".join(
        "BEGIN:VEVENT" + component.replace("subscription-fixture@publisher.example",
                                           str(index) + "@publisher.example") + "END:VEVENT\r\n"
        for index in range(501)
    ) + footer.lstrip("\r\n")
    origin.responses = [response(payload)]
    source = {"source_key": source_key(URL), "feed_url": URL,
              "kind": "ical", "platform_adapter": "ical"}
    if claim_version is not None:
        source["calendar_subscription_version"] = claim_version
    if expected_error:
        with pytest.raises(worker.PreviewError, match="^" + expected_error + "$"):
            worker.preview_source(source, deadline_at=150)
    else:
        result = worker.preview_source(source, deadline_at=150)
        assert result["p_error"] is None
        assert result["p_future_count"] == len(result["p_events"]) == 501
        assert len({event["id"] for event in result["p_events"]}) == 501
    assert origin.session.get.call_count == 1


@pytest.mark.parametrize("historical_key", ["municipal_mapsee_fixture", "municipal_udell_fixture"])
def test_historical_ics_source_uses_guarded_subscription_transport(
        origin, monkeypatch, historical_key):
    from roomquest import ics_adapter, mapsee_adapter
    monkeypatch.setattr(mapsee_adapter, "profiles", lambda: {
        historical_key: {"type": "ics", "url": URL},
    })
    parse = Mock(wraps=ics_adapter.parse)
    monkeypatch.setattr(ics_adapter, "parse", parse)
    source = {"source_key": historical_key, "feed_url": URL,
              "kind": "ical", "platform_adapter": "ical",
              "calendar_subscription_version": 1}

    result = worker.preview_source(source, deadline_at=150)

    assert result["p_future_count"] == len(result["p_events"]) == 1
    assert result["p_events"][0]["title"] == "Community reading"
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]
    assert origin.requests[1][2] - origin.requests[0][2] >= 2
    assert origin.session.get.call_args.kwargs["headers"]["Accept"] == "text/calendar"
    # Transport eligibility cannot manufacture the separate registered-source capacity proof.
    assert "calendar_subscription_version" not in parse.call_args.args[1]


@pytest.mark.parametrize("historical_key", ["municipal_mapsee_fixture", "municipal_udell_fixture"])
def test_historical_ics_source_retains_500_event_limit(
        origin, monkeypatch, calendar_body, historical_key):
    from roomquest import mapsee_adapter
    monkeypatch.setattr(mapsee_adapter, "profiles", lambda: {
        historical_key: {"type": "ics", "url": URL},
    })
    header, remainder = calendar_body.split("BEGIN:VEVENT", 1)
    component, footer = remainder.split("END:VEVENT", 1)
    payload = header + "".join(
        "BEGIN:VEVENT" + component.replace("subscription-fixture@publisher.example",
                                           str(index) + "@publisher.example") + "END:VEVENT\r\n"
        for index in range(501)
    ) + footer.lstrip("\r\n")
    origin.responses = [response(payload)]
    source = {"source_key": historical_key, "feed_url": URL,
              "kind": "ical", "platform_adapter": "ical",
              "calendar_subscription_version": 1}

    with pytest.raises(worker.PreviewError, match="^source_record_limit$"):
        worker.preview_source(source, deadline_at=150)
    assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]


@pytest.mark.parametrize("profile", [
    {"type": "ics", "url": "https://publisher.example/another.ics"},
    {"type": "jsonld", "url": URL},
])
def test_historical_mapsee_profile_still_requires_exact_registered_ics_identity(
        origin, monkeypatch, profile):
    from roomquest import mapsee_adapter
    monkeypatch.setattr(mapsee_adapter, "profiles", lambda: {"municipal_mapsee_fixture": profile})
    with pytest.raises(worker.PreviewError, match="^unregistered_mapsee_source$"):
        worker.preview_source({"source_key": "municipal_mapsee_fixture", "feed_url": URL,
                               "kind": "ical", "platform_adapter": "ical"}, deadline_at=150)
    assert origin.requests == []


@pytest.mark.parametrize("url", [
    "https://publisher.example/api/private/calendar.ics",
    "https://publisher.example/api/calendar.ics?token=synthetic-secret",
    "https://publisher.example/api/events",
])
def test_historical_ics_does_not_bypass_private_or_non_subscription_paths(
        origin, monkeypatch, url):
    from roomquest import mapsee_adapter
    monkeypatch.setattr(mapsee_adapter, "profiles", lambda: {
        "municipal_mapsee_fixture": {"type": "ics", "url": url},
    })
    with pytest.raises(worker.PreviewError, match="^robots_denied$"):
        worker.preview_source({"source_key": "municipal_mapsee_fixture", "feed_url": url,
                               "kind": "ical", "platform_adapter": "ical"}, deadline_at=150)
    assert [kind for kind, *_ in origin.requests] == ["robots"]
    origin.session.get.assert_not_called()


@pytest.mark.parametrize("request_url,accept,success", [
    (URL, "text/calendar", True),
    ("https://publisher.example/api/other.ics", "text/calendar", False),
    (URL, "text/html", False),
])
def test_named_ics_collector_subscription_is_limited_to_its_enrolled_calendar_request(
        origin, monkeypatch, calendar_body, request_url, accept, success):
    from roomquest import omaha_lincoln
    key = "named_ics_fixture"
    monkeypatch.setattr(omaha_lincoln, "new_ical_feeds", lambda: {key: URL})

    def collect(source, fetch):
        assert fetch(request_url, accept) == calendar_body
        return []

    monkeypatch.setattr(omaha_lincoln, "collect", collect)
    source = {"source_key": key, "feed_url": URL, "kind": "ical", "platform_adapter": "ical"}
    if success:
        result = worker.preview_source(source, deadline_at=150)
        assert result["p_future_count"] == 0
        assert [kind for kind, *_ in origin.requests] == ["robots", "calendar"]
    else:
        with pytest.raises(worker.PreviewError, match="^robots_denied$"):
            worker.preview_source(source, deadline_at=150)
        origin.session.get.assert_not_called()


def test_historical_subscription_still_stops_at_actual_publisher_access_denial(origin, monkeypatch):
    from roomquest import mapsee_adapter
    monkeypatch.setattr(mapsee_adapter, "profiles", lambda: {
        "municipal_mapsee_fixture": {"type": "ics", "url": URL},
    })
    origin.responses = [response("Denied", status=403)]
    with pytest.raises(worker.PreviewError, match="^publisher_http_403$"):
        worker.preview_source({"source_key": "municipal_mapsee_fixture", "feed_url": URL,
                               "kind": "ical", "platform_adapter": "ical"}, deadline_at=150)
    assert origin.session.get.call_count == 1


def test_ics_shaped_url_does_not_admit_an_unregistered_html_source(origin):
    with pytest.raises(worker.PreviewError, match="^unregistered_html_source$"):
        worker.preview_source({"source_key": "historical_html_fixture", "feed_url": URL,
                               "kind": "html", "platform_adapter": "html"}, deadline_at=150)
    assert origin.requests == []


@pytest.mark.parametrize("feed", [
    "https://branch.example/events/feed/ical",
    "https://branch.example/events/feed/ical?branches%5B77%5D=77",
    "https://branch.example/events/feed/ical?branches%5B80%5D=80&start=2026-11-28&end=2027-01-27",
])
def test_librarymarket_subscription_keeps_filters(feed):
    from roomquest.calendar_subscription import is_calendar_subscription_url, valid_subscription_redirect
    assert is_calendar_subscription_url(feed)
    assert valid_subscription_redirect(feed, feed)
    assert not valid_subscription_redirect(feed, feed + ("&" if "?" in feed else "?") + "branches=1")


@pytest.mark.parametrize("family", ["maryland", "atlantic", "beaufort", "st_helena"])
def test_library_specialty_preview_uses_subscription_on_actual_export(family, monkeypatch):
    from roomquest import atlantic_city_community, beaufort_library_branches, maryland_sources
    if family == "maryland":
        key, url = next(iter(maryland_sources.LIBRARIES.items()))
        collect_url = url
    elif family == "atlantic":
        key = atlantic_city_community.COUNTY
        url = collect_url = atlantic_city_community.SOURCES[key][0]
    else:
        key = (beaufort_library_branches.ST_HELENA_KEY if family == "st_helena"
               else next(iter(beaufort_library_branches.SOURCES)))
        url = beaufort_library_branches.feed_url(key)
        collect_url = beaufort_library_branches.collection_url(key)

    def capture(target, accept, **options):
        assert target == collect_url and accept == "text/calendar"
        assert options["respect_robots"] and options["calendar_subscription"]
        assert options["allowed_hosts"] == (urlsplit(url).hostname,)
        raise worker.PreviewError("test_subscription_observed")

    from urllib.parse import urlsplit
    monkeypatch.setattr(worker, "fetch_publisher", capture)
    with pytest.raises(worker.PreviewError, match="test_subscription_observed"):
        worker.preview_source({"source_key": key, "feed_url": url, "kind": "ical",
                               "platform_adapter": "ical", "timezone": "America/New_York"})
