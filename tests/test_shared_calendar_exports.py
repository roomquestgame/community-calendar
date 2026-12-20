from datetime import datetime,timedelta,timezone
from urllib.parse import quote
from icalendar import Calendar
import pytest
from roomquest.apptegy_calendar import is_subscription
from roomquest.calendar_subscription import is_calendar_subscription_url
from roomquest.feed_registration import classify
from roomquest.ics_adapter import parse,apply_declared_calendar_timezone
from roomquest.registration_formats import source_key,probe
from roomquest.ical_venue_address import complete_us_street
BASE='https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/'
def url(org='25933',query='filter_ids&section_ids'):
 return BASE+org+'/cms/events/generate_ical'+('?' + query if query else '')
def source(u):return {'url':u,'source_key':source_key(u),'calendar_subscription_version':1}
def payload(zone='America/Chicago',start=None,extra=''):
 start=start or (datetime.now(timezone.utc)+timedelta(days=2)).replace(hour=14,minute=0,second=0,microsecond=0)
 return '\r\n'.join(['BEGIN:VCALENDAR','VERSION:2.0','PRODID:icalendar-ruby','BEGIN:VTIMEZONE','TZID:'+zone,'BEGIN:STANDARD','DTSTART:20261101T020000','TZOFFSETFROM:-0500','TZOFFSETTO:-0600','END:STANDARD','END:VTIMEZONE','BEGIN:VEVENT','UID:fixture-event','SUMMARY:Library program','DTSTART:'+start.strftime('%Y%m%dT%H%M%S'),'DTEND:'+(start+timedelta(hours=1)).strftime('%Y%m%dT%H%M%S'),'LOCATION:Public Library\\, 1124 W 2nd St.\\, Grand Island 68801 NE',extra,'END:VEVENT','END:VCALENDAR'])
@pytest.mark.parametrize('org,zone',[('25933','America/Chicago'),('25136','America/Chicago'),('817','America/Los_Angeles')])
def test_all_tenants_share_registration_and_collection(org,zone,monkeypatch):
 u=url(org);body=payload(zone)
 assert is_subscription(u) and is_calendar_subscription_url(u)
 assert classify('https://publisher.example/events','<a href="'+u.replace('&','&amp;')+'">Download calendar</a>')['p_endpoint']==u
 assert probe(u,body,'ical')
 from roomquest import preview_worker
 monkeypatch.setattr(preview_worker,'fetch_publisher',lambda *a,**k:body)
 registered={**source(u),'feed_url':u,'kind':'ical','platform_adapter':'ical'}
 rows=preview_worker.preview_source(registered)['p_events']
 assert len(rows)==1 and rows[0]['timezone']==zone
 assert rows[0]['venue_address']=='1124 W 2nd St., Grand Island, NE 68801'
 assert rows[0]['lat'] is None and rows[0]['lng'] is None
 assert preview_worker.preview_source(registered)['p_events']==rows
@pytest.mark.parametrize('month,hour',[(1,20),(7,19)])
def test_clock_observes_dst(month,hour):
 c=Calendar.from_ical(payload(start=datetime(2027,month,5,14)))
 assert apply_declared_calendar_timezone(c,source(url()))
 assert c.walk('VEVENT')[0].decoded('DTSTART').astimezone(timezone.utc).hour==hour
@pytest.mark.parametrize('query',['token=abc','filter_ids=1&filter_ids=2','event_id=4','section_ids=bad','filter_ids=1&extra=2'])
def test_invalid_or_private_operations_remain_held(query):
 assert not is_subscription(url(query=query))
 assert not is_calendar_subscription_url(url(query=query))
@pytest.mark.parametrize('mutation',['wrong_host','wrong_key','wrong_prodid'])
def test_not_a_generic_vtimezone_guess(mutation):
 s=source(url());body=payload()
 if mutation=='wrong_host':s=source(url().replace('thrillshare-cmsv2.services.thrillshare.com','other.example'))
 if mutation=='wrong_key':s['source_key']='wrong'
 if mutation=='wrong_prodid':body=body.replace('icalendar-ruby','another-exporter')
 assert not apply_declared_calendar_timezone(Calendar.from_ical(body),s)
@pytest.mark.parametrize('mutation',['missing','multiple','invalid','header_conflict'])
def test_unresolved_clocks_fail_closed(mutation):
 c=Calendar.from_ical(payload())
 if mutation=='missing':c.subcomponents=[x for x in c.subcomponents if x.name!='VTIMEZONE']
 if mutation=='multiple':c.add_component(Calendar.from_ical(payload('America/Phoenix')).walk('VTIMEZONE')[0])
 if mutation=='invalid':c.walk('VTIMEZONE')[0]['TZID']='Unknown/Zone'
 if mutation=='header_conflict':c['X-WR-TIMEZONE']='America/New_York'
 with pytest.raises(ValueError,match='calendar_timezone_'):apply_declared_calendar_timezone(c,source(url()))
@pytest.mark.parametrize('extra',['RRULE:FREQ=WEEKLY','RECURRENCE-ID:20261220T140000'])
def test_no_floating_recurrence_expansion(extra):
 c=Calendar.from_ical(payload(extra=extra));before=c.to_ical()
 assert not apply_declared_calendar_timezone(c,source(url()))
 assert c.to_ical()==before
@pytest.mark.parametrize('page',['https://webflow.example/','https://wordpress.example/calendar','https://custom.example/events'])
def test_google_embeds_work_across_cms_families(page):
 cid='shared-calendar@group.calendar.google.com'
 result=classify(page,'<iframe src="https://calendar.google.com/calendar/embed?src='+quote(cid)+'"></iframe>')
 assert result['p_outcome']=='discovered'
 assert result['p_endpoint']=='https://calendar.google.com/calendar/ical/'+quote(cid,safe='')+'/public/basic.ics'
@pytest.mark.parametrize('body',['<script>const x="https://calendar.google.com/calendar/embed?src=a%40example.com"</script>','<iframe src="https://evil.example/calendar/embed?src=a%40example.com"></iframe>','<iframe src="https://calendar.google.com/calendar/event?eid=abc"></iframe>'])
def test_non_calendar_embeds_are_not_sources(body):
 assert classify('https://publisher.example/',body)['p_outcome']=='review'
def test_multiple_embeds_and_filters_are_not_widened():
 embed=lambda c:'<iframe src="https://calendar.google.com/calendar/embed?src='+c+'%40example.com"></iframe>'
 assert classify('https://publisher.example/',embed('a')+embed('b'))['p_reason']=='multiple_calendar_links'
 assert classify('https://publisher.example/?category=1',embed('a'))['p_outcome']=='review'
@pytest.mark.parametrize('line,expected',[('Library, 1124 W 2nd St., Grand Island 68801 NE','1124 W 2nd St., Grand Island, NE 68801'),('Civic Hall, 100 Main St., Another Town 10001 NY','100 Main St., Another Town, NY 10001'),('Library, Grand Island 68801 NE',None),('100 Main St., Town 68801 ZZ',None),('Online 100 Main St., Town 68801 NE',None)])
def test_postal_before_state_is_shared_evidence(line,expected):
 assert complete_us_street(line,allow_venue_prefix=True)==expected

def test_explicit_times_do_not_require_a_floating_default():
 c=Calendar.from_ical(payload())
 c.subcomponents=[x for x in c.subcomponents if x.name!='VTIMEZONE']
 for e in c.walk('VEVENT'):
  for k in ['DTSTART','DTEND']:e[k].dt=e[k].dt.replace(tzinfo=timezone.utc)
 before=c.to_ical()
 assert not apply_declared_calendar_timezone(c,source(url()))
 assert c.to_ical()==before

def test_selected_export_parameters_are_preserved():
 u=url('500','filter_ids=3,4&section_ids=18')
 assert is_subscription(u)
 r=classify('https://publisher.example/events','<a href="'+u.replace('&','&amp;')+'">Calendar</a>')
 assert r['p_endpoint']==u
 assert classify('https://publisher.example/events?section_ids=99','<a href="'+u.replace('&','&amp;')+'">Calendar</a>')['p_outcome']=='review'
