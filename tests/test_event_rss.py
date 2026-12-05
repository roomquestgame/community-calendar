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

    def test_daily_pop_up_uses_weekday_hours_and_closures_from_the_main_hours_block(self):
        # Published schedule from Reservoir Distillery's Virginia listing 42143.
        page = detail(start='2026-11-27', end='2027-01-03', dates='',
                      clock='1:00 PM to 9:00 PM', recurrence='Recurring daily')
        page = page.replace(NARRATIVE, '<p>Hours:</p><p>Monday, Wednesday–Saturday: 1–9 PM</p>'
                            '<p>Sunday: 1–6 PM</p><p>Closed Tuesday</p>'
                            '<p>Holiday Happy Hour:</p><p>Sunday: 3–7 PM</p>')
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, event_rss.compact_detail(URL, page), URL)
        self.assertEqual(len(rows), 26)
        self.assertEqual([(r['starts_at'], r['ends_at']) for r in rows[:3]], [
            ('2026-12-05T18:00:00+00:00', '2026-12-06T02:00:00+00:00'),
            ('2026-12-06T18:00:00+00:00', '2026-12-06T23:00:00+00:00'),
            ('2026-12-07T18:00:00+00:00', '2026-12-08T02:00:00+00:00')])
        self.assertFalse(any(r['starts_at'].startswith('2026-12-08') for r in rows))

    def test_every_week_day_exhibition_and_date_specific_closure(self):
        # Native recurrence from Virginia exhibition 42604. A separate opening
        # reception mentioned in the description does not recur every week.
        page = detail(start='2026-10-08', end='2026-12-21', dates='',
                      clock='10:00 AM to 6:00 PM', recurrence='Recurring every week day')
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, page, URL)
            closed = event_rss.parse_detail(SOURCE, page.replace(
                NARRATIVE, '<p>Monday, December 7: Closed</p>'), URL)
        self.assertEqual(len(rows), 11)
        self.assertEqual((rows[0]['starts_at'], rows[0]['ends_at']),
                         ('2026-12-07T15:00:00+00:00', '2026-12-07T23:00:00+00:00'))
        self.assertEqual(rows[-1]['starts_at'], '2026-12-21T15:00:00+00:00')
        self.assertEqual([r['starts_at'] for r in closed], [r['starts_at'] for r in rows[1:]])

    def test_fairfax_market_uses_dated_shorthand_hours_for_each_session(self):
        page = detail(dates='12/05/2026, 12/11/2026, 12/13/2026', clock='12:00 PM to 6:00 PM')
        page = page.replace(NARRATIVE, '<p>Sat, Dec. 5: 12-6 p.m:</p>'
                            '<p>Fri, Dec. 11: 5-8 p.m:</p><p>Sun, Dec. 13: 12-5 p.m:</p>')
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, event_rss.compact_detail(URL, page), URL)
        self.assertEqual([(r['starts_at'], r['ends_at']) for r in rows], [
            ('2026-12-05T17:00:00+00:00', '2026-12-05T23:00:00+00:00'),
            ('2026-12-11T22:00:00+00:00', '2026-12-12T01:00:00+00:00'),
            ('2026-12-13T17:00:00+00:00', '2026-12-13T22:00:00+00:00')])

    def test_unbounded_hidden_recurrence_keeps_only_the_published_start(self):
        # Virginia #39213 advertises an April 25 ribbon cutting, while a CMS
        # flag says daily with no end date and no visible Dates field.
        with collection_scope(SOURCE):
            for start, expected in [('2026-04-25', []), ('2026-12-12', ['2026-12-12T14:00:00+00:00'])]:
                page = detail(start=start, end=None, dates='', clock='9:00 AM to 10:00 AM',
                              recurrence='Recurring daily')
                rows = event_rss.parse_detail(SOURCE, event_rss.compact_detail(URL, page), URL)
                self.assertEqual([r['starts_at'] for r in rows], expected)
            for visible_dates, text in [('', 'A weekly market.'), ('', 'Join us every Wednesday at 9 AM.'),
                                        ('Recurring weekly on Wednesday', 'The market meets downtown.')]:
                page = detail(start='2026-04-25', end=None, dates=visible_dates,
                              clock='9:00 AM to 10:00 AM', recurrence='Recurring weekly on Wednesday')
                rows = event_rss.parse_detail(SOURCE, page.replace(NARRATIVE, text), URL)
                self.assertEqual(rows[0]['starts_at'], '2026-12-09T14:00:00+00:00')
                self.assertEqual(len(rows), 8)
            page = detail(start='2026-12-05', end=None, dates='', clock='9:00 AM', recurrence='Recurring daily')
            rows = event_rss.parse_detail(SOURCE, page.replace(NARRATIVE, 'This event runs every day.'), URL)
            self.assertGreater(len(rows), 1)

    def test_dated_times_after_inline_html_emphasis(self):
        # Virginia #35897 bolds the date, with the colon and range after the bold tag.
        page = detail(dates='12/05/2026, 12/10/2026', clock='3:00 PM to 9:00 PM')
        page = page.replace(NARRATIVE, '<p><strong>Saturday, Dec. 5</strong>: 2-9 PM</p>'
                            '<p><strong>Thursday, Dec. 10</strong>: 5-9 PM</p>')
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, page, URL)
        self.assertEqual([r['starts_at'] for r in rows],
                         ['2026-12-05T19:00:00+00:00', '2026-12-10T22:00:00+00:00'])

    def test_overnight_clock_requires_compatible_end_date(self):
        # #43223 says 8 p.m.–9:15 a.m. on a single explicit calendar day.
        with collection_scope(SOURCE):
            for last_day, expected_end in [('2026-12-12', None), ('2026-12-13', '2026-12-13T14:15:00+00:00')]:
                page = detail(start='2026-12-12', end=last_day, dates='12/12/2026',
                              clock='8:00 PM to 9:15 AM')
                rows = event_rss.parse_detail(SOURCE, page, URL)
                self.assertEqual([r['starts_at'] for r in rows], ['2026-12-13T01:00:00+00:00'])
                self.assertEqual(rows[0].get('ends_at'), expected_end)

    def test_canonical_slug_alias_and_http_embedded_identity_retain_https_detail(self):
        alias = URL.replace('https:', 'http:').replace('winter-market', 'Winter%20Market')
        body = detail().replace(URL, alias)
        with collection_scope(SOURCE):
            rows = event_rss.parse_detail(SOURCE, body, URL, categories=['Markets'])
        self.assertEqual(rows[0]['event_url'], URL)
        self.assertIn('Markets', rows[0]['publisher_categories'])
