"""Rejected provider addresses are bounded private evidence, not acceptance."""
import json
import pytest
from roomquest.forward_geocoder import (
    _result_diagnostic, _record_failure, sanitize_diagnostic, sanitize_us_candidate,
    address_matches,
)


def response():
    return {"results": [{"address_components": {
        "number": "204", "predirectional": "Northeast", "street": "Central",
        "suffix": "Ave", "city": "Amite", "state_province": "LA",
        "zip": "70422", "country": "US", "raw": "not retained"},
        "location": {"lat": 30.7, "lng": -90.5}, "accuracy": 1,
        "accuracy_type": "rooftop"}]}


def diagnostic():
    return _result_diagnostic(response(), "204 NE Central Ave,Amite,LA", "US", 200)


def test_exact_components_do_not_accept_rejected_street():
    payload = response()
    assert not address_matches(payload["results"][0], "204 NE Central Ave,Amite,LA")
    d = diagnostic()
    assert d["cause"] == "result_mismatch" and not d["street_match"]
    assert d["candidate"]["address_components"] == {
        "number": "204", "predirectional": "Northeast", "street": "Central",
        "suffix": "Ave", "city": "Amite", "state_province": "LA", "zip": "70422"}
    assert not address_matches(payload["results"][0], "204 NE Central Ave,Amite,LA")


@pytest.mark.parametrize("value", ["X"*97, "Central\nSecret", "Central\tStreet", "Central\x7f", 23, {}, None, ""])
def test_invalid_field_is_dropped_without_losing_valid_fields(value):
    d = diagnostic()["candidate"]
    d["address_components"]["street"] = value
    clean = sanitize_us_candidate(d)["address_components"]
    assert "street" not in clean and clean["number"] == "204"


def test_bounds_unknown_keys_and_exact_spelling():
    c = diagnostic()["candidate"]
    c["address_components"] = {"street": "X"*96, "city": "  Amite  ", "secret": "no",
                               "state_province": "Louisiana", "zip": "70422-1234"}
    assert sanitize_us_candidate(c)["address_components"] == {
        "street": "X"*96, "city": "  Amite  ", "zip": "70422-1234"}


def test_invalid_candidate_or_other_country_cannot_carry_address():
    d = diagnostic()
    d["candidate"]["country_code"] = "GB"
    assert "candidate" not in sanitize_diagnostic(d)
    d = diagnostic(); d["cause"] = "provider_error"
    assert sanitize_diagnostic(d) == {}
    d["cause"] = "http_rejected"
    assert "candidate" not in sanitize_diagnostic(d)


def test_private_rpc_receives_components_but_runtime_log_does_not(capsys):
    sent = []
    _record_failure(lambda action, payload: sent.append((action, payload)),
                    {"venue_key": "key", "request_id": "request"}, "ambiguous", diagnostic())
    assert sent[0][1]["diagnostic"]["candidate"]["address_components"]["street"] == "Central"
    log = capsys.readouterr().out
    assert "Central" not in log and "Northeast" not in log and "address_components" not in log
    assert "candidate" not in json.loads(log)["diagnostic"]
