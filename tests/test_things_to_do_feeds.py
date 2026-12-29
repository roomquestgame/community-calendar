from hashlib import sha256

from roomquest.things_to_do_feeds import discover_feeds, kind

BASE = "https://parks.example.gov/park/lake-park"


def h(address):
    return sha256(address.encode("utf-8")).hexdigest()


def test_ical_links():
    for href in ("/events/?ical=1", "webcal://parks.example.gov/cal.ics", "https://calendar.google.com/calendar/ical/x%40group.calendar.google.com/public/basic.ics",
                 "/common/modules/iCalendar/iCalendar.aspx?feed=calendar&catID=4", "/events?outputformat=ics", "/feeds/events.ics"):
        assert kind(href, BASE) == "ical", href
    assert kind("/subscribe", BASE, link_type="text/calendar") == "ical"


def test_api_links():
    for href in ("/wp-json/tribe/events/v1/events", "https://services.arcgis.com/abc/arcgis/rest/services/Parks/FeatureServer/0",
                 "https://data.example.gov/resource/abcd-1234.json", "/api/2/events", "/parks.geojson", "/parks?format=json",
                 "https://api.trumba.com/calendars/x.json"):
        assert kind(href, BASE) == "api", href
    assert kind("https://parks.example.gov/wp-json/", BASE, rel="https://api.w.org/") == "api"


def test_ordinary_links_are_not_feeds():
    for href in ("/parks", "/park/lake-park/directions", "/apiary-tour", "/events", "/rss", "/about-the-api-program",
                 "mailto:parks@example.gov", "/maps/park.pdf", "#top"):
        assert kind(href, BASE) is None, href


def test_page_counts_distinct_sources_as_hashes_only():
    raw = ("<html><head><link rel='https://api.w.org/' href='https://parks.example.gov/wp-json/'></head><body>"
           "<a href='/events/?ical=1'>Add to calendar</a><a href='/events/?ical=1#x'>Again</a>"
           "<a href='webcal://parks.example.gov/events/?ical=1'>Subscribe</a>"
           "<a href='/wp-json/tribe/events/v1/events'>API</a><a href='/parks'>Parks</a></body></html>")
    found = discover_feeds(raw, BASE)
    assert found["ical"] == [h("parks.example.gov/events/?ical=1")]
    assert sorted(found["api"]) == sorted([h("parks.example.gov/wp-json/"), h("parks.example.gov/wp-json/tribe/events/v1/events")])
    assert all(len(x) == 64 for x in found["ical"] + found["api"])


def test_cap_per_kind():
    raw = "".join(f"<a href='/cal{i}.ics'>x</a>" for i in range(30))
    assert len(discover_feeds(raw, BASE)["ical"]) == 20


def test_bad_input():
    assert discover_feeds(None, BASE) == {"ical": [], "api": []}
