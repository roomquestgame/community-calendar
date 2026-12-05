import unittest
from datetime import date, datetime, timezone

from roomquest.reviewed_event_clock import confirmed_start


class ReviewedEventClockTest(unittest.TestCase):
    def setUp(self):
        self.occurrence = {
            "event_url": "https://events.patternchess.com/events/11155",
            "title": "4th Annual Hall of Fame Memorial",
            "local_date": date(2026, 12, 19),
            "venue_address": "Wyndham Omaha/West Dodge, 655 N 108th Ave, Omaha, NE 68154, USA",
            "source_owner": "nebraskachess",
            "status": "scheduled",
            "source_description": (
                "Location: Wyndham Omaha/West Dodge, 655 N 108th Ave, Omaha, NE 68154, USA. "
                "The last Nebraska CCC event of the year."
            ),
        }

    def test_confirmed_first_round_in_venue_timezone(self):
        start, evidence_url = confirmed_start(**self.occurrence)
        self.assertEqual(start.tzinfo.key, "America/Chicago")
        self.assertEqual(start.astimezone(timezone.utc), datetime(2026, 12, 19, 15, tzinfo=timezone.utc))
        self.assertEqual(evidence_url, "https://www.kingregistration.com/event/4THHOFMemorial")

    def test_review_only_applies_to_the_same_scheduled_occurrence(self):
        changes = {
            "event_url": "https://events.patternchess.com/events/11156",
            "source_owner": "kingreg-ne",
            "title": "4th Annual Hall of Fame Memorial Blitz",
            "local_date": date(2026, 12, 20),
            "venue_address": "Wyndham Omaha/West Dodge, Omaha, NE",
            "source_description": self.occurrence["source_description"] + " First round moved to 10 AM.",
            "status": "cancelled",
        }
        for key, changed in changes.items():
            with self.subTest(changed=key):
                self.assertIsNone(confirmed_start(**{**self.occurrence, key: changed}))
