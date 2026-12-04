import unittest
from base64 import urlsafe_b64encode

from roomquest.linked_google_calendar import subscriptions
from roomquest.preview_worker import PreviewError
from roomquest.venue_discovery import discover


ICS = ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Test//Calendar//EN\r\n"
       "BEGIN:VEVENT\r\nUID:fixture\r\nDTSTAMP:20261204T000000Z\r\n"
       "DTSTART:20261220T160000Z\r\nSUMMARY:Volleyball\r\n"
       "END:VEVENT\r\nEND:VCALENDAR\r\n")
ROOT = "https://example.org/"
PAGE = ROOT + "calendar/"
GOOGLE = "https://calendar.google.com/"
FIRST = GOOGLE + "calendar/ical/first%40group.calendar.google.com/public/basic.ics"
SECOND = GOOGLE + "calendar/ical/second%40group.calendar.google.com/public/basic.ics"


class LinkedGoogleRoverTests(unittest.TestCase):
    def run_discovery(self, pages, origin="discovery"):
        calls = []

        def fetch(url, accept, **options):
            calls.append(url)
            if url.startswith(GOOGLE):
                self.assertEqual(options["allowed_hosts"], ("calendar.google.com",))
                self.assertTrue(options["calendar_subscription"])
                self.assertEqual(accept, "text/calendar")
            if url not in pages:
                raise PreviewError("publisher_http_404")
            return pages[url]

        lead = {"origin": origin, "name": "Regional Volleyball Center",
                "address": "10 Sample Road, Durham, NC", "website": ROOT, "event_url": ROOT}
        return discover(lead, fetch), calls

    def test_multiple_distinct_publisher_linked_calendars(self):
        pages = {ROOT: '<h1>Regional Volleyball Center</h1>10 Sample Road<a href="/calendar/">Calendar</a>',
                 PAGE: '<iframe src="' + GOOGLE + 'calendar/embed?src=first%40group.calendar.google.com'
                       '&amp;src=second%40group.calendar.google.com"></iframe>',
                 FIRST: ICS, SECOND: ICS}
        result, calls = self.run_discovery(pages)
        self.assertEqual(result["p_feed_urls"], [FIRST, SECOND])
        self.assertEqual(calls.count(FIRST), 1)
        result, calls = self.run_discovery(pages, "findlocal")
        self.assertNotIn("p_feed_urls", result)
        self.assertNotIn(FIRST, calls)

    def test_public_event_link_can_prove_calendar_identity(self):
        event = urlsafe_b64encode(b"event first@g").decode().rstrip("=")
        self.assertEqual(subscriptions("https://www.google.com/calendar/event?eid=" + event), (FIRST,))
        self.assertFalse(subscriptions(GOOGLE + "calendar/ical/first%40example.org/private/basic.ics"))
        self.assertFalse(subscriptions("https://calendar.google.com.bad.example/calendar/embed?src=first%40example.org"))

    def test_facility_directory_and_unsupported_provider(self):
        facility = ROOT + "regional-volleyball-center/"
        result, calls = self.run_discovery({
            ROOT: '<a href="/facilities/">Facilities</a>',
            ROOT + "facilities/": '<a href="/regional-volleyball-center/">Regional Volleyball Center</a>',
            facility: '<h1>Regional Volleyball Center</h1>10 Sample Road'
                      '<a href="https://anc.apm.activecommunities.com/durham/activity/search">Classes</a>',
        })
        self.assertEqual(calls[:3], [ROOT, ROOT + "facilities/", facility])
        self.assertEqual(result["p_website_url"], facility)
        self.assertEqual(result["p_reason"], "activenet_collection_unsupported")
        self.assertIsNone(result["p_feed_url"])
