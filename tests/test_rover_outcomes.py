"""Rover outcomes expose stages without publisher or model payloads."""
from contextlib import redirect_stdout
import io
import json
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from roomquest import rover, venue_discovery, venue_research


SECRET = "fixture-private-sentinel"
PERMIT = "398adf59-2255-4351-8972-8f507a10b305"
TICKET = "57f7ca57-46a6-4ada-93e2-87c757924c02"
WEBSITE = "https://venue.example/"
PROGRAM = WEBSITE + "program"
CONFIG = {"model": rover.APPROVED_MODEL, "model_key": "oidc-" + SECRET}
HOME = ('<h1>Example Venue</h1><p>123 Publisher Street, Charlotte, NC</p>'
        '<a href="/program">Program</a>')
LISTING = """<main><h1>Upcoming events</h1>
<a href="/events/alpha">Alpha</a><time datetime="2026-12-01">December 1</time>
<a href="/events/bravo">Bravo</a><time datetime="2026-12-02">December 2</time>
<a href="/events/charlie">Charlie</a><time datetime="2026-12-03">December 3</time>
</main>"""


class Response:
    def __init__(self, body, status=200):
        self.status_code = status
        self.body = json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def iter_content(self, chunk_size):
        yield self.body


def messages(text):
    return {"stop_reason": "end_turn", "content": [{"type": "text", "text": text}]}


class RoverOutcomeTests(unittest.TestCase):
    def setUp(self):
        budget = patch.object(venue_research.feedzilla_resources, "model_reservation",
                              return_value=(Mock(), {"input": "0.0000001", "output": "0.0000004"}))
        budget.start()
        self.addCleanup(budget.stop)

    def outcome(self, output):
        lines = output.splitlines()
        records = [json.loads(line.split(" ", 1)[1]) for line in lines
                   if line.startswith("rover_calendar_outcome ")]
        self.assertEqual(len(records), 1)
        for value in (SECRET, TICKET, PERMIT, WEBSITE, PROGRAM, rover.MODEL_SYSTEM):
            self.assertNotIn(value, output)
        record = records[0]
        self.assertGreaterEqual(record["candidate_count"], 0)
        self.assertLessEqual(record["candidate_count"], rover.MAX_LINKS)
        return record

    def research(self, text=None, *, body=LISTING, permit=True, html=HOME,
                 provider_status=200, deadline=None):
        events = []
        output = io.StringIO()
        admit = Mock(side_effect=lambda ticket: (
            events.append("admit") or ({"permit_id": PERMIT} if permit else None)))

        def post(url, **options):
            events.append("model")
            request = options["json"]
            self.assertEqual(request["model"], rover.APPROVED_MODEL)
            self.assertEqual(request["max_tokens"], 128)
            self.assertEqual(request["thinking"], {"type": "disabled"})
            payload = json.loads(request["messages"][0]["content"])
            response_text = (json.dumps({"candidate_id": payload["links"][0]["id"]})
                             if text is None else text)
            if provider_status != 200:
                return Response({"error": {"code": "customer_verification_required",
                                           "message": SECRET}}, provider_status)
            return Response(messages(response_text))

        def fetch(url, accept, **options):
            events.append("fetch")
            self.assertEqual(url, PROGRAM)
            self.assertTrue(options["respect_robots"])
            self.assertEqual(options["allowed_hosts"], ("venue.example",))
            return body

        with patch.object(venue_research.requests, "post", side_effect=post) as http, \
                redirect_stdout(output):
            result = rover.research_clean_miss(
                {"name": "Example Venue " + SECRET}, WEBSITE, html, ticket=TICKET,
                admit=admit, complete=lambda permit_id, system, payload, until:
                    rover.model_completion(CONFIG, permit_id, system, payload, until),
                fetch=fetch, deadline=monotonic() + 10 if deadline is None else deadline)
        return result, self.outcome(output.getvalue()), events, admit.call_count, http.call_count

    def test_selected_then_validation_miss_is_distinct_from_abstention(self):
        result, trace, events, _, calls = self.research(body="<h1>About " + SECRET + "</h1>")
        self.assertEqual(result, {"status": "review", "reason": "calendar_not_verified"})
        self.assertEqual(trace, {"candidate_count": 1, "selection": "selected",
                                "candidate_id": rover.candidates(HOME, WEBSITE)[0]["id"],
                                "stage": "validation", "status": "review",
                                "reason": "calendar_not_verified"})
        self.assertEqual(events, ["admit", "model", "fetch"])
        self.assertEqual(calls, 1)

    def test_explicit_null_is_abstention_without_publisher_fetch(self):
        result, trace, events, _, calls = self.research('{"candidate_id":null}')
        self.assertEqual(result, {"status": "review", "reason": "rover_no_verified_selection"})
        self.assertEqual(trace, {"candidate_count": 1, "selection": "abstained",
                                "stage": "model", "status": "review",
                                "reason": "rover_no_verified_selection"})
        self.assertEqual(events, ["admit", "model"])
        self.assertEqual(calls, 1)

    def test_invalid_output_never_logs_a_returned_id_or_fetches(self):
        accepted = rover.candidates(HOME, WEBSITE)[0]["id"]
        for response in (SECRET, json.dumps({"candidate_id": SECRET}),
                         json.dumps({"candidate_id": "0" * 24}),
                         json.dumps({"candidate_id": accepted, "url": PROGRAM + SECRET}),
                         '{"candidate_id":null,"extra":true}',
                         "```json\n{\"candidate_id\":null}\n```",
                         SECRET * (rover.MAX_RESPONSE // len(SECRET) + 1), "\ud800"):
            with self.subTest(response=response[:80]):
                result, trace, events, _, calls = self.research(response)
                self.assertEqual(result, {"status": "review", "reason": "rover_no_verified_selection"})
                self.assertEqual(trace["selection"], "invalid_response")
                self.assertNotIn("candidate_id", trace)
                self.assertEqual(events, ["admit", "model"])
                self.assertEqual(calls, 1)

    def test_valid_candidate_retains_handoff_and_records_validation_kind(self):
        result, trace, events, _, calls = self.research()
        self.assertEqual(result, {"status": "candidate", "url": PROGRAM, "kind": "html_listing"})
        self.assertEqual(trace, {"candidate_count": 1, "selection": "selected",
                                "candidate_id": rover.candidates(HOME, WEBSITE)[0]["id"],
                                "stage": "validation", "status": "candidate", "kind": "html_listing"})
        self.assertEqual(events, ["admit", "model", "fetch"])
        self.assertEqual(calls, 1)

    def test_provider_failure_preserves_retry_and_one_model_call(self):
        result, trace, events, _, calls = self.research(provider_status=403)
        self.assertEqual(result, {"status": "retry", "reason": "rover_model_unavailable"})
        self.assertEqual(trace, {"candidate_count": 1, "selection": "not_attempted",
                                "stage": "model", "status": "retry", "reason": "rover_model_unavailable"})
        self.assertEqual(events, ["admit", "model"])
        self.assertEqual(calls, 1)

    def test_no_permit_never_calls_model_or_publisher(self):
        result, trace, events, admissions, calls = self.research(permit=False)
        self.assertEqual(result, {"status": "review", "reason": "rover_not_admitted"})
        self.assertEqual(trace, {"candidate_count": 1, "selection": "not_attempted",
                                "stage": "admission", "status": "review", "reason": "rover_not_admitted"})
        self.assertEqual(events, ["admit"])
        self.assertEqual((admissions, calls), (1, 0))

    def test_no_candidates_and_expired_deadline_never_spend_permit(self):
        for options, reason in (({"html": "<h1>" + SECRET + "</h1>"}, "rover_no_candidates"),
                                ({"deadline": monotonic() - 1}, "source_fetch_deadline")):
            with self.subTest(reason=reason):
                result, trace, events, admissions, calls = self.research(**options)
                self.assertEqual(result["reason"], reason)
                self.assertEqual(trace["reason"], reason)
                self.assertEqual(trace["stage"], "input")
                self.assertEqual(trace["candidate_count"], 0)
                self.assertEqual(trace["selection"], "not_attempted")
                self.assertEqual((events, admissions, calls), ([], 0, 0))

    def test_candidate_count_is_the_bounded_model_input(self):
        html = "".join(f'<a href="/program-{i}">Program {i}</a>' for i in range(200))
        _, trace, events, _, calls = self.research('{"candidate_id":null}', html=html)
        self.assertEqual(trace["candidate_count"], rover.MAX_LINKS)
        self.assertEqual(events, ["admit", "model"])
        self.assertEqual(calls, 1)

    def test_unsupported_validator_fields_are_not_logged_or_changed(self):
        result = {"status": "review", "reason": SECRET, "kind": SECRET, "url": PROGRAM}
        with patch.object(rover, "inspect_selection", return_value=result):
            observed, trace, events, _, _ = self.research()
        self.assertIs(observed, result)
        self.assertEqual(trace["reason"], "unclassified")
        self.assertNotIn("kind", trace)
        self.assertEqual(events, ["admit", "model"])

    def test_real_gateway_validation_and_worker_finish_handoff(self):
        lead = {"name": "Example Venue", "address": "123 Publisher Street, Charlotte, NC",
                "website": WEBSITE, "event_url": "", "rover_eligible": True}
        expected_id = rover.candidates(HOME, WEBSITE)[0]["id"]
        events = []
        finish = []
        output = io.StringIO()

        def rpc(name, params, **options):
            if name == "community_collector_claim_api_venue_discovery":
                events.append("claim")
                self.assertEqual(params, {"p_ticket": TICKET})
                return lead
            if name == "community_collector_admit_rover_calendar":
                events.append("admit")
                self.assertEqual(params, {"p_ticket": TICKET, "p_model": rover.APPROVED_MODEL})
                return {"permit_id": PERMIT}
            self.assertEqual(name, "community_collector_finish_api_venue_discovery")
            events.append("finish")
            finish.append(params)
            return {"status": "submitted"}

        def fetch(url, accept, **options):
            self.assertTrue(options["respect_robots"])
            self.assertEqual(options["allowed_hosts"], ("venue.example",))
            if url == WEBSITE:
                events.append("homepage")
                return HOME
            self.assertEqual(url, PROGRAM)
            events.append("validation")
            return LISTING

        def post(url, **options):
            events.append("model")
            self.assertEqual(url, "https://ai-gateway.vercel.sh/v1/messages")
            body = options["json"]
            self.assertEqual(body["model"], rover.APPROVED_MODEL)
            self.assertEqual(body["max_tokens"], 128)
            self.assertEqual(body["thinking"], {"type": "disabled"})
            payload = json.loads(body["messages"][0]["content"])
            self.assertEqual(payload["links"], [{"id": expected_id, "label": "Program"}])
            return Response(messages(json.dumps({"candidate_id": expected_id})))

        env = {"ROVER_CALENDAR_ENABLED": "true", "ROVER_CALENDAR_MODEL": rover.APPROVED_MODEL}
        # Inject only the existing publisher fetch argument. All discovery,
        # selection, Messages parsing, validation, and finish assembly are real.
        with patch.dict("os.environ", env, clear=True), \
                patch.object(venue_discovery.discover, "__defaults__", (fetch,)), \
                patch.object(venue_discovery, "supabase_rpc", side_effect=rpc), \
                patch.object(venue_research.requests, "post", side_effect=post) as http, \
                redirect_stdout(output):
            result = venue_discovery.run(TICKET, oidc_token=CONFIG["model_key"])
        self.assertEqual(result, {"outcome": "submitted"})
        self.assertEqual(http.call_count, 1)
        self.assertEqual(events, ["claim", "homepage", "admit", "model", "validation", "finish"])
        self.assertEqual(finish, [{"p_ticket": TICKET, "p_outcome": "verified",
                                  "p_website_url": WEBSITE, "p_feed_url": PROGRAM,
                                  "p_proof": "name_and_street", "p_reason": "html_listing_found"}])
        trace = self.outcome(output.getvalue())
        self.assertEqual(trace["candidate_id"], expected_id)
        self.assertEqual((trace["stage"], trace["status"], trace["kind"]),
                         ("validation", "candidate", "html_listing"))
