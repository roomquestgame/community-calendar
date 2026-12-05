import json
import unittest

from roomquest.libcal_room_evidence import physical_address, room_in_building
from roomquest.venue_resolver import resolve
from bs4 import BeautifulSoup

class RoomProofTests(unittest.TestCase):
    def setUp(self):
        self.home = 'https://library.example.org/'
        self.event = 'https://example.libcal.com/event/25'
        self.claim = {'venue_name':'Allen Hall','event_title':'Book Club','event_url':self.event,
                      'publisher_url':'https://example.libcal.com/','raw_address':None}
        self.node = {'@type':'Event','url':self.event,'name':'Book Club','location':{'@type':'Place','name':'Allen Hall'},
                     'eventAttendanceMode':'https://schema.org/OfflineEventAttendanceMode'}
        self.room = self.home+'rooms'
        self.address = self.home+'directions'
        self.site = f'<title>Example Library</title><a href="{self.event}">Calendar</a><a href="/rooms">Meeting Rooms</a><a href="/directions">Hours &amp; Location</a>'
        self.pages = {self.home:self.site,self.room:'<h4>Allen Hall</h4><p>Located on the top floor of the library.</p>',
                      self.address:'<p>We are located at 19 Pleasant Street in Barre, Massachusetts.</p>'}

    def event_page(self):
        return '<ol class="breadcrumb"><li><a href="'+self.home+'">Example Library</a></li></ol><script type="application/ld+json">'+json.dumps(self.node)+'</script>'

    def run_steps(self):
        self.pages[self.event] = self.event_page()
        checkpoint = {}
        self.visited = []
        def fetch(url):
            self.visited.append(url)
            return self.pages[url]
        for _ in range(4):
            proof = resolve({**self.claim,'room_checkpoint':checkpoint},fetcher=fetch,deadline=15,clock=lambda:0)
            if not proof: return None
            checkpoint.update(proof)
        return proof

    def test_room_once_per_lease_and_address(self):
        self.assertEqual(self.run_steps()['address'],'19 Pleasant Street, Barre, MA')
        self.assertEqual(self.visited,[self.event,self.home,self.room,self.address])

    def test_offsite_on_same_calendar(self):
        self.node['location']['name'] = 'Barre/Hardwick Senior Center'
        self.pages[self.claim['publisher_url']] = '<footer>19 Pleasant Street, Barre, MA</footer>'
        self.assertIsNone(self.run_steps())

    def test_remote_and_competing(self):
        self.node['eventAttendanceMode']='https://schema.org/OnlineEventAttendanceMode'
        self.pages[self.claim['publisher_url']]=''
        self.assertIsNone(self.run_steps())
        self.node['eventAttendanceMode']='https://schema.org/OfflineEventAttendanceMode'
        self.pages[self.home] += '<a href="/branch">Our locations</a>'
        self.assertIsNone(self.run_steps())

    def test_reciprocal_link_required(self):
        self.pages[self.home]=self.site.replace(self.event,'https://other.libcal.com')
        self.assertIsNone(self.run_steps())

    def test_directions_ignore_parking_and_mail(self):
        page='<h2>Getting There</h2><p>525 Hope Street (RI-114)<br>P.O. Box 538<br>Bristol, RI 02809</p><p>Parking at 308 Thames Street, Bristol, RI 02809</p>'
        self.assertEqual(physical_address(BeautifulSoup(page,'html.parser'),'Example Library'),'525 Hope Street, Bristol, RI 02809')

    def test_two_streets_and_moved_room(self):
        self.pages[self.address]+='<p>We are located at 20 Pleasant Street in Barre, Massachusetts.</p>'
        self.assertIsNone(self.run_steps())
        self.assertFalse(room_in_building(BeautifulSoup('<h4>Allen Hall</h4><p>Located on the top floor of the town hall.</p>','html.parser'),'Allen Hall'))

if __name__ == '__main__':
    unittest.main()
