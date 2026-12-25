from pathlib import Path

from roomquest import things_to_do_localities as localities
from roomquest import things_to_do_templates as templates

FIXTURE = Path(__file__).parent / "fixtures" / "next_accordion_parks.html"
URL = "https://www.birminghamal.gov/government/city-departments/parks-recreation/city-parks"
CONTEXT = {"source_key": "web:birmingham-parks", "parser": "general", "city": "Birmingham",
           "state": "AL", "locality_key": "birmingham-metro-al"}


class Page:
    def __init__(self, raw):
        self.url, self.raw, self.context = URL, raw, CONTEXT


def test_accordion_items_with_one_address_become_records():
    page = Page(FIXTURE.read_text())
    reader = templates.NextAccordionDirectory()
    assert reader.detect(page)
    records = reader.records(page)
    assert [(r["title"], r["location_text"]) for r in records] == [
        ("4th Avenue History Park", "1700 4th Avenue North, Birmingham, AL 35203"),
        ("A.G. Gaston Park", "916 Washington Avenue S.W., Birmingham, AL 35211"),
    ]
    assert all(r["location_evidence"]["method"] == "publisher_accordion_item" for r in records)
    assert len({r["external_id"] for r in records}) == 2


def test_next_text_references_resolve():
    payload = templates._next_payload(FIXTURE.read_text())
    texts = templates._next_texts(payload)
    assert "1700 4th Avenue North" in templates._next_ref("$3b", texts)
    assert templates._next_ref("plain", texts) == "plain"
    assert templates._next_ref("$ff", texts) is None


def test_birmingham_profile():
    profile = localities.PROFILES["birmingham-metro-al"]
    assert profile["state"] == "AL"
    assert "hoover" in profile["towns"] and "vestavia hills" in profile["towns"]
    assert profile["zip"].match("35124") and not profile["zip"].match("36104")


def test_accordion_reader_ignores_other_pages():
    assert not templates.NextAccordionDirectory().detect(Page("<html>no payload</html>"))


def test_accordion_reader_is_host_independent_and_locality_checked():
    raw = FIXTURE.read_text()
    page = Page(raw)
    page.url = "https://www.example-city.gov/parks"
    assert templates.NextAccordionDirectory().detect(page)
    assert len(templates.NextAccordionDirectory().records(page)) == 2
    page.context = dict(CONTEXT, state="MI", locality_key="oakland-county-mi")
    assert templates.NextAccordionDirectory().records(page) == []
    assert any(isinstance(t, templates.NextAccordionDirectory) for t in templates.GENERAL_TEMPLATES)
