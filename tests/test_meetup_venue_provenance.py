import copy
import json
from roomquest.meetup_calendar import apply_venues

FEED = "https://www.meetup.com/example-group/events/ical/"
PREFIX = FEED.removesuffix("ical/")
START = "2027-01-06T17:30:00+00:00"
VENUE = dict(id="55", name="City Library", address="277 Oxford Street, Swansea SA1 3EL",
             city="Swansea", state="", country="gb", __typename="Venue")
POINT = (51.620113, -3.944054)

def html(props):
    return '<script id="__NEXT_DATA__" type="application/json">'+json.dumps(
        {"props":{"pageProps":props}})+'</script>'

def record(eid):
    return {"id":f"event_{eid}@meetup.com","event_url":PREFIX+eid+"/","starts_at":START,
            "reason":"missing_verified_venue_geo","lat":None,"lng":None,
            "source_semantics_v1":{"version":1,"is_all_day":False,
              "source_latitude":None,"source_longitude":None,"original_uid":f"event_{eid}@meetup.com"}}

def fixture(rows):
    state={"Venue:55":VENUE}
    for row in rows:
        eid=row["event_url"].rstrip("/").split("/")[-1]
        state["Event:"+eid]={"id":eid,"eventUrl":row["event_url"],"dateTime":START,
                              "isOnline":False,"venue":{"__ref":"Venue:55"}}
    eid=rows[0]["event_url"].rstrip("/").split("/")[-1]
    detail={"event":{"id":eid,"eventUrl":rows[0]["event_url"],"dateTime":START,"isOnline":False,
                     "venue":dict(VENUE,lat=POINT[0],lng=POINT[1])}}
    return state,detail

def test_shared_exact_venue_proof_preserves_raw_ics_geo_and_probe_bound():
    rows=[record("123"),record("456")]
    state,detail=fixture(rows)
    requests=[]
    def fetch(url):
        requests.append(url)
        return html(detail)
    apply_venues(rows,FEED,html({"__APOLLO_STATE__":state}),fetch)
    assert requests==[PREFIX+"123/"]
    for row,eid in zip(rows,("123","456")):
        semantics=row["source_semantics_v1"]
        assert semantics["source_latitude"] is None and semantics["source_longitude"] is None
        proof=semantics["meetup_venue_point"]
        assert proof["event_id"]==eid and proof["anchor_event_id"]=="123"
        assert proof["starts_at_utc"]=="2027-01-06T17:30:00.000000Z"
        assert proof["venue_id"]=="55" and proof["venue_address"]==row["venue_address"]
        assert (row["lat"],row["lng"])==POINT

def test_no_proof_if_detail_changes_place_time_or_online():
    for patch in ({"dateTime":"2027-01-06T18:30:00+00:00"}, {"isOnline":True},
                  {"venue":dict(VENUE,address="278 Oxford Street",lat=POINT[0],lng=POINT[1])},
                  {"venue":dict(VENUE,lat=999,lng=POINT[1])}, {"eventUrl":PREFIX+"888/"}):
        rows=[record("123")]
        state,detail=fixture(rows)
        detail["event"].update(patch)
        apply_venues(rows,FEED,html({"__APOLLO_STATE__":state}),lambda _:html(detail))
        assert "meetup_venue_point" not in rows[0]["source_semantics_v1"]
        assert rows[0]["lat"] is None

def test_raw_ics_geo_remains_authoritative():
    rows=[record("123"),record("456")]
    rows[0].update(lat=51.63,lng=-3.94)
    rows[0]["source_semantics_v1"].update(source_latitude="51.63",source_longitude="-3.94")
    state,detail=fixture(rows)
    apply_venues(rows,FEED,html({"__APOLLO_STATE__":state}),lambda _:html(detail))
    assert (rows[0]["lat"],rows[0]["lng"])==(51.63,-3.94)
    assert "meetup_venue_point" not in rows[0]["source_semantics_v1"]
    assert rows[1]["source_semantics_v1"]["meetup_venue_point"]["event_id"]=="456"

def test_invalid_uid_or_venue_reference_does_not_attach_evidence():
    rows=[record("123")]
    rows[0]["source_semantics_v1"]["original_uid"]="other"
    state,detail=fixture(rows)
    apply_venues(rows,FEED,html({"__APOLLO_STATE__":state}),lambda _:html(detail))
    assert "meetup_venue_point" not in rows[0]["source_semantics_v1"]
    rows=[record("123")]
    state,detail=fixture(rows)
    state["Venue:55"]=dict(VENUE,id="99")
    apply_venues(rows,FEED,html({"__APOLLO_STATE__":state}),lambda _:html(detail))
    assert "meetup_venue_point" not in rows[0]["source_semantics_v1"]
