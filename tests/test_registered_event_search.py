"""Shared event-search contract, synthetic structural fixtures and exact counts."""
from copy import deepcopy
from datetime import datetime, timezone
import html
import json
from unittest.mock import Mock
from urllib.parse import urlencode

import pytest

from roomquest import feed_registration, preview_worker, registered_event_search as search
from roomquest import registered_html_calendar as calendar
from roomquest.registered_native_content import validate_record
from roomquest.registration_formats import source_key

BASE = 'https://venue.example.org'
URL = BASE + '/events'
START = '2026-12-09T15:00:00'
ADDRESS = '12 College Parkway, Example City, CA 95630'


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    class Meta(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class Clock(datetime, metaclass=Meta):
        @classmethod
        def now(cls, tz=None):
            value = datetime(2026, 11, 29, tzinfo=timezone.utc)
            return value.astimezone(tz) if tz else value.replace(tzinfo=None)
    monkeypatch.setattr(preview_worker, 'datetime', Clock)


def source(url=URL):
    return {'source_key': source_key(url), 'feed_url': url, 'kind': 'html',
            'platform_adapter': 'html', 'registered_html_calendar_version': 1,
            'registered_native_content_version': 1}


def footer(name='Example Hall', address=ADDRESS):
    return ('<footer><section class="address-container"><img class="footer-logo" alt="'
            + name + '"><a title="Address Link" href="https://maps.google.com/?'
            + html.escape(urlencode({'q': address})) + '">' + address + '</a></section></footer>')


def card(i):
    return (f'<div class="event-flex-wrap"><div class="listing-box _event">'
            f'<p class="img-wrap"><a href="/show-{i}"><img src="/images/show-{i}.jpg"></a></p>'
            f'<h3 class="primary-text"><a href="/show-{i}">Show {i}</a></h3>'
            f'<p><strong>Wed, Dec 9 - 3:00 PM</strong></p>'
            f'<a href="/show-{i}">More information</a></div></div>')


def listing(indices=(1,), *, total=None, venue_proof=True):
    indices = tuple(indices)
    total = len(indices) if total is None else total
    controls = ''
    script = ''
    if total > len(indices):
        controls = ('<button id="show_more_button" value="1">Show More</button>'
                    '<button id="show_all_button" value="1">Show All</button>')
        script = '''<script>
$("#show_all_button").on("click", function (e) {
var searchForm = document.getElementById("search_form");
var requestData = {"pageSize": ''' + str(len(indices)) + ''', "page": parseInt(this.value) + 1, "showAll":"1"};
for (var ei=0; ei<searchForm.elements.length; ei++) {
var formElement=searchForm.elements[ei];
if (formElement.value != "") { requestData[formElement.name] = formElement.value; }
}
$.get("/events", requestData).done(function (data) {
var parsedData=$(data); $("#events_root").append(parsedData);
});
});
</script>'''
    statement = ('Each year Example Hall hosts over 100 events. Our Event Search page helps guests.'
                 if venue_proof else 'Example Hall supports community programs.')
    fields = ''.join('<input type="hidden" name="' + field + '" value="'
                     + ('all' if field == 'range' else '') + '">' for field in search.FIELDS)
    return ('<html><head><meta name="description" content="' + statement + '"></head>'
            '<body><h1>Search Events</h1><main><div class="events-filter-count">'
            + str(total) + ' events found.</div><div id="events_root">'
            + ''.join(card(i) for i in indices) + '</div>' + controls
            + '<form id="search_form" method="get" action="/events">' + fields + '</form>'
            '</main>' + script + footer() + '</body></html>')


def detail(i=1, *, starts=(START,), title=None, narrative=None, **overrides):
    title = f'Show {i}' if title is None else title
    events = [{'@type': 'Event', 'name': title, 'url': BASE.replace('https:', 'http:') + f'/show-{i}',
               'startDate': at, 'location': None, 'image': None, 'description': '',
               'organizer': {'@type': 'Organization', 'name': 'Visiting Ensemble'}, **overrides}
              for at in starts]
    times = []
    for at in starts:
        clock = datetime.fromisoformat(at)
        label = clock.strftime('%A, %B ') + str(clock.day) + clock.strftime(', %Y at %I:%M %p')
        label = label.replace('at 0', 'at ')
        shown = clock.strftime('%I:%M %p').lstrip('0')
        times.append('<div class="time" aria-label="' + label + '">' + shown + '</div>')
    prose = '<p>A visiting ensemble performs an evening program.</p>' if narrative is None else narrative
    return ('<html><head><script type="application/ld+json">' + json.dumps(events)
            + '</script></head><body><main><div class="crumbs"><a href="/events">Search Events</a></div>'
            '<div class="content"><div class="h-group"><h1 class="headline">' + title
            + '</h1></div><a class="jump-to-button" href="#eventTimes">Event times</a>'
            + '<span><p><img src="/images/show-' + str(i) + '.jpg"></p>' + prose + '</span>'
            '<div class="tab-wrap">Box-office instructions do not belong in the description.</div></div>'
            '<div id="eventTimes"><ul id="eventTimesList">' + ''.join(times) + '</ul></div></main>'
            + footer() + '</body></html>')


def complete_pages(size=2):
    first = listing((1,), total=size)
    next_url = URL + '?pageSize=1&page=2&showAll=1&range=all'
    return {URL: first, next_url: ''.join(card(i) for i in range(2, size + 1)),
            **{BASE + f'/show-{i}': detail(i) for i in range(1, size + 1)}}


def test_scope_and_locator_use_shared_cards_instead_of_path_guess():
    from roomquest.venue_calendar_locator import _signals, find_calendar
    body = listing((1, 2))
    assert search.supports_listing(URL, body)
    assert calendar.supports_listing(URL, body)
    assert _signals(body, URL).is_dated_listing(body)
    fetch = Mock(side_effect=AssertionError('No speculative probe is necessary'))
    assert find_calendar(body, URL, BASE + '/show-1', fetch, None,
                         publisher_linked_page=True) == (URL, 'html_listing')


@pytest.mark.parametrize('replace', [
    ('Each year Example Hall hosts over 100 events. Our Event Search page helps guests.', 'Community organization.'),
    ('alt="Example Hall"', 'alt="Unrelated Museum"'),
    ('Search Events</h1>', 'Featured Events</h1>'),
    ('CA 95630', 'TX 95630'),
    ('<div class="events-filter-count">2 events', '<div class="events-filter-count">5001 events'),
])
def test_scope_and_address_ambiguity_remain_held(replace):
    body = listing((1, 2)).replace(*replace)
    assert not search.supports_listing(URL, body)


def test_complete_two_page_collection_preserves_native_fields_and_local_fingerprint():
    pages = complete_pages()
    requested = []
    def fetch(url, accept):
        requested.append(url)
        return pages[url]
    rows = calendar.collect(source(), fetch)
    assert len(rows) == 2
    assert requested == [URL, next(u for u in pages if '?' in u), BASE + '/show-1', BASE + '/show-2']
    for row in rows:
        assert row['starts_at'] == '2026-12-09T23:00:00+00:00'
        assert row['timezone'] == 'America/Los_Angeles'
        assert row['venue_name'] == 'Example Hall'
        assert row['venue_address'] == ADDRESS
        assert row['lat'] is None and row['lng'] is None
        assert row['description'] == 'A visiting ensemble performs an evening program.'
        assert row['image_url'] == BASE + '/images/' + row['title'].lower().replace(' ', '-') + '.jpg'
        assert row['collector_event_content_v1']['facts']['starts_at_local'] == START
        assert 'starts_at_utc' not in row['collector_event_content_v1']['facts']
        validate_record(row, source())


@pytest.mark.parametrize('mutation,reason', [
    (lambda body: card(1), 'pagination_incomplete'),
    (lambda body: card(2) + card(3), 'pagination_incomplete'),
    (lambda body: '<html>' + body + '</html>', 'pagination_response_invalid'),
    (lambda body: body + '<button>Show More</button>', 'pagination_response_invalid'),
])
def test_incomplete_or_wrong_append_response_never_returns_partial_events(mutation, reason):
    pages = complete_pages()
    continuation = next(u for u in pages if '?' in u)
    pages[continuation] = mutation(pages[continuation])
    with pytest.raises(ValueError, match=reason):
        calendar.collect(source(), lambda url, accept: pages[url])


@pytest.mark.parametrize('old,new', [
    ('$.get("/events", requestData)', '$.get("https://elsewhere.example/events", requestData)'),
    ('"pageSize": 1', '"pageSize": 2'),
    ('name="genre" value=""', 'name="genre" value="music"'),
    ('value="1">Show All', 'value="2">Show All'),
])
def test_changed_unverified_pagination_contract_is_not_admitted(old, new):
    assert not search.supports_listing(URL, listing((1,), total=2).replace(old, new))


def parse_detail(body, *, title='Show 1'):
    venue = search.listing(URL, listing())['venue']
    return search.detail(source(), body, BASE + '/show-1',
                         {'title': title, 'image': BASE + '/images/show-1.jpg'}, venue)


@pytest.mark.parametrize('raw', [BASE + '/different', BASE + '/show-1?other=1',
                                 'http://other.example.org/show-1'])
def test_http_identity_repair_does_not_change_host_path_or_query(raw):
    with pytest.raises(ValueError, match='detail_identity_conflict'):
        parse_detail(detail(url=raw))


@pytest.mark.parametrize('narrative', [
    '<p>Location: 123 Main Street, Sacramento, CA 95814</p>',
    '<p>Meet at 123 Main Street, Sacramento, CA 95814 for the show.</p>',
    '<p>This performance will be held at Another Theater.</p>',
    '<p>Join us at Another Theater for this performance.</p>',
    '<p>This is an online-only virtual event.</p>',
])
def test_explicit_offsite_or_online_evidence_cannot_inherit_calendar_venue(narrative):
    with pytest.raises(ValueError, match='event_location_requires_review'):
        parse_detail(detail(narrative=narrative))


def test_event_location_field_is_not_overwritten_by_calendar_default():
    with pytest.raises(ValueError, match='event_location_requires_review'):
        parse_detail(detail(location={'@type': 'Place', 'name': 'Another Hall'}))


def test_location_beside_schedule_overrides_calendar_venue_default():
    body = detail().replace('<div id="eventTimes">', '<div id="eventTimes"><p>Location: '
                            '123 Main Street, Sacramento, CA 95814</p>')
    with pytest.raises(ValueError, match='event_location_requires_review'):
        parse_detail(body)


def test_conflicting_explicit_canonical_is_not_ignored():
    body = detail().replace('<head>', '<head><link rel="canonical" href="' + BASE + '/other">')
    with pytest.raises(ValueError, match='detail_identity_conflict'):
        parse_detail(body)


@pytest.mark.parametrize('status', ['EventCancelled', 'EventPostponed'])
def test_cancelled_and_postponed_events_do_not_publish(status):
    assert parse_detail(detail(eventStatus='https://schema.org/' + status)) == []


@pytest.mark.parametrize('change', [
    lambda b: b.replace('Wednesday, December 9, 2026 at 3:00 PM', 'Thursday, December 9, 2026 at 3:00 PM'),
    lambda b: b.replace('at 3:00 PM', 'at 4:00 PM'),
    lambda b: b.replace('<ul id="eventTimesList">', '<ul id="eventTimesList"><div class="time" aria-label="extra">extra</div>'),
])
def test_visible_schedule_conflicts_fail_whole_detail(change):
    with pytest.raises(ValueError, match='clock_conflict'):
        parse_detail(change(detail()))


def test_individual_performances_across_new_year_keep_explicit_years():
    rows = parse_detail(detail(starts=('2026-12-31T19:30:00', '2027-01-01T14:00:00')))
    assert [row['starts_at'] for row in rows] == ['2027-01-01T03:30:00+00:00', '2027-01-01T22:00:00+00:00']


def test_no_year_in_visible_clock_is_allowed_only_when_structured_day_and_weekday_match():
    assert len(parse_detail(detail().replace('December 9, 2026 at', 'December 9 at'))) == 1


@pytest.mark.parametrize('title,narrative', [
    ('2026-27 Season Subscription', '<p>Season subscriptions cover all concerts.</p>'),
    ('Announcing the 2026-27 Season', '<p>Season subscriptions include five concerts.</p>'),
    ('Season Tickets', '<p>Your season tickets include three productions.</p>'),
])
def test_package_headings_with_real_package_evidence_are_excluded(title, narrative):
    assert parse_detail(detail(title=title, narrative=narrative), title=title) == []


def test_legitimate_multiple_performance_show_is_not_a_package():
    assert len(parse_detail(detail(starts=(START, '2026-12-09T19:30:00')))) == 2


def test_explicit_series_ticket_subheading_is_a_package_even_with_generic_show_title():
    body = detail(narrative='<p>A season of performances is included.</p>').replace(
        '</h1>', '</h1><div class="subhead">Series Tickets</div>')
    assert parse_detail(body) == []


def test_dated_season_inventory_is_excluded_without_duplicate_individual_shows():
    title = '2026-2027 Season'
    prose = ('<h2>Join us for our 2026-2027 Season featuring the following shows:</h2>'
             '<p><strong>December 9 - Winter Show</strong><br>'
             '<strong>January 3 - New Year Show</strong></p>')
    assert parse_detail(detail(title=title, narrative=prose), title=title) == []
    assert len(parse_detail(detail(title='Winter Show'), title='Winter Show')) == 1


@pytest.mark.parametrize('prose', [
    '<p>A concert celebrating the new season.</p>',
    '<p>Our season featuring the following shows: an exciting performance.</p>',
    '<h2>Our season featuring the following shows:</h2><p><strong>December 9 - Winter Show</strong></p>',
])
def test_season_word_or_ambiguous_package_prose_does_not_remove_an_individual_event(prose):
    title = '2026-2027 Season'
    assert len(parse_detail(detail(title=title, narrative=prose), title=title)) == 1


def test_explicit_empty_calendar_can_finish_registered_refresh_without_a_pager():
    body = listing((), total=0).replace('<div id="events_root"></div>',
        '<section id="_results">No events were returned using the current filters.</section>')
    assert search.supports_listing(URL, body)
    assert calendar.collect(source(), lambda u, a: body) == []


def test_zero_count_without_publisher_empty_result_contract_is_not_complete():
    assert not search.supports_listing(URL, listing((), total=0))


def test_durable_capture_finishes_57_details_without_raising_synchronous_cap():
    pages = complete_pages(57)
    with pytest.raises(ValueError, match='html_calendar_detail_limit'):
        calendar.collect(source(), lambda url, accept: pages[url])
    captured = []
    _, request, _ = calendar.resume_capture(source(), captured)
    stream, request, rows = calendar.resume_capture(source(), [{'url': URL, 'body': pages[URL]}])
    requested = [URL]
    while request is not None:
        requested.append(request[0])
        try:
            request = stream.send(pages[request[0]])
        except StopIteration as done:
            rows = done.value
            request = None
    assert len(rows) == 57
    assert len(requested) == 59
    assert len(set(requested)) == 59


def test_homepage_handoff_creates_discovery_receipt_before_child_durable_capture(monkeypatch):
    root = BASE + '/'
    parent = {'url': root, 'registered_html_calendar_version': 1,
              'registered_html_checkpoint_version': 1}
    recorded = []
    monkeypatch.setattr(feed_registration, 'supabase_rpc', lambda name, args, **kw:
                        parent if name == 'community_collector_claim_registration'
                        else recorded.append((name, args)) or True)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', lambda url, *a, **kw:
                        '<html><main><a href="/events">Events</a></main></html>'
                        if url == root else listing(range(1, 13), total=57))
    monkeypatch.setattr(feed_registration, 'recover_html_feed', lambda *a: None)
    monkeypatch.setattr(feed_registration, 'verify_html_calendar',
                        Mock(side_effect=AssertionError('Parent must not synchronously fetch 57 details')))
    result = feed_registration.register('ticket')
    assert result == {'outcome': 'discovered'}
    assert recorded[-1][0] == 'community_collector_finish_registration'
    assert recorded[-1][1]['p_endpoint'] == URL
    assert recorded[-1][1]['p_outcome'] == 'discovered'
    assert recorded[-1][1]['p_type'] == 'html'


def test_original_receipt_handoff_then_full_child_checkpoint_precedes_source_creation(monkeypatch):
    from roomquest import registered_html_checkpoint as capture
    root = BASE + '/'
    capabilities = {'registered_html_calendar_version': 1,
                    'registered_html_checkpoint_version': 1}
    receipts = {'original-ticket': {'url': root, **capabilities}}
    origins = {'original-ticket': 'findlocal:original-item'}
    saved = {'revision': 0, 'checkpoint': None}
    created = []
    outcomes = []
    pages = complete_pages(57)
    requested = []

    def fetch(url, *args, **kwargs):
        requested.append(url)
        if url == root:
            return '<html><main><a href="/events">Events</a></main></html>'
        return pages[url]

    def rpc(method, args, **kwargs):
        ticket = args['p_ticket']
        if method == 'community_collector_claim_registration':
            return deepcopy(receipts[ticket])
        if method == 'community_collector_read_fetch_checkpoint':
            assert ticket == 'child-ticket'
            assert args['p_source_key'] == source_key(URL)
            assert args['p_category'] == 'registration'
            return deepcopy(saved)
        if method == 'community_collector_write_fetch_checkpoint':
            assert ticket == 'child-ticket'
            assert args['p_expected_revision'] == saved['revision']
            assert args['p_checkpoint']['record_count'] == 0
            saved.update(revision=saved['revision'] + 1, checkpoint=args['p_checkpoint'])
            return {'checkpoint_saved': True, 'revision': saved['revision']}
        assert method == 'community_collector_finish_registration'
        outcomes.append(args['p_outcome'])
        if args['p_outcome'] == 'discovered':
            assert ticket == 'original-ticket'
            assert args['p_endpoint'] == URL and args['p_type'] == 'html'
            assert saved['revision'] == 0 and not created
            # Model the existing receiver's parent/child provenance transfer:
            # the collector must finish the original ticket, not replace it.
            receipts['child-ticket'] = {'url': args['p_endpoint'], 'endpoint_only': True,
                                        'type_hint': 'html', **capabilities}
            origins['child-ticket'] = origins[ticket]
        elif args['p_outcome'] == 'retry':
            assert args['p_reason'] == capture.PENDING
            assert saved['checkpoint']['phase'] == 'fetch' and not created
            receipts[ticket]['html_capture_pending'] = True
        else:
            assert args['p_outcome'] == 'verified' and ticket == 'child-ticket'
            assert saved['revision'] == 8 and saved['checkpoint']['phase'] == 'stage'
            created.append({'url': args['p_endpoint'], 'origin': origins[ticket]})
        return True

    monkeypatch.setattr(feed_registration, 'supabase_rpc', rpc)
    monkeypatch.setattr(feed_registration, 'fetch_publisher', fetch)
    monkeypatch.setattr(feed_registration, 'recover_html_feed', lambda *a: None)
    assert feed_registration.register('original-ticket') == {'outcome': 'discovered'}
    assert requested == [root, URL] and not created
    for attempt in range(8):
        assert feed_registration.register('child-ticket') == {
            'outcome': 'verified' if attempt == 7 else 'retry'}
    assert outcomes == ['discovered'] + ['retry'] * 7 + ['verified']
    assert created == [{'url': URL, 'origin': 'findlocal:original-item'}]
    assert len(requested[2:]) == 59 and len(set(requested[2:])) == 59
    replay = capture.collect_chunk(dict(source(), registered_html_checkpoint_version=1),
        Mock(side_effect=AssertionError('Terminal receipt replays without another fetch')),
        checkpoint=saved['checkpoint'])
    assert replay['complete'] and len(replay['events']) == 57

