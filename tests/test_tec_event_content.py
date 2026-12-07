from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import md5
import json
from unittest.mock import patch
import pytest

from roomquest.tec_event_content import original_content, retain


def publisher():
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)
    return {'id': 42, 'title': 'Publisher workshop', 'description': '<p>Original narrative.</p>',
        'utc_start_date': start.isoformat(), 'utc_end_date': (start+timedelta(hours=1)).isoformat(),
        'timezone': 'Europe/London', 'status': 'publish', 'url': 'https://publisher.example/event/42/',
        'venue': {'id': 7, 'venue': 'Publisher Hall', 'address': '1 Publisher Street', 'city': 'Ware',
                  'country': 'United Kingdom', 'geo_lat': 51.81, 'geo_lng': -.03},
        'image': {'url': 'https://publisher.example/uploads/42.jpg'},
        'categories': [{'name': 'Art'}], 'cost': '£10'}


def accepted():
    return {'id': '42', 'title': 'Publisher workshop', 'description': 'Display narrative',
            'starts_at': publisher()['utc_start_date'], 'ends_at': publisher()['utc_end_date'],
            'venue_name': 'Reviewed Hall', 'venue_address': '99 Reviewed Street',
            'lat': 40, 'lng': -80, 'event_url': publisher()['url']}


def test_publisher_location_is_independent_of_reviewed_or_geocoded_display():
    event, row = publisher(), accepted()
    before = deepcopy(row); envelope = original_content(event, row)
    assert row == before
    facts = envelope['facts']
    assert facts['venue_name'] == 'Publisher Hall' and facts['venue_address'] == '1 Publisher Street'
    assert facts['source_latitude'] == 51.81 and facts['source_longitude'] == -.03
    row.update(venue_address='New reviewed address', lat=10, lng=20)
    assert original_content(event, row) == envelope


def test_missing_native_venue_stays_missing_in_facts_despite_reviewed_completion():
    event = publisher() | {'venue': None}
    facts = original_content(event, accepted())['facts']
    assert all(facts[k] is None for k in ('venue_name','venue_address','venue_city','source_latitude','source_longitude'))


def test_identity_and_provider_metadata_are_not_event_facts():
    event, row = publisher(), accepted(); original = original_content(event, row)
    event.update(provider_label='Renamed', refresh_minutes=10080, expires_at='2099-01-01', software_version=9)
    row.update(provider_label='Other', next_attempt_at='2099-01-01', source_key='different', lease='x')
    assert original_content(event, row) == original
    assert original_content(event | {'id': 99}, row) is None


@pytest.mark.parametrize('key,value', [('title','New title'),('description','New narrative'),('cost','£12'),
    ('url','https://publisher.example/event/changed'),('event_status','cancelled'),
    ('image',{'url':'https://publisher.example/uploads/new.jpg'}),('venue',{'venue':'New Hall'})])
def test_actual_publisher_fact_changes_are_detected(key,value):
    event, row = publisher(), accepted()
    assert original_content(event | {key:value}, row) != original_content(event, row)


def test_organizers_performers_admission_registration_audience_are_retained():
    event = publisher() | {'organizer':[{'organizer':'Book Club','url':'https://publisher.example/club'}],
        'performers':[{'name':'Author'}], 'registration_required':True,
        'registration_urls':'https://publisher.example/register', 'audience':['Adults'],
        'is_free':False,'standard_fee':10}
    facts = original_content(event, accepted())['facts']
    assert facts['publisher_details']['organizer_name']=='Book Club'
    assert facts['publisher_details']['performer_names']==['Author']
    assert facts['registration_urls']==['https://publisher.example/register']
    assert facts['registration_required'] is True and facts['standard_fee']==10
    assert facts['audience']==['Adults'] and facts['is_free'] is False


def test_multiple_organizer_order_does_not_create_a_false_change():
    people=[{'organizer':'B','url':'https://b.example/'},{'organizer':'A','url':'https://a.example/'}]
    event=publisher()|{'organizer':people}
    facts=original_content(event,accepted())['facts']
    assert facts['publisher_details']['organizer_name']==['A','B']
    assert facts['publisher_details']['organizer_url']==['https://a.example/','https://b.example/']
    assert original_content(event,accepted()) == original_content(event|{'organizer':list(reversed(people))},accepted())


def test_all_day_source_end_is_preserved_without_guessing_exclusive_end():
    event=publisher()|{'all_day':True,'start_date':'2027-01-01 00:00:00','end_date':'2027-01-01 23:59:59'}
    facts=original_content(event,accepted())['facts']
    assert facts['is_all_day'] is True and facts['all_day_start_date']=='2027-01-01'
    assert facts['all_day_end_date_exclusive'] is None
    assert facts['publisher_details']['all_day_source_end']=='2027-01-01 23:59:59'
    assert facts['starts_at_utc'] is None and facts['ends_at_utc'] is None


def test_reviewed_timezone_does_not_change_original_wall_clock():
    event=publisher()|{'timezone':'UTC+0','start_date':'2027-01-01 10:00:00','end_date':'2027-01-01 11:00:00'}
    row=accepted(); a=original_content(event,row)
    row.update(starts_at='2027-01-01T15:00:00Z',timezone='America/New_York')
    assert original_content(event,row)==a
    assert a['facts']['starts_at_local']=='2027-01-01T10:00:00'


def test_existing_specialist_schedule_is_preserved_while_venue_provenance_is_fixed():
    row=accepted()|{'collector_event_content_v1':{'version':1,'event_id':'42','facts':{
        'title':'Old title','is_all_day':False,'starts_at_utc':'2027-01-01T15:00:00Z',
        'ends_at_utc':None,'venue_address':'Reviewed street'}}}
    facts=original_content(publisher(),row)['facts']
    assert facts['starts_at_utc']=='2027-01-01T15:00:00Z'
    assert facts['venue_address']=='1 Publisher Street'


def test_original_input_is_not_mutated_and_duplicate_ids_are_not_guessed():
    event=publisher();before=deepcopy(event);rows=[accepted()]
    retain(rows,[event]);assert event==before and rows[0]['collector_event_content_v1']['event_id']=='42'
    rows=[accepted()];retain(rows,[event,event|{'title':'Conflicting'}])
    assert rows[0]['collector_event_content_v1'] is None


def test_registered_wordpress_captures_before_reviewed_venue_transformations():
    from roomquest.wordpress_adapter import collect
    url='https://www.lucasoilstadium.com/wp-json/tribe/events/v1/events'
    event=publisher()|{'url':'https://www.lucasoilstadium.com/event/42/','venue':None}
    source={'feed_url':url,'kind':'json','platform_adapter':'wordpress','timezone':'Europe/London',
        'source_key':'municipal_'+md5(('feed_registration:'+url).encode()).hexdigest()[:24],
        'registered_native_content_version':1}
    calls=[]
    def fetch(url,accept):calls.append(url);return json.dumps({'events':[event],'total':1,'total_pages':1})
    rows=collect(source,fetch)
    assert len(calls)==1 and len(rows)==1
    assert rows[0]['venue_address'] and 'Capitol' in rows[0]['venue_address']
    assert rows[0]['collector_event_content_v1']['facts']['venue_address'] is None


def test_current_native_timed_envelope_is_identical_when_original_facts_are_complete():
    from roomquest.mapsee_adapter import parse_tribe
    event=publisher();event.update(start_date=event['utc_start_date'],end_date=event['utc_end_date'])
    source={'feed_url':'https://publisher.example/wp-json/tribe/events/v1/events',
        'kind':'json','platform_adapter':'wordpress','registered_native_content_version':1,
        'source_key':'municipal_'+md5(b'feed_registration:https://publisher.example/wp-json/tribe/events/v1/events').hexdigest()[:24]}
    # Date is in winter UTC so explicit local and UTC representations agree.
    event['timezone']='Europe/London'
    rows=parse_tribe({'events':[event]},strict_public=True,native_source=source)
    original=deepcopy(rows[0]['collector_event_content_v1'])
    retain(rows,[event]);assert rows[0]['collector_event_content_v1']==original
