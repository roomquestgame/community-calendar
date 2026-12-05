"""Numbered-street comparison fixtures; no provider calls or saved coordinates."""
import copy
import unittest

from roomquest import forward_geocoder as g


def candidate(number="158", street="115th", *, direction="E", suffix="St",
              city="New York", state="NY", postal="10029", kind="rooftop"):
    return {
        "accuracy_type": kind,
        "address_components": {
            "number": number, "predirectional": direction, "street": street,
            "suffix": suffix, "city": city, "state_province": state,
            "postal_code": postal, "country": "US",
        },
    }


class NumberedStreetComparisonTests(unittest.TestCase):
    def test_reviewed_nyc_cardinal_streets_accept_equivalent_provider_ordinals(self):
        # Current held venue identities collapse to these sixteen street queries;
        # the two Gertrude Ederle rooms share the 533 West 59 Street query.
        cases = [
            ("24-02", "", "19", "19th", "st", "astoria"),
            ("431", "", "6", "6th", "ave", "brooklyn"),
            ("430", "w", "25", "25th", "st", "new york"),
            ("348", "e", "54", "54th", "st", "new york"),
            ("2170", "", "1", "1st", "ave", "new york"),
            ("533", "w", "59", "59th", "st", "new york"),
            ("29", "e", "4", "4th", "st", "new york"),
            ("35-38", "", "35", "35th", "st", "astoria"),
            ("158", "e", "115", "115th", "st", "new york"),
            ("518", "w", "125", "125th", "st", "new york"),
            ("331", "e", "10", "10th", "st", "new york"),
            ("150", "w", "100", "100th", "st", "new york"),
            ("39-07", "", "57", "57th", "st", "woodside"),
            ("38-23", "", "104", "104th", "st", "corona"),
            ("645", "", "tenth", "10th", "ave", "new york"),
            ("43-31", "", "39", "39th", "st", "sunnyside"),
        ]
        for number, direction, supplied, returned, suffix, city in cases:
            query = " ".join(x for x in (number, direction, supplied, suffix) if x)
            query += f",{city},ny"
            row = candidate(number, returned, direction=direction, suffix=suffix, city=city)
            with self.subTest(query=query):
                self.assertTrue(g.address_matches(row, query))
                self.assertEqual(row["address_components"]["number"], number)

    def test_cardinal_ordinal_words_and_correct_numeric_suffixes(self):
        forms = (("one", 1, "1st"), ("first", 1, "1st"),
                 ("two", 2, "2nd"), ("second", 2, "2nd"),
                 ("three", 3, "3rd"), ("third", 3, "3rd"),
                 ("ten", 10, "10th"), ("tenth", 10, "10th"),
                 ("eleven", 11, "11th"), ("eleventh", 11, "11th"),
                 ("twelve", 12, "12th"), ("twelfth", 12, "12th"),
                 ("twenty", 20, "20th"), ("twentieth", 20, "20th"))
        for word, number, ordinal in forms:
            row = candidate("645", ordinal, direction="", suffix="Ave")
            with self.subTest(word=word):
                self.assertTrue(g.address_matches(row, f"645 {word} ave,new york,ny"))
                self.assertTrue(g.address_matches(
                    candidate("645", word, direction="", suffix="Ave"),
                    f"645 {number} ave,new york,ny"))
        for number, ordinal in ((11, "11th"), (12, "12th"), (13, "13th"),
                                (21, "21st"), (22, "22nd"), (23, "23rd"),
                                (111, "111th"), (112, "112th"), (113, "113th")):
            with self.subTest(number=number):
                self.assertTrue(g.address_matches(
                    candidate(street=ordinal), f"158 e {number} st,new york,ny"))

    def test_new_equivalence_keeps_number_direction_type_and_locality(self):
        query = "158 e 115 st,new york,ny"
        for field, value in (("number", "159"), ("number", "158-1"),
                             ("predirectional", "W"), ("predirectional", ""),
                             ("postdirectional", "E"), ("street", "116th"),
                             ("suffix", "Ave"), ("city", "Bronx"),
                             ("city", "Brooklyn"), ("city", "Manhattan"),
                             ("state_province", "NJ"), ("country", "CA")):
            row = candidate()
            row["address_components"][field] = value
            with self.subTest(field=field, value=value):
                # Country is the verify boundary's separate existing gate.
                if field == "country":
                    self.assertFalse(g.country_matches(value, "US"))
                else:
                    self.assertFalse(g.address_matches(row, query))
        row = candidate()
        row["address_components"]["postdirectional"] = "E"
        self.assertTrue(g.address_matches(row, "158 e 115 st e,new york,ny"))

    def test_hyphenated_house_numbers_are_never_collapsed_or_rewritten(self):
        query = "39-07 57 st,woodside,ny"
        self.assertTrue(g.address_matches(candidate(
            "39-07", "57th", direction="", city="Woodside"), query))
        for number in ("3907", "39-7", "39", "07", "39-08"):
            with self.subTest(number=number):
                self.assertFalse(g.address_matches(candidate(
                    number, "57th", direction="", city="Woodside"), query))

    def test_supplied_zip_conflict_is_not_hidden_by_new_street_equivalence(self):
        self.assertTrue(g.address_matches(candidate(), "158 e 115 st,new york,ny 10029"))
        self.assertFalse(g.address_matches(candidate(), "158 e 115 st,new york,ny 10030"))
        # A missing postal field retains the existing no-invention policy.
        self.assertTrue(g.address_matches(candidate(postal=""),
                                          "158 e 115 st,new york,ny 10029"))

    def test_scope_is_ny_and_whole_numbered_street_or_avenue_only(self):
        self.assertFalse(g.address_matches(candidate(state="NJ"), "158 e 115 st,new york,nj"))
        invalid = ("11st", "12nd", "13rd", "21th", "115st", "0", "01", "10000",
                   "twenty first", "twenty-one", "first american", "main 1st", "northfirst")
        for value in invalid:
            with self.subTest(value=value):
                self.assertIsNone(g._numbered_street_key(f"{value} st", allow_cardinals=True))
        for value in ("115th road", "115th rd", "route 115", "115th avenue extended",
                      "158 e 115th st", "e 115th st apt 1", "e 115th st,bronx,ny"):
            with self.subTest(value=value):
                self.assertIsNone(g._numbered_street_key(value, allow_cardinals=True))
        self.assertFalse(g.address_matches(candidate(street="First American", direction=""),
                                           "158 1 american st,new york,ny"))

    def test_us_spelled_and_numeric_ordinals_keep_the_same_building_and_locality(self):
        query = "194 Second Street, Amherst, VA 24521"
        row = candidate("194", "2nd", direction="", city="Amherst", state="VA", postal="24521")
        self.assertTrue(g.address_matches(row, query))
        self.assertTrue(g._result_diagnostic({"results": [row]}, query, "US", 200)["street_match"])
        components = row["address_components"]
        for field, value in (("number", "195"), ("number", ""), ("street", "2"),
                             ("street", "two"), ("street", "2th"), ("street", "3rd"),
                             ("street", "Second Stage"), ("predirectional", "W"),
                             ("postdirectional", "W"), ("suffix", "Ave"), ("city", "Lynchburg"),
                             ("state_province", "NC"), ("postal_code", "24522")):
            with self.subTest(field=field, value=value):
                wrong = {**row, "address_components": {**components, field: value}}
                self.assertFalse(g.address_matches(wrong, query))
        wrong_house = {**row, "accuracy_type": "range_interpolation",
                       "address_components": {**components, "number": "195"}}
        self.assertFalse(g.address_matches(wrong_house, query))
        for word, ordinal in (("First", "1st"), ("Eleventh", "11th"), ("Twentieth", "20th")):
            with self.subTest(word=word):
                spelled = candidate("31", word, direction="N", suffix="Ave", city="Lincoln", state="NE")
                self.assertTrue(g.address_matches(spelled, f"31 north {ordinal} Avenue,Lincoln,NE"))

    def test_existing_precision_rules_and_unchanged_exact_comparison_remain(self):
        row = candidate(number="160", kind="range_interpolation")
        self.assertTrue(g.address_matches(row, "158 e 115 st,new york,ny"))
        row["accuracy_type"] = "point"
        self.assertFalse(g.address_matches(row, "158 e 115 st,new york,ny"))
        exact = candidate("2808", "Gerritsen", direction="", suffix="Ave", city="Brooklyn")
        self.assertTrue(g.address_matches(exact, "2808 gerritsen ave,brooklyn,ny"))
        unchanged = copy.deepcopy(exact)
        g.address_matches(exact, "2808 gerritsen ave,brooklyn,ny")
        self.assertEqual(exact, unchanged)

    def test_diagnostic_reports_equivalent_street_without_hiding_other_mismatch(self):
        row = candidate(number="159")
        diagnostic = g._result_diagnostic({"results": [row]},
                                          "158 e 115 st,new york,ny", "US", 200)
        self.assertTrue(diagnostic["street_match"])
        self.assertFalse(diagnostic["address_match"])
        self.assertTrue(diagnostic["town_match"])


if __name__ == "__main__":
    unittest.main()
