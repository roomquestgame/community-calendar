import pytest
from roomquest import registered_html_calendar as calendar
from roomquest.registration_formats import source_key

VENUE = "https://venue.example/the-hall/"
DETAIL = "https://venue.example/event-detail/local-show"
PAGE = """<main><h1>The Hall</h1><nav><a href="/whats-on/">All venues</a></nav>
<h2 class="whats-on" id="whats-on">What's On</h2><div>
<article class="upcoming-week"><header class="event-header"><h3 class="entry-title">
<a href="/event-detail/local-show">Local show (Free)</a></h3></header>
<div class="event-datetimes"><ul><li><span>Sunday</span> 13/12/2026<br>7:30 PM</li></ul></div></article></div>
<div id="map"><h2>Where it’s on</h2><p>The Hall, 2 High Street, London, N1 8DY</p></div>
<aside><a href="/event-detail/elsewhere">Elsewhere</a></aside></main>"""


def test_venue_calendar_remains_scoped_to_its_own_dated_cards(monkeypatch):
    seen = []
    def detail(source, body, url, *, listing_evidence):
        seen.append((url, listing_evidence))
        return []
    monkeypatch.setattr(calendar, "_detail", detail)
    assert calendar.supports_listing(VENUE, PAGE)
    def fetch(url, accept):
        assert url == DETAIL
        return "<main>No ticket provider access needed</main>"
    source = {"feed_url": VENUE, "source_key": source_key(VENUE), "kind": "html", "platform_adapter": "html",
              "registered_html_calendar_version": 1, "registered_native_content_version": 1}
    calendar.collect(source, fetch, listing=PAGE)
    assert seen == [(DETAIL, {"title": "Local show (Free)", "venue_name": "The Hall",
                             "date": "2026-12-13", "clock": "19:30", "address": "2 High Street, London, N1 8DY"})]


@pytest.mark.parametrize("old,new", [
    ("Sunday", "Saturday"),
    ("/event-detail/local-show", "https://elsewhere.example/event-detail/local-show"),
    ("<li><span>Sunday", "<li>Unknown time</li><li><span>Sunday"),
    ("The Hall, 2 High Street, London, N1 8DY", "The Hall"),
])
def test_malformed_or_unverified_programme_is_held(old, new):
    assert not calendar.supports_listing(VENUE, PAGE.replace(old, new))


def test_homepage_highlights_cannot_replace_venue_calendar():
    assert not calendar.supports_listing("https://venue.example/", PAGE)
