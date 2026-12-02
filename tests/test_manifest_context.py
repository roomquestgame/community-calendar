"""No-network proof that parser changes retain only exact normalized bodies."""
import unittest
from unittest.mock import patch
from roomquest import incremental_snapshot as inc

CLAIM = {"version": 1, "policy_context": "a" * 64}
TICKET = {"p_category": "wordpress", "p_ticket": "lease"}
SOURCE = {"kind": "json", "platform_adapter": "wordpress", "source_key": "municipal_fixture", "feed_url": "https://publisher.test/events", "incremental_snapshot": CLAIM}
EVENT = {"id": "one", "starts_at": "2027-01-01T10:00:00+00:00", "title": "Market", "lat": None, "lng": None}

def output(events):
    return {"p_error": None, "p_future_count": len(events), "p_venue_count": sum(e.get("lat") is not None for e in events)}

def saved_source(source=SOURCE, events=None):
    events = [EVENT] if events is None else events
    snapshot = inc.Snapshot(source, TICKET, CLAIM)
    receipt = snapshot.receipt(snapshot.plan(events, output(events)))
    return {**source, "incremental_snapshot": {**receipt, "baseline_id": "00000000-0000-0000-0000-000000000001"}}

class ManifestContextTests(unittest.TestCase):
    def test_package_change_keeps_exact_normalized_baseline(self):
        with patch.object(inc, "_global_parser_context", return_value="old"):
            source = saved_source()
        with patch.object(inc, "_global_parser_context", return_value="new") as parser:
            snap = inc.Snapshot(source, TICKET, source["incremental_snapshot"])
            self.assertEqual(snap.plan([EVENT], output([EVENT]))["changed"], [])
            parser.assert_not_called()

    def test_changed_and_new_facts_are_still_staged(self):
        source = saved_source()
        snap = inc.Snapshot(source, TICKET, source["incremental_snapshot"])
        for field, value in [("title", "Changed"), ("starts_at", "2027-01-02T10:00:00+00:00"), ("lat", 35), ("description", "New prose"), ("image_url", "https://publisher.test/new.jpg"), ("status", "cancelled")]:
            event = {**EVENT, field: value}
            self.assertEqual(len(snap.plan([event], output([event]))["changed"]), 1, field)
        event = {**EVENT, "id": "two"}
        plan = snap.plan([EVENT, event], output([EVENT, event]))
        self.assertEqual([r["event"]["id"] for r in plan["changed"]], ["two"])

    def test_membership_removal_remains_in_complete_manifest(self):
        source = saved_source()
        snap = inc.Snapshot(source, TICKET, source["incremental_snapshot"])
        self.assertEqual(snap.plan([], output([])), {"events": [], "changed": []})

    def test_source_configuration_still_invalidates(self):
        source = saved_source()
        for change in [{"feed_url": "https://publisher.test/new"}, {"timezone": "Europe/London"}, {"source_key": "different"}]:
            changed = {**source, **change}
            snap = inc.Snapshot(changed, TICKET, changed["incremental_snapshot"])
            self.assertEqual(len(snap.plan([EVENT], output([EVENT]))["changed"]), 1)

    def test_incomplete_duplicate_oversized_and_failed_plans_are_rejected(self):
        snap = inc.Snapshot(SOURCE, TICKET, CLAIM)
        self.assertIsNone(snap.plan([EVENT], {**output([EVENT]), "p_future_count": 2}))
        self.assertIsNone(snap.plan([EVENT, EVENT], output([EVENT, EVENT])))
        self.assertIsNone(snap.plan([EVENT] * 501, output([EVENT] * 501)))
        self.assertIsNone(snap.plan([EVENT], {**output([EVENT]), "p_error": "failed"}))

    def test_enrolled_ical_context_is_preserved(self):
        source = {**SOURCE, "kind": "ical", "platform_adapter": "ical", "source_key": "municipal_0123456789abcdef01234567", "ical_optimization_enabled": True}
        self.assertEqual(inc.manifest_context(source), inc.parser_context(source))

    def test_legacy_baseline_is_not_silently_reinterpreted(self):
        source = saved_source()
        source["incremental_snapshot"]["context_hash"] = "b" * 64
        snap = inc.Snapshot(source, TICKET, source["incremental_snapshot"])
        self.assertEqual(len(snap.plan([EVENT], output([EVENT]))["changed"]), 1)

    def test_detail_evidence_still_invalidates_on_parser_change(self):
        source = {**SOURCE, "kind": "xml", "platform_adapter": "growthzone"}
        ticket = {**TICKET, "p_category": "chambermaster"}
        url, accept = "https://publisher.test/detail", "text/calendar"
        detail = {"kind": "chambermaster_ical_v1", "id": EVENT["id"], "starts_at": EVENT["starts_at"], "status": "scheduled", "venue_address": "1 Main St", "lat": None, "lng": None}
        with patch.object(inc, "_global_parser_context", return_value="old"), inc.capture_snapshot(source, ticket) as snap:
            with inc.detail_request(url, accept, EVENT):
                snap.record_body(url, accept, b"ics", {"ETag": '"v1"'})
                snap.remember_detail(url, accept, detail)
            receipt = snap.receipt(snap.plan([EVENT], output([EVENT])))
        source = {**source, "incremental_snapshot": {**receipt, "baseline_id": "00000000-0000-0000-0000-000000000001"}}
        for parser_context, reuse in [("old", True), ("new", False)]:
            with patch.object(inc, "_global_parser_context", return_value=parser_context), inc.capture_snapshot(source, ticket) as snap:
                self.assertEqual(snap.plan([EVENT], output([EVENT]))["changed"], [])
                with inc.detail_request(url, accept, EVENT):
                    self.assertEqual(bool(snap.conditional_headers(url, accept)), reuse)

if __name__ == "__main__":
    unittest.main()
