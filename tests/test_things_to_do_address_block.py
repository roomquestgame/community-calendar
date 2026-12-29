import re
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


def test_shared_house_number_forms():
    from roomquest import things_to_do_directory as directory
    from roomquest.things_to_do_records import STREET
    ok = localities.address_ok
    c = ctx("New York", [NYS])
    assert directory.address("4-44 47th Road, Long Island City, NY 11101", c, locality=ok)[0] == \
        "4-44 47th Road, Long Island City, NY 11101"
    assert directory.address("1A Croton Point Avenue, Croton-on-Hudson, NY 10520", c, locality=ok)[0] == \
        "1A Croton Point Avenue, Croton-on-Hudson, NY 10520"
    assert directory.address("95-111 Clarendon Street, Brooklyn, NY 11226", c, locality=ok)
    # Not house numbers: an ordinal street, a route, a phone number.
    assert directory.address("2nd Avenue, New York, NY 10003", c, locality=ok) is None
    assert directory.address("Route 117, Mount Pleasant, NY 10570", c, locality=ok) is None
    assert directory.address("Call 914-995-2000, White Plains, NY 10601", c, locality=ok) is None
    assert STREET.match("4-44 47th Road") and STREET.match("1A Croton Point Avenue")
    assert not STREET.match("Route 117")


def test_labelled_line_with_lettered_number():
    assert [r["location_text"] for r in _records(
        "<li>Directions: 1A Croton Point Avenue, Croton-on-Hudson, NY 10520</li>")] == \
        ["1A Croton Point Avenue, Croton-on-Hudson, NY 10520"]


def test_reservation_is_a_place_name_not_a_booking():
    from roomquest import things_to_do_directory as directory
    for title in ("Blue Mountain Reservation", "Ward Pound Ridge Reservation", "Bronx River Reservation",
                  "South Mountain Reservation"):
        assert templates.ACTIVITY.search(title) and directory.HINT.search(title), title
    for title in ("Shelter Reservations", "Make a Reservation", "Picnic Reservation", "Online Reservation",
                  "Facility Reservations", "Reservation Request Form", "reservation required",
                  "Park Reservation", "Cancel Reservation", "Mountain Reservation Form"):
        # Only the new form is tested here: "Picnic" was already a place word.
        assert not re.search(directory.RESERVATION_PLACE, title), title


def test_reservation_page_with_directions_line():
    raw = ("<html><body><main><h1>Blue Mountain Reservation</h1><ul>"
           "<li><a href='https://maps.google.com/?q=x'>Directions</a>: 435 Welcher Avenue, Peekskill, NY 10566</li>"
           "<li>Park hours: 8 a.m. to dusk.</li></ul></main>"
           "<footer>148 Martine Avenue, White Plains, NY 10601</footer></body></html>")
    [record] = read_page(raw, WCH + "/blue-mountain-reservation", ctx("White Plains", [WCH])).records
    assert record["title"] == "Blue Mountain Reservation"
    assert record["location_text"] == "435 Welcher Avenue, Peekskill, NY 10566"


def test_route_alias_is_dropped_by_the_shared_pattern():
    from roomquest.things_to_do_records import drop_route_alias
    for given, want in (
            ("712 Kitchawan Rd. (Route 134), Ossining, NY 10562", "712 Kitchawan Rd., Ossining, NY 10562"),
            ("10 Main St (Rte. 9A), Ossining", "10 Main St, Ossining"),
            ("5 Old Post Rd (NY-22), Bedford", "5 Old Post Rd, Bedford"),
            ("1 Boston Post Road (US Route 1), Rye", "1 Boston Post Road, Rye"),
            ("40 Lake Rd (State Route 17 North), Monroe", "40 Lake Rd, Monroe"),
            ("8 Mill Rd (CR 11), Pound Ridge", "8 Mill Rd, Pound Ridge"),
            ("2 Bay Rd (U.S. 9W), Nyack", "2 Bay Rd, Nyack")):
        assert drop_route_alias(given) == want, given
    for kept in ("12 Pier Ave (rear entrance), Rye", "9 Main St (Exit 5), Rye", "Suite (200)",
                 "Call (914) 231-4500", "40 Shore Rd (at 5 p.m.)"):
        assert drop_route_alias(kept) == kept, kept


def test_directions_line_with_route_alias():
    # Kitchawan Preserve, Westchester County Parks, as published 2026-12-29.
    raw = ("<html><body><main><h1 property='headline'>Kitchawan Preserve</h1><table><tr><td><ul>"
           "<li>Admission and fees:&nbsp;<a href='/park-passes'>County park pass</a> is not required.</li>"
           "<li><a href='http://maps.google.com/maps?q=Kitchawan+Preserve,+712+Kitchawan+Rd,+Ossining,+NY+10562'"
           " title='Get directions using Google Maps'>Directions</a>: 712 Kitchawan Rd. (Route 134), Ossining, NY 10562</li>"
           "<li>Park hours: Open seven days a week, 8 a.m. to dusk, year-round.</li>"
           "<li>Phone: (914) 231-4500</li></ul></td></tr></table></main>"
           "<footer>148 Martine Avenue, White Plains, NY 10601</footer></body></html>")
    reading = read_page(raw, WCH + "/kitchawan-preserve", ctx("White Plains", [WCH]))
    assert reading.template == "place_address_block"
    [record] = reading.records
    assert record["title"] == "Kitchawan Preserve"
    assert record["location_text"] == "712 Kitchawan Rd., Ossining, NY 10562"


def test_address_table_cell_with_route_alias():
    from roomquest.things_to_do_records import drop_route_alias
    from roomquest.things_to_do_templates import TABLE_NUMBER, TABLE_STREET
    street = drop_route_alias("712 Kitchawan Road (Route 134)")
    assert TABLE_STREET.match(street) and len(TABLE_NUMBER.findall(street)) == 1
