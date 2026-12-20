from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
import base64
import gzip
import re
from icalendar import Calendar
import pytest
from roomquest.ics_adapter import parse, apply_declared_calendar_timezone
from roomquest.preview_worker import preview_source
from roomquest.registration_formats import probe, source_key
from roomquest.reviewed_venue_addresses import complete_address, TANGIPAHOA, TANGIPAHOA_BRANCHES
from roomquest.thrillshare_ical import KEY, URL, without_closure_notices
SOURCE = dict(url=URL, source_key=KEY)

def payload(start='20270105T180000', end='20270105T190000', extra='', title='Community program'):
    return '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:icalendar-ruby',
        'BEGIN:VTIMEZONE','TZID:America/Chicago','BEGIN:STANDARD','DTSTART:20261101T010000',
        'TZOFFSETFROM:-0500','TZOFFSETTO:-0600','RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11',
        'END:STANDARD','END:VTIMEZONE','BEGIN:VEVENT','UID:stable','DTSTAMP:20261219T000000Z',
        'DTSTART:'+start,'DTEND:'+end,'SUMMARY:'+title,extra,
        'LOCATION:Grand Island Public Library\\, 1124 W 2nd St.\\, Grand Island 68801 NE',
        'END:VEVENT','END:VCALENDAR',''])

@pytest.mark.parametrize('month,hour',[(1,0),(7,23)])
def test_shared_zone_observes_dst(month,hour):
    cal=Calendar.from_ical(payload(f'2027{month:02d}05T180000',f'2027{month:02d}05T190000'))
    assert apply_declared_calendar_timezone(cal,SOURCE)
    assert cal.walk('VEVENT')[0].decoded('DTSTART').astimezone(timezone.utc).hour==hour
    assert not apply_declared_calendar_timezone(cal,SOURCE)

@pytest.mark.parametrize('start,reason',[('20270314T023000','timezone_nonexistent'),('20271107T013000','timezone_ambiguous')])
def test_shared_dst_holds(start,reason):
    with pytest.raises(ValueError,match=reason):
        apply_declared_calendar_timezone(Calendar.from_ical(payload(start)),SOURCE)

@pytest.mark.parametrize('src',[dict(url=URL,source_key='wrong'),dict(url=URL.replace('25933','25136'),source_key=KEY),dict(url=URL+'&x=1',source_key=KEY)])
def test_closure_filter_exact_source(src):
    rows=[dict(id='closed',title='Library Closed: Holiday')]
    assert without_closure_notices(rows,src) is rows

@pytest.mark.parametrize('title',['Library Closed: Holiday','LIBRARY CLOSED: Staff In-Service'])
def test_closures_leave_other_event_facts_untouched(title):
    program=dict(id='stable',title='Library Closed Door Book Club',starts_at='2027-01-05T18:00:00Z')
    rows=[dict(id='notice',title=title),program]
    filtered=without_closure_notices(rows,SOURCE)
    assert filtered==[program] and filtered[0] is program
    assert without_closure_notices(filtered,SOURCE)==filtered

@pytest.mark.parametrize('kind',['utc','date','floating'])
def test_missing_vtimezone_never_overrides_explicit_time_contract(kind):
    cal=Calendar.from_ical(payload())
    cal.subcomponents=[component for component in cal.subcomponents if component.name!='VTIMEZONE']
    event=cal.walk('VEVENT')[0]
    if kind=='utc':
        for field in ('DTSTART','DTEND'):
            event[field].dt=event[field].dt.replace(tzinfo=timezone.utc)
    elif kind=='date':
        for field in ('DTSTART','DTEND'):
            value=event[field].dt.date();event.pop(field);event.add(field,value)
    before=cal.to_ical()
    if kind=='floating':
        with pytest.raises(ValueError,match='calendar_timezone_unresolved'):
            apply_declared_calendar_timezone(cal,SOURCE)
    else:
        assert not apply_declared_calendar_timezone(cal,SOURCE)
        assert before==cal.to_ical()
        if kind=='date':
            with pytest.raises(ValueError,match='unsupported_all_day_time'):
                parse(before.decode(),SOURCE)
        else:
            assert parse(before.decode(),SOURCE)[0]['id']=='stable'


def test_registration_refresh_stable_content():
    start=(datetime.now(timezone.utc)+timedelta(days=3)).replace(hour=18,minute=0,second=0,microsecond=0)
    raw=payload(start.strftime('%Y%m%dT%H%M%S'),(start+timedelta(hours=1)).strftime('%Y%m%dT%H%M%S'))
    assert probe(URL,raw,'ical')
    source=dict(feed_url=URL,source_key=KEY,kind='ical',platform_adapter='ical')
    with patch('roomquest.preview_worker.fetch_publisher',return_value=raw):
        first=preview_source(source)['p_events']
    with patch('roomquest.preview_worker.fetch_publisher',return_value=raw.replace('20261219T000000Z','20261220T000000Z')):
        repeat=preview_source(source)['p_events']
    assert first==repeat and len(first)==1 and first[0]['id']=='stable'
    assert first[0]['venue_address']=='1124 W 2nd St., Grand Island, NE 68801'
    with patch('roomquest.preview_worker.fetch_publisher',return_value=raw.replace('Community program','Edited program')):
        edited=preview_source(source)['p_events'][0]
    assert edited['id']==first[0]['id'] and edited!=first[0]


def test_actual_capture_shared_normalization_excludes_only_three_timed_notices(monkeypatch):
    from roomquest import preview_worker
    from roomquest.collection_window import collection_scope
    source=dict(SOURCE,collection_window=dict(version=1,start='2026-12-19T00:00:00Z',end='2027-02-17T00:00:00Z'),ical_optimization_enabled=True)
    start=datetime(2026,12,19,tzinfo=timezone.utc);end=start+timedelta(days=60)
    monkeypatch.setattr(preview_worker,'_future_datetime',lambda value:value if isinstance(value,datetime) and value.tzinfo and start<=value<=end else None)
    raw=gzip.decompress(base64.b64decode((Path(__file__).parent/'fixtures/grand_island/library.ics.gz.b64').read_text())).decode()
    with collection_scope(source):
        with patch('roomquest.thrillshare_ical.without_closure_notices',side_effect=lambda rows,source:rows):
            all_rows=parse(raw,source)
        rows=parse(raw,source)
        repeat=parse(re.sub(r'(?m)^DTSTAMP:.*$', 'DTSTAMP:20261220T000000Z',raw),source)
    notices=[row for row in all_rows if row['title'].strip().casefold().startswith('library closed:')]
    assert len(notices)==3
    assert rows==[row for row in all_rows if row not in notices]
    assert rows==repeat and len(rows)>70
    from roomquest.ical_venue_address import extract_venue_addresses
    extract_venue_addresses(rows)
    assert all('1124 W 2nd St' in row['venue_address'] and 'Grand Island, NE 68801' in row['venue_address'] for row in rows)

def test_actual_full_preview_refresh_preserves_content(monkeypatch):
    from roomquest import preview_worker
    from roomquest.collection_window import collection_scope
    source=dict(feed_url=URL,source_key=KEY,kind='ical',platform_adapter='ical',
        collection_window=dict(version=1,start='2026-12-19T00:00:00Z',end='2027-02-17T00:00:00Z'),ical_optimization_enabled=True)
    start=datetime(2026,12,19,tzinfo=timezone.utc);end=start+timedelta(days=60)
    monkeypatch.setattr(preview_worker,'_future_datetime',lambda value:value if isinstance(value,datetime) and value.tzinfo and start<=value<=end else None)
    raw=gzip.decompress(base64.b64decode((Path(__file__).parent/'fixtures/grand_island/library.ics.gz.b64').read_text())).decode()
    with collection_scope(source):
        with patch.object(preview_worker,'fetch_publisher',return_value=raw):
            first=preview_source(source)['p_events']
        with patch.object(preview_worker,'fetch_publisher',return_value=re.sub(r'(?m)^DTSTAMP:.*$', 'DTSTAMP:20261220T000000Z',raw)):
            repeat=preview_source(source)['p_events']
    assert first==repeat and len(first)==77
    assert all('Grand Island, NE 68801' in row['venue_address'] for row in first)

def test_tangipahoa_all_branches():
 for city,(street,postal,labels) in TANGIPAHOA_BRANCHES.items():
  for label in labels:
   row=dict(id='stable',venue_name=label,venue_address='');complete_address(row,dict(url=TANGIPAHOA,source_key=source_key(TANGIPAHOA)))
   assert row['venue_address']==f'{street}, {city}, LA {postal}';assert row['venue_name']==label and row['id']=='stable';assert 'lat' not in row
@pytest.mark.parametrize('label',['Ponchatoula Branch (Large) Meeting Room, Amite Branch Library','Unknown Branch Library','Online, Amite Branch Library','','Library'])
def test_unknown_or_ambiguous_held(label):
 row=dict(venue_name=label,venue_address='');complete_address(row,dict(url=TANGIPAHOA,source_key=source_key(TANGIPAHOA)));assert row['venue_address']==''
def test_no_overwrite_or_wrong_source():
 for delta in [dict(venue_address='Existing'),dict(lat=30,lng=-90),dict(venue_city='Other')]:
  row=dict(venue_name='Amite Branch Library',venue_address='');row.update(delta);before=row.copy();complete_address(row,dict(url=TANGIPAHOA,source_key=source_key(TANGIPAHOA)));assert row==before
 row=dict(venue_name='Amite Branch Library',venue_address='');complete_address(row,dict(url=TANGIPAHOA,source_key='wrong'));assert row['venue_address']==''


def test_hammond_publisher_complete_street():
    row=dict(venue_name='Community Room, Hammond Branch Library',venue_address='')
    complete_address(row,dict(url=TANGIPAHOA,source_key=source_key(TANGIPAHOA)))
    assert row['venue_address']=='314 East Thomas Street, Hammond, LA 70401'
