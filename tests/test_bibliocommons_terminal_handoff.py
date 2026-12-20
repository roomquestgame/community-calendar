"""Completed registration bytes survive expired policy evidence and stage offline."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from time import monotonic
from bs4 import BeautifulSoup
import pytest
from roomquest import registered_html_checkpoint as capture, publisher_robots_checkpoint as robots
from roomquest import preview_worker, category_worker
from roomquest.registered_native_content import validate_record
from test_bibliocommons_capture import URL, body, source

@pytest.mark.parametrize('age', [301, 900])
def test_terminal_handoff_keeps_original_expired_receipt_and_stages(monkeypatch, age):
    src=dict(source(),source_id=999,action='collect')
    pages={URL:body('full-listing'),URL+'?page=2':body('full-page2')}
    detail=body('full-detail')
    event=next(json.loads(n.string)['@graph'][0] for n in BeautifulSoup(detail,'html.parser').select('script[type="application/ld+json"]') if '@graph' in json.loads(n.string))
    for listing in list(pages.values()):
        state=json.loads(BeautifulSoup(listing,'html.parser').select_one('script[data-iso-key="_0"]').string)
        for identity in state['events']['eventsSearch']['results']:
            pages[URL+'/'+identity]=detail.replace(event['@id'],identity)
    checkpoint=None
    for _ in range(3):
        chunk=capture.collect_chunk(src,lambda u,a:pages[u],checkpoint=checkpoint,deadline_at=monotonic()+60)
        checkpoint=chunk['checkpoint']
    assert chunk['complete'] and len(chunk['events'])==21
    now=datetime.now(timezone.utc);fetched=now-timedelta(seconds=age)
    secret='fixture-only-terminal-key'.ljust(64,'x')
    monkeypatch.setenv('ROOMQUEST_COLLECTOR_TOKEN',secret)
    receipt=robots.seal(src,robots.response_evidence('yumalibrary.bibliocommons.com',b'User-agent: *\nCrawl-delay: 120\n',200,now=fetched),secret=secret,now=fetched,not_before=fetched+timedelta(seconds=120),retry_after_until=None)
    terminal=robots.attach(checkpoint,receipt)
    assert robots.restore(src,receipt,secret=secret,now=now) is None
    for field in ('_robots_cache','_robots_delays','_publisher_next','_publisher_retry_after'):
        monkeypatch.setattr(preview_worker,field,type(getattr(preview_worker,field))())
    staged=[];calls=[]
    def rpc(method,args,**kwargs):
        calls.append(method)
        if method=='community_collector_claim_category':return src
        if method=='community_collector_read_fetch_checkpoint':return {'revision':1,'checkpoint':deepcopy(terminal)}
        if method=='community_collector_write_fetch_checkpoint':
            # This is exactly the same-cursor DB acceptance contract. The
            # unchanged envelope is separately checked by the PostgreSQL test.
            assert args['p_checkpoint']==terminal
            assert args['p_expected_revision']==1
            return {'checkpoint_saved':True,'revision':2}
        if method=='community_collector_record_staged_events':
            for row in args['p_events']:validate_record(row,src)
            staged.extend(args['p_events']);return len(args['p_events'])
        if method=='community_collector_record_preview_v3':
            assert args['p_error'] is None and args['p_future_count']==21
            return None
        if method=='community_collector_publish_category':return {'outcome':'continued'}
        if method=='community_collector_finish_category':
            assert args['p_outcome']=='complete';return True
        pytest.fail(method)
    monkeypatch.setattr(category_worker,'supabase_rpc',rpc)
    monkeypatch.setattr(preview_worker,'supabase_rpc',rpc)
    monkeypatch.setattr(preview_worker,'fetch_publisher',lambda *a,**k:pytest.fail('terminal replay downloaded publisher data'))
    result=category_worker.collect_category('html','fixture-ticket')
    assert result['complete']==1 and result['failed']==0 and result['staged']==21
    assert len(staged)==21
    assert terminal[robots.FIELD]==receipt
    assert preview_worker._checkpoint_robots_snapshot(src) is None
    assert robots.restore(src,terminal[robots.FIELD],secret=secret,now=now) is None
    assert 'community_collector_rotate_fetch_checkpoint' not in calls
