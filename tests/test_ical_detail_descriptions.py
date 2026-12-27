from copy import deepcopy
from unittest.mock import Mock
import json
import pytest

from roomquest import ical_detail_descriptions as details
from roomquest.preview_worker import PreviewError

FEED = "https://publisher.example/calendar.ics"
SOURCE = {"source_key":"municipal_fixture", "feed_url":FEED,"kind":"ical","platform_adapter":"ical",
          "ical_content_reuse_enabled":True,"ical_detail_enrichment_enabled":True,"ical_detail_recovery_enabled":True}
URL = "https://publisher.example/event/woodworking"
ROW = {"id":"wood-100","event_url":URL, "title":"Woodworking","starts_at":"2026-12-12T14:00:00+00:00",
       "description":"Bring tools."}
BODY = "Bring tools. Join the library's workshop for an introduction to joinery."


def enrich(source,rows,fetch,deadline,*,read_evidence=None):
    return details.enrich(source,rows,fetch,deadline,read_evidence=read_evidence or (
        lambda *_, **options: {"truncated":False,"events":[]}))


def structured(row=ROW, **updates):
    node = {"@type":"EducationEvent", "@id":row["event_url"]+"#event","url":row["event_url"],"name":row["title"],
            "identifier":row["id"],"startDate":row["starts_at"],"description":"<p>"+BODY+"</p>"}
    return dict(node, **updates)


def page(*nodes):
    return "<script type=\"application/ld+json\">"+json.dumps({"@context":"https://schema.org","@graph":nodes})+"</script>"


@pytest.fixture
def cache(monkeypatch):
    memory={}
    def access(namespace,feed,entries=None,**options):
        if entries is not None:
            memory[(namespace,feed)]=deepcopy(entries)
        return deepcopy(memory.get((namespace,feed),{}))
    monkeypatch.setattr(details, "detail_cache", access)
    monkeypatch.setattr("roomquest.preview_worker.robots_allowed",lambda *_a,**_kw:True)
    return memory


def test_matching_uses_one_same_origin_read_per_page_and_reuses_weekly_evidence(cache):
    second=dict(ROW, id="second",starts_at="2026-12-13T16:00:00+00:00")
    fetch=Mock(return_value=page(structured(),structured(second,description="Bring tools. Second workshop details.")))
    rows=[dict(ROW),dict(second)]
    enrich(SOURCE,rows,fetch,None)
    assert [r["description"] for r in rows] == [BODY,"Bring tools. Second workshop details."]
    fetch.assert_called_once()
    assert fetch.call_args.kwargs["allowed_hosts"]==("publisher.example",)
    assert fetch.call_args.kwargs["respect_robots"] and fetch.call_args.kwargs["follow_redirects"] is False
    fresh=[dict(ROW),dict(second)]
    enrich(SOURCE,fresh,fetch,None)
    assert fresh==rows and fetch.call_count==1


def test_same_claim_description_and_venue_share_one_protected_detail_read(cache):
    from roomquest.occurrence_venue import capture_detail_fetch, enrich as enrich_venue
    # Real shared modules, with their network and DB boundaries mocked.
    source = dict(SOURCE, source_key='municipal_' + 'a' * 24)
    stored = {}
    item = dict(ROW, venue_name='Workshop Hall')
    node = structured(location={'@type':'Place','name':'Workshop Hall','address':{
        'addressCountry':'US','addressRegion':'NC','addressLocality':'Raleigh'}})
    fetch = Mock(return_value=page(node))
    enrich(source,[item],capture_detail_fetch(fetch,stored),None)
    context = Mock(return_value=[])
    enrich_venue(source,[item],rpc=context,fetch=fetch,deadline=15,clock=lambda:0,prefetched_pages=stored)
    assert fetch.call_count == 1 and context.call_count == 1
    assert item['description'] == BODY
    assert item['venue_city'] == 'Raleigh' and item['venue_address'] == 'Raleigh, NC'
    assert item['occurrence_venue_evidence']['url'] == URL and 'lat' not in item
    # Discard the capture after the claim; no new persistent HTML cache.
    assert list(stored) == [URL]


def test_detail_capture_ignores_unsafe_transport_and_caps_memory():
    from roomquest.occurrence_venue import capture_detail_fetch, MAX_HTML
    stored = {}
    raw = Mock(return_value='page')
    fetch = capture_detail_fetch(raw,stored)
    for options in ({'respect_robots':False,'follow_redirects':False,'allowed_hosts':('publisher.example',)},
                    {'respect_robots':True,'follow_redirects':True,'allowed_hosts':('publisher.example',)},
                    {'respect_robots':True,'follow_redirects':False,'allowed_hosts':('other.example',)}):
        assert fetch(URL,'text/html',**options) == 'page'
    assert stored == {}
    secure = {'respect_robots':True,'follow_redirects':False,'allowed_hosts':('publisher.example',)}
    raw.return_value='x' * (MAX_HTML + 1)
    fetch(URL,'text/html',**secure)
    assert stored == {}
    raw.return_value='page'
    for i in range(3):
        fetch(URL+str(i),'text/html',**secure)
    assert list(stored) == [URL+'0',URL+'1']


@pytest.mark.parametrize("override",[{"@id":"https://publisher.example/event/other#event"},
    {"url":"https://wrong.example/event/woodworking"},{"identifier":"another-event"},{"name":"Board meeting"},
    {"startDate":"2026-12-12T14:00:00"},{"startDate":"2026-12-12T15:00:00Z"},
    {"eventStatus":"https://schema.org/EventCancelled"}])
def test_conflicting_identity_status_or_time_never_supplies_text(cache, override):
    fetch=Mock(return_value=page(structured(**override)))
    row=dict(ROW)
    enrich(SOURCE,[row],fetch,None)
    assert row==ROW


def test_budgets_group_urls_and_skip_cross_origin_private_fallback_rich_and_specialist_rows(cache):
    bad=[dict(ROW,event_url=url) for url in (FEED,"https://elsewhere.example/event/one","http://publisher.example/e",
                                              "https://publisher.example:8443/e","https://publisher.example/")]
    bad += [dict(ROW,description="x"*201),dict(ROW,collector_event_content_v1={"schema":"known"})]
    fetch=Mock(return_value=page())
    enrich(SOURCE,bad,fetch,None)
    for key in ("ical_content_reuse_enabled","ical_detail_enrichment_enabled","ical_detail_recovery_enabled"):
        enrich({**SOURCE,key:False},[dict(ROW)],fetch,None)
    fetch.assert_not_called()
    many=[dict(ROW,id=str(i),event_url=URL+str(i)) for i in range(5)]
    enrich(SOURCE,many,fetch,None)
    fetch.assert_not_called()
    enrich(SOURCE,many,fetch,None)
    fetch.assert_not_called()


def test_transient_transport_failure_never_claims_a_verified_empty_description(cache):
    fetch=Mock(side_effect=PreviewError("publisher_http_503"))
    original=dict(ROW)
    enrich(SOURCE,[original],fetch,None)
    assert original==ROW and not cache


def test_due_claim_uses_transport_then_stages_matching_description_before_fingerprinting(cache, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from roomquest.preview_worker import _process_claimed_source
    from icalendar import Calendar, Event
    start = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)
    event = Event()
    for key,value in (("uid",ROW["id"]),("summary",ROW["title"]),("description",ROW["description"]),("dtstart",start),
                      ("url",URL),("location","Workshop Hall"),("geo",(38.0,-77.0))):
        event.add(key,value)
    cal = Calendar()
    cal.add("version","2.0")
    cal.add_component(event)
    raw = cal.to_ical().decode()
    expected = {**ROW,"starts_at":start.isoformat()}
    requested, staged = [], []
    def fetch(url,accept,**options):
        requested.append(url)
        if url==FEED: return raw
        assert url==URL
        return page(structured(expected))
    def rpc(name,args,**options):
        if name=="community_collector_read_ical_detail_descriptions":
            assert args=={"p_category":"ical","p_ticket":"test-ticket","p_source_key":SOURCE["source_key"],
                          "p_candidates":[{"id": ROW["id"], "starts_at":start.isoformat()}], "p_metadata_only":False,"p_offset":0}
            return {"events":[],"truncated":False}
        if name=="community_collector_record_staged_events":
            staged.extend(args["p_events"])
        return len(args.get("p_events",[]))
    monkeypatch.setattr("roomquest.preview_worker.fetch_publisher", fetch)
    monkeypatch.setattr("roomquest.preview_worker.supabase_rpc", rpc)
    ticket={"p_category":"ical","p_ticket":"test-ticket"}
    outcome=_process_claimed_source(SOURCE,collection_context=ticket)
    assert outcome["failed"]==0 and len(staged)==1
    assert requested==[FEED,URL] and staged[0]["description"]==BODY
    from roomquest.incremental_snapshot import fingerprint
    enhanced_fingerprint=fingerprint(staged[0])
    requested.clear()
    staged.clear()
    _process_claimed_source(SOURCE)
    assert requested==[FEED] and staged[0]["description"]==ROW["description"]
    assert fingerprint(staged[0])!=enhanced_fingerprint
    cache.clear()
    staged.clear()
    def unavailable(url,accept,**options):
        if url==FEED: return raw
        raise PreviewError("publisher_http_503")
    monkeypatch.setattr("roomquest.preview_worker.fetch_publisher",unavailable)
    outcome=_process_claimed_source(SOURCE,collection_context=ticket)
    assert outcome["failed"]==0 and outcome["staged"]==1 and staged[0]["description"]==ROW["description"]


def test_explicit_clear_is_distinct_from_temporarily_unconfirmed_structure(cache, monkeypatch):
    clock=[1800000000]
    monkeypatch.setattr(details,"time",lambda:clock[0])
    enrich(SOURCE,[dict(ROW)],Mock(return_value=page(structured())),None)
    clock[0]+=details.WEEK+10
    receipt = {"events":[{**ROW,"source_text":ROW["description"],"description":BODY}],"truncated":False}
    restore = dict(ROW)
    enrich(SOURCE,[restore],Mock(return_value="<html>Unavailable</html>"),None,read_evidence=lambda *_, **options:receipt)
    assert restore["description"]==BODY
    row=dict(ROW)
    enrich(SOURCE,[row],Mock(return_value=page(structured(description=""))),None)
    assert row==ROW
    fetch=Mock(side_effect=AssertionError("unexpected request for confirmed empty occurrence"))
    enrich(SOURCE,[dict(ROW)],fetch,None)
    fetch.assert_not_called()


def test_same_feed_different_origin_and_credential_query_not_fetched(cache):
    fetch=Mock()
    enrich(SOURCE,[dict(ROW,event_url=URL+"?api_key=private"),
                           dict(ROW,event_url="https://user@publisher.example/event/one")],fetch,None)
    fetch.assert_not_called()


def test_scope_and_cache_key_ignore_no_inner_calendar_overrides(cache):
    fetch=Mock(return_value=page(structured()))
    enrich(SOURCE,[dict(ROW)],fetch,None)
    # A changed publisher teaser produces a different key. It cannot inherit the old body on a cache hit.
    altered=dict(ROW,description="A changed workshop for staff.")
    fresh=Mock(return_value=page(structured(ROW,description="")))
    enrich(SOURCE,[altered],fresh,None)
    assert altered["description"]=="A changed workshop for staff."
    fresh.assert_called_once()


def accepted(rows):
    return {"truncated":False,"events":[{**row,"source_text":row["ical_detail_description_v1"]["source_text"]}
                                        for row in rows]}


def test_growth_after_cache_eviction_restores_exact_rows_and_passes_new_or_changed_occurrences(cache):
    second=dict(ROW,id="second",event_url=URL+"-2")
    third=dict(ROW,id="third",event_url=URL+"-3")
    initial=[dict(ROW),dict(second)]
    pages={row["event_url"]:page(structured(row)) for row in initial}
    enrich(SOURCE,initial,lambda url,*a,**kw:pages[url],None)
    assert all(r["ical_detail_description_v1"]=={"source_text":"Bring tools."} for r in initial)
    cache.clear()
    previous=Mock(return_value=accepted(initial))
    fetch=Mock(side_effect=PreviewError("publisher_http_503"))
    rows=[dict(ROW),dict(second),dict(third)]
    enrich(SOURCE,rows,fetch,None,read_evidence=previous)
    assert fetch.call_count==2 and previous.call_count==2
    assert rows[:2]==initial and rows[2]==third
    cache.clear()
    updated=[dict(ROW,description="Revised age restrictions."),dict(second),dict(third)]
    enrich(SOURCE,updated,Mock(return_value="<html>Offline</html>"),None,read_evidence=previous)
    assert updated[0]["description"]=="Revised age restrictions." and "ical_detail_description_v1" not in updated[0]
    assert updated[1]==initial[1] and updated[2]==third
    # Removed/cancelled occurrences are not resurrected by stored evidence.
    removed=[dict(third)]
    enrich(SOURCE,removed,Mock(return_value="<html>Offline</html>"),None,read_evidence=previous)
    assert removed==[third]


@pytest.mark.parametrize("status",["publisher_http_404","publisher_http_410","robots_denied"])
def test_definitive_removal_clears_prior_evidence(status,cache):
    row=dict(ROW)
    enrich(SOURCE,[row],Mock(return_value=page(structured())),None)
    saved=accepted([row])
    cache.clear()
    current=dict(ROW)
    enrich(SOURCE,[current],Mock(side_effect=PreviewError(status)),None,read_evidence=lambda *_, **options:saved)
    assert current==ROW


def test_hot_robots_withdrawal_clears_positive_cache(cache,monkeypatch):
    row=dict(ROW)
    enrich(SOURCE,[row],Mock(return_value=page(structured())),None)
    saved=accepted([row])
    monkeypatch.setattr("roomquest.preview_worker.robots_allowed",lambda *a,**kw:False)
    current=dict(ROW)
    fetch=Mock(side_effect=AssertionError("unexpected request"))
    enrich(SOURCE,[current],fetch,None,read_evidence=lambda *_, **options:saved)
    assert current==ROW
    monkeypatch.setattr("roomquest.preview_worker.robots_allowed",lambda *a,**kw:True)
    enrich(SOURCE,[current],fetch,None,read_evidence=lambda *_, **options:{"events":[],"truncated":False})
    assert current==ROW
    fetch.assert_not_called()


def test_truncated_state_never_masquerades_as_an_empty_batch_and_large_cohorts_make_progress(cache):
    many=[dict(ROW,id=str(i)) for i in range(9)]
    fetch=Mock(return_value=page())
    enrich(SOURCE,many,fetch,None)
    fetch.assert_not_called()
    assert all(row["description"]==ROW["description"] for row in many)
    with pytest.raises(PreviewError,match="ical_detail_evidence_incomplete"):
        enrich(SOURCE,many,fetch,None,read_evidence=lambda *_, **options:{"events":[],"truncated":True})
    fetch.assert_not_called()


def test_budget_expiry_restores_exact_accepted_text_without_request(cache):
    row=dict(ROW)
    enrich(SOURCE,[row],Mock(return_value=page(structured())),None)
    saved=accepted([row])
    cache.clear()
    current=dict(ROW)
    fetch=Mock(side_effect=AssertionError("unexpected request"))
    enrich(SOURCE,[current],fetch,0,read_evidence=lambda *_, **options:saved)
    assert current==row


def test_large_cold_source_without_priors_does_not_lookup_or_fetch(cache):
    source={**SOURCE, "incremental_snapshot":{"ical_detail_evidence_exists":False}}
    rows=[dict(ROW,id=str(i),event_url=URL+str(i)) for i in range(90)]
    expected=deepcopy(rows)
    fetch=Mock()
    read=Mock()
    enrich(source,rows,fetch,None,read_evidence=read)
    assert rows==expected
    fetch.assert_not_called()
    read.assert_not_called()


def test_dense_receipts_page_by_current_identity_and_preserve_every_occurrence_over_network_budget(cache):
    rows=[dict(ROW,id=str(i),event_url=URL+str(i)) for i in range(67)]
    receipts={r["id"]:{**r,"source_text":r["description"],"description":BODY} for r in rows}
    calls=[]
    def read(keys,offset,*,metadata_only=False):
        calls.append((keys,offset))
        if keys is None:
            assert metadata_only
            vals=list(receipts.values())[offset:offset+64]
            return {"events":[{k:v for k,v in e.items() if k!="description"} for e in vals],
                    "truncated":offset==0,"next_offset":64 if not offset else None}
        selected=[receipts[k["id"]] for k in keys]
        portion=selected[offset:offset+17]
        more=offset+len(portion)<len(selected)
        return {"events":portion,"truncated":more,"next_offset":offset+len(portion) if more else None}
    fetch=Mock(side_effect=PreviewError("publisher_http_503"))
    enrich(SOURCE,rows,fetch,None,read_evidence=read)
    assert all(row["description"]==BODY and row["ical_detail_description_v1"]=={"source_text":"Bring tools."} for row in rows)
    assert fetch.call_count==2
    assert [(len(keys) if keys else None,offset) for keys,offset in calls]==[(None,0),(None,64),(64,0),(64,17),(64,34),(64,51),(3,0)]


def test_previous_venue_or_duration_changes_prevent_restoration(cache):
    previous={**ROW,"venue_name":"Original Hall","ends_at":"2026-12-12T15:00:00Z",
              "source_text":ROW["description"],"description":BODY}
    for change in ({"venue_name":"Moved to South Hall"},{"ends_at":"2026-12-12T16:00:00Z"}):
        row={**ROW,"venue_name":"Original Hall","ends_at":"2026-12-12T15:00:00+00:00",**change}
        enrich(SOURCE,[row],Mock(side_effect=PreviewError("publisher_http_503")),None,
               read_evidence=lambda *args, **kwargs:{"events":[previous],"truncated":False})
        assert row["description"]==ROW["description"] and "ical_detail_description_v1" not in row
