import json

from roomquest.occurrence_venue import enrich


SOURCE = {"source_key": "registered-feed", "feed_url": "https://calendar.google.com/calendar.ics"}
HOME = "https://organizer.example.org/"
DETAIL = HOME + "calendar"
START = "2026-12-06T21:30:00+00:00"


def row(**facts):
    return {"title": "Open Studio", "starts_at": START, **facts}


def event(name="Civic Arts Studio", starts_at=START):
    return {"@type": "Event", "name": "Open Studio", "startDate": starts_at,
            "location": {"@type": "Place", "name": name}}


def html(*events):
    return '<script type="application/ld+json">' + json.dumps({"@graph": events}) + '</script>'


def resolve(rows, pages, *, website=HOME, clock=lambda: 0):
    requests = []

    def fetch(url, accept, **kwargs):
        requests.append((url, kwargs["allowed_hosts"]))
        return pages[url]

    enrich(SOURCE, rows, rpc=lambda *args, **kwargs: [website], fetch=fetch,
           deadline=15, clock=clock)
    return requests


def test_rover_receipt_website_recovers_name_for_shared_resolver():
    rows = [row(), row(starts_at="2026-12-07T21:30:00+00:00")]
    requests = resolve(rows, {
        HOME: '<a href="/calendar">Events calendar</a>',
        DETAIL: html(event(starts_at="2026-12-06T16:30:00-05:00")),
    })
    assert requests == [(HOME, ("organizer.example.org",)), (DETAIL, ("organizer.example.org",))]
    assert rows[0]["venue_name"] == "Civic Arts Studio"
    assert rows[0]["publisher_details"]["occurrence_venue_evidence"]["url"] == DETAIL
    assert "venue_name" not in rows[1]


def test_conflicts_and_offsite_locations_keep_original_facts():
    rows = [row(), row(venue_name="Away Arena")]
    resolve(rows, {HOME: html(event(), event(name="Other Studio"))})
    assert "venue_name" not in rows[0]
    assert rows[1]["venue_name"] == "Away Arena"


def test_only_registered_origin_can_supply_external_detail():
    rows = [row(event_url="https://other.example.org/events/studio")]
    assert resolve(rows, {HOME: html(event(starts_at="2026-12-06"))}) == [
        (HOME, ("organizer.example.org",))]
    assert "venue_name" not in rows[0]


def test_same_host_exact_event_works_for_direct_registration():
    source = {"source_key": "ordinary-admin", "feed_url": HOME + "events.json"}
    rows = [row(event_url=DETAIL)]
    enrich(source, rows, rpc=lambda *args, **kwargs: [], fetch=lambda *args, **kwargs: html(event()),
           deadline=15, clock=lambda: 0)
    assert rows[0]["venue_name"] == "Civic Arts Studio"
