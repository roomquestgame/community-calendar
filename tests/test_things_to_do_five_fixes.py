"""Owner request 2026-12-30: the five collector changes from the four-metro reviews."""
from hashlib import sha256

from roomquest.things_to_do_extract import read_page
from roomquest.things_to_do_feeds import discover_feeds


def ctx(key, city, state, prefix):
    return {"source_key": "web:test", "parser": "general", "city": city, "state": state,
            "locality_key": key, "url_prefixes": [prefix]}


METRO = ctx("columbus-metro-oh", "Columbus", "OH", "https://www.metroparks.net/parks-and-trails/")


def highbanks(first_label="Highbanks"):
    # Metro Parks, as published 2026-12-30: three map links, each a name line
    # then the street and "Town OH  ZIP" (no comma before the state).
    link = ("<div class='media map-link'><span class='map-link'><a href='http://www.google.com/maps/place/{q}'>"
            "{label}<br />\n{street}<br />\n{town} OH  {zip}<br />\n</a></span></div>")
    return ("<html><body><nav><a href='/parks-and-trails/bank-run/'>Bank Run</a></nav>"
            "<div class='wpb_wrapper'><h1>Highbanks</h1><p>Bluffs above the Olentangy.</p>"
            "<h2>Map &amp; Directions</h2>"
            + link.format(q="9466+Columbus+Pike", label=first_label, street="9466 Columbus Pike (US Rt 23 N),",
                          town="Lewis Center", zip="43035")
            + link.format(q="685+Powell", label="Dragonfly Day Camp", street="685 Powell Road,",
                          town="Lewis Center", zip="43035")
            + link.format(q="8400+Olentangy", label="Overlook Lot", street="8400 Olentangy River Road,",
                          town="Columbus", zip="43235")
            + "</div><footer>1069 W Main St, Westerville, OH 43081</footer></body></html>")


def test_multi_entrance_park_takes_the_entrance_named_like_the_page():
    reading = read_page(highbanks(), "https://www.metroparks.net/parks-and-trails/highbanks/", METRO)
    assert reading.template == "place_map_link"
    [record] = reading.records
    assert record["title"] == "Highbanks"
    assert record["location_text"] == "9466 Columbus Pike, Lewis Center, OH 43035"
    assert record["location_evidence"]["method"] == "publisher_map_link_main_entrance"


def test_multi_entrance_park_without_a_named_entrance_takes_the_first():
    [record] = read_page(highbanks("North Lot"), "https://www.metroparks.net/parks-and-trails/highbanks/", METRO).records
    assert record["location_text"] == "9466 Columbus Pike, Lewis Center, OH 43035"
    assert record["location_evidence"]["method"] == "publisher_map_link_first_entrance"


def test_heading_without_place_word_needs_a_park_directory_url():
    reading = read_page(highbanks(), "https://www.metroparks.net/about/highbanks/",
                        ctx("columbus-metro-oh", "Columbus", "OH", "https://www.metroparks.net/"))
    assert not reading.records


def test_listing_with_a_few_map_links_is_not_one_place():
    raw = highbanks().replace("<h1>Highbanks</h1>", "<h1>Parks &amp; Trails</h1>")
    reading = read_page(raw, "https://www.metroparks.net/parks-and-trails/", METRO)
    assert reading.template != "place_map_link"


GASTONIA = ctx("charlotte-metro-nc", "Gastonia", "NC", "https://gastonianc.gov/city-parks.html")


def gastonia_section(name, street, zipcode):
    style = "<span style='font-family: verdana; font-size: 12pt;'>{}</span>"
    return ("<div class='mfp-hide white-popup-block'><div class='modal-inner-block'>"
            f"<div><h1>{style.format('<strong>' + name + '</strong>')}</h1>"
            + style.format("A neighborhood park with open space and a playground.&nbsp;") + "</div>"
            "<div><strong>House of Operation:&nbsp;</strong></div><div>" + style.format("Dawn to Dusk, daily.&nbsp;") + "</div>"
            "<div>" + style.format("<strong>Physical Address:&nbsp;</strong>") + "</div>"
            "<div>" + style.format(street) + "</div><div>" + style.format(f"Gastonia, NC {zipcode}") + "</div>"
            "</div></div>")


def test_labelled_address_sections_on_one_page_without_main():
    # Gastonia City Parks, as published 2026-12-30 (SP Page Builder modals, no <main>).
    raw = ("<html><body><header>City of Gastonia</header>"
           + gastonia_section("All American Park", "1992 Garland Ave", "28052")
           + gastonia_section("Hemlock Park", "2104 Hemlock Ave", "28054")
           + "<div><h2>Contact Information:</h2><p>Memorial Hall 109 W. Second Avenue, Gastonia, NC 28052</p></div>"
           "<div><strong>Mailing Address:</strong> PO Box 1748, Gastonia, NC 28053</div></body></html>")
    reading = read_page(raw, "https://gastonianc.gov/city-parks.html", GASTONIA)
    assert reading.template == "labelled_address_sections"
    assert [(r["title"], r["location_text"]) for r in reading.records] == [
        ("All American Park", "1992 Garland Ave, Gastonia, NC 28052"),
        ("Hemlock Park", "2104 Hemlock Ave, Gastonia, NC 28054")]
    assert len({r["external_id"] for r in reading.records}) == 2


def test_one_labelled_place_is_left_to_other_readers():
    import pytest
    raw = "<html><body>" + gastonia_section("All American Park", "1992 Garland Ave", "28052") + "</body></html>"
    try:
        reading = read_page(raw, "https://gastonianc.gov/city-parks.html", GASTONIA)
    except ValueError as exc:  # no <main> and no structural reader takes it
        assert str(exc) == "unusable_activity_page"
    else:
        assert reading.template != "labelled_address_sections"


def test_sports_complex_is_a_place():
    raw = ("<html><body><main><h1>Hubert Soccer Complex</h1><a href='https://www.arcgis.com/apps/mapviewer/index.html?find=x'>"
           "3600 Hubert Drive<br/>Marietta, GA 30008</a></main></body></html>")
    [record] = read_page(raw, "https://www.cobbcounty.gov/parks/find-park/hubert-soccer-complex",
                         ctx("atlanta-metro-ga", "Marietta", "GA", "https://www.cobbcounty.gov/parks/find-park")).records
    assert record["title"] == "Hubert Soccer Complex"


def h(address):
    return sha256(address.encode("utf-8")).hexdigest()


def test_wordpress_api_links_count_once_per_site():
    # Columbus Recreation and Parks: every page links its own /wp-json/wp/v2/pages/<id>
    # and oEmbed URL; those are one site API, not one per page.
    page = lambda n: ("<html><head><link rel='https://api.w.org/' href='https://columbusrecparks.com/wp-json/'>"
                      f"<link rel='alternate' type='application/json' href='https://columbusrecparks.com/wp-json/wp/v2/pages/{n}'>"
                      f"<link rel='alternate' type='application/json+oembed' href='https://columbusrecparks.com/wp-json/oembed/1.0/embed?url=https%3A%2F%2Fcolumbusrecparks.com%2Fparks%2F{n}%2F'>"
                      "<link rel='alternate' href='https://columbusrecparks.com/wp-json/tribe/events/v1/'></head></html>")
    one, two = discover_feeds(page(11), "https://columbusrecparks.com/parks/a/"), discover_feeds(page(12), "https://columbusrecparks.com/parks/b/")
    assert sorted(one["api"]) == sorted(two["api"]) == sorted([h("columbusrecparks.com/wp-json/"),
                                                                h("columbusrecparks.com/wp-json/tribe/events/v1/")])


def test_other_apis_count_by_their_service():
    raw = ("<a href='https://services.arcgis.com/x/arcgis/rest/services/Parks/FeatureServer/0/query?where=1'>a</a>"
           "<a href='https://services.arcgis.com/x/arcgis/rest/services/Parks/FeatureServer/3'>b</a>"
           "<a href='https://data.example.gov/resource/abcd-1234.json?$limit=5'>c</a>"
           "<a href='https://example.gov/api/v1/parks/12'>d</a><a href='https://example.gov/api/v1/parks/13'>e</a>")
    assert sorted(discover_feeds(raw, "https://example.gov/")["api"]) == sorted([
        h("services.arcgis.com/x/arcgis/rest/services/Parks/FeatureServer"),
        h("data.example.gov/resource/abcd-1234.json"), h("example.gov/api/v1/")])


def test_paragraph_heading_is_not_a_place_name():
    # Gastonia re-run 2026-12-30: one section's heading was a paragraph about field
    # scheduling. The reader takes the nearest short heading before it instead.
    para = ("Lighted outdoor facilities operate independently when scheduled. The Athletics Office "
            "schedules all field use at Ferguson Park.")
    raw = ("<html><body>"
           + gastonia_section("All American Park", "1992 Garland Ave", "28052")
           + "<div><h1>Ferguson Park</h1><h2>" + para + "</h2>"
           "<div><strong>Physical Address:</strong></div><div>1401 Golf Course Dr</div><div>Gastonia, NC 28054</div></div>"
           + gastonia_section("Hemlock Park", "2104 Hemlock Ave", "28054") + "</body></html>")
    titles = [r["title"] for r in read_page(raw, "https://gastonianc.gov/city-parks.html", GASTONIA).records]
    assert titles == ["All American Park", "Ferguson Park", "Hemlock Park"]
