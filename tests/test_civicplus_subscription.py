import importlib.util
from pathlib import Path
import pytest
from icalendar import Calendar
from roomquest.registration_formats import source_key
p=Path(__file__).resolve().parents[1]/'roomquest/civicplus_subscription.py'
s=importlib.util.spec_from_file_location('civicplus_subscription',p); m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
URL=m.LAWTON_LIBRARY_FEED
LISTING='https://www.lawtonok.gov/calendar.aspx?CID=25'
INDEX='<input name="chkCalendarID" checked value="25"><a id="content_lnkiCal" href="/iCalendar.aspx">Subscribe</a>'
FEED='<a href="/common/modules/iCalendar/iCalendar.aspx?catID=25&amp;feed=calendar">Library</a>'
def test_advertised_chain_and_other_city():
 for host,cid in [('www.lawtonok.gov','25'),('city.example','14')]:
  calls=[]
  def fetch(url,accept):
   calls.append((url,accept));return FEED.replace('25',cid)
  assert m.discover(f'https://{host}/calendar.aspx?CID={cid}',INDEX.replace('25',cid),fetch)==URL.replace('www.lawtonok.gov',host).replace('25',cid)
  assert calls==[(f'https://{host}/iCalendar.aspx','text/html')]
@pytest.mark.parametrize('suffix',['CID=25&year=2026','CID=25&CID=25','CID=0','CID=1,25','EID=25','CID=25#x'])
def test_selector_preserved(suffix):
 assert m.discover(LISTING.split('?')[0]+'?'+suffix,INDEX,lambda *a:pytest.fail('unexpected fetch')) is None
@pytest.mark.parametrize('href',['https://other.example/iCalendar.aspx','/iCalendar.aspx?x=1','/iCalendar.aspx#x','/other'])
def test_index_must_be_actual_same_host(href):
 assert m.subscription_index(LISTING,f'<a href="{href}">Subscribe</a>') is None
@pytest.mark.parametrize('url',[URL.replace('25','26'),URL+'&EID=1',URL+'&catID=25',URL.replace('feed=calendar','feed=event'),URL.replace('www.lawtonok.gov','evil.example'),URL.replace('https:','http:'),URL+'#x'])
def test_exact_endpoint(url):
 assert m.subscription_endpoint('https://www.lawtonok.gov/iCalendar.aspx',f'<a href="{url}">Feed</a>','25') is None
def test_multiple_categories_and_duplicate_links():
 assert m.subscription_endpoint('https://www.lawtonok.gov/iCalendar.aspx',FEED+FEED+FEED.replace('25','26'),'25')==URL
def test_failure_propagates():
 def fail(*a):raise RuntimeError('network')
 with pytest.raises(RuntimeError,match='network'):m.discover(LISTING,INDEX,fail)
def cal(location):
 return Calendar.from_ical('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:stable\r\nDTSTART:20261225T180000Z\r\nLOCATION:'+location+'\r\nEND:VEVENT\r\nEND:VCALENDAR')
def test_location_identity_and_idempotence():
 c=cal('<p>@ Library</p><p><img src="flyer.png"></p> - 110 SW 4th Street  Lawton OK 73501')
 src=dict(feed_url=URL,source_key=source_key(URL));before=c.walk('VEVENT')[0].decoded('DTSTART')
 assert m.prepare_locations(c,src)
 e=c.walk('VEVENT')[0];assert str(e['LOCATION'])=='Library - 110 SW 4th Street Lawton OK 73501';assert str(e['UID'])=='stable';assert e.decoded('DTSTART')==before
 assert not m.prepare_locations(c,src)
@pytest.mark.parametrize('location',['Plain street','<script>x</script> - street','<div>Unknown</div>'])
def test_unreviewed_markup_preserved(location):
 c=cal(location);assert not m.prepare_locations(c,dict(feed_url=URL,source_key=source_key(URL)));assert str(c.walk('VEVENT')[0]['LOCATION'])==location
@pytest.mark.parametrize('source',[dict(feed_url=URL,source_key='wrong'),dict(feed_url=URL+'&x=1',source_key=source_key(URL))])
def test_exact_source_binding(source):
 assert not m.prepare_locations(cal('<p>@ Library</p> - street'),source)

def test_registration_preserves_receipt_and_creates_child(monkeypatch):
 import sys
 from unittest.mock import patch
 spec=importlib.util.spec_from_file_location('registration_under_test',p.parent/'feed_registration.py')
 reg=importlib.util.module_from_spec(spec);spec.loader.exec_module(reg)
 monkeypatch.setitem(sys.modules,'roomquest.civicplus_subscription',m)
 with patch.object(reg,'supabase_rpc',side_effect=[{'url':LISTING},True]) as rpc, patch.object(reg,'classify',return_value={'p_outcome':'review','p_reason':'no_reusable_calendar'}), patch.object(reg,'fetch_publisher',side_effect=[INDEX,FEED]) as fetch:
  assert reg.register('original-ticket')=={'outcome':'discovered'}
 assert rpc.call_args.args[1]=={'p_ticket':'original-ticket','p_outcome':'discovered','p_type':'ical','p_endpoint':URL}
 assert fetch.call_count==2
 assert fetch.call_args.kwargs['respect_robots'] is True
 assert fetch.call_args.kwargs['allowed_hosts']==('www.lawtonok.gov',)
 assert 'deadline_at' in fetch.call_args.kwargs

def test_mixed_physical_and_online_locations_preserved():
 from roomquest.ical_venue_address import extract_civicplus_venue_addresses
 src=dict(url=URL,source_key=source_key(URL))
 for raw,wanted in [('<p>@ Library</p><img src="flyer"> - 110 SW 4th Street Lawton OK 73501','110 SW 4th Street, Lawton, OK 73501'),('<p>@ Chick-Fil-A</p><img src="flyer"> - 2301 NW Cache Rd Lawton OK 73505','2301 NW Cache Rd, Lawton, OK 73505'),('<p>@ Online Zoom</p> - 110 SW 4th Street Lawton OK 73501','')]:
  c=cal(raw);assert m.prepare_locations(c,src)
  row=dict(venue_name=str(c.walk('VEVENT')[0]['LOCATION']),venue_address='')
  extract_civicplus_venue_addresses([row]);assert row['venue_address']==wanted
