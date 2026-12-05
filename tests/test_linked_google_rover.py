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
    def run_discovery(self, pages, origin="discovery", venue=None):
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
        if venue:
            lead.update(venue)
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

    def test_branch_calendar_verifies_only_the_matching_store(self):
        omaha = ROOT + "the-game-shoppe-omaha-events/"
        bellevue = ROOT + "the-game-shoppe-bellevue-events/"
        nav = (f'<nav><a href="{bellevue}">The Game Shoppe Bellevue Events</a>'
               f'<a href="{omaha}">The Game Shoppe Omaha Events</a></nav>')
        embed = urlsafe_b64encode(b"first@group.calendar.google.com").decode().rstrip("=")
        site = {'name': 'The Game Shoppe', 'address': '4014 N 144th St, Omaha, NE 68116, USA'}
        footer = '<footer>The Game Shoppe, 4014 N 144th St, Omaha, NE 68116</footer>'
        heading = '<h1>The Game Shoppe Omaha Events</h1>'
        address = '<p>Directions: <a>4014 N 144th St, Omaha, NE 68116</a></p>'
        frame = f'<iframe src="{GOOGLE}calendar/embed?src={embed}"></iframe>'
        pages = {
            ROOT: nav + footer + f'<a href="{omaha}">Omaha Store Events</a>',
            omaha: nav + heading + f'<main>{address}{frame}</main>' + footer,
            bellevue: f'<iframe src="{GOOGLE}calendar/embed?src=second%40group.calendar.google.com"></iframe>',
            FIRST: ICS, SECOND: ICS,
        }
        result, calls = self.run_discovery(pages, venue=site)
        self.assertEqual(calls, [ROOT, omaha, FIRST])
        self.assertEqual(result['p_website_url'], omaha)
        self.assertEqual(result['p_feed_urls'], [FIRST])
        self.assertEqual(result['p_proof'], 'name_and_street')
        self.assertEqual(result['p_reason'], 'publisher_linked_google_ical')

        for description, page in {
            'sibling address': heading + '<main>1406 Harlan Dr, Bellevue' + frame + '</main>' + footer,
            'sibling heading': '<h1>The Game Shoppe Bellevue Events</h1>' + address + frame,
            'calendar from footer': heading + address + '<footer>' + frame + '</footer>',
        }.items():
            with self.subTest(description):
                result, calls = self.run_discovery({**pages, omaha: page}, venue=site)
                self.assertNotIn('p_feed_urls', result)
                self.assertNotIn(bellevue, calls)
                self.assertNotIn(FIRST, calls)
                self.assertNotIn(SECOND, calls)
        other = ROOT + "another-omaha-schedule/"
        result, calls = self.run_discovery({
            **pages, ROOT: pages[ROOT] + f'<a href="{other}">Omaha Store Schedule</a>',
        }, venue=site)
        self.assertNotIn('p_feed_urls', result)
        self.assertEqual(calls, [ROOT])
