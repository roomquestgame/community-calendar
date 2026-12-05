from copy import deepcopy
import json

import pytest

from roomquest import tec_library_directory as directory


SITE = "https://elm.example.org/"
NAME = "Elm Public Library"
SOURCE = {"feed_url": SITE + "wp-json/tribe/events/v1/events", "publisher_name": NAME}
INVITATION = "Join Us for Storytime & Crafts at the Library! No registration required."


def library_page(*, visitor="22 Dunn Street<br>Melton<br>Virginia 23002", nav="", data=None):
    library = {"@type": "Library", "url": SITE, "name": NAME,
               "address": {"@type": "PostalAddress", "streetAddress": "22 Dunn Street",
                           "addressLocality": "Melton", "addressRegion": "VA", "postalCode": "23002"}}
    return ('<script type="application/ld+json">' + json.dumps({**library, **(data or {})})
            + '</script>' + nav + '<footer><h4>Visit Us</h4><div>' + visitor
            + '<a href="/map"> Get Directions →</a></div></footer>')


def occurrence(title="Children’s Storytime", body=INVITATION):
    return {"id": "120", "event_url": SITE + "event/storytime", "starts_at": "2027-01-08T15:00:00Z",
            "title": title, "description": body, "venue_name": "", "venue_address": "", "lat": None,
            "lng": None, "collector_event_content_v1": {"facts": {"publisher_categories": ["Kids"]}}}


def apply(rows, html, source=SOURCE):
    calls = []
    def fetch(url, kind):
        calls.append((url, kind))
        return html
    directory.enrich(rows, source, fetch)
    assert calls == [(SITE, "text/html")]


def test_singular_publisher_address_and_event_invitation_keep_native_receipt():
    rows = [occurrence(), occurrence("Storytime @ the Library", "Doors open at 9.")]
    receipts = [deepcopy(row["collector_event_content_v1"]) for row in rows]
    apply(rows, library_page())
    for row, receipt in zip(rows, receipts):
        assert row["venue_name"] == NAME
        assert row["venue_address"] == "22 Dunn Street, Melton, VA 23002"
        assert row["lat"] is None and row["lng"] is None
        assert row["occurrence_venue_evidence"]["url"] == SITE
        assert row["collector_event_content_v1"] == receipt


@pytest.mark.parametrize("page", [
    library_page(visitor="24 Dunn Street<br>Melton<br>VA 23002"),
    library_page(visitor="22 Dunn Street<br>Melton<br>NC 23002"),
    library_page(visitor="22 Dunn Street<br>Melton<br>VA 23456"),
    library_page(visitor="22 Dunn Street<br>Melton<br>VA 23002<br>18 Oak St"),
    library_page(nav='<a href="/our-branches/">Hours</a>'),
    library_page(nav='<a href="/explore/">Library locations</a>'),
    library_page(nav="<h3>Western Branch</h3>"),
    library_page(data={"department": [{"@type": "Library", "name": "Second branch"}]}),
    library_page(data={"subOrganization": {"@id": "#branch"}}),
    library_page(data={"url": "https://other.example.org/"}),
    library_page(nav='<script type="application/ld+json">{"@type":"Library","name":"Annex"}</script>'),
    library_page(nav='<section><h4>Visit Us</h4><div>88 Main Street, Melton, VA 23002</div></section>'),
    library_page().replace("Visit Us", "Email us"),
])
def test_cannot_claim_a_single_visitor_building(page):
    row = occurrence()
    apply([row], page)
    assert not row["venue_address"]


@pytest.mark.parametrize(("title", "body"), [
    ("Chair Yoga", INVITATION),
    ("Registration at the Library", ""),
    ("No Storytime at the Library", ""),
    ("Storytime", "Pick up your registration form at the library."),
    ("Storytime", "Join us for storytime at the library of history."),
    ("Storytime", "Online: " + INVITATION),
    ("Storytime", INVITATION + " This week meet at the park."),
    ("Storytime", INVITATION + " Field trip to the museum."),
    ("Storytime", "We normally meet at the library. No venue announced."),
    ("Chair Yoga", "Open to everyone."),
])
def test_occurrence_must_identify_its_own_onsite_activity(title, body):
    row = occurrence(title, body)
    directory.enrich([row], SOURCE, lambda *args: library_page())
    assert not row["venue_address"]


def test_preserves_original_other_venue_and_precise_point():
    named, pointed = occurrence(), occurrence()
    named["venue_name"] = "City Hall"
    named["collector_event_content_v1"]["facts"]["venue_name"] = "City Hall"
    pointed.update(lat=35.0, lng=-78.0)
    apply([named, pointed], library_page())
    assert not named["venue_address"] and not pointed["venue_address"]


def branded_page(label="Elm Public Library", canonical=SITE, extra=""):
    return (f'<head><title>{label}</title><link rel="canonical" href="{canonical}">{extra}</head>'
            + library_page(data={"name": "Walter J. Elm Public Library"}))


def test_real_claim_shape_uses_registered_homepage_owner_with_independent_branding():
    # The category worker emits source_id/key, adapter, feed URL and native
    # capability but no publisher_name. Run this contract through collection.
    from datetime import datetime, timedelta, timezone
    from roomquest.registration_formats import source_key
    from roomquest.wordpress_adapter import collect
    item_time = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    source = {"source_id": 100, "source_key": source_key(SOURCE["feed_url"]),
              "feed_url": SOURCE["feed_url"], "kind": "json", "platform_adapter": "wordpress",
              "timezone": None, "action": "collect", "registered_native_content_version": 1}
    event = {"id": 22, "status": "publish", "title": "Children's Storytime",
             "description": INVITATION, "start_date": item_time, "utc_start_date": item_time,
             "timezone": "Africa/Accra", "venue": [], "url": SITE + "events/storytime"}
    def fetch(url, kind):
        if kind == "text/html":
            assert url == SITE
            return branded_page()
        return json.dumps({"events": [event], "total_pages": 1, "total": 1})
    row, = collect(source, fetch)
    assert row["venue_name"] == "Walter J. Elm Public Library"
    assert row["venue_address"] == "22 Dunn Street, Melton, VA 23002"
    assert row["collector_event_content_v1"]["facts"]["venue_name"] is None


@pytest.mark.parametrize(("page", "label"), [
    (branded_page(), "Another Public Library"),
    (branded_page(label="Public Library"), None),
    (branded_page(label="Friends of Elm Public Library"), None),
    (branded_page(canonical="https://other.example.org/"), None),
    (branded_page(extra='<meta property="og:site_name" content="Town Hall">'), None),
    (library_page(), None),
])
def test_missing_or_contradictory_publisher_identity_keeps_venue_empty(page, label):
    row = occurrence()
    apply([row], page, source={**SOURCE, "publisher_name": label})
    assert not row["venue_address"]
