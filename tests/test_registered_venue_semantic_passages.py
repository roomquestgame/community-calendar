"""Shared registered venue evidence admission, independent of feed adapter."""
import json
from unittest.mock import Mock

import pytest
from roomquest.venue_research import passages_from_page, research

SCOPE = {"permit_id":"p", "venue":"Brooklyn Athletic Center", "locality":"Brooklyn",
         "region":"NY", "country":"US", "hosts":["venue.example"], "scope_version":"registered_venue_v1"}
URL = "https://venue.example/locations"
CLAIM = {"venue_name": SCOPE["venue"], "venue_key":"fixture", "lease_id":"lease"}
STREET = "123 Main Street"
ADDRESS = f"{STREET}, Brooklyn, NY 11201"

def evaluate(html, **patch):
    def complete(payload):
        p = payload["passages"][0]
        return json.dumps({"passage_id":p["id"],"street":STREET,"locality":"Brooklyn",
                           "postal_code":"11201","quote":p["text"], **patch})
    model = Mock(side_effect=complete)
    result = research(CLAIM, admit=lambda _:SCOPE, search=lambda *a,**k:[URL],
                      fetch=lambda *a,**k:html, complete=model,model="fixture",deadline=30,clock=lambda:0)
    return result, model

@pytest.mark.parametrize("html", [
    f"<main><h1>Locations</h1><h3>Brooklyn Athletic Center</h3><address>{ADDRESS}</address><h3>Other venue</h3><p>456 Other Road, Brooklyn, NY</p></main>",
    f"<main><h1>Directory</h1><table><tr><th>Brooklyn Athletic Center</th><td>{ADDRESS}</td></tr><tr><th>Other venue</th><td>456 Other Road, Brooklyn, NY</td></tr></table></main>",
    f"<main><h2>Brooklyn Athletic Center</h2><p>{ADDRESS}</p></main>",
    f"<main><h4>Brooklyn Athletic Center</h4><div><address>{ADDRESS}</address></div></main>",
    f"<main><address><strong>Brooklyn Athletic Center</strong> {ADDRESS}</address></main>",
    f"<main><header><h1>Brooklyn Athletic Center</h1></header><section><address>{ADDRESS}</address></section></main>",
])
def test_explicit_named_block_admits_existing_model_and_proposal(html):
    result, model = evaluate(html)
    assert result["status"] == "proposed"
    assert result["candidate"]["address"] == ADDRESS
    assert result["candidate"]["evidence_name"] == SCOPE["venue"]
    model.assert_called_once()

@pytest.mark.parametrize("html", [
    f"<main><h3>Brooklyn Athletic Center</h3><h3>Other venue</h3><address>{ADDRESS}</address></main>",
    f"<main><h3>Brooklyn Athletic Center Annex</h3><address>{ADDRESS}</address></main>",
    f"<main><h3>Brooklyn Athletic Center</h3><footer>{ADDRESS}</footer></main>",
    f"<main><table><tr><th>Brooklyn Athletic Center</th></tr><tr><td>{ADDRESS}</td></tr></table></main>",
    f"<main><h3>Brooklyn Athletic Center</h3><div><h4>Other venue</h4><address>{ADDRESS}</address></div></main>",
    f"<main><h3>Other venue</h3><p>Brooklyn Athletic Center {ADDRESS}</p></main>",
])
def test_no_cross_location_or_footer_evidence(html):
    result, model = evaluate(html)
    assert result["reason"] == "no_scoped_passage"
    model.assert_not_called()

def test_multiple_conflicting_named_rows_never_call_model():
    html=f"<main><table><tr><th>Brooklyn Athletic Center</th><td>{ADDRESS}</td></tr><tr><th>Brooklyn Athletic Center</th><td>456 Other Road, Brooklyn, NY 11201</td></tr></table></main>"
    result, model = evaluate(html)
    assert result["reason"] == "conflicting_evidence"
    model.assert_not_called()

def test_overfull_evidence_is_not_truncated_to_first_two():
    rows="".join(f"<tr><th>Brooklyn Athletic Center</th><td>{n} Main Street, Brooklyn, NY 11201</td></tr>" for n in (123,456,789))
    result, model = evaluate("<main><table>"+rows+"</table></main>")
    assert result["reason"] == "incomplete_evidence_set"
    model.assert_not_called()

def test_wrong_region_and_invented_quote_remain_held():
    wrong="<main><h3>Brooklyn Athletic Center</h3><address>123 Main Street, Brooklyn, OH 11201</address></main>"
    assert evaluate(wrong)[0]["status"] == "held"
    correct=f"<main><h3>Brooklyn Athletic Center</h3><address>{ADDRESS}</address></main>"
    assert evaluate(correct,quote="invented quote")[0]["status"] == "held"

def test_legacy_nonregistered_scope_not_broadened():
    html=f"<main><h3>Brooklyn Athletic Center</h3><address>{ADDRESS}</address></main>"
    scope={k:v for k,v in SCOPE.items() if k!="scope_version"}
    assert passages_from_page(html,URL,scope)==[]


@pytest.mark.parametrize("street,accepted", [("10613 NY Route 98",True),("1500 Interstate 20",True),("1498 OH 511",False)])
def test_numbered_routes_must_agree_with_exact_region(street, accepted):
    html=f"<main><h3>Brooklyn Athletic Center</h3><address>{street}, Brooklyn, NY 11201</address></main>"
    result, _ = evaluate(html, street=street)
    assert (result["status"] == "proposed") is accepted
