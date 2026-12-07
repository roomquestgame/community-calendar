import copy,json
from datetime import datetime,timedelta,timezone
from hashlib import md5
from urllib.parse import urlsplit,parse_qs
import pytest
from roomquest import registered_tec_checkpoint as capture
from roomquest import registered_native_content as native
from roomquest import national_feed_checkpoint as codec

NOW=datetime.now(timezone.utc).replace(microsecond=0)
URL='https://publisher.example/wp-json/tribe/events/v1/events?venue=533'

def source(url=URL):
 return {'source_key':'municipal_'+md5(('feed_registration:'+url).encode()).hexdigest()[:24],
         'feed_url':url,'kind':'json','platform_adapter':'wordpress','timezone':'Europe/London',
         'registered_native_content_version':1,'registered_tec_checkpoint_version':1}

@pytest.fixture
def context(monkeypatch):
 monkeypatch.setattr(capture,'_context',lambda s:'a'*64)


def traversal(pages):
 def collect(s,fetch,**kwargs):
  out=[]
  for i in range(pages):
   out+=json.loads(fetch(s['feed_url']+'&page='+str(i+1),'application/json'))['events']
  return out
 return collect


def test_four_pages_resume_once_each_with_no_partial_events(context,monkeypatch):
 monkeypatch.setattr(native,'validate_record',lambda *_:None)
 s=source();saved=None;calls=[]
 def fetch(url,accept):
  calls.append(url);return json.dumps({'events':[{'id':parse_qs(urlsplit(url).query)['page'][0]}]})
 for i in range(4):
  chunk=capture.collect_chunk(s,fetch,checkpoint=saved,at=NOW,collect=traversal(4))
  assert chunk['requests']==1 and len(calls)==i+1
  assert chunk['checkpoint']['cursor']==i+1
  assert chunk['complete']==(i==3)
  assert chunk['events']==([{'id':str(k)} for k in range(1,5)] if i==3 else None)
  saved=chunk['checkpoint']
 assert len(set(calls))==4
 # Complete transport replay resumes staging without another external request.
 chunk=capture.collect_chunk(s,lambda *_:pytest.fail('duplicate external request'),checkpoint=saved,at=NOW,collect=traversal(4))
 assert chunk['complete'] and chunk['requests']==0

@pytest.mark.parametrize('edit',[{'registered_tec_checkpoint_version':True},{'registered_tec_checkpoint_version':0},{'kind':'html'},{'platform_adapter':'jsonld'},{'source_key':'unrelated'},{'feed_url':'http://publisher.example/events'}])
def test_capability_and_registration_identity_are_required(edit,context):
 with pytest.raises(ValueError):capture.collect_chunk({**source(),**edit},lambda *_:pytest.fail('must reject before HTTP'),at=NOW,collect=traversal(1))


def test_read_error_consumes_no_capture_and_follows_existing_retry(context):
 def failed(*_):raise ValueError('source_network_error')
 with pytest.raises(ValueError,match='source_network_error'):capture.collect_chunk(source(),failed,at=NOW,collect=traversal(4))

@pytest.mark.parametrize('kind',['corrupt','different_source','rewind','expired','traversal','scope'])
def test_checkpoint_identity_age_integrity_and_order(context,kind):
 s=source();chunk=capture.collect_chunk(s,lambda *_:'{"events":[]}',at=NOW,collect=traversal(4));saved=copy.deepcopy(chunk['checkpoint']);at=NOW
 if kind=='corrupt':saved['payload']=saved['payload'][1:]
 elif kind=='different_source':s=source(URL+'&venue=999')
 elif kind=='rewind':saved['cursor']=0
 elif kind=='expired':at=NOW+timedelta(hours=5)
 elif kind=='scope':s['collection_window']={'version':1,'start':(NOW+timedelta(days=1)).isoformat(),'end':(NOW+timedelta(days=61)).isoformat()}
 elif kind=='traversal':
  def changed(s,f,**_):return f(s['feed_url']+'&page=99','application/json')
  with pytest.raises(ValueError,match='traversal_changed'):capture.collect_chunk(s,lambda *_:pytest.fail('must not fetch'),checkpoint=saved,at=at,collect=changed)
  return
 with pytest.raises(ValueError):capture.collect_chunk(s,lambda *_:pytest.fail('must not fetch'),checkpoint=saved,at=at,collect=traversal(4))


def test_cross_origin_next_request_never_downloaded(context):
 def collect(s,f,**_):return f('https://unrelated.example/event','application/json')
 with pytest.raises(ValueError,match='origin_changed'):capture.collect_chunk(source(),lambda *_:pytest.fail('cross-origin'),at=NOW,collect=collect)


def test_parser_rejection_does_not_certify_or_save_bad_page(context):
 def collect(s,f,**_):f(s['feed_url'],'application/json');raise ValueError('wordpress_pagination_incomplete')
 with pytest.raises(ValueError,match='pagination_incomplete'):capture.collect_chunk(source(),lambda *_:'{"events":[]}',at=NOW,collect=collect)


def test_local_deadline_saves_existing_prefix_without_recollection(context):
 import time
 s=source();chunk=capture.collect_chunk(s,lambda *_:'{"events":[]}',at=NOW,collect=traversal(3))
 with pytest.raises(ValueError,match='collection_deadline'):capture.collect_chunk(s,lambda *_:pytest.fail('deadline'),checkpoint=chunk['checkpoint'],deadline_at=time.monotonic()+1,at=NOW,collect=traversal(3))


def test_cas_mismatch_never_claims_completion(context,monkeypatch):
 monkeypatch.setattr(capture,'collect_chunk',lambda *a,**kw:{'checkpoint':{},'complete':False})
 calls=[]
 def rpc(name,args,**kw):
  calls.append((name,args));return {'revision':0,'checkpoint':None} if name.endswith('read_fetch_checkpoint') else {'revision':5,'checkpoint_saved':True}
 with pytest.raises(ValueError,match='invalid_response'):capture.collect_and_save(source(),lambda *_:'{}',rpc,{'wait_unbounded':False,'crawl_delay_seconds':0,'retry_after_seconds':0},category='wordpress',ticket='ticket',deadline_at=1000)
 assert len(calls)==2 and calls[1][1]['p_expected_revision']==0


def test_actual_tec_parser_keeps_157_occurrences_and_canonical_envelopes(context):
 s=source();start=(NOW+timedelta(days=3)).replace(microsecond=0)
 def event(i):
  return {'id':i,'title':'Publisher workshop '+str(i),'status':'publish','url':'https://publisher.example/event/'+str(i),
          'description':'<p>Original publisher registration and attendance facts.</p>',
          'start_date':start.isoformat(),'end_date':(start+timedelta(hours=2)).isoformat(),
          'utc_start_date':start.isoformat(),'utc_end_date':(start+timedelta(hours=2)).isoformat(),
          'timezone':'Europe/London','all_day':False,'categories':[{'name':'Classes'}],
          'venue':{'id':533,'venue':'Publisher Hall','address':'12 High Street','city':'Ware','country':'United Kingdom','zip':'SG12 7BS'}}
 def body(page):return json.dumps({'events':[event(i) for i in range((page-1)*50+1,min(page*50,157)+1)],'total':157,'total_pages':4,'next_rest_url':None if page==4 else 'https://publisher.example/ignored-next'})
 calls=[]
 def fetch(url,accept):
  calls.append(url);return body(int(parse_qs(urlsplit(url).query)['page'][0]))
 from roomquest.wordpress_adapter import collect
 direct=collect(s,fetch);assert len(direct)==157;calls.clear();checkpoint=None
 for i in range(4):
  chunk=capture.collect_chunk(s,fetch,checkpoint=checkpoint,at=NOW)
  checkpoint=chunk['checkpoint'];assert len(calls)==i+1
 assert chunk['complete'] and chunk['events']==direct
 assert all(r['collector_event_content_v1']['facts']['description']=='Original publisher registration and attendance facts.' for r in direct)

@pytest.mark.parametrize('budget,deadline,expected',[(None,118,(3,7)),(15,118,(3,15)),(15,105,(2.5,2)),(15,101,(0.5,.1))])
def test_actual_transport_budget_keeps_existing_total_deadline(monkeypatch,budget,deadline,expected):
 from roomquest import preview_worker as worker
 calls=[]
 class Response:
  status_code=200;headers={'Content-Type':'application/json'};encoding='utf-8'
  def close(self):pass
  def iter_content(self,**_):return iter([b'{"events":[]}'])
  def raise_for_status(self):pass
 class Session:
  def __enter__(self):return self
  def __exit__(self,*_):pass
  def get(self,url,**kw):calls.append(kw);return Response()
 monkeypatch.setattr(worker.requests,'Session',Session)
 for name,value in {'public_source_url':lambda *_:True,'validate_public_dns':lambda *_:None,'robots_allowed':lambda *a,**kw:True,'pace_publisher':lambda *a,**kw:None,'activity_before_request':lambda *a,**kw:None,'_observe_retry_after':lambda *a,**kw:None,'current_snapshot':lambda:None,'monotonic':lambda:100,'_publisher_body_limit':lambda *_:3_000_000}.items():monkeypatch.setattr(worker,name,value)
 options={} if budget is None else {'calendar_page_read_seconds':budget}
 assert worker.fetch_publisher(URL,'application/json',respect_robots=True,allowed_hosts=('publisher.example',),deadline_at=deadline,**options)=='{"events":[]}'
 assert calls[0]['timeout']==expected
 assert sum(calls[0]['timeout'])<=min(18,deadline-100)
 assert calls[0]['allow_redirects'] is False

@pytest.mark.parametrize('updates',[{'calendar_page_read_seconds':True},{'calendar_page_read_seconds':18},{'calendar_page_read_seconds':15,'respect_robots':False},{'calendar_page_read_seconds':15,'accept':'text/html'},{'calendar_page_read_seconds':15,'url':'https://publisher.example/private'}])
def test_slow_page_budget_cannot_expand_to_arbitrary_transport(updates):
 from roomquest.preview_worker import fetch_publisher,PreviewError
 args={'url':URL,'accept':'application/json','respect_robots':True,**updates}
 with pytest.raises(PreviewError,match='invalid_calendar_page_read_budget'):fetch_publisher(**args)


def test_actual_worker_capture_block_yields_before_any_staging(monkeypatch):
 import ast,inspect
 from roomquest import preview_worker as worker
 tree=ast.parse(inspect.getsource(worker._process_claimed_source_with_pacing))
 node=next(n for n in ast.walk(tree) if isinstance(n,ast.If) and ast.unparse(n.test)=='tec_capture.enabled(source)')
 node=copy.deepcopy(node);node.orelse=[]
 # Execute the changed worker block, with normal continuation represented by
 # its local output. No fixture substitutes for the actual block being tested.
 fn=ast.FunctionDef(name='run',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=x) for x in ('source','collection_context','chunk')],kwonlyargs=[],kw_defaults=[],defaults=[]),body=[node,ast.Return(value=ast.Call(func=ast.Name(id='locals',ctx=ast.Load()),args=[],keywords=[]))],decorator_list=[])
 module=ast.fix_missing_locations(ast.Module(body=[fn],type_ignores=[]));http=[]
 class Capture:
  def enabled(self,s):return True
  def collect_and_save(self,s,f,rpc,pacing,**kwargs):
   f(URL,'application/json');return active['chunk']
 active={}
 ns={**worker.__dict__,'tec_capture':Capture(),'deadline':1000,'pacing':{},'NATIVE_VERSION':'registered_native_content_v1','fetch_publisher':lambda *a,**kw:http.append(kw),'supabase_rpc':lambda *a,**kw:pytest.fail('no stage/preview inside capture block')}
 exec(compile(module,'actual-tec-worker-block','exec'),ns)
 active['chunk']={'complete':False,'requests':1,'checkpoint':{'cursor':2}}
 out=ns['run'](source(),{'p_category':'wordpress','p_ticket':'ticket'},active['chunk'])
 assert out=={'complete':0,'failed':0,'staged':0,'fetch_pending':True,'external_fetch_requests':1,'fetch_pages_saved':2}
 assert http[-1]['calendar_page_read_seconds']==15 and http[-1]['respect_robots'] is True
 active['chunk']={'complete':True,'requests':1,'checkpoint':{'cursor':4},'events':[]}
 out=ns['run'](source(),{'p_category':'wordpress','p_ticket':'ticket'},active['chunk'])
 assert out['output']['p_source_key']==source()['source_key'] and out['output']['p_parser_capability']=='registered_native_content_v1'
 assert out['tec_observation']=={'external_fetch_requests':1,'fetch_pages_saved':4}
 with pytest.raises(worker.PreviewError):ns['run'](source(),None,active['chunk'])
