from pathlib import Path

from roomquest import things_to_do_localities as localities
from roomquest.things_to_do_extract import read_page, discover_links
from roomquest.things_to_do_records import annotate, covered_links, dedupe

FIX = Path(__file__).parent / "fixtures"
LISTING = "https://www.wake.gov/departments-government/parks-recreation-open-space/all-parks-trails"
CONTEXT = {"source_key": "web:wake", "parser": "general", "city": "Wake County", "state": "NC",
           "locality_key": "wake-county-nc", "url_prefixes": [LISTING]}


def test_wake_county_park_cards_are_complete_listing_records():
    raw = (FIX / "wake_county_park_cards.html").read_text()
    reading = read_page(raw, LISTING, CONTEXT)
    titles = [r["title"] for r in reading.records]
    assert len(titles) == 12 and "Lake Crabtree County Park" in titles
    crabtree = next(r for r in reading.records if r["title"] == "Lake Crabtree County Park")
    assert crabtree["location_text"] == "1400 Aviation Parkway, Morrisville, NC 27560"
    assert crabtree["source_url"] == LISTING + "/lake-crabtree-county-park"
    # Each card already gives the park's page and street address, so no detail page is queued.
    records = dedupe(annotate(reading.records))
    assert covered_links(discover_links(raw, LISTING, CONTEXT), records) == []


def test_wake_and_omaha_profiles():
    wake = localities.PROFILES["wake-county-nc"]
    omaha = localities.PROFILES["omaha-metro-ne"]
    assert "willow spring" in wake["towns"] and wake["zip"].match("27592") and wake["zip"].match("27614")
    assert not wake["zip"].match("27527") and not wake["zip"].match("27701") and "durham" not in wake["towns"]
    assert "papillion" in omaha["towns"] and omaha["zip"].match("68046") and omaha["zip"].match("68123")
    assert not omaha["zip"].match("68510") and "lincoln" not in omaha["towns"]


def test_richmond_profile():
    rva = localities.PROFILES["richmond-metro-va"]
    assert "glen allen" in rva["towns"] and "petersburg" not in rva["towns"]
    for z in ("23060", "23228", "23225", "23832", "23111", "23005"):
        assert rva["zip"].match(z), z
    for z in ("23801", "23834x", "22030", "23451"):
        assert not rva["zip"].match(z), z


def test_hampton_roads_profile():
    hr = localities.PROFILES["hampton-roads-va"]
    assert "virginia beach" in hr["towns"] and "williamsburg" not in hr["towns"]
    for z in ("23464", "23504", "23320", "23606", "23666", "23704", "23434"):
        assert hr["zip"].match(z), z
    for z in ("23185", "23228", "23801"):
        assert not hr["zip"].match(z), z


def test_lincoln_profile():
    lnk = localities.PROFILES["lincoln-ne"]
    assert lnk["state"] == "NE" and "lincoln" in lnk["towns"] and "omaha" not in lnk["towns"]
    for z in ("68508", "68516", "68588", "68462", "68372", "68317"):
        assert lnk["zip"].match(z), z
    for z in ("68102", "68046", "68601", "68510x"):
        assert not lnk["zip"].match(z), z
