"""Owner request 2026-12-30 (Las Vegas, Grand Rapids, Louisville, Orlando/Tampa):
short local addresses on profiled sources, and the heading-address reader."""
from roomquest import things_to_do_directory as directory
from roomquest.things_to_do_extract import read_page


def ctx(key, city, state, prefix):
    return {"source_key": "web:test", "parser": "general", "city": city, "state": state,
            "locality_key": key, "url_prefixes": [prefix]}


LV = ctx("las-vegas-metro-nv", "Las Vegas", "NV", "https://www.lasvegasnevada.gov/Residents/Parks-Facilities")
GR = ctx("grand-rapids-metro-mi", "Grand Rapids", "MI", "https://www.grandrapidsmi.gov/parks-and-facilities/")
ORL = ctx("orlando-tampa-fl", "Orlando", "FL", "https://www.orlando.gov/Parks-the-Environment/Directory")
NOPROFILE = ctx("", "Las Vegas", "NV", "https://www.lasvegasnevada.gov/")


def heritage(address="908 N. Las Vegas Blvd., 89101"):
    # City of Las Vegas, as published 2026-12-30: no <main>, the h1 and the
    # address share a hero block; City Hall is in the footer.
    return ("<html><body><form id='Form' method='post'><header><a href='/'>Home</a></header>"
            "<div class='top-hero'><div class='interior-hero-info content-wrap'>"
            "<h1>Heritage Park</h1><p></p><div class='pt-2 location-info-wrap'>"
            f"<div class='address'>{address}</div><div class='hours'>7 a.m. – 11 p.m.</div>"
            "</div></div></div><div><p>This park features a desert garden.</p></div>"
            "<footer>495 S. Main St. Las Vegas, NV 89101</footer></form></body></html>")


def test_heading_address_reads_a_street_and_zip_on_a_profiled_source():
    url = "https://www.lasvegasnevada.gov/Residents/Parks-Facilities/Heritage-Park"
    reading = read_page(heritage(), url, LV)
    assert reading.template == "heading_address"
    [record] = reading.records
    assert record["title"] == "Heritage Park"
    assert record["location_text"] == "908 N. Las Vegas Blvd., Las Vegas, NV 89101"
    assert record["location_evidence"]["quote"] == "908 N. Las Vegas Blvd., 89101"


def test_zip_only_address_needs_a_zip_town_entry():
    # 890xx ZIPs (Henderson, North Las Vegas) name no single town.
    assert directory.short_address("2400 Wigwam Pkwy, 89074", LV) is None
    assert directory.short_address("908 N. Las Vegas Blvd., 89101", NOPROFILE) is None


def test_no_zip_address_needs_a_listed_town_in_the_profile_state():
    found = directory.address("2230 Eastern Ave NE, Grand Rapids, Michigan United States of America", GR)
    assert found[0] == "2230 Eastern Ave NE, Grand Rapids, MI"
    assert directory.address("2230 Eastern Ave NE, Grand Rapids, Minnesota", GR) is None
    assert directory.address("2230 Eastern Ave NE, Detroit, Michigan", GR) is None


def test_no_state_address_needs_a_listed_town_and_profile_zip():
    found = directory.address("512 East Washington Street, Orlando 32801", ORL)
    assert found[0] == "512 East Washington Street, Orlando, FL 32801"
    assert directory.address("512 East Washington Street, Orlando 90210", ORL) is None


def test_a_full_address_still_wins_and_two_short_ones_read_nothing():
    text = "908 N. Las Vegas Blvd., 89101 | 495 S. Main St., Las Vegas, NV 89101"
    assert directory.address(text, LV)[0] == "495 S. Main St., Las Vegas, NV 89101"
    assert directory.short_address("908 N. Las Vegas Blvd., 89101 | 7151 W. Oakey Blvd., 89117", LV) is None


def test_heading_address_skips_a_page_with_two_address_blocks():
    page = heritage().replace("<div class='hours'>", "<div class='address'>7151 W. Oakey Blvd., 89117</div><div class='hours'>")
    reading = read_page(page, "https://www.lasvegasnevada.gov/Residents/Parks-Facilities/Heritage-Park", LV)
    assert reading.template != "heading_address"


def test_a_listing_without_main_follows_its_own_child_pages():
    from roomquest.things_to_do_extract import discover_links
    items = "".join(f"<li><a href='/Residents/Parks-Facilities/{n}'>{n.replace('-', ' ')}</a></li>"
                    for n in ("All-American-Park", "Aloha-Shores-Park", "Alyn-Beck-Park", "Angel-Park"))
    raw = ("<html><body><form id='Form' method='post'><nav><a href='/Residents/Parks-Facilities/Menu-Item'>Menu</a></nav>"
           "<div class='dnn'><h1>Parks &amp; Facilities</h1><ul>" + items + "</ul>"
           "<a href='/Residents/Parks-Facilities/Angel-Park/Map'>map</a><a href='/News'>News</a></div>"
           "<footer>495 S. Main St. Las Vegas, NV 89101</footer></form></body></html>")
    url = "https://www.lasvegasnevada.gov/Residents/Parks-Facilities"
    reading = read_page(raw, url, LV)
    assert reading.records == []
    links = discover_links(raw, url, LV)
    assert links == [url + "/" + n for n in ("All-American-Park", "Aloha-Shores-Park", "Alyn-Beck-Park", "Angel-Park")]


def test_a_place_named_all_something_is_not_a_listing():
    from roomquest.things_to_do_templates import LISTING_TITLE
    assert not LISTING_TITLE.search("All-American Park")
    assert not LISTING_TITLE.search("All Saints Park")
    for title in ("All Locations", "Our Parks", "Find a Park", "Parks & Trails", "All City Parks"):
        assert LISTING_TITLE.search(title), title
    page = heritage("1551 S. Buffalo Drive, 89117").replace("Heritage Park", "All-American Park")
    reading = read_page(page, "https://www.lasvegasnevada.gov/Residents/Parks-Facilities/All-American-Park", LV)
    assert [r["title"] for r in reading.records] == ["All-American Park"]


def test_address_heading_section_reads_one_address_section_without_main():
    gr = ctx("grand-rapids-metro-mi", "Grand Haven", "MI", "https://miottawa.org/park-locations/")
    raw = ("<html><body><header><a href='/'>Ottawa County</a></header><div id='page-container'>"
           "<h1>Hager Park</h1><a href='/HagerParkMap.pdf'>Park Map</a>"
           "<div><h2>Address</h2><p>8134 28th Avenue<br />Jenison, MI 49428<br /><a href='https://goo.gl/maps/x'>Directions</a></p></div>"
           "<div><h2>Hours</h2><p>7 a.m. to sunset</p></div>"
           "<h2>Contact Us</h2><h3>Administration</h3><p>12220 Fillmore St<br/>West Olive, MI 49460</p></div>"
           "<footer>12220 Fillmore St, West Olive, MI 49460</footer></body></html>")
    reading = read_page(raw, "https://miottawa.org/park-locations/hager-park/", gr)
    assert reading.template == "address_heading_section"
    [record] = reading.records
    assert (record["title"], record["location_text"]) == ("Hager Park", "8134 28th Avenue, Jenison, MI 49428")


def test_address_heading_section_reads_a_definition_list_location():
    lou = ctx("louisville-metro-ky", "Louisville", "KY", "https://www.olmstedparks.org/park/")
    raw = ("<html><body><main><header class='hero'><h1>Cherokee Park</h1></header>"
           "<div class='single-park-info'><dl><dt><span></span>Location</dt>"
           "<dd>Cherokee Park, 745 Cochran Hill Rd, Louisville, KY 40206</dd>"
           "<dt>Hours</dt><dd>6 am - 11 pm</dd></dl></div>"
           "<section><h2>Other parks</h2><p>Iroquois Park, 5216 New Cut Rd, Louisville, KY 40214</p></section>"
           "</main></body></html>")
    reading = read_page(raw, "https://www.olmstedparks.org/park/cherokee-park/", lou)
    assert reading.template == "address_heading_section"
    assert [(r["title"], r["location_text"]) for r in reading.records] == [
        ("Cherokee Park", "745 Cochran Hill Rd, Louisville, KY 40206")]


def test_opencities_list_view_pages_are_index_pages():
    url = "https://www.orlando.gov/Parks-the-Environment/Directory"
    raw = ("<html><body><main><div class='pagination'>"
           "<a href='/Parks-the-Environment/Directory?dlv_OC%20CL%20Public%20Directory=(pageindex=2)'>2</a>"
           "<a href='/Parks-the-Environment/Directory?dlv_OC%20CL%20Public%20Directory=(pageindex=3)'>3</a>"
           "<a href='/Parks-the-Environment/Directory?sort=name'>9</a></div></main></body></html>")
    pages = directory.index_links(raw, url, ORL, in_scope=lambda u, c: True)
    from urllib.parse import parse_qsl, urlsplit
    assert [dict(parse_qsl(urlsplit(p).query)) for p in pages] == [
        {"dlv_OC CL Public Directory": "(pageindex=2)"}, {"dlv_OC CL Public Directory": "(pageindex=3)"}]


def test_address_table_finds_a_repeated_header_and_reads_full_addresses():
    atx = ctx("austin-metro-tx", "Austin", "TX", "https://www.austintexas.gov/parks/")
    rows = "".join(f"<tr><td>&nbsp;</td><td>{n}</td><td>{a}</td><td>1.0</td></tr>" for n, a in (
        ("A.B. Dittmar Neighborhood Park", "1009 W Dittmar Rd., Austin, Texas 78748"),
        ("Adams-Hemphill Neighborhood Park", "201 W 30th St., Austin, Texas 78705"),
        ("Agave Neighborhood Park", "5900 Sendero Hills Parkway")))
    raw = ("<html><body><main><table><tr><td>&nbsp;</td><td>A</td><td>&nbsp;</td><td>&nbsp;</td></tr>"
           "<tr><td>&nbsp;</td><td><strong>Park Name</strong></td><td><strong>Address</strong></td><td>Acres</td></tr>"
           + rows + "</table></main></body></html>")
    reading = read_page(raw, "https://www.austintexas.gov/parks/park-directory", atx)
    assert reading.template == "address_table"
    assert [r["location_text"] for r in reading.records] == [
        "1009 W Dittmar Rd., Austin, TX 78748", "201 W 30th St., Austin, TX 78705", "5900 Sendero Hills Parkway, Austin, TX"]
