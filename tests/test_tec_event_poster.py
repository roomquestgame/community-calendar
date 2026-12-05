from datetime import datetime, timedelta, timezone
import json

import pytest

from roomquest import tec_event_poster as poster
from roomquest.registration_formats import source_key
from roomquest.wordpress_adapter import collect


SITE = "https://library.example/"
FEED = SITE + "wp-json/tribe/events/v1/events"
SOURCE = {"feed_url": FEED, "source_key": source_key(FEED), "publisher_name": "County Library",
          "kind": "json", "platform_adapter": "wordpress", "registered_native_content_version": 1}
START = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
IMAGE = SITE + "wp-content/uploads/2026/11/event.png"


def body(alt="Riverside Chair Exercises", narrative="Move with us.", src=IMAGE):
    return f'<p>{narrative}</p><p><img src="{src}" alt="{alt}"></p>'


def event(i=1, title="Chair Exercises", categories=("Riverside",), **more):
    start = START.strftime("%Y-%m-%d %H:%M:%S")
    return {"id": i, "title": title, "status": "publish", "start_date": start,
            "utc_start_date": start, "timezone": "Africa/Accra", "description": body(),
            "url": SITE + "event/chairs", "categories": [{"name": c} for c in categories],
            "venue": [], **more}


def run(*items):
    def library(name, street):
        return {"@type": "Library", "name": name, "address": {"@type": "PostalAddress",
                "streetAddress": street, "addressLocality": "Merton", "addressRegion": "VA",
                "postalCode": "23900"}}
    branches = [library("Riverside Branch Library", "120 Main Street"),
                library("Hillside Branch Library", "240 Green Street")]
    home = json.dumps({"@type": "Library", "url": SITE, "department": branches})
    def fetch(url, accept):
        if accept == "text/html":
            assert url == SITE
            return f'<script type="application/ld+json">{home}</script>'
        assert "/wp-json/tribe/events/v1/events" in url
        return json.dumps({"events": list(items), "total": len(items), "total_pages": 1})
    return collect(SOURCE, fetch)


def test_same_occurrence_category_program_and_poster_match_directory():
    row, = run(event(description=body(narrative="A program aimed at beginners.")))
    assert row["venue_name"] == "Riverside Branch Library"
    assert row["venue_address"].startswith("120 Main Street")
    assert row["occurrence_venue_evidence"]["method"] == "publisher_library_event_poster"
    assert row["occurrence_venue_evidence"]["url"] == row["event_url"]
    assert row["collector_event_content_v1"]["facts"]["venue_name"] is None
    assert row["description"] == "A program aimed at beginners."
    assert "poster_evidence" not in row and row["lat"] is None and row["lng"] is None


@pytest.mark.parametrize("attrs", [
    {"description": body("Riverside Library logo")},
    {"description": body("Hillside Chair Exercises")},
    {"description": body(src="https://ads.example/wp-content/uploads/event.png")},
    {"description": body(src="https://library.example/wp-content/themes/logo.png")},
    {"description": body() + body("Hillside Chair Exercises")},
    {"description": "<footer>" + body() + "</footer>"},
    {"description": body(narrative="Meeting at City Hall.")},
    {"description": body(narrative="Meeting at 124 Main Street.")},
    {"description": body(narrative="Join us in the city park.")},
    {"description": body(narrative="Join us for a virtual session.")},
    {"description": body(narrative="We moved to the social hall.")},
    {"categories": [{"name": "Riverside"}, {"name": "Hillside"}]},
    {"categories": [], "tags": [{"name": "Riverside"}]},
    {"venue": [{"venue": "Riverside"}, {"venue": "Hillside"}]},
    {"title": "Chess", "description": body()},
])
def test_no_venue_assigned_from_conflicting_or_incidental_images(attrs):
    item = event()
    item.update(attrs)
    row, = run(item)
    assert not row["venue_address"] and "occurrence_venue_evidence" not in row


def test_poster_from_other_occurrence_of_same_id_cannot_supply_this_one():
    next_start = (START + timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
    a, b = run(event(), event(start_date=next_start, utc_start_date=next_start,
                                description=body("Hillside logo")))
    assert a["venue_address"] and not b["venue_address"]


def test_native_place_wins():
    row, = run(event(venue={"venue": "Gym", "address": "550 Bay St", "city": "Merton",
                            "state": "VA", "zip": "23900", "geo_lat": 37, "geo_lng": -78}))
    assert row["venue_name"] == "Gym" and row["lat"] == 37 and row["lng"] == -78
    assert "occurrence_venue_evidence" not in row


@pytest.mark.parametrize("notice", [
    "Please be advised that this event has been cancelled. Thank you for your interest.",
    "This class is canceled! Please join us another week.",
])
def test_full_snapshot_withdraws_a_previously_eligible_cancelled_member(notice):
    old = run(event(), event(i=2))
    new = run(event(), event(i=2, description=body(narrative=notice)))
    assert [row["id"] for row in old] == ["1", "2"]
    assert [row["id"] for row in new] == ["1"]


@pytest.mark.parametrize("text", ["The old event has been cancelled.",
    "This event has been cancelled if it rains.", "Register if your prior class is cancelled.",
    "This event has been cancelled. It has been reinstated.", "Cancel your registration online."])
def test_unrelated_or_conditional_cancellations_never_withdraw(text):
    assert len(run(event(description=body(narrative=text)))) == 1


def test_only_cancellation_poster_named_for_same_event_can_withdraw_it():
    assert not run(event(description=body("Chair Exercises CANCELLED")))
    assert len(run(event(description=body("Yoga CANCELLED")))) == 1


def test_dated_poster_matches_title_gerund_only_on_publisher_occurrence_date():
    when = f"{START:%b} {START.day}"
    positive, negative = run(
        event(1, "Book Bedazzling", description=body(f"Book Bedazzle {when} Riverside")),
        event(2, "Book Bedazzling", description=body("Book Bedazzle Dec 31 1999 Riverside")))
    assert positive["venue_address"] and not negative["venue_address"]
    assert poster.program_words("S.T.E.A.M") == "steam"
