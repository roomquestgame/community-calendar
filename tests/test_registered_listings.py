from datetime import datetime, timedelta

from roomquest import registered_listings as listings
from roomquest.jsonld_adapter import parse
import json


def test_rooms_and_duplicate_cards():
    date = (datetime.now(listings.EASTERN) + timedelta(days=2)).strftime('%B %d, %Y')
    card = ('<div class="tessera-show-card" data-fulldate="' + date + '" data-venue="Broadway Comedy Club">'
            '<a href="' + listings.BROADWAY + 'shows/one/"><h3 class="card-title">Matinee</h3></a>'
            '<div class="tessera-venue">Red Room</div><div class="tessera-showTimes">Show 2PM</div></div>')
    body = '<footer><span>318 W. 53rd St<br>New York, NY 10019</span></footer>' + card * 2
    rows = listings.collect({'feed_url':listings.BROADWAY,'source_key':listings.source_key(listings.BROADWAY)},
                            lambda *_: body)
    assert len(rows) == 1 and rows[0]['venue_name'].endswith('Red Room')


def test_tessera_reads_public_show_copy_in_id_batches():
    import pytest
    from urllib.parse import parse_qs, urlsplit
    from roomquest.event_content import attach_original_event_content

    date = (datetime.now(listings.EASTERN) + timedelta(days=2)).strftime('%B %d, %Y')
    urls = {i: listings.BROADWAY + f'shows/{i}/' for i in range(1, 103)}
    cards = "".join(
        f'<div class="tessera-show-card" id="{i}" data-fulldate="{date}" data-venue="Broadway Comedy Club">'
        f'<a href="{url}"><h3 class="card-title">Show {i}</h3></a><div class="tessera-venue">Red Room</div>'
        '<div class="tessera-showTimes">Show 2PM</div></div>'
        for i, url in urls.items())
    body = '<footer><span>318 W. 53rd St<br>New York, NY 10019</span></footer>' + cards
    requests = []
    partial = None

    def fetch(url, accept):
        assert accept == 'application/json'
        assert urlsplit(url).path == '/wp-json/wp/v2/shows'
        ids = [int(n) for n in parse_qs(urlsplit(url).query)['include'][0].split(',')]
        requests.append(ids)
        posts = [{
            'id': i, 'status': 'publish', 'link': urls[i],
            'acf': {'show_description': '<p>Public show narrative</p>' if i not in (2, 3) else ''},
            'tessera': {'show_description': 'Alternate show narrative' if i == 2 else ''},
        } for i in reversed(ids)]
        if partial and ids[-1] == 102:
            if partial == 'missing':
                posts.pop()
            elif partial == 'duplicate':
                posts[-1] = posts[0]
            elif partial == 'mismatched':
                posts[-1]['link'] = urls[3]
            elif partial == 'no fields':
                posts[-1].pop('acf')
                posts[-1].pop('tessera')
            else:
                raise TimeoutError('publisher request timed out')
        return json.dumps(posts)

    source = {'feed_url': listings.BROADWAY, 'source_key': listings.source_key(listings.BROADWAY),
              'kind': 'html', 'platform_adapter': 'html'}
    rows = listings.collect(source, fetch, listing=body)
    attach_original_event_content(rows, source)
    by_url = {r['event_url']: r for r in rows}
    assert len(rows) == 102 and list(map(len, requests)) == [100, 2]
    assert by_url[urls[1]]['description'] == 'Public show narrative'
    assert by_url[urls[2]]['description'] == 'Alternate show narrative'
    assert not by_url[urls[3]].get('description')
    for partial in ('missing', 'duplicate', 'mismatched', 'no fields'):
        with pytest.raises(ValueError, match='tessera_show_response'):
            listings.collect(source, fetch, listing=body)
    partial = 'timeout'
    with pytest.raises(TimeoutError):
        listings.collect(source, fetch, listing=body)
    assert by_url[urls[1]]['collector_event_content_v1']['facts']['description'] == 'Public show narrative'


def test_full_postal_address_in_street_field():
    event = {'@type':'Event','name':'Workshop','url':'https://example.org/studio/class',
             'startDate':(datetime.now(listings.EASTERN)+timedelta(days=3)).isoformat(),
             'location':{'name':'Studio','address':{'streetAddress':'101 Masons Ln, Leesburg, VA 20175, USA',
                'addressLocality':'Leesburg','addressRegion':'VA','postalCode':'20175'}}}
    assert parse(json.dumps(event))[0]['venue_address'] == '101 Masons Ln, Leesburg, VA 20175'


def test_lynchburg_uses_first_party_activity_cards_not_webtrac_checkout():
    day = (datetime.now(listings.EASTERN) + timedelta(days=2)).strftime('%m/%d/%Y')
    body = f'''<body class="archive post-type-archive post-type-archive-cl_and_activ">
      <div class="pna-item"><h6 class="pna-title"><a href="{listings.LYNCHBURG}class-one/">Class One</a></h6>
        <div class="pna-location">Miller Center</div><span class="pna-dates">{day} -</span>
        <span class="pna-times">Start: 11:00 AM</span>
        <a href="https://cityweb.myvscloud.com/webtrac/web/search.html?keyword=class">Register</a></div>
      <div class="pna-item"><h6 class="pna-title"><a href="{listings.LYNCHBURG}unknown/">No Clock</a></h6>
        <div class="pna-location">City Armory</div><span class="pna-dates">{day} -</span>
        <span class="pna-times">Start: Varies</span></div></body>'''
    rows = listings.collect(
        {'feed_url': listings.LYNCHBURG, 'source_key': listings.source_key(listings.LYNCHBURG)},
        lambda *_: body)
    assert len(rows) == 1
    assert rows[0]['title'] == 'Class One'
    assert rows[0]['venue_name'] == 'Miller Center'
    assert rows[0]['venue_address'] == '301 Grove Street, Lynchburg, VA 24501'
    assert rows[0]['event_url'] == listings.LYNCHBURG + 'class-one/'


def test_lynchburg_requires_exact_publisher_template():
    body = '<body><div class="pna-item"></div></body>'
    try:
        listings.collect(
            {'feed_url': listings.LYNCHBURG, 'source_key': listings.source_key(listings.LYNCHBURG)},
            lambda *_: body)
    except ValueError as exc:
        assert str(exc) == 'lynchburg_activity_archive_changed'
    else:
        raise AssertionError('unproved template was accepted')


def test_state_theatre_uses_real_calendar_and_detail_show_time(monkeypatch):
    day = (datetime.now(listings.EASTERN) + timedelta(days=2)).date()
    month = day.strftime('%B %Y')
    calendar = f'''<body class="page-calendar"><div class="goo_calendar_container goo_calendar_active" data-post_id="19186">
      <table class="goo_table_scheduler"><tr><th class="goo_month_name">{month}</th></tr><tr>
      <td class="goo_TD"><span class="scheduler_heading">{day.day:02d}</span>
        <div class="cal-entry-headliner"><a href="https://statetheatreportland.com/events/show-one/">
          <span class="goo_cal_link" data-post_id="20858" data-calendar_id="19186">Show One</span></a></div>
      </td></tr></table></div>
      <div class="goo_calendar_container goo_calendar_active" data-post_id="19187">
        <table class="goo_table_scheduler"><th class="goo_month_name">{(day + timedelta(days=65)).strftime('%B %Y')}</th></table>
      </div></body>'''
    detail = f'''<article class="tm_event type-tm_event"><div class="edp-view-details vevent">
      <h1 class="headliners summary">Show One</h1><h2 class="edp-dates">{day.strftime('%a, %B')} {day.day}, {day.year}</h2>
      <h2 class="venue location">State Theatre</h2><h2 class="edp-times">Doors: 7:00pm - Show: 8:00pm - all ages</h2></div>
      <img class="wp-post-image" src="https://statetheatreportland.com/media/show.jpg"></article>
      <div class="edp-bio-content">A complete first-party event description.</div>'''

    rows = listings.collect(
        {'feed_url': listings.STATE_THEATRE, 'source_key': listings.source_key(listings.STATE_THEATRE)},
        lambda url, _accept: calendar if url == listings.STATE_THEATRE else detail)
    assert len(rows) == 1
    assert rows[0]['title'] == 'Show One'
    assert rows[0]['venue_address'] == '609 Congress Street, Portland, ME 04101'
    assert datetime.fromisoformat(rows[0]['starts_at']).astimezone(listings.EASTERN).hour == 20
    assert rows[0]['image_url'] == 'https://statetheatreportland.com/media/show.jpg'


def test_state_theatre_refuses_partial_snapshot_when_detail_changes():
    day = (datetime.now(listings.EASTERN) + timedelta(days=2)).date()
    calendar = f'''<body class="page-calendar"><div class="goo_calendar_container goo_calendar_active" data-post_id="19186">
      <table class="goo_table_scheduler"><th class="goo_month_name">{day.strftime('%B %Y')}</th>
      <td class="goo_TD"><span class="scheduler_heading">{day.day}</span><div class="cal-entry-headliner">
      <a href="https://statetheatreportland.com/events/changed/"><span class="goo_cal_link" data-post_id="1" data-calendar_id="19186">Changed</span></a>
      </div></td></table></div></body>'''
    try:
        listings.collect(
            {'feed_url': listings.STATE_THEATRE, 'source_key': listings.source_key(listings.STATE_THEATRE)},
            lambda url, _accept: calendar if url == listings.STATE_THEATRE else '<article class="tm_event type-tm_event"></article>')
    except ValueError as exc:
        assert str(exc) == 'state_theatre_event_detail_changed'
    else:
        raise AssertionError('partial snapshot was accepted')
