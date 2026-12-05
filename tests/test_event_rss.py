import json
from unittest import TestCase

from roomquest import event_rss
from roomquest.collection_window import collection_scope
from roomquest.registered_native_content import validate_record
from roomquest.registration_formats import source_key

FEED = 'https://tourism.example/event/rss/'
URL = 'https://tourism.example/event/winter-market/43216/'
SOURCE = {'kind': 'html', 'platform_adapter': 'html', 'source_key': source_key(FEED),
          'feed_url': FEED, 'registered_html_calendar_version': 1,
          'registered_native_content_version': 1,
          'collection_window': {'version': 1, 'start': '2026-12-05T02:00:00Z',
                                'end': '2027-02-03T02:00:00Z'}}
NARRATIVE = '<p>' + 'A local show. ' * 70 + '</p><p>Closing paragraph.</p>'
IMAGE = 'https://assets.simpleviewinc.com/images/2026-market.jpg'


def sample_feed(items, metadata=''):
    entries = ''.join(f'<item><title>Listing</title><link>{url}</link>'
                      '<pubDate>Fri, 04 Dec 2026 23:59:59 -0500</pubDate></item>'
                      for url in items)
    return ('<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>'
            '<title>Events Calendar</title>' + entries + metadata + '</channel></rss>')


def detail(*, start='2026-12-04', end='2026-12-13', dates='12/05/2026, 12/11/2026',
           clock='5:00 PM to 8:00 PM', recurrence=None, status='EventScheduled',
           zone=None, region='VA'):
    schema = {'@type': 'Festival', 'name': 'Winter market', 'url': URL,
              'startDate': start, 'endDate': end, 'eventStatus': 'https://schema.org/' + status,
              'location': {'@type': 'Place', 'name': 'Old Town Square', 'address': {
                  'streetAddress': '10415 North Street', 'addressLocality': 'Fairfax',
                  'addressRegion': region, 'postalCode': '22030'}},
              'description': 'Short teaser', 'image': {'url': IMAGE}}
    data = {'recid': 43216, 'title': schema['name'], 'description': NARRATIVE,
            'recurrence': recurrence, 'timezone': zone, 'categories': [{'catName': 'Winter'}]}
    return (f'<link rel="canonical" href="{URL}"><main><h1>Winter market</h1>'
            f'<li><span>Dates:</span> {dates}</li><li><b>Time:</b> {clock}</li></main>'
            f'<script type="application/ld+json">{json.dumps(schema)}</script>'
            f'<script>var data = {json.dumps(data)};</script>')


class EventRssTests(TestCase):
    def test_content_based_manifest_ignores_pubdate_and_duplicate_guids(self):
        url2 = URL.replace('winter-market/43216', 'show/17')
        self.assertEqual(event_rss.manifest(FEED, sample_feed([URL, URL, url2])), [URL, url2])
        self.assertEqual(event_rss.manifest(FEED, sample_feed([URL])), [URL])
        self.assertEqual(event_rss.manifest(FEED, sample_feed([])), [])
        for url in (URL.replace('tourism.example', 'outside.example'), FEED, URL+'?day=4'):
            self.assertIsNone(event_rss.manifest(FEED, sample_feed([url])))
        self.assertIsNone(event_rss.manifest(URL, sample_feed([URL, url2])))
        with self.assertRaisesRegex(ValueError, 'pagination_needed'):
            event_rss.manifest(FEED, sample_feed([URL], '<atom:link rel="next" href="?page=2"/>'))

    def test_occurrences_come_from_detail_dates_clocks_and_full_event_content(self):
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, detail(), URL)
        self.assertEqual([r['starts_at'] for r in rows],
                         ['2026-12-05T22:00:00+00:00', '2026-12-11T22:00:00+00:00'])
        self.assertEqual(rows[0]['ends_at'], '2026-12-06T01:00:00+00:00')
        self.assertEqual(rows[0]['venue_city'], 'Fairfax')
        self.assertIn('10415 North Street', rows[0]['venue_address'])
        self.assertTrue(rows[0]['description'].endswith('Closing paragraph.'))
        self.assertEqual(rows[0]['image_url'], IMAGE)
        self.assertEqual(rows[0]['timezone'], 'America/New_York')
        self.assertEqual(rows[0]['publisher_categories'], ['Winter'])
        for row in rows:
            validate_record(row, SOURCE)
        compact = event_rss.compact_detail(URL, detail())
        with collection_scope(SOURCE):
            self.assertEqual(event_rss.parse_detail(SOURCE, compact, URL), rows)

    def test_unproven_or_past_ranges_and_cancellations_do_not_become_sessions(self):
        with collection_scope(SOURCE):
            for options in ({'dates': '', 'recurrence': None}, {'clock': 'times vary'},
                            {'status': 'EventCancelled'}, {'status': 'EventPostponed'},
                            {'region': 'XX', 'zone': None},
                            {'start': '2025-12-01', 'end': '2025-12-13', 'dates': ''}):
                self.assertEqual(event_rss.parse_detail(SOURCE, detail(**options), URL), [])
            rows = event_rss.parse_detail(SOURCE, detail(dates='', recurrence='Recurring weekly on Friday',
                                                         region='CA', zone='America/Los_Angeles'), URL)
            self.assertEqual([r['starts_at'] for r in rows], ['2026-12-05T01:00:00+00:00', '2026-12-12T01:00:00+00:00'])

    def test_date_specific_changed_and_postponed_times_override_generic_field(self):
        changed = detail().replace(NARRATIVE, '<p>Saturday, Dec. 5: POSTPONED</p>'
                                   '<p>Friday, Dec. 11: 3:00 PM to 4:00 PM</p>')
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, changed, URL)
        self.assertEqual([row['starts_at'] for row in rows], ['2026-12-11T20:00:00+00:00'])

    def test_canonical_slug_alias_and_http_embedded_identity_retain_https_detail(self):
        alias = URL.replace('https:', 'http:').replace('winter-market', 'Winter%20Market')
        body = detail().replace(URL, alias)
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, body, URL, categories=['Markets'])
        self.assertEqual(rows[0]['event_url'], URL)
        self.assertIn('Markets', rows[0]['publisher_categories'])
