from copy import deepcopy
from html import escape
import pytest
from bs4 import BeautifulSoup
from roomquest.sharepoint_library_context import address
from roomquest.venue_resolver import extract_candidates

URL='https://publisher.example/locations/example'
NAME='Meeting Room, Example Library'
CLAIM={'venue_name':NAME,'provider':'feedzilla_venue_v1','evidence_hint':URL,
       'research_scope':{'scope_version':'registered_venue_v1','venue':NAME,'locality':'Example City',
                         'region':'VA','country':'US','hosts':['publisher.example']}}

def page(*,name='Example Library',url=URL,streets=('123 Main St, 23924',),frame=True):
    fields=''.join('<td>'+escape('<div>'+street+'<br></div>')+'</td>' for street in streets)
    if frame:
        fields+='<td>'+escape('<iframe title="'+name+'" src="https://www.google.com/maps/embed?ignored"></iframe>')+'</td>'
    return ('<meta name="GENERATOR" content="Microsoft SharePoint"><div class="ms-WPBody"><table><tr>'
            '<td><a href="'+url+'">'+name+'</a></td><td>'+name+'</td>'+fields+'</tr></table></div>')

def test_native_street_postcode_uses_registered_locality_not_map_coordinates():
    html=page()
    assert address(BeautifulSoup(html,'html.parser'),URL,CLAIM)=='123 Main St, Example City, VA 23924'
    result=extract_candidates(html,URL,CLAIM)
    assert result==[{'address':'123 Main St, Example City, VA 23924','evidence_url':URL,
                     'evidence_name':NAME,'method':'venue_contact'}]

@pytest.mark.parametrize('patch', [
    {'country':'GB'},{'region':'XX'},{'locality':''},{'venue':'Other Library'},
    {'scope_version':'other'},{'hosts':['other.example']},
])
def test_scope_is_required(patch):
    claim=deepcopy(CLAIM);claim['research_scope'].update(patch)
    assert address(BeautifulSoup(page(),'html.parser'),URL,claim) is None

@pytest.mark.parametrize('html',[page(name='Other Library'),page(url='https://other.example/venue'),
    page(streets=('123 Main St, 23924','456 Other St, 23924')),page(frame=False),
    page(streets=('PO Box 123, 23924',)),page(streets=('123 Main St, 000',)),page()+page()])
def test_conflicting_or_unbound_record_is_not_evidence(html):
    assert address(BeautifulSoup(html,'html.parser'),URL,CLAIM) is None

def test_legacy_claim_cannot_infer_city_from_publisher_domain():
    claim={**CLAIM,'provider':None}
    assert address(BeautifulSoup(page(),'html.parser'),URL,claim) is None
    claim={**CLAIM,'research_scope':{}}
    assert address(BeautifulSoup(page(),'html.parser'),URL,claim) is None
