from copy import deepcopy
from pathlib import Path
import json

from bs4 import BeautifulSoup
import pytest

from roomquest.bibliocommons import pagination, detail_candidates

FIXTURES = Path(__file__).parent / "fixtures" / "bibliocommons"
URL = "https://yumalibrary.bibliocommons.com/v2/events"


def fixture(name):
    return BeautifulSoup((FIXTURES / (name + ".html")).read_text(), "html.parser")


def mutate(soup, change):
    node = soup.select_one('script[data-iso-key="_0"]')
    state = json.loads(node.string)
    change(state)
    node.string = json.dumps(state)
    return soup


def event(soup):
    return json.loads(soup.select_one('script[type="application/ld+json"]').string)["@graph"]


def test_live_listing_duplication_and_exact_next_page():
    soup = fixture("listing")
    assert pagination(soup, URL, URL, ()) == (URL + "?page=2", {URL + "?page=2"})


@pytest.mark.parametrize("change", [
    lambda s: s["events"]["eventsSearch"]["pagination"].update(pages=9),
    lambda s: s["events"]["eventsSearch"]["pagination"].update(count=23, pages=3),
    lambda s: s["events"]["eventsSearch"]["query"].update(locations="3"),
    lambda s: s["events"]["eventsSearch"]["results"].pop(),
    lambda s: s["events"]["eventsSearch"].update(isFetching=True),
    lambda s: s["analytics"]["siteDataLayer"].update({"bc.domain": "other-library"}),
])
def test_incomplete_or_conflicting_listing_remains_held(change):
    with pytest.raises(ValueError, match="bibliocommons_"):
        pagination(mutate(fixture("listing"), change), URL, URL, ())


def test_pager_scope_does_not_follow_foreign_or_filtered_url():
    soup = fixture("listing")
    soup.select_one('nav a[data-page]')["href"] = "https://other.example/events?page=2"
    with pytest.raises(ValueError, match="bibliocommons_pagination_scope"):
        pagination(soup, URL, URL, ())


def test_missing_declared_next_link_is_not_completion():
    soup = fixture("listing")
    for n in soup.select('nav a[href]'):
        n.decompose()
    with pytest.raises(ValueError, match="bibliocommons_pagination_next_missing"):
        pagination(soup, URL, URL, ())


def test_genuine_terminal_page():
    soup = fixture("listing")
    def last(state):
        search = state["events"]["eventsSearch"]
        search["query"]["page"] = 2
        search["pagination"]["page"] = 2
        search["results"] = search["results"][-2:]
    mutate(soup, last)
    for n in soup.select('.pagination__page-number--desktop'):
        n.string = "2"
    assert pagination(soup, URL+"?page=2", URL, (URL,)) == (None, {URL+"?page=2"})


def test_exact_utc_state_and_branch_timezone_corroborate_naive_detail():
    soup = fixture("detail")
    candidates = event(soup)
    before = deepcopy(candidates)
    result = detail_candidates(soup, candidates[0]["url"], candidates)
    assert result[0]["startDate"] == "2026-12-29T00:30:00Z"
    assert result[0]["endDate"] == "2026-12-29T01:30:00Z"
    assert result[0]["location"] == before[0]["location"]
    assert candidates == before


@pytest.mark.parametrize("change", [
    lambda s: s["events"]["eventsDetails"].update(id="f"*24),
    lambda s: s["events"]["eventsDetails"]["event"]["registrationWindow"].update(libraryId="other"),
    lambda s: s["events"]["eventsDetails"]["event"].update(indexStart="2026-12-29T01:30:00Z"),
    lambda s: s["events"]["eventsDetails"]["event"].update(indexStart="2026-12-28T17:30"),
    lambda s: s["events"]["eventsDetails"]["event"]["definition"].update(title="Wrong event"),
    lambda s: s["events"]["eventsDetails"]["event"]["definition"].update(isCancelled=True),
    lambda s: s["entities"]["locations"]["3"]["mapLocation"].update(timeZone="America/New_York"),
    lambda s: s["entities"]["locations"]["3"]["address"].update(number="2952"),
    lambda s: s["events"]["eventsDetails"]["event"]["definition"].update(nonBranchLocationId="remote"),
])
def test_detail_conflicts_reject_without_inventing_schedule_or_venue(change):
    soup = mutate(fixture("detail"), change)
    candidates = event(soup)
    with pytest.raises(ValueError, match="bibliocommons_"):
        detail_candidates(soup, candidates[0]["url"], candidates)


def test_unrelated_host_does_not_gain_platform_repair():
    soup = fixture("detail")
    assert detail_candidates(soup, "https://example.org/v2/events/"+"a"*24, event(soup)) is None

