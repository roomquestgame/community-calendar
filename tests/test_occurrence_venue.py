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


REGISTERED = {'source_key': 'municipal_' + 'b' * 24, 'kind': 'ical', 'platform_adapter': 'ical',
              'feed_url': HOME + 'events.ics'}
MATCH_URL = HOME + 'event/fixture'


def postal_event(address, **fields):
    return {**event(name='Away Arena'), 'url': MATCH_URL,
            'location': {'@type': 'Place', 'name': 'Away Arena', 'address': address}, **fields}


def enrich_match(native, *events, prefetched=False):
    requests = []
    rpc_calls = []
    def rpc(name, args, **options):
        rpc_calls.append((name, args))
        return []
    def fetch(url, accept, **options):
        requests.append(url)
        assert options['respect_robots'] is True and options['allowed_hosts'] == ('organizer.example.org',)
        return html(*events)
    enrich(REGISTERED, [native], rpc=rpc, fetch=fetch, deadline=15, clock=lambda: 0,
           prefetched_pages={MATCH_URL: html(*events)} if prefetched else None)
    return requests, rpc_calls


def test_exact_occurrence_preserves_explicit_gb_country_and_locality_from_existing_page():
    address = {'addressCountry': 'GB', 'addressLocality': 'Belfast',
               'streetAddress': '296 Ormeau Road', 'postalCode': 'BT7 2GD'}
    prospective = row(event_url=MATCH_URL, venue_name='Away Arena', venue_address='', publisher_timezone='UTC')
    received = dict(prospective)
    requests, calls = enrich_match(received, postal_event(address), prefetched=True)
    assert requests == [] and len(calls) == 1
    assert received['venue_city'] == 'Belfast'
    assert received['venue_address'] == '296 ormeau rd,belfast,BT7 2GD, United Kingdom'
    assert received['venue_name'] == 'Away Arena' and 'lat' not in received and 'lng' not in received
    fresh = dict(prospective)
    requests, same_calls = enrich_match(fresh, postal_event(address))
    assert requests == [MATCH_URL] and calls == same_calls and fresh == received


def test_exact_named_and_blank_occurrence_partial_locality_not_a_geocode():
    us = {'addressLocality': 'Raleigh', 'addressCountry': 'US', 'addressRegion': 'North Carolina'}
    gb = {'addressLocality': 'Ammanford', 'addressCountry': {'name': 'United Kingdom'}, 'postalCode': 'SA18 3DY'}
    for place, expected in [(us, 'Raleigh, NC'), (gb, 'Ammanford, SA18 3DY, United Kingdom')]:
        for native in (row(event_url=MATCH_URL, venue_name='Away Arena'), row(event_url=MATCH_URL)):
            enrich_match(native, postal_event(place))
            assert native['venue_name'] == 'Away Arena'
            assert native['venue_address'] == expected and native['venue_city'] == place['addressLocality']
            assert 'lat' not in native and 'lng' not in native


def test_partial_locality_requires_explicit_valid_country_region_and_no_malformed_street():
    us = {'addressLocality': 'Raleigh', 'addressRegion': 'NC', 'addressCountry': 'US'}
    for invalid in [{**us, 'addressCountry': ''}, {**us, 'addressRegion': 'ZZ'},
                    {**us, 'postalCode': 'oops'}, {**us, 'addressLocality': 'Raleigh / Durham'},
                    {**us, 'streetAddress': 'somewhere TBD'}, {**us, 'addressCountry': 'France'}]:
        native = row(event_url=MATCH_URL, venue_name='Away Arena')
        enrich_match(native, postal_event(invalid))
        assert not native.get('venue_address') and not native.get('venue_city')


def test_conflicting_place_city_time_status_and_url_never_replace_publisher_facts():
    address = {'addressLocality': 'Raleigh', 'addressRegion': 'NC', 'addressCountry': 'US'}
    valid = postal_event(address)
    for invalid in [postal_event(address, startDate='2026-12-06T23:30:00+00:00'),
                    postal_event(address, name='Other event'),
                    postal_event(address, url=HOME+'event/other'),
                    postal_event(address, eventStatus='https://schema.org/EventCancelled'),
                    postal_event(address, eventAttendanceMode='https://schema.org/OnlineEventAttendanceMode')]:
        native = row(event_url=MATCH_URL, venue_name='Away Arena')
        enrich_match(native, invalid, prefetched=True)
        assert not native.get('venue_address') and not native.get('venue_city')
    native = row(event_url=MATCH_URL, venue_name='Away Arena', venue_city='Charlotte')
    enrich_match(native, valid)
    assert native['venue_city'] == 'Charlotte' and not native.get('venue_address')
    native = row(event_url=MATCH_URL, venue_name='Away Arena')
    enrich_match(native, valid, postal_event({**address, 'addressLocality': 'Durham'}))
    assert not native.get('venue_address') and not native.get('venue_city')


def test_prefetched_unrelated_page_is_not_reused_and_two_page_limit_is_retained():
    native = row(event_url=MATCH_URL, venue_name='Away Arena')
    address = {'addressLocality': 'Raleigh', 'addressRegion': 'NC', 'addressCountry': 'US'}
    calls = []
    def fetch(url, accept, **options):
        calls.append(url)
        return html(postal_event(address))
    enrich(REGISTERED, [native], rpc=lambda *args, **kwargs: [], fetch=fetch,
           deadline=15, clock=lambda: 0,
           prefetched_pages={HOME+'other': html(postal_event(address))})
    assert calls == [MATCH_URL] and native['venue_city'] == 'Raleigh'
