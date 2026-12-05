import unittest

from roomquest.event_description import description
from roomquest.tec_poster_schedule import cleaned_description


ALT = "Book Bedazzle Dec 17 Gretna"
OLD = "<h3><strong>Thursday, </strong><strong>November 19 at 5:30 – 6:30 pm</strong></h3>"
PROSE = "Bring a book. Registration is required."
HTML = f'<p><img alt="{ALT}" src="/poster.png"></p>{OLD}<p>{PROSE}</p>'
FACTS = {"source_timezone": "America/New_York", "starts_at_utc": "2026-12-17T22:30:00+00:00",
         "ends_at_utc": "2026-12-17T23:30:00+00:00"}


class PosterScheduleTests(unittest.TestCase):
    def check(self, html=HTML, alt=ALT, facts=None):
        row = {"description": description(html), "collector_event_content_v1": {"facts": facts or FACTS}}
        return cleaned_description(row, html, alt)

    def test_keep_narrative_with_verified_date_and_matching_local_times(self):
        self.assertEqual(self.check(), PROSE)

    def test_preserve_other_headings_and_schedules(self):
        for before, after in [
            ("November 19", "December 17"), ("November 19", "October 1"),
            ("November 19", "November 20"), ("5:30", "5:00"), ("6:30", "7:30"),
            ("Thursday,", "Registration deadline Thursday,"),
            (OLD, OLD + "<h4>Another session</h4>"),
            ("<p><img", "<p>Poster credit</p><p><img"),
            ("<p><img", "<p><img alt='second'><img"),
        ]:
            with self.subTest(change=after):
                self.assertIsNone(self.check(HTML.replace(before, after)))

    def test_require_one_corroborated_poster_date(self):
        for alt in ("Book Bedazzle Dec 16", "Dec 17 or Dec 18", "Dec 17-18", "Gretna Book Bedazzle"):
            with self.subTest(alt=alt):
                self.assertIsNone(self.check(HTML.replace(ALT, alt), alt))
        self.assertIsNone(self.check(alt=ALT.replace("Book", "Other")))
        self.assertIsNone(self.check(facts={**FACTS, "ends_at_utc": None}))
        self.assertIsNone(self.check(facts={**FACTS, "starts_at_utc": "2026-12-17T22:30:00"}))

    def test_preserve_separately_updated_narrative(self):
        self.assertIsNone(cleaned_description(
            {"description": "Official revised narrative", "collector_event_content_v1": {"facts": FACTS}},
            HTML, ALT))
