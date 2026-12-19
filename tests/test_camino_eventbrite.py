from datetime import date
from pathlib import Path
import unittest
from roomquest import camino_eventbrite as c
from roomquest.collection_window import collection_scope

FIX=Path(__file__).with_name('fixtures')
class CaminoTests(unittest.TestCase):
 def setUp(self):
  self.listing=(FIX/'camino.html').read_text()
  self.body=(FIX/'eventbrite_eagle.html').read_text()
  self.row=c.manifest(c.SOURCE,self.listing)['2003376983487']
 def test_manifest_includes_both_cities_and_all40(self):
  rows=c.manifest(c.SOURCE,self.listing)
  self.assertEqual(len(rows),40)
  self.assertEqual({r['city'] for r in rows.values()},{'Eagle Pass','Lytle'})
  self.assertEqual(self.row['date'],date(2027,1,21))
 def test_production_parser_exact_venue_and_clocks(self):
  rows=c.parse_detail(self.row,self.body)
  self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]['starts_at'],'2027-01-21T14:30:00+00:00')
  self.assertEqual(rows[0]['ends_at'],'2027-01-21T22:30:00+00:00')
  self.assertEqual(rows[0]['venue_city'],'Eagle Pass')
  self.assertIsNone(rows[0]['lat'])
  self.assertIn('2644 Encino Park Drive',rows[0]['venue_address'])
 def test_window_filters_only_explicit_dates(self):
  with collection_scope({'collection_window':{'version':1,'start':'2026-12-19T00:00:00Z','end':'2027-02-17T00:00:00Z'}}):
   rows=c.selected(c.SOURCE,self.listing)
  self.assertEqual(len(rows),6)
  self.assertEqual(sum(r['city']=='Eagle Pass' for r in rows),3)
 def test_wrong_organizer_rejected(self):
  with self.assertRaisesRegex(ValueError,'organizer_unverified'):
   c.parse_detail(self.row,self.body.replace('109894758901','109894758902'))
 def test_wrong_event_rejected(self):
  with self.assertRaisesRegex(ValueError,'detail_identity_unverified'):
   c.parse_detail(dict(self.row,id='2003376983488'),self.body)
 def test_wrong_city_rejected(self):
  with self.assertRaisesRegex(ValueError,'venue_unverified'):
   c.parse_detail(dict(self.row,city='Lytle'),self.body)
 def test_wrong_date_rejected(self):
  with self.assertRaisesRegex(ValueError,'schedule_conflict'):
   c.parse_detail(dict(self.row,date=date(2027,1,22)),self.body)
 def test_scope_is_not_general_eventbrite(self):
  self.assertIsNone(c.manifest('https://elsewhere.example/',self.listing))
  self.assertIsNone(c.event_id('https://www.eventbrite.com.evil/e/2003376983487'))
  self.assertIsNone(c.event_id('https://www.eventbrite.com:443/e/2003376983487'))
 def test_missing_date_holds_whole_manifest(self):
  with self.assertRaisesRegex(ValueError,'date_unverified'):
   c.manifest(c.SOURCE,self.listing.replace('January 21, 2027','Date to be confirmed'))

class IntegrationTests(unittest.TestCase):
 def test_checkpoint_resume_and_native_proof(self):
  from roomquest import registered_html_checkpoint as checkpoint
  from roomquest import registered_native_content as native
  source={'source_key':c.SOURCE_KEY,'feed_url':c.SOURCE,'kind':'html','platform_adapter':'html',
          native.CAPABILITY:1,native.HTML_CAPABILITY:1,'registered_html_checkpoint_version':1,
          'collection_window':{'version':1,'start':'2026-12-19T00:00:00Z','end':'2027-02-17T00:00:00Z'}}
  pages={c.SOURCE:(FIX/'camino.html').read_text()}
  for path in FIX.glob('eventbrite_2*.html'):
   pages['https://www.eventbrite.com/e/'+path.stem.removeprefix('eventbrite_')]=path.read_text()
  calls=[]
  def fetch(url,accept):
   calls.append(url)
   return pages[url]
  with collection_scope(source):
   first=checkpoint.collect_chunk(source,fetch,max_requests=2)
   self.assertFalse(first['complete'])
   second=checkpoint.collect_chunk(source,fetch,checkpoint=first['checkpoint'],max_requests=8)
   self.assertTrue(second['complete'])
   self.assertEqual(len(second['events']),6)
   for row in second['events']:
    native.validate_record(row,source)
   final=checkpoint.collect_chunk(source,lambda *_:self.fail('fresh replay fetched'),checkpoint=second['checkpoint'])
  self.assertEqual(final['events'],second['events'])
  self.assertEqual(len(calls),7)
  self.assertEqual(len(set(calls)),7)
 def test_registration_actual_parser(self):
  from unittest.mock import patch
  from time import monotonic
  from roomquest import feed_registration
  pages={c.SOURCE:(FIX/'camino.html').read_text()}
  for path in FIX.glob('eventbrite_2*.html'):
   pages['https://www.eventbrite.com/e/'+path.stem.removeprefix('eventbrite_')]=path.read_text()
  def fetch(url,accept,**kwargs):
   self.assertTrue(kwargs['respect_robots'])
   self.assertEqual(kwargs['allowed_hosts'],('www.eventbrite.com',))
   return pages[url]
  with collection_scope({'collection_window':{'version':1,'start':'2026-12-19T00:00:00Z','end':'2027-02-17T00:00:00Z'}}),patch.object(feed_registration,'fetch_publisher',side_effect=fetch):
   result=feed_registration.verify_html_calendar(c.SOURCE,pages[c.SOURCE],monotonic()+30)
  self.assertEqual(result['p_outcome'],'verified')

class BoundaryTests(unittest.TestCase):
 def test_unreviewed_manifest_fails_explicitly(self):
  body=(FIX/'camino.html').read_text().replace('2003376983487','2003376983488')
  with self.assertRaisesRegex(ValueError,'unreviewed_event_id'):
   c.manifest(c.SOURCE,body)
 def test_reviewed_but_not_advertised_task_is_not_verified(self):
  body=(FIX/'camino.html').read_text().replace('2003376983487','2003377025613')
  # A duplicate pointing at another date also holds rather than admitting a task.
  with self.assertRaisesRegex(ValueError,'manifest_conflict'):
   c.verified_detail_host(c.SOURCE,body,'https://www.eventbrite.com/e/2003376983487')
 def test_transport_source_identity_bound(self):
  from roomquest.registered_html_scope import transport_hosts
  source={'feed_url':c.SOURCE,'source_key':c.SOURCE_KEY}
  self.assertEqual(transport_hosts(source,'https://www.eventbrite.com/e/2003376983487'),('www.eventbrite.com',))
  with self.assertRaises(ValueError):
   transport_hosts(dict(source,source_key='municipal_wrong'),'https://www.eventbrite.com/e/2003376983487')
  with self.assertRaises(ValueError):
   transport_hosts(source,'https://www.eventbrite.com/e/2003376983488')
 def test_compaction_replays_identical_production_rows(self):
  body=(FIX/'eventbrite_eagle.html').read_text()
  source={'feed_url':c.SOURCE,'source_key':c.SOURCE_KEY}
  url='https://www.eventbrite.com/e/2003376983487'
  compact=c.compact_capture(source,url,body)
  self.assertLess(len(compact),len(body)//10)
  row=c.manifest(c.SOURCE,(FIX/'camino.html').read_text())['2003376983487']
  self.assertEqual(c.parse_detail(row,body),c.parse_detail(row,compact))
if __name__=='__main__': unittest.main()
