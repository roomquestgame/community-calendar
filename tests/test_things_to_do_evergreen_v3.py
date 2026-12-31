"""evergreen-v3: many activities per site, the daily robots cache, unchanged pages.

Fixtures are synthetic. Directory shapes follow common municipal park sites:
card grids, headed sections, <details> accordions and numbered pagination.
"""
import base64
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

from roomquest import preview_worker as worker
from roomquest import things_to_do_directory as directory
from roomquest.activity_request_admission import admitted_requests
from roomquest.things_to_do_extract import discover_links, index_links, parse_page
from roomquest.things_to_do_worker import _robots_from_claim, _robots_payload, run_batch

KEY = 'web:' + 'e' * 64
SITE = 'https://www.springfieldparks.example.gov'
URL = SITE + '/parks/directory'
CTX = dict(parser='general', source_key=KEY, city='Springfield', state='VA',
           url_prefixes=[SITE + '/parks/'])


def card(i, address=True, title=None):
    where = f'<p>{100 + i} Oak Street<br/>Springfield, VA 22150</p>' if address else '<p>Open daily</p>'
    return (f'<div class="park-card"><h3><a href="/parks/park-{i}?utm_source=x">'
            f'{title or f"Park {i}"}</a></h3>{where}</div>')


def page(body, extra_head=''):
    return (f'<html><head>{extra_head}</head><body><header><a href="/parks/home">Parks</a></header>'
            f'<main><h1>Our Parks</h1>{body}</main>'
            '<footer><div class="park-card"><h3><a href="/parks/hq">Parks HQ</a></h3>'
            '<p>1 Government Center<br/>Springfield, VA 22150</p></div>'
            '<a href="/parks/park-footer">Footer park</a></footer></body></html>')


def directory_page():
    cards = ''.join(card(i, address=i < 10) for i in range(160))
    return page(f'<div class="grid">{cards}</div>')


def test_card_directory_yields_addressed_records_and_detail_leads():
    raw = directory_page()
    records = parse_page(raw, URL, CTX)
    assert [r['title'] for r in records] == [f'Park {i}' for i in range(10)]
    assert records[0]['location_text'] == '100 Oak Street, Springfield, VA 22150'
    assert records[0]['location_evidence']['method'] == 'listing_card_address'
    assert all(r['extracted_from_url'] == URL and r['evidence_level'] == 'listing' for r in records)
    leads = discover_links(raw, URL, CTX)
    assert leads == [f'{SITE}/parks/park-{i}' for i in range(150)]
    assert not any(link.endswith(('/parks/hq', '/parks/park-footer', '/parks/home')) for link in leads)


def test_card_record_shares_identity_with_its_detail_page():
    first = parse_page(directory_page(), URL, CTX)[0]
    detail = f'{SITE}/parks/park-0'
    assert first['source_url'] == detail
    assert first['external_id'] == 'web:sha256:' + sha256(detail.encode()).hexdigest()


def test_cards_on_one_page_get_distinct_identities():
    cards = ''.join(f'<div class="c"><h3>Lake {i} Park</h3><p>{i + 1} Elm Road, Springfield, VA 22151</p>'
                    f'<a href="/parks/lake-{i}">More</a></div>' for i in range(3))
    records = parse_page(page(f'<section>{cards}</section>'), URL, CTX)
    assert len(records) == 3 and len({r['external_id'] for r in records}) == 3


def sections():
    return page(''.join(
        f'<h2 id="s{i}">{name}</h2><p>Trails and a playground.</p><p>{i + 5} Pine Lane<br/>Springfield, VA 22152</p>'
        for i, name in enumerate(['Burke Park', 'Pine Trail', 'Oak Nature Center'])))


def test_headed_sections_each_become_an_activity_with_stable_identity():
    first, second = parse_page(sections(), URL, CTX), parse_page(sections(), URL, CTX)
    assert [r['title'] for r in first] == ['Burke Park', 'Pine Trail', 'Oak Nature Center']
    assert len({r['external_id'] for r in first}) == 3
    assert [r['external_id'] for r in first] == [r['external_id'] for r in second]
    assert all(r['source_url'] == URL for r in first)
    assert first[0]['external_id'] == directory.item_identity(URL, '#s0')


def test_single_addressed_section_is_not_split_from_its_page():
    raw = page('<h2>Burke Park Location</h2><p>5 Pine Lane<br/>Springfield, VA 22152</p>'
               '<h2>Hours</h2><p>Dawn to dusk</p>')
    assert parse_page(raw, URL, CTX) == []


@pytest.mark.parametrize('address', [
    '5 Pine Lane<br/>Arlington, VA 22201',      # outside the verified locality
    '5 Pine Lane<br/>Springfield, MD 22152',    # other state
    '5 Pine Lane<br/>Springfield',              # incomplete
])
def test_non_local_or_incomplete_addresses_are_not_records(address):
    raw = page(''.join(f'<h2>{n}</h2><p>{address}</p>' for n in ('Burke Park', 'Pine Trail')))
    assert parse_page(raw, URL, CTX) == []


def test_dated_cards_are_events_not_activities():
    cards = ''.join(f'<div class="c"><h3><a href="/parks/e{i}">Park Cleanup {i}</a></h3>'
                    f'<p>March 3, 2027</p><p>{i + 1} Elm Road, Springfield, VA 22151</p></div>' for i in range(3))
    assert parse_page(page(f'<section>{cards}</section>'), URL, CTX) == []


def test_accordion_panels_in_html_are_extracted():
    panels = ''.join(f'<details id="a{i}"><summary>{n}</summary><p>{i + 7} Birch Court<br/>'
                     f'Springfield, VA 22153</p></details>'
                     for i, n in enumerate(['Birch Dog Park', 'Willow Pool']))
    records = parse_page(page(panels), URL, CTX)
    assert [r['title'] for r in records] == ['Birch Dog Park', 'Willow Pool']


def test_client_only_accordion_is_reported_distinctly():
    raw = page('<button aria-controls="p1">Birch Dog Park</button><div id="p1" data-src="/x"></div>'
               '<button aria-controls="p2">Willow Pool</button><div id="p2"></div>')
    with pytest.raises(ValueError, match='accordion_content_not_in_html'):
        parse_page(raw, URL, CTX)


def test_pagination_is_separate_bounded_and_same_directory():
    nav = ('<div class="pages"><a href="?page=2">2</a><a href="?page=3">3</a>'
           '<a rel="next" href="?page=2">Next</a><a href="/parks/news?page=2">2</a></div>')
    raw = page(f'<div class="grid">{"".join(card(i) for i in range(3))}</div>{nav}',
               extra_head=f'<link rel="next" href="{URL}?page=2">')
    assert index_links(raw, URL, CTX) == [URL + '?page=2', URL + '?page=3']
    assert not any('page=' in link for link in discover_links(raw, URL, CTX))
    many = ''.join(f'<a href="?page={n}">{n}</a>' for n in range(2, 12))
    assert len(index_links(page(many), URL, CTX)) == directory.MAX_INDEX


def test_crawl_url_drops_fragments_and_tracking():
    assert directory.crawl_url('/parks/a?utm_medium=x&id=4&fbclid=z#map', URL) == SITE + '/parks/a?id=4'


def test_fairfax_listing_uses_reviewed_locality_and_content_column():
    fx = 'https://www.fairfaxcounty.gov/parks/nature-centers'
    ctx = dict(CTX, city='Fairfax County', url_prefixes=['https://www.fairfaxcounty.gov/parks/'])
    cards = ''.join(f'<div class="card"><h3><a href="/parks/{s}">{n}</a></h3><p>{a}</p></div>' for s, n, a in [
        ('hidden-oaks', 'Hidden Oaks Nature Center', '7701 Royce Street<br/>Annandale, VA 22003'),
        ('hidden-pond', 'Hidden Pond Nature Center', '8511 Greeley Blvd.<br/>Springfield, VA 22152'),
        ('riverbend', 'Riverbend Park', '8700 Potomac Hills St.<br/>Great Falls, VA 22066'),
        ('elsewhere', 'Elsewhere Park', '1 Main St<br/>Richmond, VA 23219')])
    raw = (f'<html><body class="page-node-type-page"><section id="sub-hero"><h1>Nature Centers</h1></section>'
           f'<div class="department-detail-rightcolumn">{cards}</div>'
           '<div class="department-contactinfo"><address>12055 Government Center Pkwy.<br/>'
           'Fairfax, VA 22035</address></div></body></html>')
    records = parse_page(raw, fx, ctx)
    assert [r['title'] for r in records] == ['Hidden Oaks Nature Center', 'Hidden Pond Nature Center', 'Riverbend Park']
    assert records[0]['external_id'] == 'web:sha256:' + sha256(
        b'https://www.fairfaxcounty.gov/parks/hidden-oaks').hexdigest()


# --- daily robots cache -----------------------------------------------------

HOST = 'www.springfieldparks.example.gov'


class Response:
    def __init__(self, body, status=200):
        self.body, self.status = body, status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, limit):
        return self.body[:limit]


@pytest.fixture(autouse=True)
def clean_robots(monkeypatch):
    monkeypatch.setattr(worker, 'sleep', Mock())
    stores = (worker._robots_cache, worker._robots_delays, worker._publisher_next, worker._publisher_retry_after)
    for store in stores:
        store.clear()
    yield
    for store in stores:
        store.clear()


def origin(monkeypatch, *answers):
    replies, calls = iter(answers), []

    def open_request(request, timeout):
        calls.append(request.full_url)
        answer = next(replies)
        if isinstance(answer, Exception):
            raise answer
        return Response(answer)

    monkeypatch.setattr(worker, 'build_opener', lambda *_: SimpleNamespace(open=open_request))
    monkeypatch.setattr(worker, 'validate_public_dns', lambda host: None)
    return calls


def test_twenty_cold_runs_reserve_one_robots_request(monkeypatch):
    calls = origin(monkeypatch, b'User-agent: *\nDisallow: /private\n')
    reserve = Mock(return_value={'status': 'reserved'})
    with admitted_requests(reserve) as state:
        assert worker.robots_allowed(HOST, '/parks/a')
    snapshot = _robots_payload(state)
    assert snapshot['response_status'] == 200
    for _ in range(19):
        worker._robots_cache.clear()  # a new serverless invocation
        assert _robots_from_claim(dict(page_url=f'https://{HOST}/parks/a', robots_snapshot=snapshot))
        with admitted_requests(reserve):
            assert worker.robots_allowed(HOST, '/parks/a')
            assert not worker.robots_allowed(HOST, '/private/x')
    assert len(calls) == 1
    assert [c.args[0] for c in reserve.call_args_list] == ['auxiliary']


@pytest.mark.parametrize('code', [401, 403])
def test_robots_denials_are_never_recorded_as_permission(monkeypatch, code):
    origin(monkeypatch, HTTPError('https://x/robots.txt', code, 'Denied', {}, None))
    with admitted_requests(Mock(return_value={'status': 'reserved'})) as state:
        with pytest.raises(worker.PreviewError, match='robots_denied'):
            worker.robots_allowed(HOST, '/parks/a')
    assert _robots_payload(state) is None


@pytest.mark.parametrize('answer', [
    HTTPError('https://x/robots.txt', 500, 'Error', {}, None),
    b'<html>gateway error</html>',
])
def test_unavailable_robots_is_not_recorded(monkeypatch, answer):
    origin(monkeypatch, answer)
    with admitted_requests(Mock(return_value={'status': 'reserved'})) as state:
        worker.robots_allowed(HOST, '/parks/a')
    assert _robots_payload(state) is None


def test_missing_robots_is_recorded_as_no_rules(monkeypatch):
    origin(monkeypatch, HTTPError('https://x/robots.txt', 404, 'Not Found', {}, None))
    with admitted_requests(Mock(return_value={'status': 'reserved'})) as state:
        assert worker.robots_allowed(HOST, '/parks/a')
    assert _robots_payload(state) == {'response_status': 404, 'body_b64': ''}


@pytest.mark.parametrize('snapshot', [
    {'response_status': 200, 'body_b64': base64.b64encode(b'<html>soft 404</html>').decode()},
    {'response_status': 403, 'body_b64': ''},
    {'response_status': 404, 'body_b64': base64.b64encode(b'User-agent: *').decode()},
    {'response_status': 200, 'body_b64': 'not base64!!'},
    'nonsense',
])
def test_unusable_snapshots_are_ignored(snapshot):
    assert not _robots_from_claim(dict(page_url=f'https://{HOST}/parks/a', robots_snapshot=snapshot))
    assert HOST not in worker._robots_cache


def test_seeded_disallow_still_denies():
    body = base64.b64encode(b'User-agent: *\nDisallow: /\n').decode()
    assert _robots_from_claim(dict(page_url=f'https://{HOST}/parks/a',
                                   robots_snapshot={'response_status': 200, 'body_b64': body}))
    assert not worker.robots_allowed(HOST, '/parks/a')


# --- worker -------------------------------------------------------------------

def run(raw, *, previous=None, parse=None, record_offset=None):
    payloads = []
    claim = dict(status='claimed', job_id='11111111-1111-1111-1111-111111111111',
                 lease_token='22222222-2222-2222-2222-222222222222', source_key=KEY,
                 page_url=URL, park_context={}, policy_version='evergreen-v3', scope=CTX,
                 previous_content_hash=previous)
    if record_offset is not None:
        claim['record_offset'] = record_offset

    def database(action, payload):
        if action == 'claim':
            return claim
        payloads.append(payload)
        if action == 'stage':
            return dict(status='staged', accepted=len(payload['activities']))
        return dict(status='finished', outcome=payload['status'])

    kwargs = dict(parse=parse) if parse else {}
    result = run_batch(database=database, fetch=lambda url, *, deadline_at: raw,
                       request_database=lambda *a: dict(status='missing'), **kwargs)
    return result, payloads


def test_v3_worker_sends_records_leads_and_index_pages():
    raw = directory_page().replace('</main>', '<a href="?page=2">2</a></main>')
    result, [payload] = run(raw)
    assert result['outcome'] == 'success'
    # 2026-12-26: the 10 complete listing cards do not queue their own pages.
    assert len(payload['activities']) == 10 and len(payload['discovered_urls']) == 140
    assert not {a['source_url'] for a in payload['activities']} & set(payload['discovered_urls'])
    assert payload['discovered_index_urls'] == [URL + '?page=2']


def test_unchanged_page_is_not_reparsed():
    raw = directory_page()
    parse = Mock(side_effect=AssertionError('reparsed'))
    result, [payload] = run(raw, previous=sha256(raw.encode()).hexdigest(), parse=parse)
    assert result['outcome'] == 'success' and payload['activities'] == [] and payload['discovered_urls'] == []
    assert payload['content_hash'] == sha256(raw.encode()).hexdigest()


def test_worker_sends_ical_and_api_discovery_hashes_only():
    # Owner request 2026-12-29: count iCal/API sources; never send or fetch their URLs.
    raw = directory_page().replace('</main>', '<a href="/events/?ical=1">iCal</a>'
                                   '<a href="/wp-json/tribe/events/v1/events">API</a></main>')
    result, [payload] = run(raw)
    assert result['outcome'] == 'success'
    feeds = payload['discovered_feeds']
    assert len(feeds['ical']) == 1 and len(feeds['api']) == 1
    assert all(len(x) == 64 and '/' not in x for x in feeds['ical'] + feeds['api'])
    assert not any('ical' in u or 'wp-json' in u for u in payload['discovered_urls'])


def test_worker_omits_discovery_when_page_has_no_feeds():
    result, [payload] = run(directory_page())
    assert 'discovered_feeds' not in payload


def _run_redirect(target):
    from roomquest.preview_worker import PreviewError
    payloads = []
    claim = dict(status='claimed', job_id='11111111-1111-1111-1111-111111111111',
                 lease_token='22222222-2222-2222-2222-222222222222', source_key=KEY,
                 page_url=URL, park_context={}, policy_version='evergreen-v3', scope=CTX)

    def database(action, payload):
        if action == 'claim':
            return claim
        payloads.append(payload)
        return dict(status='finished', outcome=payload['status'])

    def fetch(url, *, deadline_at):
        error = PreviewError('redirect_blocked')
        error.redirect_to = target
        raise error
    run_batch(database=database, fetch=fetch, request_database=lambda *a: dict(status='missing'))
    return payloads[-1]


def test_same_site_redirect_is_reported_not_followed():
    # Owner request 2026-12-30: a page that moved within the same site is reported
    # so the database can admit the new address; the worker never follows it.
    from urllib.parse import urlsplit
    host = urlsplit(URL).hostname
    payload = _run_redirect(f'https://{host}/facilities/parks/#top')
    assert payload['error_code'] == 'redirect_blocked'
    assert payload['redirected_to'] == f'https://{host}/facilities/parks/'


def test_other_site_redirect_is_not_reported():
    payload = _run_redirect('https://elsewhere.example.net/parks/')
    assert payload['error_code'] == 'redirect_blocked' and 'redirected_to' not in payload


def test_same_site_rule():
    from roomquest.things_to_do_worker import same_site
    assert same_site('https://www.cobbcounty.org/parks/find-park', 'https://www.cobbcounty.gov/parks/find-park')
    assert same_site('https://columbusrecparks.com/parks/', 'https://columbusrecparks.com/facilities/parks/')
    assert same_site('https://parks.example.gov/a', 'https://www.parks.example.gov/b')
    assert not same_site('https://www.cobbcounty.org/', 'https://www.cobbcounty.co.uk/')
    assert not same_site('https://columbusrecparks.com/', 'http://columbusrecparks.com/')
    assert not same_site('https://columbusrecparks.com/', 'https://columbusrecparks.com:8443/')
    assert not same_site('https://a.example.gov/', 'https://b.example.gov/')
    assert not same_site('https://example.gov/', 'https://user@example.gov/')


def big_directory_page(n):
    cards = ''.join(card(i, address=True) for i in range(n))
    return page(f'<div class="grid">{cards}</div>')


def test_long_page_is_saved_in_slices_with_a_continuation_offset():
    # Owner request 2026-12-31 (Austin's ~380-park table): a claim saves 150
    # records and reports where the next slice starts; the last slice reports none.
    raw = big_directory_page(320)

    def collect(result_payloads):
        return [a['title'] for p in result_payloads for a in p['activities']]

    result, payloads = run(raw)
    assert result['outcome'] == 'success'
    last = payloads[-1]
    assert last['next_record_offset'] == 150
    titles = collect(payloads)
    assert titles[:2] == ['Park 0', 'Park 1'] and len(titles) == 150
    result, payloads = run(raw, record_offset=150)
    assert payloads[-1]['next_record_offset'] == 300
    assert collect(payloads)[0] == 'Park 150' and len(collect(payloads)) == 150
    result, payloads = run(raw, record_offset=300)
    assert 'next_record_offset' not in payloads[-1]
    assert collect(payloads)[0] == 'Park 300' and len(collect(payloads)) == 20


def test_a_short_page_reports_no_continuation_and_bad_offsets_read_from_the_start():
    result, [payload] = run(directory_page())
    assert 'next_record_offset' not in payload
    result, [payload] = run(directory_page(), record_offset='150')
    assert payload['activities'][0]['title'] == 'Park 0'
