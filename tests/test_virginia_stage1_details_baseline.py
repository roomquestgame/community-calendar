"""Stage-1, offline DCR detail baseline for EVE-145.

These tests make no network requests and do not change extraction, collection,
fingerprints, bulk freshness, staging, publication, or source clocks.
"""
from unittest.mock import patch

import pytest

from roomquest import virginia_state_parks as va

PARK = va.catalog()["oc"]
FIRST_ID = "2026-10-31-13-54-17-713870-g0t"
SECOND_ID = "2026-11-02-07-41-23-538641-2tm"
DESCRIPTION = (
    "Join us at Occoneechee State Park for a ranger-led First Day Hike. "
    "The moderate trail is 0.8 miles one way, a total of 1.6 miles. "
    "Bring water, snacks, and appropriate clothing."
)
BACKGROUND = (
    "Each January 1, Virginia State Parks celebrates First Day Hikes. "
    "The program encourages visitors to explore nature at state parks."
)
DETAILS = (
    "Standard parking or admission fee applies: <b>Yes.</b><br>"
    "Extra fee: <b>No.</b><br>"
    "Registration required: <b>No.</b><br>"
    "Children welcome: <b>Yes.</b><br>"
    "Phone: <b>434-374-2210</b><br>"
    "Email Address: <a href='mailto:Occoneechee@dcr.virginia.gov'>"
    "Occoneechee@dcr.virginia.gov</a>"
)


def source_html(schedule):
    return (
        "<main><h1>Tutelo Trail First Day Hike</h1>"
        "<h2>Where</h2><p><b>Program Location:</b> Tutelo Birding Trailhead<br>"
        "<b>Main Park Address:</b> Occoneechee State Park, "
        "1192 Occoneechee Park Rd., Clarksville, VA 23927.</p>"
        "<h2>When</h2><p>" + schedule + "</p>"
        "<div id='event_description'><p>" + DESCRIPTION + "</p></div>"
        "<h2>About First Day Hikes</h2><p>" + BACKGROUND + "</p>"
        "<h2>Other details</h2><p>" + DETAILS + "</p>"
        "</main>"
    )


def parse(event_id, schedule):
    url = va.ROOT + "/state-parks/event?id=" + event_id
    with patch.object(va, "record", side_effect=lambda title, start, end, *args, **kwargs: {\n        "id": "offline-fixture", "starts_at": start, "ends_at": end\n    }):
        return va.parse_event(source_html(schedule), url, PARK)


@pytest.mark.parametrize("event_id,schedule,hour", [
    (FIRST_ID, "Jan. 1, 2027. 10:00 a.m. - 12:00 p.m.", "15:00:00"),
    (SECOND_ID, "Jan. 1, 2027. 2:00 p.m. - 4:00 p.m.", "19:00:00"),
])
def test_existing_fields_remain_distinct_and_fact_preservation(event_id, schedule, hour):
    event = parse(event_id, schedule)
    assert event["details_evidence_url"].endswith(event_id)
    assert event["description"].startswith(DESCRIPTION)
    assert event["description"].endswith("Meeting Location: Tutelo Birding Trailhead")
    assert event["publisher_details"] == {
        "meeting_location": "Tutelo Birding Trailhead",
        "standard_fee": "Yes.",
        "extra_fee": "No.",
        "registration_required": "No.",
        "children_welcome": "Yes.",
    }
    assert hour in event["starts_at"]
    assert event["details_extractor_version"] == "virginia_event_details_v1"
    # The collector does not infer free admission from "Extra fee: No".
    assert "is_free" not in event


@pytest.mark.xfail(strict=True, reason=(
    "Stage 1 documents missing secondary background extraction. "
    "Publishing narrative requires independent rights review."
))
def test_secondary_heading_requires_explicit_review_and_extraction():
    event = parse(FIRST_ID, "Jan. 1, 2027. 10:00 a.m. - 12:00 p.m.")
    assert BACKGROUND in event["description"]
