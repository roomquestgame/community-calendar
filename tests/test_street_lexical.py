"""Only complete, exact, high confidence state-route and compound street spellings."""
import copy
import unittest
from roomquest import forward_geocoder as g

def result(number, street, suffix, city, state, postal):
    return {"results": [{"accuracy": 1, "accuracy_type": "rooftop",
                         "location": {"lat": 35.7, "lng": -78.6},
                         "address_components": {"number": number, "street": street, "suffix": suffix,
                           "city": city, "state_province": state, "country": "US", "postal_code": postal}}]}

class StreetSpellingTests(unittest.TestCase):
    def test_reviewed_state_route_and_compound_street(self):
        cases = [
            ("10613 pa-98,edinboro,pa 16412", result("10613","State Rte 98","","Edinboro","PA","16412")),
            ("11274 hanford-armona rd,hanford,ca 93230", result("11274","Hanford Armona","Rd","Hanford","CA","93230")),
        ]
        for address, payload in cases:
            with self.subTest(address=address):
                self.assertIsNotNone(g.verify(payload, address))
                for field, value in (("number","1"), ("city","Other City"), ("state_province","TX"),
                                     ("country","CA"), ("postal_code","99999"), ("predirectional","N"),
                                     ("postdirectional","S"), ("street","Another Road"), ("suffix","Ave")):
                    other=copy.deepcopy(payload)
                    other["results"][0]["address_components"][field]=value
                    self.assertIsNone(g.verify(other,address),field)
                for field, value in (("accuracy",.99), ("accuracy","1"), ("accuracy",None),
                                     ("accuracy_type","range_interpolation"), ("accuracy_type","street_center")):
                    other=copy.deepcopy(payload)
                    other["results"][0][field]=value
                    self.assertIsNone(g.verify(other,address),field)

    def test_route_system_and_number_stay_distinct(self):
        address="10613 pa-98,edinboro,pa"
        for street in ("US Route 98","County Rte 98","I-98","State Rte 99","OH-98","State Rte 98 Alt","State Rte 98 N"):
            with self.subTest(street=street):
                self.assertIsNone(g.verify(result("10613",street,"","Edinboro","PA","16412"),address))

    def test_different_suffix_not_equivalent(self):
        self.assertIsNone(g.verify(result("301","Independence","Ave","Enid","OK","73701"),"301 independence st,enid,ok"))
