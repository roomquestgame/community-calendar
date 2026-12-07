"""Resume the ordinary registered TEC parser from verified response bytes.

No partial rows or source successes are persisted. Existing private lease/CAS
checkpoint RPCs own transport progress; normal staging/publication owns events.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from time import monotonic
from urllib.parse import urlsplit
from roomquest import national_feed_checkpoint as codec
from roomquest.collection_window import claimed_window, collection_scope, collection_window
from roomquest.publisher_pacing import pacing_rpc_fields

CAPABILITY = 'registered_tec_checkpoint_version'
MAX_REQUESTS = 1

class CapturePending(Exception):
    pass


def enabled(source):
    return type(source.get(CAPABILITY)) is int and source[CAPABILITY] == 1


def _source(source):
    from roomquest.registered_native_content import enabled as native_enabled
    if (not enabled(source) or source.get('kind') != 'json'
            or source.get('platform_adapter') != 'wordpress'
            or not native_enabled(source, adapter='wordpress')):
        raise ValueError('tec_capture_source_invalid')


def _context(source):
    from roomquest.incremental_snapshot import fingerprint, parser_context
    return fingerprint({'version': 1, 'source_key': source['source_key'],
                        'feed_url': source['feed_url'], 'parser': parser_context(source)})


def _digest(page):
    return sha256(json.dumps({k:page[k] for k in ('url','accept','body')},
                sort_keys=True,separators=(',',':')).encode()).hexdigest()


def collect_chunk(source, fetch, *, checkpoint=None, deadline_at=None, at=None, collect=None):
    _source(source)
    from roomquest.wordpress_adapter import collect as ordinary_collect
    collect = collect or ordinary_collect
    context = _context(source)
    if checkpoint is None:
        current = codec.now(at)
        window = collection_window(current)
        state = {'started_at': current.isoformat(), 'events': [], 'context': context,
                 'window': {'version':1,'start':window.start.isoformat(),'end':window.end.isoformat()},
                 'complete':False,'pages':[]}
    else:
        state = codec.decode(source, checkpoint, at=at)
        if (set(state) != {'started_at','events','context','window','complete','pages'}
                or state['events'] != [] or state['context'] != context
                or type(state['complete']) is not bool or type(state['pages']) is not list
                or len(state['pages']) != checkpoint['cursor']
                or not 1 <= len(state['pages']) <= 500
                or checkpoint['record_count'] != 0 or checkpoint['stage_cursor'] != 0
                or checkpoint['manifest_count'] != len(state['pages']) + (0 if state['complete'] else 1)
                or (checkpoint['phase']=='stage') != state['complete']):
            raise ValueError('tec_capture_invalid')
        anchored = claimed_window({'collection_window':state['window']})
        explicit = claimed_window(source)
        if anchored.end-anchored.start != timedelta(days=60) or (explicit is not None and anchored != explicit):
            raise ValueError('tec_capture_window_changed')
        for page in state['pages']:
            if (set(page) != {'url','accept','body','sha256'}
                    or page['accept'] not in ('application/json','text/html')
                    or type(page['body']) is not str or len(page['body'].encode())>3_000_000
                    or urlsplit(page['url']).hostname != urlsplit(source['feed_url']).hostname
                    or _digest(page) != page['sha256']):
                raise ValueError('tec_capture_invalid')
    pages=state['pages'];index=0;requests=0
    def replay(url,accept):
        nonlocal index,requests
        if index<len(pages):
            page=pages[index]
            if (page['url'],page['accept']) != (url,accept):
                raise ValueError('tec_capture_traversal_changed')
            index+=1
            return page['body']
        if requests>=MAX_REQUESTS or (deadline_at is not None and monotonic()+19>=deadline_at):
            raise CapturePending()
        # Only the existing traversal may select a request; never follow a raw
        # checkpoint/body next URL or permit another publisher origin.
        if urlsplit(url).hostname != urlsplit(source['feed_url']).hostname:
            raise ValueError('tec_capture_origin_changed')
        body=fetch(url,accept)
        if type(body) is not str or len(body.encode())>3_000_000:
            raise ValueError('tec_capture_payload_invalid')
        if accept=='application/json':json.loads(body)
        page={'url':url,'accept':accept,'body':body};page['sha256']=_digest(page)
        pages.append(page);index+=1;requests+=1
        return body
    complete=False;rows=None
    scoped={**source,'collection_window':state['window']}
    try:
        with collection_scope(scoped):
            rows=collect(scoped,replay,deadline_at=deadline_at)
        if index!=len(pages):raise ValueError('tec_capture_traversal_changed')
        complete=True
    except CapturePending:
        if index!=len(pages) or not requests:
            raise ValueError('collection_deadline')
    except ValueError as exc:
        # Preserve a newly proven page prefix on a local deadline/pacing yield.
        # An upstream/parser failure on the first request keeps normal retries.
        if not requests or str(exc) not in ('collection_deadline','publisher_pacing_deferred','source_fetch_deadline'):
            raise
    if not pages:raise ValueError('collection_deadline')
    if complete:
        from roomquest.registered_native_content import validate_record
        if not isinstance(rows,list):raise ValueError('tec_capture_invalid')
        for row in rows:validate_record(row,source)
    state['complete']=complete
    envelope=codec.encode(source,state,phase='stage' if complete else 'fetch',
                          cursor=len(pages),count=len(pages)+(0 if complete else 1))
    return {'checkpoint':envelope,'complete':complete,'events':rows if complete else None,'requests':requests}


def collect_and_save(source, fetch, rpc, pacing, *, category, ticket, deadline_at):
    if category!='wordpress' or not isinstance(ticket,str) or not ticket:
        raise ValueError('fetch_checkpoint_context_missing')
    _source(source)
    args={'p_category':category,'p_ticket':ticket,'p_source_key':source['source_key']}
    saved=rpc('community_collector_read_fetch_checkpoint',args,timeout=6)
    if (not isinstance(saved,dict) or type(saved.get('revision')) is not int
            or saved['revision']<0 or 'checkpoint' not in saved
            or (saved['checkpoint'] is None)!=(saved['revision']==0)):
        raise ValueError('fetch_checkpoint_invalid_response')
    chunk=collect_chunk(source,fetch,checkpoint=saved['checkpoint'],deadline_at=deadline_at)
    if pacing['wait_unbounded']:raise ValueError('publisher_wait_requires_review')
    ack=rpc('community_collector_write_fetch_checkpoint',{
        **args,'p_expected_revision':saved['revision'],'p_checkpoint':chunk['checkpoint'],
        **pacing_rpc_fields(pacing)},timeout=8)
    if (not isinstance(ack,dict) or ack.get('checkpoint_saved') is not True
            or type(ack.get('revision')) is not int or ack['revision']!=saved['revision']+1):
        raise ValueError('fetch_checkpoint_invalid_response')
    return chunk
