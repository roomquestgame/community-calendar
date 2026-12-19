"""Published Location Details fallback: no network or fabricated venue points."""
import copy
import pytest
from roomquest.ical_venue_address import extract_venue_addresses

LOCATION = 'Location Details: 1770 N. McCulloch Blvd - Lake Havasu City, AZ 86403 / 928-453-0718'

def row(**kwargs):
    return dict(title='Knotty Knitters', venue_name=None, venue_address=None,
                description='Knitting and Crochet\n' + LOCATION + '\nAudience: All ages',
                attendance_mode='in_person', lat=None, lng=None, **kwargs)

def test_published_line_is_a_street_not_an_invented_venue():
    value = row()
    before = copy.deepcopy(value)
    extract_venue_addresses([value])
    assert value == {**before, 'venue_address':'1770 N. McCulloch Blvd, Lake Havasu City, AZ 86403',
                     'venue_city':'Lake Havasu City'}
    extract_venue_addresses([value])
    assert value['venue_address'] == '1770 N. McCulloch Blvd, Lake Havasu City, AZ 86403'

@pytest.mark.parametrize('replacement', [
    LOCATION + '\n' + LOCATION,
    LOCATION.replace('Location Details:', 'Parking:'),
    LOCATION.replace('AZ 86403', '86403'),
    LOCATION.replace('AZ 86403', 'ON 86403'),
    LOCATION.replace('AZ 86403', 'AZ'),
    LOCATION.replace(' / 928-453-0718', ' / 12 Main St, Flagstaff, AZ 86001'),
    LOCATION.replace(' / 928-453-0718', ' / https://example.com'),
    LOCATION.replace('1770 N.', 'P.O. Box 10,'),
    LOCATION.replace('1770 N.', 'Library, 1770 N.'),
    LOCATION.replace('1770 N.', 'Online at 1770 N.'),
])
def test_ambiguous_or_incomplete_description_does_not_supply_location(replacement):
    value=row()
    value['description']=replacement
    before=copy.deepcopy(value)
    extract_venue_addresses([value])
    assert value == before

@pytest.mark.parametrize('extra', [
    {'venue_name':'Different Library'}, {'venue_address':'12 Main St, Flagstaff, AZ 86001'},
    {'venue_city':'Flagstaff'}, {'lat':34.5}, {'lng':-114.3},
    {'attendance_mode':'online'}, {'title':'Virtual Knitting'},
])
def test_other_location_evidence_and_online_status_win(extra):
    value=row()
    value.update(extra)
    before=copy.deepcopy(value)
    extract_venue_addresses([value])
    assert value == before

def test_regular_location_parser_still_works():
    values=[dict(venue_name='Hall, 44 Park Ave, Auburn, WA 98001', venue_address=''),
            dict(venue_name='Online',venue_address='')]
    extract_venue_addresses(values)
    assert values[0]['venue_address']=='44 Park Ave, Auburn, WA 98001'
    assert values[1]['venue_address']==''

@pytest.mark.parametrize('title', ["Christian Men&#39;s Meeting", 'LEGO&#8482; League', 'DIY @ the Library'])
def test_title_punctuation_is_not_location_ambiguity(title):
    value=row()
    value['title']=title
    extract_venue_addresses([value])
    assert value['venue_address']=='1770 N. McCulloch Blvd, Lake Havasu City, AZ 86403'
