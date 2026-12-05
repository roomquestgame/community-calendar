import json

import pytest
from bs4 import BeautifulSoup

from roomquest import wordpress_visible_event as wp
from roomquest.collection_window import collection_scope
from roomquest.registration_formats import source_key
from roomquest.registered_native_content import CAPABILITY


FEED = "https://venue.example/whats-on/"


def source():
    return {"feed_url": FEED, "source_key": source_key(FEED), "kind": "html",
            "platform_adapter": "html", "registered_html_calendar_version": 1,
            CAPABILITY: 1}


def shell(body, *, description="Publisher description"):
    return BeautifulSoup(
        '<meta property="og:site_name" content="Example Venue">'
        f'<meta property="og:description" content="{description}">'
        '<meta property="og:image" content="https://venue.example/image.jpg">'
        f'<main>{body}</main>', "html.parser")


def test_embedded_booking_sessions_cross_check_visible_wordpress_fields():
    sessions = [{"session_id": 22, "session_status": "Active",
                 "start_date": "2026-12-06", "start_time": "10:30:00",
                 "end_time": "16:30:00"}]
    body = ('<header class="page--header--event"><h1>Marbling Course</h1>'
            '<div class="page--header__introduction">Learn marbling.</div>'
            '<div class="page--header__event-details">'
            '<div class="event-detail"><p class="event-detail__title">Date</p>'
            '<p class="event-detail__info">Sunday 6 December 2026</p></div>'
            '<div class="event-detail"><p class="event-detail__title">Time</p>'
            '<p class="event-detail__info">10.30am–4.30pm</p></div>'
            '<div class="event-detail"><p class="event-detail__title">Where</p>'
            '<p class="event-detail__info">Studio<br>Museum - 1 High Street, SW4 0QW</p>'
            '</div></div></header>')
    soup = shell(body)
    soup.append(BeautifulSoup('<footer><address>1 High Street London SW4 0QW</address></footer>',
                              "html.parser"))
    soup.append(BeautifulSoup('<script id="json-data" type="application/json">' +
                              json.dumps(sessions) + '</script>', "html.parser"))
    rows = wp.read(source(), soup, FEED + "marbling/")
    assert len(rows) == 1
    assert rows[0]["starts_at"] == "2026-12-06T10:30:00+00:00"
    assert rows[0]["venue_name"] == "Studio"
    assert rows[0]["id"].endswith(":22")


def test_yearless_event_header_uses_exact_listing_date_filter_evidence():
    detail = shell(
        '<header class="entry-header"><h1 class="entry-title">Workshop</h1>'
        '<p class="eventdates">Saturday 12th December, 6pm</p>'
        '<p class="eventvenue">Example Hall</p></header>'
        '<div class="venueinfo">Venue information Example Hall 1 High Street London SW4 0QW '
        'Get directions</div>',
        description="Workshop information")
    evidence = {"display": "Saturday 12th December, 6pm", "date": "2026-12-12"}
    [row] = wp.read(source(), detail, FEED + "workshop/", listing=evidence)
    assert row["starts_at"] == "2026-12-12T18:00:00+00:00"


def test_listing_evidence_requires_one_matching_publisher_date():
    listing = BeautifulSoup(
        '<select><option value="?date=2026-12-12">12 December 2026</option></select>'
        '<article class="type-events"><h2 class="entry-title">'
        '<a href="/whats-on/workshop/">Workshop</a></h2>'
        '<p class="eventdates">Saturday 12th December, 6pm</p></article>', "html.parser")
    assert wp.listing_evidence(listing, FEED)[FEED + "workshop/"]["date"] == "2026-12-12"


def test_nested_heading_time_and_room_leave_street_for_shared_resolver():
    soup = shell(
        '<header><h1>Artist Talk<div class="date-range">FRI 11 DEC 2026, 6:30-8pm</div>'
        '</h1></header><div class="article-info"><span>Free event</span>'
        '<span>Clore Studio</span></div><div class="article-body">A conversation.</div>')
    [row] = wp.read(source(), soup, FEED + "artist-talk/")
    assert row["title"] == "Artist Talk"
    assert row["ends_at"] == "2026-12-11T20:00:00+00:00"
    assert row["venue_name"] == "Example Venue — Clore Studio"
    assert row["venue_address"] == ""


def test_landmark_widget_compacts_repeated_name_to_named_physical_address():
    detail = shell(
        '<header class="entry-header"><h1 class="entry-title">Concert</h1>'
        '<p class="eventdates">Saturday 12th December, 6pm</p>'
        '<p class="eventvenue">Tower of London — The Chapel</p></header>'
        '<div class="venueinfo">Venue information Tower of London — The Chapel '
        'Tower of London London EC3N 4AB United Kingdom Get directions</div>',
        description="Saturday 12 December 2026, 6pm concert")
    [row] = wp.read(source(), detail, FEED + "concert/")
    assert row["venue_address"] == "Tower of London, London, EC3N 4AB, United Kingdom"


def test_unbounded_visible_recurrence_is_an_explicit_non_discrete_exclusion():
    soup = shell('<header><h1>Garden Trail<div class="date-range">'
                 'EVERY SAT &amp; SUN, 12-6PM</div></h1></header>')
    assert wp.read(source(), soup, FEED + "trail/") == []


PROGRAM_URL = FEED + "event-detail/raw-wednesday/"
PROGRAM_CARD = {"title": "Comedy RAW (Free)", "date": "2026-12-16", "clock": "19:30",
                "venue_name": "The Camden Head", "address": "2 Camden Walk, London, N1 8DY"}


@pytest.fixture
def december_program_window():
    with collection_scope({"collection_window": {"version": 1, "start": "2026-12-01T00:00:00Z",
                                                 "end": "2027-01-30T00:00:00Z"}}):
        yield


def program_detail(age="This is an 18+ event", title="Comedy RAW (Free)", canonical=PROGRAM_URL):
    # The publisher's actual second JSON-LD block is malformed and contains
    # an unrelated US template address. It must never supply event facts.
    return shell(f'<link rel="canonical" href="{canonical}">'
                 '<script type="application/ld+json">{"@type":"Event","name":Bad,'
                 '"streetAddress":"100 West Snickerpark Dr"}</script>'
                 '<div class="event-detail-box"><div class="event-detail-content">'
                 f'<h1>{title}</h1><h2 class="date">Wednesday 16th December 2026, '
                 '7:30pm to 9:00pm - The Camden Head</h2><div class="event-description">'
                 f'<p>7:00 PM - Doors open</p><p>Presented by Angel Comedy</p><p>{age}</p>'
                 '</div></div></div><footer>Other shows are free for children.</footer>')


def test_program_detail_records_the_published_admission_age_and_canonical_venue(december_program_window):
    from roomquest.registered_html_calendar import _detail
    [row] = _detail(source(), str(program_detail()), PROGRAM_URL.rstrip("/"), listing_evidence=PROGRAM_CARD)
    assert row["event_url"] == PROGRAM_URL
    assert row["starts_at"] == "2026-12-16T19:30:00+00:00"
    assert row["ends_at"] == "2026-12-16T21:00:00+00:00"
    assert row["venue_address"] == PROGRAM_CARD["address"]
    facts = row["collector_event_content_v1"]["facts"]
    assert (facts["cost_text"], facts["venue_name"], facts["venue_address"]) == (
        "Free", PROGRAM_CARD["venue_name"], PROGRAM_CARD["address"])
    assert "This is an 18+ event" in row["description"] and "children" not in row["description"]
    assert row["registered_native_content"]["evidence_url"] == PROGRAM_URL
    assert "image_url" not in row and not facts.get("source_image_url")


def test_program_detail_keeps_an_unlabelled_number_and_leaves_unstated_admission_unknown(december_program_window):
    [row] = wp.read(source(), program_detail(age="18", title="Evening Comedy"), PROGRAM_URL,
                    listing={**PROGRAM_CARD, "title": "Evening Comedy"})
    assert row["description"].endswith("18") and "18+" not in row["description"]
    assert "cost_text" not in row["collector_event_content_v1"]["facts"]


@pytest.mark.parametrize("override", [{"title": "Other show"}, {"date": "2026-12-15"},
                                      {"clock": "19:00"}, {"venue_name": "The Bill Murray"}])
def test_program_detail_rejects_another_listed_occurrence(override):
    with pytest.raises(ValueError, match="venue_program_detail_unverified"):
        wp.read(source(), program_detail(), PROGRAM_URL, listing={**PROGRAM_CARD, **override})


def test_program_detail_rejects_another_canonical_and_invalid_weekday():
    with pytest.raises(ValueError, match="identity_conflict"):
        wp.read(source(), program_detail(canonical=FEED + "another/"), PROGRAM_URL, listing=PROGRAM_CARD)
    wrong_day = BeautifulSoup(str(program_detail()).replace("Wednesday 16th", "Monday 16th"), "html.parser")
    with pytest.raises(ValueError, match="venue_program_detail_unverified"):
        wp.read(source(), wrong_day, PROGRAM_URL, listing=PROGRAM_CARD)
