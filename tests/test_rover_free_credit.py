"""Rover's approved free-credit model stays isolated from address research."""
from contextlib import redirect_stdout
import io
import json
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from roomquest import rover, venue_research
from roomquest.preview_worker import PreviewError


MODEL = "google/gemini-2.5-flash-lite"
PERMIT = "398adf59-2255-4351-8972-8f507a10b305"
CONFIG = {"model": MODEL, "model_key": "fixture-request-oidc"}
ENV = {"ROVER_CALENDAR_ENABLED": "true", "ROVER_CALENDAR_MODEL": MODEL}


class Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size):
        for offset in range(0, len(self.body), chunk_size):
            yield self.body[offset:offset + chunk_size]


def answer(text='{"candidate_id":null}'):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}


class RoverFreeCreditTests(unittest.TestCase):
    def setUp(self):
        # These tests exercise the Messages/Rover contract. Shared account
        # admission and real receipts are covered in test_feedzilla_resources.
        budget = patch.object(venue_research.feedzilla_resources, "model_reservation",
                              return_value=(Mock(), {"input": "0.0000001", "output": "0.0000004"}))
        budget.start()
        self.addCleanup(budget.stop)

    def complete(self, payload=None, **overrides):
        args = {"config": CONFIG, "permit_id": PERMIT, "system": rover.MODEL_SYSTEM,
                "payload": {"venue": "Venue", "links": []} if payload is None else payload,
                "deadline": monotonic() + 10}
        args.update(overrides)
        return rover.model_completion(**args)

    def test_rover_requires_enable_exact_model_and_request_oidc(self):
        self.assertEqual(rover.configured(ENV, oidc_token="fixture-request-oidc"), CONFIG)
        for key, values in {
            "ROVER_CALENDAR_ENABLED": (None, "", "false", "True"),
            "ROVER_CALENDAR_MODEL": (None, "", "anthropic/claude-haiku-5.5",
                                     "openai/gpt-5.4-nano", "google/gemini-2.5-flash"),
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.assertIsNone(rover.configured({**ENV, key: value}, oidc_token="fixture"))
        for token in (None, "", " ", False):
            with self.subTest(token=token):
                self.assertIsNone(rover.configured(
                    {**ENV, "VERCEL_OIDC_TOKEN": "fixture-env-token",
                     "AI_GATEWAY_API_KEY": "fixture-api-key"}, oidc_token=token))

    def test_rover_never_falls_back_to_address_model_or_credentials(self):
        env = {"ROVER_CALENDAR_ENABLED": "true", "VENUE_RESEARCH_ENABLED": "true",
               "VENUE_RESEARCH_MODEL_PROVIDER": "vercel_gateway",
               "VENUE_RESEARCH_MODEL": MODEL, "VERCEL_OIDC_TOKEN": "fixture-env-token",
               "VENUE_AI_ANTHROPIC_API_KEY": "fixture-address-key"}
        self.assertIsNone(rover.configured(env, oidc_token="fixture"))
        self.assertIsNone(rover.configured({**env, "ROVER_CALENDAR_MODEL": "anthropic/paid"},
                                          oidc_token="fixture"))
        self.assertIsNone(rover.configured({**env, "ROVER_CALENDAR_MODEL": MODEL}))

    def test_rover_configuration_is_independent_of_address_settings(self):
        for provider in (None, "anthropic", "vercel_gateway", "unsupported"):
            with self.subTest(provider=provider):
                env = {**ENV, "VENUE_RESEARCH_ENABLED": "false",
                       "VENUE_RESEARCH_MODEL_PROVIDER": provider,
                       "VENUE_RESEARCH_MODEL": "anthropic/paid"}
                self.assertEqual(rover.configured(env, oidc_token="fixture-request-oidc"), CONFIG)

    def test_address_configuration_is_not_enabled_or_retargeted_by_rover(self):
        self.assertIsNone(venue_research.configured(ENV, oidc_token="fixture"))
        env = {**ENV, "VENUE_RESEARCH_ENABLED": "true",
               "VENUE_RESEARCH_MODEL_PROVIDER": "vercel_gateway",
               "VENUE_RESEARCH_TAVILY_API_KEY": "fixture-search"}
        self.assertIsNone(venue_research.configured(env, oidc_token="fixture"))
        self.assertEqual(venue_research.configured(
            {**env, "VENUE_RESEARCH_MODEL": MODEL}, oidc_token="fixture")["model"], MODEL)
        self.assertEqual(venue_research.configured(
            {**env, "VENUE_RESEARCH_MODEL": "anthropic/address-fixture"}, oidc_token="fixture"),
            {"model": "anthropic/address-fixture", "model_key": "fixture",
             "search_key": "fixture-search", "provider": "vercel_gateway"})

    def test_completion_rechecks_exact_model_and_nonempty_identity(self):
        configs = (None, {}, {**CONFIG, "model": "anthropic/claude-haiku-5.5"},
                   {**CONFIG, "model": "openai/gpt-5.4-nano"},
                   {**CONFIG, "model_key": ""}, {**CONFIG, "model_key": None})
        with patch.object(venue_research.requests, "post") as post:
            for config in configs:
                with self.subTest(config=config):
                    with self.assertRaisesRegex(ValueError, "^invalid_rover_model_request$"):
                        self.complete(config=config)
            post.assert_not_called()

    def test_completion_requires_uuid_permit_and_original_prompt(self):
        with patch.object(venue_research.requests, "post") as post:
            for change in ({"permit_id": "invalid"}, {"permit_id": None},
                           {"system": "A different task"}):
                with self.subTest(change=change):
                    with self.assertRaises(ValueError):
                        self.complete(**change)
            post.assert_not_called()

    def test_actual_completion_sends_bounded_gemini_messages_request(self):
        payload = {"venue": "Fixture Venue", "links": [{"id": "candidate", "label": "Program"}]}
        with patch.object(venue_research.requests, "post", return_value=Response(answer())) as post:
            self.assertEqual(self.complete(payload), '{"candidate_id":null}')
        post.assert_called_once()
        self.assertEqual(post.call_args.args, ("https://ai-gateway.vercel.sh/v1/messages",))
        opts = post.call_args.kwargs
        self.assertEqual(opts["headers"], {"anthropic-version": "2023-06-01",
                         "Authorization": "Bearer fixture-request-oidc"})
        self.assertEqual(opts["json"], {"model": MODEL, "max_tokens": 128,
                         "system": rover.MODEL_SYSTEM,
                         "messages": [{"role": "user", "content": json.dumps(payload)}],
                         "thinking": {"type": "disabled"}})
        self.assertEqual(opts["timeout"], 5)
        self.assertIn("Return only the JSON object, with no Markdown fences or other text.",
                      opts["json"]["system"])
        self.assertFalse(opts["allow_redirects"])
        self.assertTrue(opts["stream"])

    def test_messages_reject_incomplete_or_nontext_responses(self):
        bad = (None, [], {**answer(), "stop_reason": "max_tokens"},
               {**answer(), "stop_reason": "stop_sequence"},
               {"stop_reason": "end_turn", "content": []},
               {"stop_reason": "end_turn", "content": [None]},
               {"stop_reason": "end_turn", "content": [{"type": "thinking", "text": "hidden"}]},
               {"stop_reason": "end_turn", "content": [{"type": "text", "text": None}]},
               {"stop_reason": "end_turn", "content": answer()["content"] * 2})
        for body in bad:
            with self.subTest(body=body):
                with patch.object(venue_research.requests, "post", return_value=Response(body)) as post:
                    with self.assertRaisesRegex(ValueError, "^(incomplete_response|response_contract)$"):
                        self.complete()
                    post.assert_called_once()

    def test_input_byte_limit_and_output_token_limit_precede_http(self):
        with patch.object(venue_research.requests, "post") as post:
            with self.assertRaisesRegex(ValueError, "^model_input_bound$"):
                self.complete({"text": "x" * 16384})
            for tokens in (True, 0, 513):
                with self.subTest(tokens=tokens):
                    with self.assertRaisesRegex(ValueError, "^model_input_bound$"):
                        venue_research.gateway_messages({}, api_key="fixture", model=MODEL,
                            system="fixture", max_tokens=tokens, deadline_at=10, clock=lambda: 0)
            with self.assertRaisesRegex(ValueError, "^model_input_bound$"):
                venue_research.gateway_messages({}, api_key="fixture", model=MODEL,
                    system="é" * 8193, max_tokens=128, deadline_at=10, clock=lambda: 0)
            post.assert_not_called()

    def test_wire_response_byte_limit_is_preserved(self):
        body = json.dumps(answer("é" * 9000), ensure_ascii=False).encode()
        with patch.object(venue_research.requests, "post", return_value=Response(body)) as post:
            with self.assertRaisesRegex(ValueError, "^response_bound$"):
                self.complete()
            post.assert_called_once()

    def test_expired_deadline_prevents_http(self):
        with patch.object(venue_research.requests, "post") as post:
            with self.assertRaisesRegex(ValueError, "^deadline$"):
                self.complete(deadline=monotonic())
            post.assert_not_called()

    def test_provider_error_classification_survives_new_helper(self):
        response = Response({"error": "SECRET provider detail",
                             "type": "no_providers_available"}, status=403)
        with patch.object(venue_research.requests, "post", return_value=response) as post:
            with self.assertRaises(venue_research.ProviderError) as caught:
                self.complete()
            post.assert_called_once()
        self.assertEqual(caught.exception.safe_details(), {
            "status": 403, "code": "no_providers_available"})
        self.assertEqual(str(caught.exception), "provider_unavailable")
        self.assertNotIn("SECRET", repr(caught.exception.__dict__))

    def run_rover(self, *, admit, fetch):
        return rover.research_clean_miss(
            {"name": "Fixture Venue"}, "https://venue.example/",
            '<a href="/program">Program</a>', ticket="fixture-ticket", admit=admit,
            complete=lambda permit, system, payload, deadline: rover.model_completion(
                CONFIG, permit, system, payload, deadline), fetch=fetch,
            deadline=monotonic() + 10)

    def test_real_rover_completion_makes_one_call_then_independent_fetch(self):
        calls = []
        link = rover.candidates('<a href="/program">Program</a>', "https://venue.example/")[0]
        def admit(ticket):
            self.assertEqual(ticket, "fixture-ticket")
            calls.append("admit")
            return {"permit_id": PERMIT}
        def post(*args, **kwargs):
            calls.append("model")
            sent = json.loads(kwargs["json"]["messages"][0]["content"])
            self.assertEqual(sent, {"venue": "Fixture Venue",
                                   "links": [{"id": link["id"], "label": "Program"}]})
            return Response(answer(json.dumps({"candidate_id": link["id"]})))
        def fetch(url, accept, **kwargs):
            calls.append("fetch")
            self.assertEqual(url, "https://venue.example/program")
            self.assertTrue(kwargs["respect_robots"])
            self.assertEqual(kwargs["allowed_hosts"], ("venue.example",))
            raise PreviewError("robots_denied")
        with patch.object(venue_research.requests, "post", side_effect=post) as request:
            self.assertEqual(self.run_rover(admit=admit, fetch=fetch),
                             {"status": "denied", "reason": "robots_denied"})
            request.assert_called_once()
        self.assertEqual(calls, ["admit", "model", "fetch"])

    def test_real_rover_without_permit_never_calls_model(self):
        fetch = Mock(side_effect=AssertionError("no publisher fetch"))
        with patch.object(venue_research.requests, "post") as post:
            self.assertEqual(self.run_rover(admit=lambda _: None, fetch=fetch),
                             {"status": "review", "reason": "rover_not_admitted"})
            post.assert_not_called()
        fetch.assert_not_called()

    def test_real_rover_provider_error_logs_safe_fields_without_retry(self):
        response = Response({"error": {"type": "permission_error", "message": "SECRET"}}, status=403)
        admit = Mock(return_value={"permit_id": PERMIT})
        fetch = Mock(side_effect=AssertionError("no publisher fetch"))
        log = io.StringIO()
        with patch.object(venue_research.requests, "post", return_value=response) as post:
            with redirect_stdout(log):
                result = self.run_rover(admit=admit, fetch=fetch)
            post.assert_called_once()
        self.assertEqual(result, {"status": "retry", "reason": "rover_model_unavailable"})
        admit.assert_called_once()
        fetch.assert_not_called()
        self.assertEqual(log.getvalue(), 'rover_model_failure {"code":"permission_error","status":403}\n'
                         'rover_calendar_outcome {"candidate_count":1,"reason":"rover_model_unavailable",'
                         '"selection":"not_attempted","stage":"model","status":"retry"}\n')

    def test_real_rover_invalid_selection_does_not_retry_or_visit(self):
        for text in ('{"candidate_id":null}', '{"candidate_id":"invented"}',
                     '{"candidate_id":"x","url":"https://other.example/"}', 'not json'):
            with self.subTest(text=text):
                fetch = Mock(side_effect=AssertionError("no publisher fetch"))
                with patch.object(venue_research.requests, "post", return_value=Response(answer(text))) as post:
                    result = self.run_rover(admit=lambda _: {"permit_id": PERMIT}, fetch=fetch)
                    post.assert_called_once()
                self.assertEqual(result, {"status": "review", "reason": "rover_no_verified_selection"})
                fetch.assert_not_called()

    def test_address_transport_defaults_and_explicit_model_gate(self):
        for provider, model, endpoint, auth in (
            ("anthropic", "address-fixture", "https://api.anthropic.com/v1/messages", {"x-api-key": "fixture"}),
            ("vercel_gateway", "anthropic/address-fixture", "https://ai-gateway.vercel.sh/v1/messages",
             {"Authorization": "Bearer fixture"}),
        ):
            with self.subTest(provider=provider):
                with patch.object(venue_research.requests, "post", return_value=Response(answer("address"))) as post:
                    self.assertEqual(venue_research.anthropic_extract(
                        {"address": "fixture"}, api_key="fixture", model=model,
                        provider=provider, deadline_at=10, clock=lambda: 0), "address")
                post.assert_called_once()
                self.assertEqual(post.call_args.args[0], endpoint)
                self.assertEqual(post.call_args.kwargs["headers"], {"anthropic-version": "2023-06-01", **auth})
                body = post.call_args.kwargs["json"]
                self.assertEqual(body["model"], model)
                self.assertEqual(body["system"], venue_research.SYSTEM)
                self.assertEqual(body["max_tokens"], 512)
                if provider == "anthropic":
                    self.assertNotIn("thinking", body)
                else:
                    self.assertEqual(body["thinking"], {"type": "disabled"})
        with patch.object(venue_research.requests, "post") as post:
            with self.assertRaisesRegex(ValueError, "^model_provider_mismatch$"):
                venue_research.anthropic_extract({}, api_key="fixture", model="google/unapproved",
                    provider="vercel_gateway", deadline_at=10, clock=lambda: 0)
            post.assert_not_called()
