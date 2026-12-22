"""EVE-219 v6: evidence-checked AI fallback, venue fields and duplicate removal.

Fixtures are synthetic. The model is a stub returning fixed JSON, so these tests
check what survives validation, never what a real model would say.
"""
import json

from roomquest import things_to_do_ai as ai
from roomquest.things_to_do_extract import in_scope
from roomquest.things_to_do_records import annotate, dedupe, derive_venue
from roomquest.things_to_do_worker import run_batch

KEY = 'web:' + 'a' * 64
SITE = 'https://www.example-county.gov'
URL = SITE + '/parks/trails'
CTX = dict(parser='general', source_key=KEY, city='Fairfax', state='VA', url_prefixes=[SITE + '/parks/'])
PAGE = ('<html><body><nav><a href="/parks/home">Parks home</a> 1 Navigation Road</nav><main>'
        '<h1>Trails in our parks</h1>'
        '<div class="x"><span>Example Nature Trail</span>'
        '<div>Example Nature Trail winds through Example Regional Park.</div>'
        '<div>Wooded walking trail along the stream.</div>'
        '<div>Find it at 4100 Example Road, Annandale, VA 22003.</div>'
        '<a href="/parks/example-regional-park">Example Regional Park</a></div>'
        '<div><span>Ridge Loop</span><div>Ridge Loop is a short hiking trail in Ridge Park.</div></div>'
        '</main><footer>Call 703-555-0100</footer></body></html>')


def record(**overrides):
    item = {"title": "Example Nature Trail", "activity_type": "Hiking trail",
            "venue_name": "Example Regional Park", "address": "4100 Example Road",
            "city": "Annandale", "description": "Wooded walking trail along the stream.",
            "link_id": None,
            "evidence": {"title": "Example Nature Trail winds through Example Regional Park.",
                         "activity_type": "Example Nature Trail winds through Example Regional Park.",
                         "venue_name": "Example Nature Trail winds through Example Regional Park.",
                         "address": "Find it at 4100 Example Road, Annandale, VA 22003.",
                         "city": "Find it at 4100 Example Road, Annandale, VA 22003.",
                         "description": "Wooded walking trail along the stream."}}
    item.update(overrides)
    return item


def stub(*items):
    calls = []

    def complete(system, payload):
        calls.append(payload)
        return json.dumps({"records": list(items)})
    complete.calls = calls
    return complete


def extract(*items):
    return ai.extract(PAGE, URL, CTX, in_scope, complete=stub(*items))


def test_supported_claims_become_a_record_with_evidence():
    [out] = extract(record())
    assert out['title'] == 'Example Nature Trail'
    assert out['venue_name'] == 'Example Regional Park'
    assert out['street_address'] == '4100 Example Road' and out['venue_city'] == 'Annandale'
    assert out['location_text'] == '4100 Example Road, Annandale, VA'
    assert out['activity_type'] == 'Hiking trail' and out['extraction_method'] == 'ai_fallback'
    assert out['description'] == 'Wooded walking trail along the stream.'
    assert set(out['claim_evidence']) == {'title', 'activity_type', 'venue_name', 'street_address',
                                          'venue_city', 'description'}
    assert out['source_url'] == URL and out['extracted_from_url'] == URL
    assert out['external_id'].startswith('web:sha256:')


def test_an_address_not_on_the_page_is_never_kept():
    invented = record(address='4200 Example Road', evidence={**record()['evidence'],
                                                            'address': '4200 Example Road, Annandale, VA'})
    [out] = extract(invented)
    assert 'street_address' not in out and out['location_text'] == 'Annandale, VA'


def test_no_stated_location_means_no_record():
    # Ridge Loop has no address or city on the page; the locality is not filled in.
    ridge = {"title": "Ridge Loop", "activity_type": "Hiking trail", "venue_name": "Ridge Park",
             "address": None, "city": "Fairfax", "description": None, "link_id": None,
             "evidence": {"title": "Ridge Loop is a short hiking trail in Ridge Park.",
                          "activity_type": "Ridge Loop is a short hiking trail in Ridge Park.",
                          "venue_name": "Ridge Loop is a short hiking trail in Ridge Park.",
                          "city": "Fairfax County"}}
    assert extract(ridge) == []


def test_summaries_and_unquoted_claims_are_null():
    loose = record(description='A wooded trail.', venue_name='Example Park',
                   evidence={**record()['evidence'], 'description': 'A wooded trail.'})
    [out] = extract(loose)
    assert 'description' not in out and 'venue_name' not in out
    assert 'description' not in out['claim_evidence']


def test_unknown_activity_type_and_link_are_dropped():
    [out] = extract(record(activity_type='Waterpark', link_id='L99'))
    assert 'activity_type' not in out and out['source_url'] == URL


def test_listed_link_becomes_the_source_page():
    text, links = ai.page_sections(PAGE, URL, CTX, in_scope)
    link = next(x for x in links if x['text'] == 'Example Regional Park')
    [out] = extract(record(link_id=link['id']))
    assert out['source_url'] == SITE + '/parks/example-regional-park'
    assert 'Navigation Road' not in text and '703-555-0100' not in text


def test_duplicates_in_one_response_collapse():
    assert len(extract(record(), record())) == 1


def test_an_alert_banner_is_not_taken_as_the_page_content():
    # County sites put a short alert banner with class "content" before the
    # real body; the cleaned text must still be the page's places.
    page = PAGE.replace('<main>', '<div class="alert"><div class="content">Alert:</div></div>'
                                  '<div id="body">').replace('</main>', '</div>')
    text, _ = ai.page_sections(page, URL, CTX, in_scope)
    assert 'Example Nature Trail' in text and text != 'Alert:'
    complete = stub(record())
    assert len(ai.extract(page, URL, CTX, in_scope, complete=complete)) == 1 and complete.calls


def test_a_heading_quote_is_stored_without_the_section_marker():
    heading = record(evidence={**record()['evidence'], 'title': '## Trails in our parks'},
                     title='Trails in our parks')
    [out] = extract(heading)
    assert out['claim_evidence']['title'] == 'Trails in our parks'


def test_a_place_the_page_says_is_closed_is_dropped():
    page = PAGE.replace('Wooded walking trail along the stream.',
                        'Example Nature Trail will be closed during stream work.')
    closed = record(description='Example Nature Trail will be closed during stream work.',
                    evidence={**record()['evidence'],
                              'description': 'Example Nature Trail will be closed during stream work.'})
    assert ai.extract(page, URL, CTX, in_scope, complete=stub(closed)) == []


def test_model_sees_no_locality_and_bounded_input():
    complete = stub(record())
    ai.extract(PAGE, URL, CTX, in_scope, complete=complete)
    [payload] = complete.calls
    assert set(payload) == {'page_url', 'links', 'text'}
    assert 'Fairfax' not in json.dumps(payload)
    assert len(json.dumps(payload).encode()) + len(ai.SYSTEM.encode()) < 16 * 1024


def test_venue_is_derived_from_the_activity_title():
    assert derive_venue('Nature Trails at Green Spring Gardens') == 'Green Spring Gardens'
    assert derive_venue('Lanesville Heritage Area (in Claude Moore Park)') == 'Claude Moore Park'
    assert derive_venue('Burke Lake Park') == 'Burke Lake Park'
    assert derive_venue('Off-Leash Dog Park at Chandon') == 'Chandon'
    assert derive_venue('Swim lessons') is None


def test_annotate_and_dedupe_template_records():
    rows = annotate([
        dict(title='Green Spring Gardens', location_text='4603 Green Spring Rd., Alexandria, VA 22312'),
        dict(title='Green Spring Gardens', location_text='4603 Green Spring Road, Alexandria, VA 22312'),
        dict(title='Nature Trails at Green Spring Gardens', location_text='4601 Green Spring Rd., Alexandria, VA'),
    ])
    out = dedupe(rows)
    assert [r['title'] for r in out] == ['Green Spring Gardens', 'Nature Trails at Green Spring Gardens']
    assert out[0]['street_address'] == '4603 Green Spring Rd.' and out[0]['extraction_method'] == 'template'
    assert out[1]['venue_name'] == 'Green Spring Gardens'


# --- worker -------------------------------------------------------------------

def run(raw, *, policy='evergreen-v6', complete=None, parse=None, discover=None):
    payloads = []
    claim = dict(status='claimed', job_id='11111111-1111-1111-1111-111111111111',
                 lease_token='22222222-2222-2222-2222-222222222222', source_key=KEY,
                 page_url=URL, park_context={}, policy_version=policy, scope=CTX)

    def database(action, payload):
        if action == 'claim':
            return claim
        payloads.append(payload)
        return dict(status='finished', outcome=payload['status'])

    result = run_batch(database=database, fetch=lambda url, *, deadline_at: raw,
                       request_database=lambda *a: dict(status='missing'),
                       parse=parse or (lambda *a: []), discover=discover or (lambda *a: []),
                       ai_complete=complete, oidc_token='')
    return result, payloads


def test_ai_runs_only_when_templates_find_nothing():
    complete = stub(record())
    result, [payload] = run(PAGE, complete=complete)
    assert result['outcome'] == 'success' and len(complete.calls) == 1
    assert payload['activities'][0]['extraction_method'] == 'ai_fallback'


def test_ai_is_not_called_when_templates_read_the_page():
    complete = stub(record())
    found = [dict(source_key=KEY, external_id='web:sha256:' + 'b' * 64, title='Burke Lake Park',
                  source_url=URL, extracted_from_url=URL, location_text='7315 Ox Road, Fairfax Station, VA 22039')]
    result, [payload] = run(PAGE, complete=complete, parse=lambda *a: [dict(x) for x in found])
    assert complete.calls == [] and payload['activities'][0]['venue_name'] == 'Burke Lake Park'
    assert payload['activities'][0]['extraction_method'] == 'template'


def test_ai_is_not_called_when_the_page_has_links():
    complete = stub(record())
    run(PAGE, complete=complete, discover=lambda *a: [SITE + '/parks/a'])
    assert complete.calls == []


def test_evergreen_v7_uses_the_ai_fallback():
    complete = stub(record())
    result, [payload] = run(PAGE, policy='evergreen-v7', complete=complete)
    assert result['outcome'] == 'success' and len(complete.calls) == 1
    assert payload['activities'][0]['extraction_method'] == 'ai_fallback'


def test_evergreen_v8_uses_the_ai_fallback():
    complete = stub(record())
    result, [payload] = run(PAGE, policy='evergreen-v8', complete=complete)
    assert result['outcome'] == 'success' and len(complete.calls) == 1
    assert payload['activities'][0]['extraction_method'] == 'ai_fallback'


def test_earlier_windows_never_use_ai():
    complete = stub(record())
    result, [payload] = run(PAGE, policy='evergreen-v5', complete=complete)
    assert complete.calls == [] and payload['status'] == 'held'


def test_ai_failure_keeps_the_conventional_outcome():
    def broken(system, payload):
        raise ValueError('model_unavailable')
    result, [payload] = run(PAGE, complete=broken)
    assert payload['status'] == 'held' and payload['error_code'] == 'unusable_activity_page'


def test_unusable_page_error_from_templates_gets_one_ai_reading():
    def unusable(*a):
        raise ValueError('unusable_activity_page')
    complete = stub(record())
    result, [payload] = run(PAGE, complete=complete, parse=unusable)
    assert payload['status'] == 'success' and len(payload['activities']) == 1
