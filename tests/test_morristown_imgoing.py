from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import pytest
from roomquest.registered_native_content import validate_record

p=Path(__file__).resolve().parents[1]/'roomquest/morristown_imgoing.py'
s=importlib.util.spec_from_file_location('morristown_imgoing',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
HTML='<div id="imgoingcalendar-wrapper" route="/MorristownTN/events" url-change="true"><app-root></app-root><p><script src="https://imgoingcalendar.com/imgoingscript.js"></script></p></div>'
SOURCE=dict(feed_url=m.SOURCE,url=m.SOURCE,source_key=m.KEY,kind='html',platform_adapter='html',registered_native_content_version=1,registered_html_calendar_version=1)
def event():
 start=datetime.now(timezone.utc).replace(microsecond=0)+timedelta(days=5)
 stamp=lambda dt:dt.strftime('%Y-%m-%dT%H:%M:%S.000Z')
 return dict(_id='6b16de58147dd31e883e620c',name='Community concert',nameId='community-concert-6b16de58147dd31e883e620c',isApproved=True,isRemoved=False,isBlocked=False,isCancelled=False,isOnlineEvent=False,isHybridEvent=False,venue='Library',address=dict(address='110 SW 4th Street, Lawton, OK 73501, USA',lat=34.6,lng=-98.4,addressComponents=[dict(long_name='Lawton',types=['locality'])]),eventTimes=[dict(_id='6b16de58147dd31e883e6215',startTime=stamp(start),endTime=stamp(start+timedelta(hours=1)),isAllDay=False,isEndAllDay=False)],description='<p>Community concert.</p>',cover={})
def parse(items,source=SOURCE):return m.parse(source,json.dumps(items))
def test_exact_listing_and_transport_scope():
 assert m.supports_listing(m.SOURCE,HTML)
 assert m.verified_api_host(m.SOURCE,HTML,m.API)
 assert m.transport_hosts(SOURCE,m.API)==('api.imgoingcalendar.com',)
 for target in [m.API+'?page=1',m.API.replace('MorristownTN','Other'),m.API.replace('https','http'),m.API+'/1']:
  assert not m.verified_api_host(m.SOURCE,HTML,target)
  assert not m.transport_hosts(SOURCE,target)
 assert not m.transport_hosts(dict(SOURCE,source_key='wrong'),m.API)
@pytest.mark.parametrize('body',[HTML.replace('MorristownTN','Other'),HTML+HTML,HTML.replace('imgoingscript.js','other.js'),HTML.replace('url-change="true"','url-change="false"'),'<script>'+HTML+'</script>'])
def test_changed_widget_held(body):assert not m.supports_listing(m.SOURCE,body)
def test_stable_occurrence_identity_and_content_for_bulk_freshness():
 e=event();a=parse([e]);b=parse([e],dict(SOURCE,last_fetched_at='later',fresh_until='later'));assert a==b
 assert len(a)==1;validate_record(a[0],SOURCE)
 e['name']='Edited concert';c=parse([e]);assert c[0]['id']==a[0]['id'];assert c[0]['collector_event_content_v1']!=a[0]['collector_event_content_v1']
 start=datetime.fromisoformat(e['eventTimes'][0]['startTime'].replace('Z','+00:00'))+timedelta(minutes=10)
 e['eventTimes'][0]['startTime']=start.strftime('%Y-%m-%dT%H:%M:%S.000Z')
 edited=parse([e]);assert edited[0]['id']==c[0]['id'];assert edited[0]['collector_event_content_v1']!=c[0]['collector_event_content_v1']
@pytest.mark.parametrize('flag',['isRemoved','isBlocked','isCancelled','isOnlineEvent','isHybridEvent'])
def test_hidden_cancelled_online_held(flag):
 e=event();e[flag]=True;assert parse([e])==[]
def test_explicit_occurrences_only_no_recurrence_invention():
 e=event();e['recurrence']={'kind':'daily'};e['frequency']='daily';assert len(parse([e]))==1
 e['eventTimes'][0]['isAllDay']=True;assert parse([e])==[]
@pytest.mark.parametrize('change',[lambda e:e.update(nameId='wrong'),lambda e:e['eventTimes'][0].update(startTime='2027-01-01T13:00:00'),lambda e:e['eventTimes'].append(deepcopy(e['eventTimes'][0]))])
def test_invalid_identity_schedule_is_atomic_failure(change):
 e=event();change(e)
 with pytest.raises(ValueError):parse([e])
def test_missing_street_or_ambiguous_city_not_geocoded_from_metro():
 for address in [dict(address='Morristown, TN',lat=36,lng=-83),dict(address='110 SW 4th Street, Lawton, OK 73501, USA',addressComponents=[])]:
  e=event();e['address']=address;assert parse([e])==[]
def test_distinct_offsite_address_and_utc_schedule():
 e=event();a=parse([e])[0];assert a['venue_city']=='Lawton';assert a['lat']==34.6
 assert a['collector_event_content_v1']['facts']['starts_at_utc'].endswith('+00:00')
 assert 'starts_at_local' not in a['collector_event_content_v1']['facts']
def test_single_bounded_native_request():
 g=m.stream(SOURCE,m.SOURCE,HTML,total_limit=2);assert next(g)==(m.API,'application/json')
 with pytest.raises(StopIteration) as done:g.send(json.dumps([event()]))
 assert len(done.value.value)==1
 with pytest.raises(ValueError):next(m.stream(SOURCE,m.SOURCE,HTML,total_limit=1))
def test_no_partial_results_from_duplicate_records():
 e=event()
 with pytest.raises(ValueError,match='identity_conflict'):parse([e,e])

@pytest.fixture
def integrated(monkeypatch):
 import sys,roomquest
 modules={}
 for name in ['morristown_imgoing','registered_html_scope','registered_html_calendar','registered_html_checkpoint','feed_registration']:
  local=p.parent/(name+'.py'); path=local if local.exists() else Path(roomquest.__file__).parent/(name+'.py')
  spec=importlib.util.spec_from_file_location('roomquest.'+name,path);module=importlib.util.module_from_spec(spec)
  monkeypatch.setitem(sys.modules,'roomquest.'+name,module);monkeypatch.setattr(roomquest,name,module,raising=False);spec.loader.exec_module(module);modules[name]=module
 return modules

def actual_payload():
 import base64,gzip
 return gzip.decompress(base64.b64decode((p.parents[1]/'tests/fixtures/morristown/native.json.gz.b64').read_text())).decode()

def test_actual_capture_checkpoint_resume_and_native_evidence(integrated,monkeypatch):
 from time import monotonic
 from roomquest.collection_window import collection_scope
 from roomquest import preview_worker
 capture=integrated['registered_html_checkpoint']
 source=dict(SOURCE,registered_html_checkpoint_version=1,collection_window=dict(version=1,start='2026-12-19T00:00:00Z',end='2027-02-17T00:00:00Z'))
 # Freeze only the final wall-clock expiry filter; the adapter still enforces
 # the real claim's 60-day interval against the captured publisher instants.
 monkeypatch.setattr(preview_worker,'_future_datetime',lambda value:value)
 def paused(*args):raise ValueError('publisher_pacing_deferred')
 with collection_scope(source):
  partial=capture.collect_chunk(source,paused,listing=HTML,deadline_at=monotonic()+30)
  assert not partial['complete'] and partial['checkpoint']['cursor']==1
  calls=[]
  def fetch(url,accept):calls.append(url);assert url==m.API;return actual_payload()
  complete=capture.collect_chunk(source,fetch,checkpoint=partial['checkpoint'],deadline_at=monotonic()+30)
  assert complete['complete'] and calls==[m.API]
  assert len(complete['events'])>25
  for row in complete['events']:validate_record(row,source)
  def forbidden(*args):pytest.fail('terminal checkpoint refetched a fresh source')
  replay=capture.collect_chunk(source,forbidden,checkpoint=complete['checkpoint'],deadline_at=monotonic()+30)
  assert replay['events']==complete['events'] and replay['checkpoint']==complete['checkpoint']

def test_registration_prefers_actual_widget_over_empty_legacy_feed(integrated,monkeypatch):
 from unittest.mock import patch
 reg=integrated['feed_registration'];calls=[]
 def fetch(url,accept,**kwargs):
  calls.append((url,kwargs));return HTML if url==m.SOURCE else json.dumps([event()])
 # Model the actual stale-plugin discovery result; native registration must
 # override it using the active visible widget and the normal verifier.
 with patch.object(reg,'supabase_rpc',side_effect=[dict(url=m.SOURCE,registered_html_calendar_version=1),True]) as rpc,patch.object(reg,'fetch_publisher',side_effect=fetch),patch.object(reg,'classify',return_value=dict(p_outcome='discovered',p_type='ical',p_endpoint=m.SOURCE+'?ical=1')):
  assert reg.register('original-5832')=={'outcome':'verified'}
 assert rpc.call_args.args[1]['p_ticket']=='original-5832'
 assert rpc.call_args.args[1]['p_endpoint']==m.SOURCE and rpc.call_args.args[1]['p_type']=='html'
 assert [call[0] for call in calls]==[m.SOURCE,m.API]
 assert calls[-1][1]['respect_robots'] and calls[-1][1]['allowed_hosts']==('api.imgoingcalendar.com',)

def test_checkpoint_rejects_foreign_native_host(integrated,monkeypatch):
 from time import monotonic
 capture=integrated['registered_html_checkpoint'];native=integrated['morristown_imgoing']
 monkeypatch.setattr(native,'stream',lambda *args,**kwargs:iter([('https://evil.example/events','application/json')]))
 def forbidden(*args):pytest.fail('unverified host fetched')
 with pytest.raises(ValueError,match='html_calendar_capture_invalid'):
  capture.collect_chunk(dict(SOURCE,registered_html_checkpoint_version=1),forbidden,listing=HTML,deadline_at=monotonic()+30)
