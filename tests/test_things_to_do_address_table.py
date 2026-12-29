from pathlib import Path

from roomquest import things_to_do_localities as localities
from roomquest import things_to_do_templates as templates
from roomquest.things_to_do_extract import read_page

FIX = Path(__file__).parent / "fixtures"
URL = "https://www.boston.gov/parks-and-playgrounds"
CONTEXT = {"source_key": "web:bos", "parser": "general", "city": "Boston", "state": "MA",
           "locality_key": "boston-metro-ma", "url_prefixes": [URL]}


def test_boston_table_rows_become_places():
    reading = read_page((FIX / "boston_parks_table.html").read_text(), URL, CONTEXT)
    assert reading.template == "address_table"
    by_title = {r["title"]: r for r in reading.records}
    assert set(by_title) == {"Cassidy Playground", "Fidelis Way Park", "Frieda Garcia Park",
                             "Myrtle Street Playground"}
    cassidy = by_title["Cassidy Playground"]
    assert cassidy["location_text"] == "379 Chestnut Hill Avenue, Boston, MA"
    assert cassidy["description"] == "Facilities: Athletic Field, Restroom, Tennis"
    assert cassidy["location_evidence"]["method"] == "listing_address_table"
    assert by_title["Frieda Garcia Park"]["location_text"] == "95-111 Clarendon Street, Boston, MA"
    # Skipped: not an activity name (Fern Square), two addresses in a cell
    # (Boston Common), and no street of its own (Copp's Hill).


def _records(raw, context=CONTEXT):
    page = templates.Page(raw, URL, context, lambda url, ctx: True)
    reader = templates.AddressTable()
    return reader.records(page) if reader.detect(page) else []


def test_needs_reviewed_profile_with_the_source_city():
    raw = (FIX / "boston_parks_table.html").read_text()
    assert _records(raw, {**CONTEXT, "locality_key": ""}) == []
    assert _records(raw, {**CONTEXT, "city": "Providence"}) == []


def test_needs_name_and_address_columns_and_three_rows():
    two = ("<html><body><main><table><thead><tr><th>Park Name</th><th>Address</th></tr></thead><tbody>"
           "<tr><td>A Park</td><td>1 Main Street</td></tr><tr><td>B Park</td><td>2 Main Street</td></tr>"
           "</tbody></table></main></body></html>")
    assert _records(two) == []
    hours = two.replace("Address", "Hours")
    assert _records(hours.replace("</tbody>", "<tr><td>C Park</td><td>3 Main Street</td></tr></tbody>")) == []


def test_boston_profile():
    bos = localities.PROFILES["boston-metro-ma"]
    assert bos["state"] == "MA" and {"boston", "dorchester", "cambridge"} <= bos["towns"]
    for z in ("02108", "02134", "02139", "02445", "02474"):
        assert bos["zip"].match(z), z
    for z in ("01901", "02601", "03101"):
        assert not bos["zip"].match(z), z


def test_cell_with_two_house_numbers_is_skipped():
    rows = "".join(f"<tr><td>{n} Park</td><td>{a}</td></tr>" for n, a in (
        ("Alpha", "1 Main Street"), ("Beta", "2 Main Street"), ("Gamma", "3 Main Street"),
        ("Golf", "420 West Street 260 West Street"), ("Pond", "345 Jamaica Way 507 Jamaica Way")))
    raw = ("<html><body><main><table><thead><tr><th>Park Name</th><th>Address</th></tr></thead>"
           f"<tbody>{rows}</tbody></table></main></body></html>")
    assert [r["title"] for r in _records(raw)] == ["Alpha Park", "Beta Park", "Gamma Park"]
    # A range and a lettered number are still one address.
    assert len(templates.TABLE_NUMBER.findall("95-111 Clarendon Street")) == 1
    assert len(templates.TABLE_NUMBER.findall("19P Jette Court")) == 1
    assert len(templates.TABLE_NUMBER.findall("180 West Fifth Street")) == 1
