from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from icalendar import Calendar
import pytest
from roomquest.ics_adapter import apply_declared_calendar_timezone
from roomquest.preview_worker import preview_source
from roomquest.registration_formats import probe,source_key
from roomquest.reviewed_venue_addresses import complete_address,TANGIPAHOA,TANGIPAHOA_BRANCHES
from roomquest.thrillshare_ical import KEY,URL,prepare_calendar
SOURCE=dict(url=URL,source_key=KEY)
def payload(start='20270105T180000',end='20270105T190000',extra='',title='Community program'):
 return '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:icalendar-ruby','BEGIN:VTIMEZONE','TZID:America/Chicago','BEGIN:STANDARD','DTSTART:20261101T010000','TZOFFSETFROM:-0500','TZOFFSETTO:-0600','RRULE:FREQ=YEARLY;BYDAY=1SU;BYMONTH=11','END:STANDARD','END:VTIMEZONE','BEGIN:VEVENT','UID:stable','DTSTAMP:20261219T000000Z','DTSTART:'+start,'DTEND:'+end,'SUMMARY:'+title,extra,'LOCATION:Grand Island Public Library\\, 1124 W 2nd St.\\, Grand Island 68801 NE','END:VEVENT','END:VCALENDAR',''])
@pytest.mark.parametrize('month,hour',[('01',0),('07',23)])
def test_zone(month,hour):
 c=Calendar.from_ical(payload(f'2027{month}05T180000',f'2027{month}05T190000'));assert prepare_calendar(c,SOURCE);assert apply_declared_calendar_timezone(c,SOURCE)
 assert c.walk('VEVENT')[0].decoded('DTSTART').astimezone(timezone.utc).hour==hour
 assert not apply_declared_calendar_timezone(c,SOURCE)
@pytest.mark.parametrize('start,reason',[('20270314T023000','timezone_nonexistent'),('20271107T013000','timezone_ambiguous')])
def test_dst_holds(start,reason):
 c=Calendar.from_ical(payload(start));prepare_calendar(c,SOURCE)
 with pytest.raises(ValueError,match=reason):apply_declared_calendar_timezone(c,SOURCE)
@pytest.mark.parametrize('src',[dict(url=URL,source_key='wrong'),dict(url=URL.replace('25933','25136'),source_key=KEY),dict(url=URL+'&x=1',source_key=KEY)])
def test_source_bound(src):
 c=Calendar.from_ical(payload());before=c.to_ical();assert not prepare_calendar(c,src);assert c.to_ical()==before
@pytest.mark.parametrize('old,new',[('icalendar-ruby','different'),('TZID:America/Chicago','TZID:America/New_York'),('BEGIN:VEVENT','X-WR-TIMEZONE:America/New_York\r\nBEGIN:VEVENT')])
def test_changed_contract(old,new):
 with pytest.raises(ValueError,match='thrillshare_calendar_timezone_contract_changed'):prepare_calendar(Calendar.from_ical(payload().replace(old,new)),SOURCE)
@pytest.mark.parametrize('field',['RRULE:FREQ=WEEKLY','RDATE:20270112T180000','EXDATE:20270112T180000','RECURRENCE-ID:20270105T180000'])
def test_recurrence_held(field):
 with pytest.raises(ValueError,match='thrillshare_finite_calendar_contract_changed'):prepare_calendar(Calendar.from_ical(payload(extra=field)),SOURCE)
def test_explicit_utc_and_date_unchanged():
 for raw in [payload('20270105T180000Z','20270105T190000Z'),payload().replace('DTSTART:20270105T180000','DTSTART;VALUE=DATE:20270105').replace('DTEND:20270105T190000','DTEND;VALUE=DATE:20270106'),payload().replace('DTSTART:','DTSTART;TZID=America/New_York:').replace('DTEND:','DTEND;TZID=America/New_York:')]:
  c=Calendar.from_ical(raw);before=c.walk('VEVENT')[0].to_ical();prepare_calendar(c,SOURCE);assert not apply_declared_calendar_timezone(c,SOURCE);assert before==c.walk('VEVENT')[0].to_ical()
@pytest.mark.parametrize('title',['Library Closed: Holiday','LIBRARY CLOSED: Staff In-Service'])
def test_closures(title):
 c=Calendar.from_ical(payload(title=title));prepare_calendar(c,SOURCE);assert not c.walk('VEVENT')
 c=Calendar.from_ical(payload(title='Library Closed Door Book Club'));prepare_calendar(c,SOURCE);assert c.walk('VEVENT')
def test_registration_refresh_stable_content():
 start=(datetime.now(timezone.utc)+timedelta(days=3)).replace(hour=18,minute=0,second=0,microsecond=0)
 raw=payload(start.strftime('%Y%m%dT%H%M%S'),(start+timedelta(hours=1)).strftime('%Y%m%dT%H%M%S'));assert probe(URL,raw,'ical')
 source=dict(feed_url=URL,source_key=KEY,kind='ical',platform_adapter='ical')
 with patch('roomquest.preview_worker.fetch_publisher',return_value=raw):first=preview_source(source)['p_events']
 with patch('roomquest.preview_worker.fetch_publisher',return_value=raw.replace('20261219T000000Z','20261220T000000Z')):repeat=preview_source(source)['p_events']
 assert first==repeat;assert len(first)==1;assert first[0]['id']=='stable';assert first[0]['venue_address']=='1124 W 2nd St., Grand Island, NE 68801'
 assert first[0]['lat'] is None and first[0]['lng'] is None
 with patch('roomquest.preview_worker.fetch_publisher',return_value=raw.replace('Community program','Edited program')):edited=preview_source(source)['p_events'][0]
 assert edited['id']==first[0]['id'] and edited!=first[0]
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

def test_multiple_or_missing_zones_are_held():
 raw=payload();zone=raw[raw.index('BEGIN:VTIMEZONE'):raw.index('BEGIN:VEVENT')]
 for changed in [raw.replace(zone,''),raw.replace(zone,zone+zone)]:
  with pytest.raises(ValueError,match='thrillshare_calendar_timezone_contract_changed'):
   prepare_calendar(Calendar.from_ical(changed),SOURCE)

def test_grand_island_mapping_is_exact():
 label='Grand Island Public Library, 1124 W 2nd St., Grand Island 68801 NE'
 for src,name in [(dict(url=URL,source_key='wrong'),label),(SOURCE,'Offsite '+label),(SOURCE,'Grand Island Public Library')]:
  row=dict(venue_name=name,venue_address='');complete_address(row,src);assert row['venue_address']==''
 row=dict(venue_name=label,venue_address='Different published street');before=row.copy();complete_address(row,SOURCE);assert row==before
