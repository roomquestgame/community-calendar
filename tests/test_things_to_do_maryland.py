from pathlib import Path

from roomquest import things_to_do_localities as localities
from roomquest import things_to_do_templates as templates

FIX = Path(__file__).parent / "fixtures"
FINDER = "https://www.pgparks.com/parks-trails/park-finder"
PARK = "https://www.pgparks.com/parks_trails/38th-avenue-park"
CONTEXT = {"source_key": "web:pgparks", "parser": "general", "city": "Riverdale", "state": "MD",
           "locality_key": "prince-georges-county-md"}
PREFIXES = ("https://www.pgparks.com/parks-trails", "https://www.pgparks.com/parks_trails")


class Page:
    def __init__(self, raw, url):
        self.url, self.raw, self.context = url, raw, CONTEXT

    @staticmethod
    def in_scope(url, context):
        return url.startswith(PREFIXES)


def test_markers_become_records_with_local_addresses_only():
    page = Page((FIX / "map_marker_parks.html").read_text(), FINDER)
    reader = templates.MapMarkerDirectory()
    assert reader.detect(page)
    records = reader.records(page)
    assert [(r["title"], r["location_text"], r["source_url"]) for r in records] == [
        ("38th Avenue Park", "4900 38th Avenue, Hyattsville, MD 20782", PARK)]
    record = records[0]
    assert record["location_evidence"]["method"] == "publisher_map_marker"
    assert record["location_evidence"]["coordinates"] == ["38.950507", "-76.9562777"]
    assert record["description"] == "Amenities: Basketball Courts, Playground Equipment"


def test_finder_card_and_park_page_merge_into_one_activity():
    finder = templates.MapMarkerDirectory().records(Page((FIX / "map_marker_parks.html").read_text(), FINDER))
    park = templates.MapMarkerDirectory().records(Page((FIX / "map_marker_park_page.html").read_text(), PARK))
    assert len(park) == 1 and park[0]["external_id"] == finder[0]["external_id"]


def test_maryland_profiles():
    mont = localities.PROFILES["montgomery-county-md"]
    pg = localities.PROFILES["prince-georges-county-md"]
    assert "silver spring" in mont["towns"] and mont["zip"].match("20878") and not mont["zip"].match("20782")
    assert "hyattsville" in pg["towns"] and pg["zip"].match("20782") and not pg["zip"].match("20878")
    assert "takoma park" in mont["towns"] and "takoma park" in pg["towns"]


def test_map_marker_reader_is_registered_and_ignores_plain_pages():
    assert any(isinstance(t, templates.MapMarkerDirectory) for t in templates.GENERAL_TEMPLATES)
    assert not templates.MapMarkerDirectory().detect(Page("<html><p>no map</p></html>", FINDER))
