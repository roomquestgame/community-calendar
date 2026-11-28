"""Previously reviewed NYC names still require current, exact directory proof."""
import ast
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from unittest.mock import Mock

import pytest

from roomquest import nyc_official_venue as n
from roomquest import nyc_reviewed_directory as reviewed


def claim_for(profile):
    name = profile["venue_name"]
    event = "https://www.nycgovparks.org/events/2026/12/02/fixture"
    scope = {"scope_version": n.VERSION, "venue": name, "evidence_venue": name,
             "locality": n.BOROUGHS[profile["borough"]], "region": "NY", "country": "US",
             "hosts": list(n.HOSTS)}
    return {"venue_key": "fixture", "lease_id": "fixture-lease", "provider": "nyc_event_calendar",
            "venue_name": name, "raw_address": profile["raw_address"], "publisher_name": "NYC Gov",
            "event_url": event, "research_scope": scope, "research_eligible": True,
            "location_identity": {"adapter": "nyc_event_calendar", "source_key": "nyc_event_calendar_public",
                                  "name": name, "address": profile["raw_address"], "event_url": event,
                                  "borough": profile["borough"]}}


@pytest.mark.parametrize("profile", reviewed.ALIASES, ids=lambda p: p["venue_name"])
def test_reviewed_alias_revalidates_exact_live_uid_and_preserves_address_contract(profile):
    claim, row = claim_for(profile), profile["directory_record"]
    fetch = Mock(return_value=json.dumps([row]))
    answer = n.resolve_official(claim, fetch=fetch, deadline_at=15)
    assert answer["directory_record"] == row
    assert answer["evidence_name"] == profile["venue_name"]
    assert answer["address"] == f"{row['addressnum']} {row['streetname']}, {row['city']}, NY {row['zipcode']}"
    assert answer["evidence_url"] == n.API + "?uid=" + row["uid"]
    fetch.assert_called_once()
    args, kwargs = fetch.call_args
    assert parse_qs(urlparse(args[0]).query) == {
        "$select": [",".join(n.FIELDS)], "uid": [row["uid"]], "$limit": ["2"]}
    assert args[1] == "application/json"
    assert kwargs == {"respect_robots": True, "deadline_at": 15, "allowed_hosts": (n.HOST,),
                      "follow_redirects": False}


@pytest.mark.parametrize("field", n.FIELDS)
@pytest.mark.parametrize("profile", reviewed.ALIASES, ids=lambda p: p["venue_name"])
def test_changed_live_identity_or_address_is_held_without_old_address_fallback(field, profile):
    changed = {**profile["directory_record"], field: "different"}
    with pytest.raises(n.DirectoryConflict, match="reviewed_directory_changed"):
        n.resolve_official(claim_for(profile), fetch=Mock(return_value=json.dumps([changed])), deadline_at=15)


@pytest.mark.parametrize("rows", [[], [{}, {}], [{"uid": "missing-required-fields"}]])
def test_absent_duplicate_or_partial_reviewed_record_is_held(rows):
    with pytest.raises(n.DirectoryConflict, match="reviewed_directory_changed"):
        n.resolve_official(claim_for(reviewed.ALIASES[0]), fetch=Mock(return_value=json.dumps(rows)), deadline_at=15)


@pytest.mark.parametrize("profile", reviewed.ALIASES, ids=lambda p: p["venue_name"])
def test_alias_requires_exact_name_raw_address_borough_and_provider_scope(profile):
    assert reviewed.record_for(profile["venue_name"].lower(), profile["raw_address"], profile["borough"]) is None
    assert reviewed.record_for(profile["venue_name"], "Meeting room", profile["borough"]) is None
    other_borough = "Mn" if profile["borough"] != "Mn" else "Bk"
    assert reviewed.record_for(profile["venue_name"], profile["raw_address"], other_borough) is None
    claim = claim_for(profile)
    assert n.reviewed_directory_record({**claim, "provider": "other"}) is None
    assert n.reviewed_directory_record({**claim, "event_url": "https://example.org/events/fixture"}) is None
    assert n.reviewed_directory_record({**claim, "publisher_name": "Other publisher"}) is None
    assert reviewed.record_for("Great Lawn", "Great Lawn in Astoria Park", "Qn") is None
    assert reviewed.record_for("Rockefeller Plaza", "48th–51st Streets", "Mn") is None


def test_alias_manifest_contains_only_exact_non_approximate_existing_reviews():
    source = Path(__file__).resolve().parents[1] / "roomquest/new_york_outdoors_final.py"
    tree = ast.parse(source.read_text())
    places = next(ast.literal_eval(node.value) for node in tree.body
                  if isinstance(node, ast.Assign)
                  and any(isinstance(target, ast.Name) and target.id == "PLACES" for target in node.targets))
    identities = {(p["venue_name"], p["raw_address"], p["borough"]) for p in reviewed.ALIASES}
    assert len(identities) == len(reviewed.ALIASES) == 25
    for item in reviewed.ALIASES:
        # The NYC API currently preserves a literal JSON-style slash escape
        # in P.S.\\/I.S. 109; the earlier Parks source had already decoded it.
        matches = [p for p in places if p.get("native_name", "").replace("\\/", "/") == item["venue_name"].replace("\\/", "/")
                   and p.get("approximate") is False
                   and p.get("evidence_url", "").endswith("/Facilities-Database/ji82-xba5")]
        assert len(matches) == 1, item["venue_name"]
        # Street spelling may differ (6 Avenue / Sixth Avenue), but the exact
        # reviewed number and ZIP must agree with the current official record.
        assert matches[0]["venue_address"].startswith(item["directory_record"]["addressnum"] + " ")
        assert matches[0]["venue_address"].endswith(item["directory_record"]["zipcode"])


def test_provider_literal_slash_escape_is_bound_exactly():
    profile = next(p for p in reviewed.ALIASES if p["venue_name"].endswith("I.S. 109"))
    assert profile["venue_name"] == "P.S.\\/I.S. 109"
    assert reviewed.record_for("P.S./I.S. 109", "P.S./I.S. 109", "Bk") is None


def test_ordinary_scoped_claim_submits_directory_proof_without_search_or_model(monkeypatch):
    from roomquest import venue_resolver as worker, venue_research as research
    profile = reviewed.ALIASES[0]
    database = Mock(return_value={"recorded": True})
    monkeypatch.setenv("FORWARD_GEOCODER_ENABLED", "true")
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setattr(research, "configured", lambda **_: {"model": "fixture-model"})
    monkeypatch.setattr(research, "search_urls", Mock(side_effect=AssertionError("deterministic proof needs no search")))
    monkeypatch.setattr(research, "anthropic_extract", Mock(side_effect=AssertionError("deterministic proof needs no model")))
    monkeypatch.setattr(worker, "fetch_publisher", Mock(return_value=json.dumps([profile["directory_record"]])))
    answer = worker.run_batch(database=database, clock=lambda: 0, deadline_seconds=28,
                              trigger_claims=[claim_for(profile)])
    assert answer["resolved"] == 1 and answer["errors"] == 0
    assert [c.args[0] for c in database.call_args_list] == ["submit"]
    assert database.call_args.args[1]["directory_record"] == profile["directory_record"]


def test_safe_transport_diagnostics_keep_causes_without_exception_payloads(capsys):
    from roomquest import venue_resolver as worker
    from roomquest.preview_worker import PreviewError
    worker.log_resolution_failure(PreviewError("invalid_source_encoding"), "venue")
    worker.log_resolution_failure(PreviewError("publisher_http_404"), "venue")
    worker.log_resolution_failure(ValueError("secret://token?private=123"), "directory")
    output = capsys.readouterr().out
    assert "invalid_source_encoding" in output and "publisher_http_404" in output
    assert "invalid_evidence" in output
    assert "secret" not in output and "private" not in output and "123" not in output
