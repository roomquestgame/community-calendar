"""Reviewed Fairfax County Park Authority reader (evergreen-v2).

Fixtures are synthetic, shaped like the live fairfaxcounty.gov/parks layout
observed 2026-11-29: hero <h1> outside the first <article>, a service-alert
first article, a page-wide contact card with the state spelled out, and a
separate facility Location article with "City, VA, ZIP".
"""
from unittest.mock import patch

import pytest

from roomquest import things_to_do_fairfax as fairfax
from roomquest.things_to_do_content import extract_retained
from roomquest.things_to_do_extract import discover_links, parse_page
from roomquest.things_to_do_worker import run_batch

KEY = 'web:' + 'c' * 64
URL = 'https://www.fairfaxcounty.gov/parks/hidden-pond'
CTX = dict(parser='general', source_key=KEY, city='Fairfax County', state='VA',
           url_prefixes=[URL, 'https://www.fairfaxcounty.gov/parks/'])


def page(title='Hidden Pond Nature Center', place='Hidden Pond Nature Center Location',
         address='8511 Greeley Blvd.<br/> Springfield, VA, 22152<br/>', node='listing-page',
         locations=1, extra=''):
    location = f'''<article class="location map-and-address clearfix"><div class="content">
      <h2 class="location-title">Click to view in Google Maps</h2>
      <h3><a href="/parks/{place.lower().replace(' ', '-')}" rel="bookmark"><span>{place}</span></a></h3>
      {address}<a href="https://www.google.com/maps/search/?api=1">Link to Google Maps</a>
      <p><a href="/parks/sites/parks/files/Assets/documents/map.pdf">Map</a></p></div></article>'''
    return f'''<html><body class="path-node page-node-type-{node} parks">
    <nav><h1>Language Selection</h1><a href="/parks/golf">Golf</a><a href="/parks/picnics">Picnics</a></nav>
    <div id="pagecontent"><section id="sub-hero"><div class="container"><h1>{title}</h1></div></section>
    <section id="content"><div class="col-lg-3 sidenavigation"><a href="/parks/burke-lake">Burke Lake Park</a></div>
    <div class="col-lg-9"><div class="department-detail-rightcolumn">
      <article class="listing-page full clearfix">NOTICE: the center has no power today.</article>
      <a href="/parks/hidden-pond/playground">Playground</a>
      <a href="https://www.fairfaxcounty.gov/parks/hidden-pond/trails">Trails</a>
      <a href="/parks/hidden-pond/rules">Park Policies</a>
      <a href="/parks/hidden-pond/animal-feeding/120926">Animal Feeding</a>
      <a href="/parks/hidden-pond/events">Events in the Park</a>
      <a href="/parks/">Parks home</a>
      <a href="https://www.fairfaxcounty.gov/government/parks-board">Parks Board</a>
      <a href="https://example.org/dog-park">Dog Park elsewhere</a>
      {location * locations}{extra}
    </div></div></section>
    <div class="department-contactinfo"><address>12055 Government Center Pkwy.<br/> Fairfax, Virginia 22035</address></div>
    </div></body></html>'''


def test_facility_page_uses_location_block_not_contact_card():
    [record] = parse_page(page(), URL, CTX)
    assert record['title'] == 'Hidden Pond Nature Center'
    assert record['location_text'] == '8511 Greeley Blvd., Springfield, VA 22152'
    assert record['location_evidence'] == {'url': URL, 'method': 'publisher_address',
                                           'quote': '8511 Greeley Blvd. Springfield, VA, 22152'}
    assert record['source_url'] == record['extracted_from_url'] == URL
    assert record['external_id'].startswith('web:sha256:') and record['source_key'] == KEY


def test_spelled_out_state_is_accepted():
    [record] = parse_page(page(address='6317 Georgetown Pike<br/> McLean, Virginia 22101<br/>'), URL, CTX)
    assert record['location_text'] == '6317 Georgetown Pike, McLean, VA 22101'


def test_subfacility_of_named_park_is_accepted():
    [record] = parse_page(page(title='Clemyjontri Park Playground', place='Clemyjontri Park Location'), URL, CTX)
    assert record['title'] == 'Clemyjontri Park Playground'


@pytest.mark.parametrize('kwargs', [
    dict(node='page'),                                   # department page: HQ only
    dict(locations=0),                                   # contact card alone is not evidence
    dict(locations=2),                                   # ambiguous facility location
    dict(place='Hidden Oaks Nature Center Location'),    # another facility's address
    dict(place='Hidden Pond Nature Center'),             # not a Location node
    dict(title='Park Authority'),                        # department hero
    dict(title='Board Meetings', place='Board Meetings Location'),  # not an activity
    dict(address='2100 Clarendon Blvd.<br/> Arlington, VA, 22201<br/>'),  # outside reviewed list
    dict(address='8511 Greeley Blvd.<br/> Springfield, VA, 65802<br/>'),  # non-NoVA ZIP
    dict(address='8511 Greeley Blvd.<br/> Springfield, MD, 22152<br/>'),  # other state
    dict(address='8511 Greeley Blvd.<br/> Springfield<br/>'),             # incomplete address
])
def test_unverifiable_pages_return_no_record(kwargs):
    assert parse_page(page(**kwargs), URL, CTX) == []


def test_links_come_from_content_column_without_assets_events_or_policies():
    assert discover_links(page(), URL, CTX) == [
        'https://www.fairfaxcounty.gov/parks/hidden-pond/playground',
        'https://www.fairfaxcounty.gov/parks/hidden-pond/trails']


def test_department_list_page_follows_facility_links_only():
    extra = ('<a href="/parks/offleash">Off-Leash Dog Parks</a>'
             '<a href="/parks/sites/parks/files/dog-guide.pdf">Dog park guide</a>')
    raw = page(node='page', locations=0, extra=extra)
    assert parse_page(raw, URL, CTX) == []
    assert 'https://www.fairfaxcounty.gov/parks/offleash' in discover_links(raw, URL, CTX)
    assert not any('/sites/' in link for link in discover_links(raw, URL, CTX))


@pytest.mark.parametrize('url,context', [
    ('https://www.fairfaxva.gov/Fun-Facilities/Parks/Dog-Park',
     dict(CTX, city='Fairfax', url_prefixes=['https://www.fairfaxva.gov/Fun-Facilities/'])),
    ('https://www.fairfaxcounty.gov/transportation/bike-walk/where-to-walk-hike-ride',
     dict(CTX, url_prefixes=['https://www.fairfaxcounty.gov/transportation/bike-walk/where-to-walk-hike-ride'])),
    (URL, dict(CTX, city='Arlington')),
    (URL, dict(CTX, state='MD')),
])
def test_reader_only_applies_to_reviewed_scope(url, context):
    assert not fairfax.applies(url, context)
    with patch.object(fairfax, 'parse_page', side_effect=AssertionError('reviewed reader used')):
        with pytest.raises(ValueError, match='unusable_activity_page'):
            parse_page('<html><body><p>x</p></body></html>', url, context)


RETAINED = '''![Fairfax County, Virginia](/logo.jpg)

# Hidden Pond Nature Center

#### Alert:

8511 Greeley Blvd.
 Springfield, Virginia

## A quiet woodland in Springfield

Undisturbed woodland, quiet trails and a tranquil pond.

## Hidden Pond Shelters Now Available to Rent

### Welcome to Hidden Pond

## Click to view in Google Maps

### [Hidden Pond Nature Center Location](/parks/hidden-pond-nature-center-location)

8511 Greeley Blvd.
 Springfield, VA, 22152
 [Link to Google Maps](https://www.google.com/maps/search/?api=1&query=%208511 Greeley Blvd.%20Springfield%20VA%2022152)

### Programs / Activities

## Contact Fairfax County
12000 Government Center Pkwy, Fairfax, VA 22035
'''


def test_retained_markdown_uses_location_block():
    [record] = extract_retained(dict(raw_content=RETAINED, request_id='req-1'), URL, KEY, context=CTX)
    assert record['title'] == 'Hidden Pond Nature Center'
    assert record['location_text'] == '8511 Greeley Blvd., Springfield, VA 22152'
    assert record['location_evidence']['method'] == 'retained_publisher_address'
    assert record['content_evidence'] == {'provider': 'tavily', 'request_id': 'req-1', 'truncated': False}


@pytest.mark.parametrize('raw,meta', [
    (RETAINED.replace('### [Hidden Pond Nature Center Location]', '### [Other Park Location]'), {}),
    (RETAINED.replace('(/parks/hidden-pond-nature-center-location)', '(/parks/hidden-pond)'), {}),
    (RETAINED + '\n### [Hidden Pond Nature Center Location](/parks/hidden-pond-nature-center-location)\n', {}),
    (RETAINED, {'raw_content_truncated': True}),
])
def test_retained_markdown_unverifiable_returns_nothing(raw, meta):
    assert extract_retained(dict(meta, raw_content=raw), URL, KEY, context=CTX) == []


def test_retained_without_reviewed_context_keeps_generic_behaviour():
    # The generic extractor rejects this layout (several activity headings).
    assert extract_retained(dict(raw_content=RETAINED), URL, KEY) == []
    assert extract_retained(dict(raw_content=RETAINED), URL, KEY, context=dict(CTX, source_key='web:' + 'd' * 64)) == []


def test_worker_passes_scope_so_retained_fairfax_page_succeeds():
    payloads = []

    def database(action, payload):
        if action == 'claim':
            return dict(status='claimed', job_id='11111111-1111-1111-1111-111111111111',
                        lease_token='22222222-2222-2222-2222-222222222222', source_key=KEY,
                        page_url=URL, park_context={}, policy_version='evergreen-v2', scope=CTX)
        payloads.append(payload)
        return dict(status='finished', outcome=payload['status'])

    with patch('roomquest.things_to_do_worker.fetch_publisher', side_effect=AssertionError('network')):
        result = run_batch(database=database, request_database=lambda *a: dict(
            status='ready', metadata=dict(raw_content=RETAINED, request_id='req-1')))
    assert result['outcome'] == 'success'
    assert payloads[0]['activities'][0]['location_text'] == '8511 Greeley Blvd., Springfield, VA 22152'
