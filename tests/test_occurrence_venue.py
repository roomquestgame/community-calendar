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
    assert rows[0]["occurrence_venue_evidence"]["url"] == DETAIL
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


def reviewed_schedule(**overrides):
    return {
        "event_title": "Open Studio",
        "first_date": "2026-11-04",
        "last_date": "2026-12-17",
        "timezone": "America/New_York",
        "weekday": 6,
        "local_start": "16:30:00",
        "venue_name": "Civic Arts Studio",
        "venue_address": "10 Main Street, Raleigh, NC 27601",
        "evidence_url": HOME + "program",
        **overrides,
    }


def test_reviewed_schedule_only_matches_the_weekly_slot_and_season():
    rows = [
        row(),
        row(starts_at="2026-12-13T21:30:00+00:00"),
        row(starts_at="2026-12-07T21:30:00+00:00"),
        row(starts_at="2026-12-20T21:30:00+00:00"),
        row(starts_at="2026-12-06T22:30:00+00:00"),
        row(starts_at="2026-12-06T21:00:00+00:00", venue_name="Away venue"),
    ]
    context = {"websites": [], "schedules": [reviewed_schedule()]}
    enrich(SOURCE, rows, rpc=lambda *args, **kwargs: context, fetch=None, deadline=15, clock=lambda: 0)
    assert [event.get("venue_name") for event in rows] == [
        "Civic Arts Studio", "Civic Arts Studio", None, None, None, "Away venue",
    ]
    assert rows[0]["occurrence_venue_evidence"] == {
        "url": HOME + "program",
        "method": "reviewed_recurring_schedule",
    }


def test_exact_event_evidence_beats_a_recurring_schedule():
    rows = [row()]
    context = {"websites": [HOME], "schedules": [reviewed_schedule()]}
    enrich(SOURCE, rows, rpc=lambda *args, **kwargs: context,
           fetch=lambda *args, **kwargs: html(event(name="Alternate Studio")),
           deadline=15, clock=lambda: 0)
    assert rows[0]["venue_name"] == "Alternate Studio"


def test_conflicting_recurring_schedule_remains_unresolved():
    rows = [row()]
    context = {"websites": [], "schedules": [
        reviewed_schedule(), reviewed_schedule(venue_name="Another Studio"),
    ]}
    enrich(SOURCE, rows, rpc=lambda *args, **kwargs: context, fetch=None, deadline=15, clock=lambda: 0)
    assert "venue_name" not in rows[0]


def test_venue_owned_open_play_uses_independent_location_and_hours():
    publisher = {"name": "River City Pinball", "address": "10 Hawthorne Street, Raleigh, NC 27601",
                 "website": HOME}
    page = ("<h1>River City Pinball</h1><p>10 Hawthorne Street, Raleigh, NC 27601</p>"
            "<p>Free play during open hours.</p><p>Sunday 4:30–8:00 PM</p>")
    url = SOURCE["feed_url"]
    rows = [
        row(title="Open Play", event_url=url, timezone="America/New_York"),
        row(title="Open Play", starts_at="2026-12-06T22:30:00+00:00", event_url=url, timezone="America/New_York"),
        row(title="League Finals", event_url=url, timezone="America/New_York"),
        row(title="Open Play", starts_at="2026-12-13T21:30:00+00:00", event_url=url,
            timezone="America/New_York", venue_name="Away Venue"),
    ]
    enrich(SOURCE, rows, rpc=lambda *args, **kwargs: {
        "websites": [HOME], "verified_publisher_venue": publisher,
    }, fetch=lambda *args, **kwargs: page, deadline=15, clock=lambda: 0)
    assert rows[0]["occurrence_venue_evidence"]["method"] == "publisher_open_play_schedule"
    assert rows[0]["venue_address"] == publisher["address"]
    assert [r.get("venue_name") for r in rows[1:]] == [None, None, "Away Venue"]


def test_registered_ical_linked_named_street_binds_title_instant_venue_and_event_url():
    source = {'source_key': 'municipal_' + 'a' * 24, 'kind': 'ical', 'platform_adapter': 'ical',
              'feed_url': HOME + 'events.ics'}
    detail = HOME + 'events/open-studio'
    native = row(venue_name='Civic Arts Studio Raleigh', venue_address='', event_url=detail)
    entry = {**event(name=native['venue_name']), 'url': detail}
    address = '23 Main St, Raleigh, NC 27601'

    def checked(publisher_event, *, narrative=None, original=None):
        item = dict(original or native)
        body = html(publisher_event) + '<footer>901 Court Street, Other City, NC 27501</footer>'
        if narrative:
            body += '<div class="tribe-events-single-event-description">' + narrative + '</div>'
        requests = []
        def fetch(url, accept, **options):
            requests.append(url)
            assert options['allowed_hosts'] == ('organizer.example.org',)
            return body
        enrich(source, [item], rpc=lambda *args, **kwargs: [], fetch=fetch, deadline=5, clock=lambda: 0)
        return item, requests

    narrative = 'The session takes place at Civic Arts Studio, ' + address
    found, requests = checked(entry, narrative=narrative)
    assert requests == [detail]
    assert found['venue_address'] == address
    assert found['venue_name'] == native['venue_name']
    assert found['occurrence_venue_evidence']['url'] == detail
    structured = {**entry, 'location': {**entry['location'], 'address': {
        'streetAddress': '23 Main St', 'addressLocality': 'Raleigh', 'addressRegion': 'NC'}}}
    assert checked(structured)[0]['venue_address'] == '23 Main St, Raleigh, NC'
    for invalid in [
        {**entry, 'name': 'Other Event'},
        {**entry, 'startDate': '2026-12-06T20:30:00+00:00'},
        {**entry, 'location': {'@type': 'Place', 'name': 'Other Studio'}},
        {**entry, 'eventAttendanceMode': 'https://schema.org/OnlineEventAttendanceMode'},
        {**entry, 'url': HOME + 'other-event'},
    ]:
        assert checked(invalid, narrative=narrative)[0]['venue_address'] == ''
    assert checked(entry)[0]['venue_address'] == ''
    for value in (source['feed_url'], HOME, 'https://other.example.org/event'):
        untouched = {**native, 'event_url': value}
        assert checked(entry, original=untouched) == (untouched, [])
