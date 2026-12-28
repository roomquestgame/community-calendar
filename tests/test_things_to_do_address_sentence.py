from pathlib import Path

from roomquest import things_to_do_templates as templates
from roomquest.things_to_do_extract import read_page

FIX = Path(__file__).parent / "fixtures"
BASE = "https://parks.virginiabeach.gov/outdoors/city-parks"
CONTEXT = {"source_key": "web:vb", "parser": "general", "city": "Virginia Beach", "state": "VA",
           "locality_key": "hampton-roads-va", "url_prefixes": [BASE]}


def _read(name, slug):
    return read_page((FIX / name).read_text(), f"{BASE}/{slug}", CONTEXT)


def test_sentence_street_confirmed_by_directions_link():
    reading = _read("vb_park_woodstock.html", "woodstock-park")
    assert reading.template == "place_address_sentence"
    [record] = reading.records
    assert record["title"] == "Woodstock Park"
    assert record["location_text"] == "5709 Providence Rd., Virginia Beach, VA 23464"
    assert record["source_url"] == f"{BASE}/woodstock-park"
    assert record["location_evidence"]["method"] == "publisher_address_sentence"
    assert record["location_evidence"]["quote"].startswith("at 5709 Providence Road")
    assert record["description"].startswith("Nestled in the heart of Kempsville")


def test_natural_area_with_acreage_in_sentence():
    [record] = _read("vb_park_stumpy_lake.html", "stumpy-lake-natural-area").records
    assert record["title"] == "Stumpy Lake Natural Area"
    assert record["location_text"] == "4797 Indian River Rd., Virginia Beach, VA 23456"


def _page(intro, link_address):
    return f"""<html><body><main><h1>Sample Park</h1><p>{intro}</p>
    <a href="https://www.google.com/maps/place/x" title="Google Directions to {link_address}">{link_address}</a>
    </main><footer>2401 Courthouse Drive, Virginia Beach, VA 23456</footer></body></html>"""


def _records(raw):
    page = templates.Page(raw, f"{BASE}/sample-park", CONTEXT, lambda url, ctx: True)
    return templates.PlaceAddressSentence().records(page)


def test_sentence_and_full_address_must_agree():
    # The directions link names another street: no record.
    assert _records(_page("Sample Park sits at 100 Oak Street.", "200 Pine Rd., Virginia Beach, VA 23464")) == []
    # Without a full address the sentence alone is never enough (the footer does not count).
    raw = "<html><body><main><h1>Sample Park</h1><p>Sample Park sits at 100 Oak Street.</p></main>" \
          "<footer>2401 Courthouse Drive, Virginia Beach, VA 23456</footer></body></html>"
    assert _records(raw) == []
    # An address outside the reviewed locality is refused.
    assert _records(_page("Sample Park sits at 100 Oak Street.", "100 Oak St., Raleigh, NC 27601")) == []
    # Acreage or times are not streets.
    assert templates.SENTENCE_STREET.search("covers 1,422 acres and opens at 5 p.m.") is None
    assert len(_records(_page("Sample Park sits at 100 Oak Street.", "100 Oak St., Virginia Beach, VA 23464"))) == 1
