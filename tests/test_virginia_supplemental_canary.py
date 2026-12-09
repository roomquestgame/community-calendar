"""EVE-145 Stage 2: Occoneechee-only HTML secondary sections.

No collection, demand or DB connection. This protects the existing occurrence
identity, metadata and source-content hash path from a parser-only enhancement.
"""
from unittest.mock import patch

import pytest

from roomquest import virginia_state_parks as va

PARK = va.catalog()["oc"]
EVENT_IDS = (
    "2026-10-31-13-54-17-713870-g0t",
    "2026-11-02-07-41-23-538641-2tm",
)
BACKGROUND = (
    "Every year on Jan. 1, Virginia State Parks celebrates First Day Hikes. "
    "This nationwide initiative invites people to ring in the new year by "
    "connecting with nature and making lasting memories at a state park. "
    "January 1 is a Free Parking Day at all Virginia State Parks."
)
MAIN = (
    "Join us at Occoneechee State Park for a ranger-led First Day Hike. "
    "Explore the wonders of the Tutelo Trail with our park interpreter. "
    "The moderate trail is 0.8 miles one way, so the hike will be a total of 1.6 miles."
)

def html(when, *, about=BACKGROUND, phone="434-374-2210",
         email="Occoneechee@dcr.virginia.gov", duplicate=False):
    extra_heading = (
        "<h2>About First Day Hikes</h2><p>Duplicate ambiguous background.</p>"
        if duplicate else ""
    )
    return (
        "<main><h1>Tutelo Trail First Day Hike</h1>"
        "<h2>Where</h2><p><b>Program Location:</b> Tutelo Birding Trailhead<br>"
        "<b>Main Park Address:</b> Occoneechee State Park, "
        "1192 Occoneechee Park Rd., Clarksville, VA 23927.</p>"
        "<h2>When</h2><p>" + when + "</p>"
        "<div id='event_description'><p>" + MAIN + "</p></div>"
        "<h2>About First Day Hikes</h2><p>" + about + "</p>"
        + extra_heading
        + "<h2>Other details</h2><p>"
        "Standard parking or admission fee applies: <b>Yes.</b><br>"
        "Extra fee: <b>No.</b><br>"
        "Registration required: <b>No.</b><br>"
        "Children welcome: <b>Yes.</b><br>"
        "Phone: <b>" + phone + "</b><br>"
        "Email Address: <a href='mailto:" + email + "'>" + email + "</a>"
        "</p><h2>Event types</h2><p>Outdoor/Nature</p>"
        "<h2>Additional dates</h2><a href='/state-parks/event?id=another-date'>Other date</a>"
        "</main>"
    )

def parse(page, event_id=EVENT_IDS[0], park=PARK):
    url = va.ROOT + "/state-parks/event?id=" + event_id
    with patch.object(va, "record", side_effect=lambda title, start, end, *args, **kwargs: {
        "id":"offline", "starts_at":start, "ends_at":end
    }):
        return va.parse_event(page, url, park, retain_original=True)

@pytest.mark.parametrize("event_id,when,hour", (
    (EVENT_IDS[0], "Jan. 1, 2027. 10:00 a.m. - 12:00 p.m.", "10:00:00"),
    (EVENT_IDS[1], "Jan. 1, 2027. 2:00 p.m. - 4:00 p.m.", "14:00:00"),
))
def test_two_publisher_occurrences_preserve_identity_and_sections(event_id, when, hour):
    first = parse(html(when),event_id)
    second = parse(html(when),event_id)
    assert first == second, "Same publisher inputs must normalize deterministically"
    assert first["details_evidence_url"].endswith(event_id)
    assert hour in first["starts_at"] and first["starts_at"].endswith("-05:00")
    assert first["description"].startswith(MAIN)
    assert "\n\nAbout First Day Hikes\n" + BACKGROUND in first["description"]
    assert "\n\nPark Contact\nPhone: 434-374-2210\nEmail: Occoneechee@dcr.virginia.gov" in first["description"]
    assert first["description"].endswith("Meeting Location: Tutelo Birding Trailhead")
    assert first["description"].count("About First Day Hikes") == 1
    assert "Additional dates" not in first["description"]
    assert "Event types" not in first["description"]
    assert first["publisher_details"] == {
        "meeting_location":"Tutelo Birding Trailhead",
        "standard_fee":"Yes.", "extra_fee":"No.",
        "registration_required":"No.", "children_welcome":"Yes."
    }
    assert first["collector_event_content_v1"]["facts"]["description"] == (
        MAIN + "\n\nAbout First Day Hikes\n" + BACKGROUND
        + "\n\nPark Contact\nPhone: 434-374-2210\nEmail: Occoneechee@dcr.virginia.gov"
    )
    assert "is_free" not in first

def test_new_contact_only_changes_content_not_schedule_venue_or_identity():
    when = "Jan. 1, 2027. 10:00 a.m. - 12:00 p.m."
    original = parse(html(when))
    changed = parse(html(when,phone="434-374-2211"))
    assert original["description"] != changed["description"]
    for field in ("starts_at","ends_at","details_evidence_url","publisher_details","location_provenance"):
        assert original[field] == changed[field]
    assert original["collector_event_content_v1"]["facts"]["description"] != changed["collector_event_content_v1"]["facts"]["description"]

def test_ambiguous_background_fails_closed_but_other_details_survive():
    event = parse(html("Jan. 1, 2027. 10:00 a.m. - 12:00 p.m.",duplicate=True))
    assert "About First Day Hikes" not in event["description"]
    assert "Park Contact\nPhone:" in event["description"]

def test_injection_and_conflicting_phone_never_become_contact():
    when = "Jan. 1, 2027. 10:00 a.m. - 12:00 p.m."
    event = parse(html(when,about="<script>alert('ignored')</script><p>" + BACKGROUND + "</p>",
                       phone="javascript:alert(1)",email="contact@attacker.example"))
    assert "alert(" not in event["description"]
    assert "Park Contact" not in event["description"]
    assert "About First Day Hikes" in event["description"]

def test_cannot_expand_other_park_with_occoneechee_canary():
    other_park = dict(PARK, code="ZZ")
    event = parse(html("Jan. 1, 2027. 10:00 a.m. - 12:00 p.m."),park=other_park)
    assert "About First Day Hikes" not in event["description"]
    assert "Park Contact" not in event["description"]

def test_missing_primary_description_does_not_publish_secondary_only():
    page = html("Jan. 1, 2027. 10:00 a.m. - 12:00 p.m.").replace("id='event_description'","id='not_description'")
    event = parse(page)
    assert event["description"] is None
