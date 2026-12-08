"""Bulk structured Communico narrative, with synthetic occurrence text."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest

from roomquest.communico_descriptions import enrich
from roomquest.incremental_snapshot import fingerprint
from roomquest.mapsee_adapter import profiles
from roomquest.preview_worker import PreviewError, preview_source


KEY = 'municipal_mapsee_04e78604d2341e38568d97e7'
SOURCE = dict(source_key=KEY, feed_url=profiles()[KEY]['url'], kind='ical',
              platform_adapter='ical', ical_detail_enrichment_enabled=True, ical_content_reuse_enabled=True,
              ical_detail_recovery_enabled=True)
ZONE = 'America/New_York'
VTIMEZONE = f'BEGIN:VTIMEZONE\r\nTZID:{ZONE}\r\nEND:VTIMEZONE\r\n'
URL = 'https://mcpl.libnet.info/event/17924737'
ROW = dict(id='17924737', title='Craft afternoon', event_url=URL, description='Make a leaf.',
           starts_at='2026-12-08T15:00:00+00:00', ends_at='2026-12-09T01:00:00+00:00')
ITEM = dict(id=17924737, title='Craft afternoon', url=URL, changed=None, private_event='0', location_id='1779',
            raw_start_time='2026-12-08 10:00:00', raw_end_time='2026-12-08 20:00:00',
            description='Make a leaf.', long_description='<p>Paper and <a href="/a">supplies</a>.</p><p>Take one home.</p>')
MARK = {'ical_detail_description_v1': {'source_text': 'Make a leaf.'}}
EXPECTED = 'Make a leaf.\n\nPaper and supplies.\n\nTake one home.'


def run(items, *, source=SOURCE, rows=None, calendar=VTIMEZONE):
    rows = deepcopy(rows if rows is not None else [ROW])
    fetch = Mock(return_value=json.dumps(items))
    enrich(source, rows, calendar, fetch, 50)
    return rows, fetch


def test_exact_bulk_join_keeps_facts_and_filters_and_never_fetches_detail_pages():
    unrelated = dict(ITEM, id='4444422', url=URL.replace('17924737', '4444422'))
    rows, fetch = run([ITEM, unrelated])
    assert rows == [dict(ROW, description=EXPECTED, **MARK)]
    fetch.assert_called_once()
    url, accept = fetch.call_args.args
    assert urlsplit(url).hostname == 'mcpl.libnet.info' and urlsplit(url).path == '/eeventcaldata'
    assert json.loads(parse_qs(urlsplit(url).query)['req'][0]) == {
        'private': False, 'date': '2026-12-08', 'days': 1, 'locations': ['1776', '1768', '1779']}
    assert fetch.call_args.kwargs == {'allowed_hosts': ('mcpl.libnet.info',), 'deadline_at': 50, 'respect_robots': True}
    assert accept == 'application/json'


@pytest.mark.parametrize('updates', [
    {'title':'Other'}, {'title':None}, {'private_event':'1'}, {'changed':'1'},
    {'location_id':'9999'}, {'url':URL+'1'}, {'raw_start_time':'2026-12-08 11:00:00'}, {'raw_end_time':'2026-12-08 19:00:00'},
    {'description':'A different summary'}, {'long_description':None},
])
def test_no_invention_on_unmatched_conflicting_cancelled_private_and_sparse_rows(updates):
    assert run([dict(ITEM, **updates)])[0] == [ROW]


def test_duplicate_publisher_id_does_not_choose_by_order():
    assert run([ITEM, dict(ITEM, long_description='second'), ITEM])[0] == [ROW]


@pytest.mark.parametrize('source,calendar', [
    (dict(SOURCE, ical_detail_enrichment_enabled=False), VTIMEZONE),
    (dict(SOURCE, ical_detail_enrichment_enabled=None), VTIMEZONE),
    (dict(SOURCE, feed_url='https://other.example/feed'), VTIMEZONE),
    (SOURCE, ''), (SOURCE, VTIMEZONE + VTIMEZONE.replace(ZONE, 'Europe/London')),
])
def test_no_secondary_request_for_ineligible_source_or_unverified_clock(source, calendar):
    rows, fetch = run([ITEM], source=source, calendar=calendar)
    assert rows == [ROW]
    fetch.assert_not_called()


def test_optional_read_failure_without_prior_evidence_keeps_the_primary_calendar():
    for fetch in [Mock(side_effect=PreviewError('publisher_pacing_deferred')), Mock(return_value='{}'),
                  Mock(return_value='[]'), Mock(return_value=json.dumps([dict(ITEM,id=19199999)]))]:
        row = dict(ROW)
        read = Mock(side_effect=AssertionError('no evidence exists'))
        enrich(dict(SOURCE,incremental_snapshot={'ical_detail_evidence_exists':False}), [row],
               VTIMEZONE, fetch, 50, read_evidence=read)
        assert row == ROW
        read.assert_not_called()


def test_unmodified_calendar_still_detects_bulk_edits_and_preserves_richer_ics():
    original = run([ITEM])[0][0]
    newer = run([dict(ITEM, long_description='<p>Updated kit collection time.</p>')])[0][0]
    assert fingerprint(original) != fingerprint(newer)
    assert fingerprint(original) == fingerprint(run([ITEM])[0][0])
    rich = dict(ROW, description='Make a leaf. The ICS already has full instructions.')
    assert run([ITEM], rows=[rich])[0] == [rich]


def test_matching_c1_punctuation_prefers_publisher_utf8_and_keeps_inline_text():
    rows, _ = run([dict(ITEM, description='• Goals', long_description='<p>• Goals</p><p>Bring <em>paper</em>.</p>')],
                  rows=[dict(ROW,description='\x95 Goals')])
    assert rows[0]['description'] == '• Goals\n\nBring paper.'


def test_normal_ical_worker_makes_one_bulk_request_for_multiple_occurrences():
    start = (datetime.now(timezone.utc) + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    end = start + timedelta(hours=1)
    zone = ZoneInfo(ZONE)
    vtimezone = f'BEGIN:VTIMEZONE\r\nTZID:{ZONE}\r\nBEGIN:STANDARD\r\nDTSTART:20261101T020000\r\nTZOFFSETFROM:-0400\r\nTZOFFSETTO:-0500\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n'
    feed = 'BEGIN:VCALENDAR\r\nVERSION:2.0\r\n' + vtimezone
    items = []
    for uid in ('17924737','17924738'):
        feed += (f'BEGIN:VEVENT\r\nUID:{uid}\r\nSUMMARY:Craft afternoon\r\n'
                 + start.strftime('DTSTART:%Y%m%dT%H%M%SZ\r\n') + end.strftime('DTEND:%Y%m%dT%H%M%SZ\r\n')
                 + 'LOCATION:Library\r\nDESCRIPTION:Make a leaf.\r\nEND:VEVENT\r\n')
        items.append(dict(ITEM, id=uid, url=URL.replace('17924737',uid),
                          raw_start_time=start.astimezone(zone).strftime('%Y-%m-%d %H:%M:%S'),
                          raw_end_time=end.astimezone(zone).strftime('%Y-%m-%d %H:%M:%S')))
    with patch('roomquest.preview_worker.fetch_publisher', side_effect=[feed+'END:VCALENDAR\r\n', json.dumps(items)]) as fetch:
        out=preview_source(dict(SOURCE))
    assert [row['description'] for row in out['p_events']] == [EXPECTED, EXPECTED]
    assert fetch.call_count == 2


def test_accepted_evidence_recovers_failed_empty_conflicting_and_missing_zone_and_flows_new_rows():
    previous = {**ROW, 'source_text': ROW['description'], 'description': EXPECTED}
    def read(keys, offset):
        assert offset == 0
        return {'truncated':False, 'next_offset':None, 'events':[previous] if any(k['id']==ROW['id'] for k in keys) else []}
    def check(items, calendar=VTIMEZONE, rows=None):
        candidate = deepcopy(rows or [ROW])
        call = Mock(side_effect=items) if isinstance(items, Exception) else Mock(return_value=json.dumps(items))
        reader = Mock(side_effect=read)
        enrich(SOURCE, candidate, calendar, call, 50, read_evidence=reader)
        return candidate,call,reader

    assert check([ITEM])[2].call_count == 0
    new = dict(ROW,id='17924738',event_url=URL.replace('17924737','17924738'),description='New event.')
    for response in (PreviewError('publisher_pacing_deferred'), [], [dict(ITEM,title='Stale title')],
                     [dict(ITEM,long_description=42)], [ITEM,dict(ITEM,long_description='ambiguous')]):
        result, _, reader = check(response, rows=[ROW,new])
        assert result == [dict(ROW,description=EXPECTED,**MARK),new]
        assert reader.call_count == 1
    unchanged,call,reader = check([], calendar='')
    assert unchanged[0]['description'] == EXPECTED and reader.call_count==1
    call.assert_not_called()
    result,_,reader = check([dict(ITEM,long_description='')])
    assert result == [ROW] and reader.call_count==0
    assert check([],rows=[dict(ROW,ends_at='2026-12-09T02:00:00+00:00')])[0][0]['description']==ROW['description']


def test_durable_recovery_is_source_batched_byte_paged_and_does_not_certify_a_partial_read():
    rows=[dict(ROW,id=str(17924737+i), event_url=URL.replace('17924737',str(17924737+i))) for i in range(72)]
    fetch=Mock(return_value='[]')
    calls=[]
    def read(keys, offset):
        calls.append((len(keys),offset))
        return {'events':[], 'truncated':len(keys)==64 and offset==0,
                'next_offset':32 if len(keys)==64 and offset==0 else None}
    enrich(SOURCE,rows,VTIMEZONE,fetch,50,read_evidence=read)
    assert calls==[(64,0),(64,32),(8,0)]
    with pytest.raises(PreviewError,match='incomplete_communico_recovery'):
        enrich(SOURCE,rows,VTIMEZONE,fetch,50,read_evidence=lambda keys,offset: {'events':[], 'truncated':True})
    assert len(rows)==72


def test_date_range_growth_keeps_core_rows_and_still_enriches_bounded_window():
    far = dict(ROW,id='17924739',event_url=URL.replace('17924737','17924739'),
               starts_at='2027-05-11T15:00:00+00:00', ends_at='2027-05-12T01:00:00+00:00')
    records,call = run([ITEM], rows=[ROW,far])
    assert records == [dict(ROW,description=EXPECTED,**MARK), far]
    assert json.loads(parse_qs(urlsplit(call.call_args.args[0]).query)['req'][0])['days'] == 90
