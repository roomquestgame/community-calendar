import json,unittest
from datetime import datetime,timedelta,timezone
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
from roomquest.wordpress_adapter import collect
from roomquest.preview_worker import preview_source,PreviewError


def test_ncma_uses_raleigh_wall_clock_and_exact_campus_venue():
    from roomquest.ncma_calendar import KEY, ROOT

    wall = (datetime.now(timezone.utc) + timedelta(days=2)).replace(hour=13, minute=0, second=0, microsecond=0, tzinfo=None)
    local = wall.isoformat(sep=' ')
    end = (wall + timedelta(hours=1)).isoformat(sep=' ')
    cafe = {'id': 2015, 'venue': 'West Building, NCMA Café', 'slug': 'west-building-ncma-cafe',
            'url': ROOT + '/venue/west-building-ncma-cafe/'}
    campus = {'id': 100, 'title': 'Art workshop', 'status': 'publish', 'url': ROOT + '/event/art-workshop/',
              'start_date': local, 'utc_start_date': local, 'end_date': end, 'utc_end_date': end,
              'timezone': 'UTC+0', 'description': '<p>Learn to make art.</p>', 'venue': cafe}
    offsite = dict(campus, id=101, venue={'id': 2279, 'venue': 'Moore Square, Raleigh'})
    unknown = dict(campus, id=102, venue=None)
    rows = collect({'source_key': KEY, 'feed_url': ROOT},
                   lambda *_: json.dumps({'events': [campus, offsite, unknown], 'total_pages': 1}))
    from zoneinfo import ZoneInfo
    assert len(rows) == 1
    assert datetime.fromisoformat(rows[0]['starts_at']) == wall.replace(tzinfo=ZoneInfo('America/New_York'))
    assert rows[0]['venue_address'] == '2110 Blue Ridge Road, Raleigh, NC, 27607'
    assert rows[0]['lat'] is None
    assert 'West Building, NCMA Café' in rows[0]['description']
    assert 'Learn to make art.' in rows[0]['description']

def event(i=1):
 start=datetime.now(timezone.utc)+timedelta(days=2)
 return {'id':i,'title':'Public concert','utc_start_date':start.isoformat(),'utc_end_date':(start+timedelta(hours=2)).isoformat(),
 'url':'https://venue.example.org/event/'+str(i),'venue':{'venue':'Hall','address':'12 Main St','city':'Raleigh','state':'NC','geo_lat':35.8,'geo_lng':-78.6},'categories':[{'name':'Music'}]}


def test_lewis_ginter_supplies_the_garden_address_only_for_missing_venues():
    from roomquest.wordpress_adapter import _lewis_ginter_events

    at_garden = {'title': 'Public garden workshop', 'start_date': '2027-01-12 13:00:00',
                 'end_date': '2027-01-12 15:00:00', 'venue': []}
    offsite = dict(at_garden, venue={'venue': 'Other Hall'})
    members = dict(at_garden, title='Members-Only Preview')
    multiday = dict(at_garden, end_date='2027-01-13 15:00:00')
    rows = _lewis_ginter_events({'events': [at_garden, offsite, members, multiday]})['events']
    assert len(rows) == 2
    assert rows[0]['venue']['address'] == '1800 Lakeside Avenue'
    assert rows[1]['venue'] == offsite['venue']


def test_virginia_rep_preserves_multiple_performances_on_the_same_day():
    from calendar import monthrange
    from zoneinfo import ZoneInfo
    from roomquest.richmond_performances import ZONE, parse_month

    zone = ZoneInfo(ZONE)
    now = datetime.now(zone)
    show_day = (now + timedelta(days=2)).date()
    month = show_day.replace(day=1)
    performances = ''.join(
        f'<li class="performance"><div class="action__time">'
        f'<a href="https://tickets.va-rep.org/42/{i}">{hour}</a></div>'
        '<p class="venue__title">November Theatre</p>'
        '<p class="venue__address">114 West Broad Street Richmond, Virginia 23220</p></li>'
        for i, hour in ((1, '2:00pm'), (2, '7:30pm'))
    )
    event = ('<ul class="events"><li class="event"><a href="https://va-rep.org/events/test/">'
             '<span class="event__title">Test Show</span></a>'
             f'<ul class="performances">{performances}</ul></li></ul>')
    cells = []
    for number in range(1, monthrange(month.year, month.month)[1] + 1):
        midnight = datetime(month.year, month.month, number, tzinfo=zone)
        markup = event if midnight.date() == show_day else ''
        cells.append(f'<div class="day" id="day-{int(midnight.timestamp())}">{markup}</div>')
    rows = parse_month('<main class="month">' + ''.join(cells) + '</main>', month, now)
    assert [row['id'] for row in rows] == ['va-rep-42-1', 'va-rep-42-2']
    assert [datetime.fromisoformat(row['starts_at']).astimezone(zone).hour for row in rows] == [14, 19]
    assert all(row['venue_address'] == '114 West Broad Street, Richmond, VA 23220' for row in rows)
    assert all(row['ends_at'] is None for row in rows)

class WordPressTests(unittest.TestCase):
 def test_endpoint_preserves_filters_and_does_not_duplicate_path(self):
  calls=[]
  def fetch(url,accept):
   calls.append(url);return json.dumps({'events':[event()], 'total_pages':1})
  rows=collect({'feed_url':'https://venue.example.org/wp-json/tribe/events/v1/events/?organizer=12&per_page=50'},fetch)
  u=urlsplit(calls[0]);q=parse_qs(u.query)
  self.assertEqual(u.path.count('/wp-json/'),1);self.assertEqual(q['organizer'],['12']);self.assertEqual(q['per_page'],['100'])
  self.assertEqual(rows[0]['id'],'1');self.assertEqual(rows[0]['lat'],35.8)
 def test_root_and_complete_pagination(self):
  calls=[]
  def fetch(url,accept):
   calls.append(url);p=int(parse_qs(urlsplit(url).query)['page'][0]);return json.dumps({'events':[event(p)],'total_pages':2,'next_rest_url':'http://127.0.0.1/' if p==1 else None})
  rows=collect({'feed_url':'https://venue.example.org'},fetch)
  self.assertEqual(len(rows),2);self.assertEqual(len(calls),2);self.assertTrue(all(urlsplit(u).hostname=='venue.example.org' for u in calls))
 def test_over_budget_is_failure(self):
  with self.assertRaisesRegex(ValueError,'pagination_limit'):
   collect({'feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[event()],'total_pages':6}))
 def test_successful_empty_remains_healthy(self):
  self.assertEqual(collect({'feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[],'total_pages':0})),[])
 def test_invalid_event_is_not_confirmed_empty(self):
  e=event();e['utc_end_date']='2001-01-01T00:00:00Z'
  with self.assertRaisesRegex(ValueError,'invalid_event_end'):
   collect({'feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
 def test_missing_geometry_keeps_actual_venue_for_shared_cache(self):
  e=event();e['venue'].pop('geo_lat');e['venue'].pop('geo_lng')
  rows=collect({'feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
  self.assertIsNone(rows[0]['lat']);self.assertIn('Raleigh',rows[0]['venue_address'])
 def test_registered_mapsee_dispatch_uses_wordpress_family(self):
  source={'source_key':'municipal_mapsee_fixture','feed_url':'https://venue.example.org','kind':'json','platform_adapter':'wordpress'}
  with patch('roomquest.mapsee_adapter.profiles',return_value={source['source_key']:{'url':source['feed_url'],'type':'tribe'}}),patch('roomquest.preview_worker.fetch_publisher',return_value=json.dumps({'events':[event()],'total_pages':1})) as fetch:
   result=preview_source(source);self.assertEqual(result['p_source_key'],source['source_key']);self.assertEqual(len(result['p_events']),1);self.assertTrue(fetch.call_args.kwargs['respect_robots'])
 def test_unregistered_mapsee_cannot_fetch(self):
  with patch('roomquest.mapsee_adapter.profiles',return_value={}),patch('roomquest.preview_worker.fetch_publisher') as fetch:
   with self.assertRaisesRegex(PreviewError,'unregistered_mapsee_source'):preview_source({'source_key':'municipal_mapsee_bad','feed_url':'https://venue.example.org','kind':'json','platform_adapter':'wordpress'})
   fetch.assert_not_called()
 def test_all_checkpoints_precede_success(self):
  from roomquest.preview_worker import _process_claimed_source
  source={'source_key':'municipal_mapsee_fixture','feed_url':'https://venue.example.org','kind':'json','platform_adapter':'wordpress'}
  def fetch(url,*args,**kwargs):
   page=int(parse_qs(urlsplit(url).query)['page'][0])
   return json.dumps({'events':[event(i) for i in range((page-1)*100,page*100)],'total_pages':2})
  def rpc(name,payload):
   return len(payload['p_events']) if name.endswith('record_staged_events') else None
  with patch('roomquest.mapsee_adapter.profiles',return_value={source['source_key']:{'url':source['feed_url'],'type':'tribe'}}),patch('roomquest.preview_worker.fetch_publisher',side_effect=fetch),patch('roomquest.preview_worker.supabase_rpc',side_effect=rpc) as db:
   result=_process_claimed_source(source)
   self.assertEqual(result,{'complete':1,'failed':0,'staged':200})
   self.assertEqual([c.args[0] for c in db.call_args_list],['community_collector_record_staged_events']*10+['community_collector_record_preview'])
   self.assertEqual(db.call_args_list[-1].args[1]['p_future_count'],200)
 def test_failed_checkpoint_never_reports_complete(self):
  from roomquest.preview_worker import _process_claimed_source
  source={'source_key':'municipal_mapsee_fixture'}
  output={'p_source_key':source['source_key'],'p_events':[{'title':str(i)} for i in range(101)],'p_error':None}
  with patch('roomquest.preview_worker.preview_source',return_value=output),patch('roomquest.preview_worker.supabase_rpc',side_effect=[100,PreviewError('database_unavailable'),None]) as db:
   result=_process_claimed_source(source)
   self.assertEqual(result['failed'],1);self.assertEqual(result['complete'],0)
   self.assertEqual(db.call_args_list[-1].args[1]['p_error'],'database_unavailable')

class ParksTests(unittest.TestCase):
 def test_madison_zone_fallback_requires_matching_official_detail(self):
  import copy
  from zoneinfo import ZoneInfo
  day=(datetime.now(timezone.utc)+timedelta(days=2)).date()
  start=f'{day} 18:00:00';end=f'{day} 19:00:00'
  e=event();e.update(status='publish',timezone='UTC+0',url='https://venue.example.org/calendar/event/',
   start_date=start,end_date=end,utc_start_date=start,utc_end_date=end)
  source={'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org','timezone':'America/Chicago'}
  page=f'<h1 class="tribe-events-single-event-title">Public concert</h1><div class="tribe-events-schedule"><span class="tribe-event-date-start">{day:%B %d} @ 6:00 pm</span><span class="tribe-event-time">7:00 pm</span></div><div class="tribe-events-start-time" title="{day}"></div>'
  calls=[]
  def fetch(url,accept):
   calls.append((url,accept));return page if accept=='text/html' else json.dumps({'events':[copy.deepcopy(e)]})
  row=collect(source,fetch)[0]
  self.assertEqual(datetime.fromisoformat(row['starts_at']),datetime.fromisoformat(start).replace(tzinfo=ZoneInfo('America/Chicago')))
  self.assertEqual(row['timezone'],'America/Chicago');self.assertEqual(len(calls),2)
  for bad in (page.replace('Public concert','Wrong event'),page.replace(str(day),str(day-timedelta(days=1))),page.replace('6:00 pm','5:00 pm'),page.replace('7:00 pm','8:00 pm')):
   with self.subTest(page=bad),self.assertRaisesRegex(ValueError,'publisher_timezone_review_required'):
    collect(source,lambda u,a:bad if a=='text/html' else json.dumps({'events':[e]}))
  e['url']='https://other.example.org/calendar/event/'
  with self.assertRaisesRegex(ValueError,'publisher_timezone_review_required'):
   collect(source,fetch)
 def test_actual_madison_api_timezone_requires_review(self):
  # Factual fields captured from live API Nov 5; no prose/coordinate fixture.
  e=event();e.update(status='publish',timezone='UTC+0',
   start_date='2026-11-17 18:00:00',end_date='2026-11-17 19:00:00',
   utc_start_date='2026-11-17 18:00:00',utc_end_date='2026-11-17 19:00:00')
  source={'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org','timezone':'America/Chicago'}
  with self.assertRaisesRegex(ValueError,'publisher_timezone_review_required'):
   collect(source,lambda *_:json.dumps({'events':[e]}))
  # Its UTC+0 representations are internally consistent, but disagree with
  # the reviewed Iowa source timezone. No six-hour correction is invented.
  # Without a reviewed zone the WordPress UTC+0 default is held, not published.
  del source['timezone']
  self.assertEqual(collect(source,lambda *_:json.dumps({'events':[e]})),[])
 def test_madison_conflicting_local_and_utc_times_fail_without_guessing(self):
  from zoneinfo import ZoneInfo
  source={'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org'}
  e=event();e.update(status='publish',timezone='America/Chicago')
  for field in ('start_date','end_date'):
   instant=datetime.fromisoformat(e['utc_'+field])
   e[field]=instant.astimezone(ZoneInfo('America/Chicago')).replace(tzinfo=None).isoformat()
  self.assertEqual(len(collect(source,lambda *_:json.dumps({'events':[e]}))),1)
  for field in ('start_date','end_date'):
   bad=dict(e);bad[field]=datetime.fromisoformat(e['utc_'+field]).replace(tzinfo=None).isoformat()
   with self.subTest(field=field),self.assertRaisesRegex(ValueError,'publisher_schedule_conflict'):
    collect(source,lambda *_:json.dumps({'events':[bad]}))
 def test_shared_wordpress_narrative_is_clean_and_bounded(self):
  e=event();e.update(status='publish',description='<p>Learn &amp; build.</p><script>bad()</script><p>Bring tools.</p>')
  for key in ('madison_county_parks_ia','nebraska_game_parks','municipal_mapsee_fixture'):
   rows=collect({'source_key':key,'feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
   self.assertEqual(rows[0]['description'],'Learn & build.\nBring tools.')
  e['description']='x'*12001
  rows=collect({'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
  self.assertEqual(len(rows[0]['description']),12000)
 def test_madison_missing_or_malformed_prose_is_not_invented(self):
  source={'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org'}
  for value in (None,''):
   e=event();e.update(status='publish',description=value)
   self.assertEqual(collect(source,lambda *_:json.dumps({'events':[e]}))[0]['description'],'')
  e['description']={'rendered':'wrong API shape'}
  with self.assertRaisesRegex(ValueError,'invalid_wordpress_description'):
   collect(source,lambda *_:json.dumps({'events':[e]}))
 def test_madison_worker_carries_narrative_to_staging_without_extra_fetch(self):
  source={'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org','kind':'json','platform_adapter':'wordpress'}
  e=event();e.update(status='publish',description='<p>Learn basket weaving.</p>')
  with patch('roomquest.preview_worker.fetch_publisher',return_value=json.dumps({'events':[e]})) as fetch:
   result=preview_source(source)
  self.assertEqual(result['p_events'][0]['description'],'Learn basket weaving.')
  self.assertEqual(result['p_events'][0]['venue_address'],'12 Main St, Raleigh, NC')
  self.assertEqual(fetch.call_count,1)
 def test_parks_preserve_timezone_and_address_but_reject_nonpublic_records(self):
  source={'source_key':'nebraska_game_parks','feed_url':'https://calendar.outdoornebraska.gov/wp-json/tribe/events/v1/events'}
  good=event();good.update(status='publish',timezone='America/Denver')
  good['venue']['stateprovince']=good['venue'].pop('state')
  bad=[dict(good,**patch) for patch in ({'status':'draft'},{'is_virtual':True},{'hide_from_listings':True},{'event_status':'cancelled'},{'all_day':True})]
  rows=collect(source,lambda *_:json.dumps({'events':[good]+bad,'total_pages':1}))
  self.assertEqual(len(rows),1);self.assertEqual(rows[0]['timezone'],'America/Denver')
  self.assertIn('NC',rows[0]['venue_address']);self.assertEqual(rows[0]['lat'],35.8)
 def test_custom_json_source_receives_worker_deadline(self):
  from roomquest.preview_worker import _process_claimed_source
  source={'source_key':'madison_county_parks_ia','kind':'json','platform_adapter':'wordpress'}
  with patch('roomquest.preview_worker.preview_source',return_value={'p_source_key':source['source_key'],'p_events':[],'p_error':None}) as preview,patch('roomquest.preview_worker.supabase_rpc'):
   _process_claimed_source(source)
   self.assertIn('deadline_at',preview.call_args.kwargs)

if __name__=='__main__':unittest.main()


class WordPressOffsetTests(unittest.TestCase):
 def test_fixed_offset_timezone_with_utc_dates(self):
  e=event();e.update(status='publish',timezone='UTC+0')
  self.assertEqual(collect({'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]})),[])
  for zone,expected in [('UTC-6','Etc/GMT+6'),('UTC+5.5','UTC')]:
   with self.subTest(zone=zone):
    e=event();e.update(status='publish',timezone=zone)
    rows=collect({'source_key':'madison_county_parks_ia','feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
    self.assertEqual(rows[0]['timezone'],expected)
    self.assertEqual(rows[0]['starts_at'],e['utc_start_date'])

 def test_park_publisher_gps_survives_highway_address(self):
  e=event();e.update(status='publish',timezone='America/Denver')
  e['venue'].update(address='210615 NE-71',city='Gering',state='Nebraska')
  rows=collect({'source_key':'nebraska_game_parks','feed_url':'https://venue.example.org'},lambda *_:json.dumps({'events':[e]}))
  self.assertEqual(rows[0]['lat'],35.8)


class MarylandCalendarTests(unittest.TestCase):
 def setUp(self):
  from roomquest import maryland_sources
  self.md = maryland_sources
  self.start = (datetime.now(timezone.utc) + timedelta(days=2)).astimezone(
   maryland_sources.ZoneInfo(maryland_sources.ZONE)).replace(hour=14, minute=0, second=0, microsecond=0)
  self.end = self.start + timedelta(hours=2)

 def test_parks_uses_public_category_and_occurrence_address(self):
  md = self.md
  url = md.PG_ROOT + '/event_list/public-concert'
  source = {'source_key': md.PG_PARKS, 'feed_url': md.PG_ROOT, 'kind': 'json',
            'platform_adapter': 'wordpress', 'timezone': md.ZONE}
  event_data = {'id': 42, 'status': 'publish', 'title': 'Public concert', 'url': url, 'venue': [],
                'timezone': md.ZONE, 'categories': [{'name': 'Music'}], 'description': '<p>Local bands.</p>',
                'start_date': self.start.replace(tzinfo=None).isoformat(),
                'end_date': self.end.replace(tzinfo=None).isoformat(),
                'utc_start_date': self.start.astimezone(timezone.utc).isoformat(),
                'utc_end_date': self.end.astimezone(timezone.utc).isoformat()}
  detail = f"""<link rel="canonical" href="{url}"><div class="addeventatc">
   <span class="start">{self.start.strftime('%A, %B %d, %Y %I:%M %p')}</span>
   <span class="end">{self.end.strftime('%m/%d/%Y %I:%M %p')}</span></div>
   <div class="event-location"><p><a href="/facilities/example">Public Hall</a></p>
   <a href="https://maps.google.com/maps?q=10+Main+Street%2C+Bowie%2C+MD%2C+USA">Map</a></div>"""
  def fetch(address, accept, **kwargs):
   self.assertTrue(kwargs['respect_robots'])
   if accept == 'text/html':
    self.assertEqual(address, url)
    return detail
   query = parse_qs(urlsplit(address).query)
   self.assertEqual(query['per_page'], ['50'])
   self.assertEqual(query['categories'], ['540'])
   return json.dumps({'events': [event_data], 'total': 1, 'total_pages': 1})
  with patch('roomquest.preview_worker.fetch_publisher', side_effect=fetch):
   result = preview_source(source)
   record = result['p_events'][0]
   self.assertEqual(record['id'], '42')
   self.assertEqual(record['venue_address'], '10 Main Street, Bowie, MD')
   self.assertEqual(record['venue_name'], 'Public Hall')
   self.assertIsNone(record['lat'])
   self.assertEqual(record['description'], 'Local bands.')
   self.assertEqual(record['publisher_categories'], ['Music'])
   detail = detail.replace('class="event-location"', 'class="unrelated"')
   with self.assertRaisesRegex(PreviewError, 'venue_extraction_unavailable'):
    preview_source(source)

 def test_parks_large_snapshot_does_not_return_a_partial_success(self):
  md = self.md
  source = {'source_key': md.PG_PARKS, 'feed_url': md.PG_ROOT, 'kind': 'json',
            'platform_adapter': 'wordpress', 'timezone': md.ZONE}
  with self.assertRaisesRegex(ValueError, 'pagination_limit'):
   md.collect_wordpress(source, lambda *_: json.dumps({'events': [], 'total': 372, 'total_pages': 8}))

 def test_state_portal_admits_park_venues_only(self):
  from icalendar import Calendar, Event
  md = self.md
  calendar = Calendar()
  calendar.add('prodid', '-//Test//EN')
  calendar.add('version', '2.0')
  for i, location in enumerate(('Pavilion,Example State Park 10 Main Street,Bowie,MD 20715',
                                'County Office,10 Main Street,Bowie,MD 20715')):
   e = Event()
   e.add('uid', f'event-{i}')
   e.add('summary', 'Accessible fishing' if i == 0 else 'Agency meeting')
   e.add('description', f'https://go.activecalendar.com/doit-md/event/event-{i}/')
   e.add('location', location)
   e.add('dtstart', self.start)
   e.add('dtend', self.end)
   calendar.add_component(e)
  source = {'source_key': md.DNR, 'feed_url': md.DNR_FEED, 'kind': 'ical',
            'platform_adapter': 'ical', 'timezone': md.ZONE}
  records = md.collect_ics(source, lambda *_: calendar.to_ical().decode())
  self.assertEqual([row['id'] for row in records], ['event-0'])
  self.assertEqual(records[0]['event_url'], 'https://go.activecalendar.com/doit-md/event/event-0/')
  self.assertEqual(records[0]['venue_address'], '10 Main Street, Bowie, MD 20715')

 def test_library_requires_exact_branch_feed_and_complete_event_address(self):
  md = self.md
  self.assertEqual(md.library_venue('East Columbia Branch, 6600 Cradlerock Way, Columbia, MD, 21045, US'),
                   ('East Columbia Branch', ('6600 Cradlerock Way, Columbia, MD 21045', 'Columbia')))
  self.assertIsNone(md.library_venue('East Columbia Branch'))
  with self.assertRaisesRegex(ValueError, 'unregistered_maryland_source'):
   md.collect_ics({'source_key': 'howard_library_east_columbia_md', 'kind': 'ical',
                   'platform_adapter': 'ical', 'timezone': md.ZONE,
                   'feed_url': 'https://howardcounty.librarycalendar.com/events/feed/ical'},
                  lambda *_: self.fail('unregistered feed was requested'))

 def test_park_and_maryland_html_sources_finalize_with_v3(self):
  from roomquest.preview_worker import _process_claimed_source
  md = self.md
  for key, kind, adapter in ((md.PG_PARKS, 'json', 'wordpress'), (md.ARTS, 'json', 'wordpress'),
                             (md.SAVAGE, 'html', 'html'), (md.HISTORY, 'html', 'html')):
   with self.subTest(key=key), patch('roomquest.preview_worker.preview_source') as preview, \
        patch('roomquest.preview_worker.supabase_rpc', side_effect=[0, None]) as rpc:
    preview.return_value = {'p_source_key': key, 'p_samples': [], 'p_future_count': 0,
                            'p_venue_count': 0, 'p_error': None, 'p_events': [],
                            'p_parser_capability': 'publisher_event_candidates_v1'}
    result = _process_claimed_source({'source_key': key, 'kind': kind, 'platform_adapter': adapter})
    self.assertEqual(result['complete'], 1)
    self.assertEqual(rpc.call_args.args[0], 'community_collector_record_preview_v3')
    self.assertEqual(rpc.call_args.args[1]['p_parser_capability'], 'publisher_event_candidates_v1')


def test_registered_query_route_preserves_endpoint_and_checks_public_status():
    from hashlib import md5
    feed = 'https://venue.example.org/calendar/?rest_route=%2Ftribe%2Fevents%2Fv1%2Fevents'
    key = 'municipal_' + md5(('feed_registration:' + feed).encode()).hexdigest()[:24]
    requested = []
    def fetch(url, accept):
        requested.append(urlsplit(url))
        return json.dumps({'events': [dict(event(1), status='publish'), dict(event(2), status='draft')]})
    rows = collect({'source_key': key, 'feed_url': feed}, fetch)
    assert [str(r['id']) for r in rows] == ['1']
    assert requested[0].path == '/calendar/'
    assert parse_qs(requested[0].query)['rest_route'] == ['/tribe/events/v1/events']


def test_tribe_excludes_explicit_cancellation_suffix_in_both_public_modes():
    from roomquest.mapsee_adapter import parse_tribe

    rows = [
        dict(event(1), status='publish', title='Afro-Cuban Jazz &#8211; CANCELED'),
        dict(event(2), status='publish', title='Wine + Dine – Cancelled'),
        dict(event(3), status='publish', event_status='cancelled'),
        dict(event(4), status='publish', title='Cancelled Flights – a jazz concert'),
    ]
    for strict_public in (False, True):
        result = parse_tribe({'events': rows}, strict_public=strict_public)
        assert [row['id'] for row in result] == ['4']
