import json
from pathlib import Path
import unittest
from roomquest import yavapai_arts as y
from roomquest import registered_native_content as native
from roomquest.collection_window import collection_scope
from roomquest.registration_formats import source_key

FIX = Path(__file__).with_name('fixtures')
SOURCE = {'source_key':source_key(y.SOURCE), 'feed_url':y.SOURCE, 'kind':'html', 'platform_adapter':'html',
          native.CAPABILITY:1, native.HTML_CAPABILITY:1, 'registered_html_checkpoint_version':1,
          'collection_window':{'version':1,'start':'2026-12-19T00:00:00Z','end':'2027-02-17T00:00:00Z'}}

class YavapaiTests(unittest.TestCase):
    def setUp(self):
        self.body=(FIX/'yavapai-events.html').read_text()
        self.script=(FIX/'yavapai-page.js').read_text()
        self.payload=(FIX/'yavapai-data.json').read_text()
    def parse(self,payload=None,body=None):
        with collection_scope(SOURCE):
            return y.parse(SOURCE,body or self.body,payload or self.payload)
    def test_live_capture_dates_clocks_and_campuses(self):
        rows=self.parse()
        self.assertEqual(len(rows),6)
        self.assertEqual(sum(r['venue_city']=='Prescott' for r in rows),5)
        reception=next(r for r in rows if r['id']=='cmwmqvfxu0001nz08m9sn2gkc')
        self.assertEqual(reception['starts_at'],'2027-01-23T00:00:00+00:00')
        self.assertEqual(reception['ends_at'],'2027-01-23T02:00:00+00:00')
        verde=next(r for r in rows if r['venue_city']=='Clarkdale')
        self.assertIn('601 Black Hills Drive',verde['venue_address'])
        for row in rows:
            native.validate_record(row,SOURCE)
            self.assertIsNone(row['lat'])
            self.assertNotIn(row['id'],y.HELD_IDS)
            self.assertEqual(row['collector_event_content_v1']['facts']['source_timezone'],'America/Phoenix')
    def test_checkpoint_replay_no_refetch_and_stable_identity(self):
        from roomquest import registered_html_checkpoint as checkpoint
        pages={y.SOURCE:self.body,y.page_script(y.SOURCE,self.body):self.script,y.API:self.payload}
        calls=[]
        def fetch(url,accept):
            calls.append(url)
            return pages[url]
        with collection_scope(SOURCE):
            first=checkpoint.collect_chunk(SOURCE,fetch,max_requests=2)
            self.assertFalse(first['complete'])
            second=checkpoint.collect_chunk(SOURCE,fetch,checkpoint=first['checkpoint'],max_requests=2)
            self.assertTrue(second['complete'])
            final=checkpoint.collect_chunk(SOURCE,lambda *_:self.fail('replay fetched'),checkpoint=second['checkpoint'])
        self.assertEqual(final['events'],second['events'])
        self.assertEqual(len(calls),3)
        self.assertEqual(second['events'],self.parse())
    def test_changed_event_retains_id(self):
        before=self.parse(); data=json.loads(self.payload)
        target=before[0]['id']
        next(r for r in data if r['id']==target)['description']='Publisher changed description'
        after=self.parse(json.dumps(data))
        self.assertEqual([r['id'] for r in before],[r['id'] for r in after])
        self.assertNotEqual(before[0]['description'],after[0]['description'])
    def test_incomplete_duplicate_hidden_and_unproven_venue(self):
        data=json.loads(self.payload)
        with self.assertRaisesRegex(ValueError,'inventory_incomplete'):
            self.parse(json.dumps(data*18))
        with self.assertRaisesRegex(ValueError,'identity_conflict'):
            self.parse(json.dumps(data+[data[0]]))
        target=self.parse()[0]['id'];next(r for r in data if r['id']==target)['hidden']=True
        self.assertNotIn(target,[r['id'] for r in self.parse(json.dumps(data))])
        with self.assertRaisesRegex(ValueError,'venue_evidence_missing'):
            self.parse(body=self.body.replace('1100 E. Sheldon Street','Elsewhere'))
    def test_exact_source_and_api_contract(self):
        self.assertFalse(y.supports_listing('https://elsewhere.example/events',self.body))
        stream=y.stream(SOURCE,y.SOURCE,self.body)
        self.assertEqual(next(stream)[0],y.page_script(y.SOURCE,self.body))
        with self.assertRaisesRegex(ValueError,'api_contract_changed'):
            stream.send(self.script.replace('/api/events?limit=2000','/api/events?limit=20'))
    def test_registration_and_event_facts(self):
        from time import monotonic
        from unittest.mock import patch
        from roomquest import feed_registration
        pages={y.page_script(y.SOURCE,self.body):self.script,y.API:self.payload}
        def fetch(url,accept,**kwargs):
            self.assertTrue(kwargs['respect_robots'])
            self.assertIn('ycarts.org',kwargs['allowed_hosts'])
            return pages[url]
        with collection_scope(SOURCE),patch.object(feed_registration,'fetch_publisher',side_effect=fetch):
            result=feed_registration.verify_html_calendar(y.SOURCE,self.body,monotonic()+30)
        self.assertEqual(result['p_outcome'],'verified')
        before=self.parse()
        after=self.parse(body=self.body.replace('What’s On','Arts Calendar'))
        self.assertEqual([r['collector_event_content_v1'] for r in before],
                         [r['collector_event_content_v1'] for r in after])
