import pytest
from roomquest.venue_resolver import calendar_building_name, extract_candidates, resolve, venue_matches

@pytest.mark.parametrize('name,expected', [
    ('Meeting Room, Yucca Library', 'yucca library'),
    ('Main Library Meeting Room, Lakeland Public Library', 'lakeland public library'),
    ('Conference Room, Example Public Library', 'example public library'),
    ('Meeting Room, Public Library', None),
    ('Somewhere, Yucca Library', None),
    ('Meeting Room, Phoenix', None),
    ('Meeting Room, Branch, Library', None),
    ('Meeting Room', None),
])
def test_explicit_generic_room_building(name, expected):
    assert calendar_building_name(name) == expected

def directory(name='Yucca Library', city='Phoenix', fields=1, records=1):
    block = '''<fieldset><legend>Physical Address</legend>
      <div class="field--name-field-physical-address">5648 N 15th Ave</div>
      <div class="field--name-field-city">%s</div>
      <div class="field--name-field-state">AZ</div>
      <div class="field--name-field-zip">85015</div></fieldset>''' % city
    return ('<main><h2>'+name+'</h2>' +
            ('<article class="node--type-library-directory">'+block*fields+'</article>')*records +
            '</main><footer>999 Office St, Phoenix, AZ 85001</footer>')

CLAIM = {'venue_name':'Meeting Room, Yucca Library', 'event_url':'https://calendar.example/event/1',
         'provider':'feedzilla_venue_v1', 'evidence_hint':'https://directory.example/yucca'}

def test_physical_directory_record_preserves_room_identity():
    result=extract_candidates(directory(),CLAIM['evidence_hint'],CLAIM)
    assert {r['address'] for r in result} == {'5648 N 15th Ave, Phoenix, AZ, 85015'}
    assert all(r['evidence_name']==CLAIM['venue_name'] for r in result)

@pytest.mark.parametrize('html', [directory(name='Ironwood Library'), directory(records=2),
                                  directory(city=''), directory(fields=0)])
def test_directory_requires_one_named_complete_record(html):
    assert extract_candidates(html,CLAIM['evidence_hint'],CLAIM)==[]

def test_conflicting_physical_addresses_do_not_pick_first():
    html=directory(fields=2).replace('5648 N 15th Ave','100 Other St',1)
    assert resolve(CLAIM,fetcher=lambda _:html,clock=lambda:0,deadline=15) is None

def test_room_contact_card_ignores_city_hall_footer():
    html='''<h1>Lakeland Public Library Main</h1><div class="info">
      <p class="title">Lakeland Public Library Main</p><p class="contactname">Lakeland Public Library Main</p>
      <div class="contactAddress"><p>100 Lake Morton Dr.</p><p>Lakeland, FL 33801</p></div></div>
      <footer>228 S Massachusetts Ave., Lakeland, FL 33801</footer>'''
    claim={**CLAIM,'venue_name':'Main Library Meeting Room, Lakeland Public Library'}
    result=resolve(claim,fetcher=lambda _:html,clock=lambda:0,deadline=15)
    assert result['address']=='100 Lake Morton Dr., Lakeland, FL 33801'
    assert result['evidence_name']==claim['venue_name']
    assert not venue_matches(claim['venue_name'],'Ironwood Library')

def test_other_department_contact_card_is_not_a_room_address():
    html='''<h1>Lakeland Public Library Main</h1><div class="info">
      <p class="title">City Hall</p><div class="contactAddress">228 S Massachusetts Ave., Lakeland, FL 33801</div></div>'''
    assert extract_candidates(html,CLAIM['evidence_hint'],CLAIM)==[]
