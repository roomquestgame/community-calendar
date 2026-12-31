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
