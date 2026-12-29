from pathlib import Path

from roomquest import things_to_do_localities as localities
from roomquest import things_to_do_templates as templates
from roomquest.things_to_do_extract import read_page

FIX = Path(__file__).parent / "fixtures"
NYS = "https://parks.ny.gov/visit/state-parks"
WCH = "https://parks.westchestercountyny.gov"


def ctx(city, prefixes):
    return {"source_key": "web:nyc", "parser": "general", "city": city, "state": "NY",
            "locality_key": "nyc-metro-ny", "url_prefixes": prefixes}


def test_address_block_with_line_break():
    url = NYS + "/bayswater-point-state-park"
    reading = read_page((FIX / "nys_park_bayswater.html").read_text(), url, ctx("New York", [NYS]))
    assert reading.template == "place_address_block"
    [record] = reading.records
    assert record["title"] == "Bayswater Point State Park"
    assert record["location_text"] == "1479 Point Breeze Place, Far Rockaway, NY 11691"
    assert record["location_evidence"]["method"] == "publisher_address_block"
    assert record["description"].startswith("Bayswater is set on 12 acres")


def test_labelled_directions_line_and_footer_ignored():
    url = WCH + "/saxon-woods-park"
    [record] = read_page((FIX / "westchester_park_saxon_woods.html").read_text(), url,
                         ctx("White Plains", [WCH])).records
    assert record["title"] == "Saxon Woods Park"
    assert record["location_text"] == "1800 Mamaroneck Avenue, White Plains, NY 10605"


def _records(body):
    raw = f"<html><body><main><h1>Sample Park</h1>{body}</main></body></html>"
    page = templates.Page(raw, WCH + "/sample-park", ctx("White Plains", [WCH]), lambda u, c: True)
    reader = templates.PlaceAddressBlock()
    return reader.records(page) if reader.detect(page) else []


def test_needs_exactly_one_local_full_address():
    one = "<li>Directions: 10 Main Street, White Plains, NY 10601</li>"
    assert len(_records(one)) == 1
    # No house number, two different addresses, an out-of-area address: nothing.
    assert _records("<li>Directions: Route 117, Mount Pleasant, NY 10570</li>") == []
    assert _records(one + "<address>20 Oak Street<br>Rye, NY 10580</address>") == []
    assert _records("<li>Address: 1 Main Street, Trenton, NJ 08608</li>") == []
    # An unlabelled address in running text does not count.
    assert _records("<p>Visit us at 10 Main Street, White Plains, NY 10601.</p>") == []


def test_nyc_profile():
    nyc = localities.PROFILES["nyc-metro-ny"]
    assert {"new york", "brooklyn", "far rockaway", "white plains", "wantagh"} <= nyc["towns"]
    for z in ("10001", "10314", "10605", "11101", "11793"):
        assert nyc["zip"].match(z), z
    for z in ("07302", "12207", "10901x"):
        assert not nyc["zip"].match(z), z
