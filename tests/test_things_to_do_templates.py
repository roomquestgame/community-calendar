"""EVE-219 template registry (owner-approved 2026-12-13).

Fixtures are synthetic, shaped like layouts observed on 2026-12-13:
fairfaxcounty.gov/parks (Drupal) and loudoun.gov (CivicPlus).
"""
import pytest

from roomquest import things_to_do_templates as templates
from roomquest.things_to_do_extract import discover_links, parse_page, read_page

FFX = 'https://www.fairfaxcounty.gov/parks/'
FCTX = dict(parser='general', source_key='web:' + 'f' * 64, city='Fairfax County', state='VA',
            locality_key='fairfax-county-va', url_prefixes=[FFX])
LDN = 'https://www.loudoun.gov/'
LCTX = dict(parser='general', source_key='web:' + 'l' * 64, city='Loudoun County', state='VA',
            locality_key='loudoun-county-va', url_prefixes=[LDN])


def fairfax_page(column, title='Park Authority', node='page'):
    return f'''<html><body class="path-node page-node-type-{node} parks">
    <section id="sub-hero"><h1>{title}</h1></section>
    <div class="department-detail-rightcolumn">{column}</div>
    <footer><address>12055 Government Center Pkwy.<br/> Fairfax, VA 22035</address></footer>
    </body></html>'''


# -- park_hub: both Location-node link forms, primary address only ----------

def hub(link, address):
    return fairfax_page(f'''<article class="location map-and-address clearfix"><div class="content">
      <h3><a href="{link}" rel="bookmark"><span>Ellanor C. Lawrence Park Location</span></a></h3>
      {address}<a href="https://www.google.com/maps/search/?api=1">Link to Google Maps</a><br/>
      <i><p>Pond Shelter<br/> 5235 Walney Road<br/> Chantilly, VA, 20151</p></i></div></article>''',
                        title='Ellanor C. Lawrence Park', node='listing-page')


@pytest.mark.parametrize('link', ['/parks/eclawrence/location', '/parks/eclawrence-location'])
def test_park_hub_accepts_both_location_link_forms_and_reads_primary_address(link):
    raw = hub(link, 'Visitor Center &amp; Amphitheater<br/> 5040 Walney Road<br/> Chantilly, VA, 20151<br/>')
    reading = read_page(raw, FFX + 'eclawrence', FCTX)
    assert reading.template == 'park_hub'
    [record] = reading.records
    assert record['title'] == 'Ellanor C. Lawrence Park'
    assert record['location_text'] == '5040 Walney Road, Chantilly, VA 20151'


def test_park_hub_location_node_links_are_not_followed():
    raw = hub('/parks/eclawrence/location', '5040 Walney Road<br/> Chantilly, VA, 20151<br/>')
    raw = raw.replace('</article>', '</article><a href="/parks/eclawrence/trails">Trails</a>')
    links = discover_links(raw, FFX + 'eclawrence', FCTX)
    assert FFX + 'eclawrence/trails' in links
    assert not any(link.endswith('/location') for link in links)


# -- name_town_list: "Name / street, Town" without state or ZIP --------------

DOG_PARKS = '''<h1>Off-Leash Dog Parks</h1><h2>Dog Licenses</h2><p>All dogs must be licensed.</p>
<h4>Baron Cameron</h4><h5>11300 Baron Cameron Avenue, Reston</h5><p>Capacity: 35 dogs</p>
<h4>Mason District</h4><h5>Intersection of Alpine Drive and Pinecrest Parkway</h5>
<h4>Rock Hill District Park (Originally Quinn Farm)</h4><h5>15150 Old Lee Rd., Chantilly</h5>
<h4>Westgrove</h4><h5>6801 Fort Hunt Rd., Alexandria</h5>'''

TRAILS = '''<h2>Equestrian Trails</h2>
<p><a href="/parks/sites/parks/files/clarks.pdf"><b>CLARKS CROSSING</b></a><br/> ADDRESS: 9850 Clarks Crossing Rd., Vienna<br/> ACRES: 143.74</p>
<p><b>COLVIN RUN STREAM VALLEY</b><br/> ADDRESS: Hunter Mill Road / Route 7<br/> ACRES: 70.90</p>
<p><b>LAKE FAIRFAX PARK</b><br/>(rails to river trail)<br/> ADDRESS: 1400 Lake Fairfax Dr., Reston</p>
<h2>Nature Trails</h2>
<p><b>BAILEY'S</b><br/> ADDRESS: 3414 Glen Carlyn Dr., Falls Church</p>
<p><b>ARLINGTON ONE</b><br/> ADDRESS: 2100 Clarendon Blvd., Arlington</p>'''


def test_dog_park_headings_list():
    reading = read_page(fairfax_page(DOG_PARKS), FFX + 'offleash', FCTX)
    assert reading.template == 'name_town_list'
    assert [(r['title'], r['location_text']) for r in reading.records] == [
        ('Off-Leash Dog Park at Baron Cameron', '11300 Baron Cameron Avenue, Reston, VA'),
        ('Off-Leash Dog Park at Rock Hill District Park (Originally Quinn Farm)', '15150 Old Lee Rd., Chantilly, VA'),
        ('Off-Leash Dog Park at Westgrove', '6801 Fort Hunt Rd., Alexandria, VA')]
    assert all(r['evidence_level'] == 'listing' and r['source_url'] == FFX + 'offleash'
               for r in reading.records)


def test_paragraph_list_uses_its_heading_and_skips_unaddressed_or_out_of_county_entries():
    records = parse_page(fairfax_page(TRAILS), FFX + 'trails/equestrian-nature', FCTX)
    assert [(r['title'], r['location_text']) for r in records] == [
        ('Equestrian Trails at Clarks Crossing', '9850 Clarks Crossing Rd., Vienna, VA'),
        ('Equestrian Trails at Lake Fairfax Park', '1400 Lake Fairfax Dr., Reston, VA'),
        ("Nature Trails at Bailey's", '3414 Glen Carlyn Dr., Falls Church, VA')]
    assert records[0]['location_evidence']['quote'] == 'CLARKS CROSSING / ADDRESS: 9850 Clarks Crossing Rd., Vienna'


def test_a_single_entry_is_left_to_other_templates():
    one = '<h2>Equestrian Trails</h2><p><b>CLARKS CROSSING</b><br/> ADDRESS: 9850 Clarks Crossing Rd., Vienna</p>'
    assert parse_page(fairfax_page(one), FFX + 'trails/x', FCTX) == []


def test_name_town_list_needs_a_reviewed_locality_profile():
    raw = '<html><body><main>' + TRAILS + '</main></body></html>'
    url = 'https://parks.example.gov/trails'
    ctx = dict(FCTX, url_prefixes=['https://parks.example.gov/'])
    assert len(parse_page(raw, url, ctx)) == 3
    assert parse_page(raw, url, dict(ctx, locality_key='somewhere-else')) == []


# -- hcard_address: CivicPlus Facilities module and other hCard pages --------

def facility(name, street='44105 Heron Way', locality='Lansdowne, VA ', postal='20176', cards=1):
    card = f'''<div class="section address"><h4>{name}</h4><p class="adr">
      <span class="street-address">{street}</span><br/>
      <span class="locality">{locality}</span> <span class="postal-code">{postal}</span></p>
      <h4>Contact</h4><a href="tel:7037770343">703-777-0343</a></div>'''
    return f'''<html><body><div id="moduleContent"><h1>Loudoun County Facilities</h1>
    <div id="FacilitiesContent" class="moduleContentNew"><div class="sidebar">{card * cards}</div></div></div>
    <footer><p class="adr"><span class="street-address">1 Harrison St SE</span>
    <span class="locality">Leesburg, VA</span> <span class="postal-code">20175</span></p></footer>
    <script src="/DocumentCenter/x.js"></script></body></html>'''


URL_FAC = LDN + 'Facilities/Facility/Details/Bazil-Newman-Riverfront-Park-31'


def test_hcard_facility_page():
    reading = read_page(facility('Bazil Newman Riverfront Park'), URL_FAC, LCTX)
    assert reading.template == 'hcard_address' and reading.platform == 'civicplus'
    [record] = reading.records
    assert record['title'] == 'Bazil Newman Riverfront Park'
    assert record['location_text'] == '44105 Heron Way, Lansdowne, VA 20176'
    assert record['source_url'] == record['extracted_from_url'] == URL_FAC
    assert record['location_evidence']['method'] == 'publisher_hcard_address'


def test_hcard_uses_first_entrance_and_trims_title_punctuation():
    raw = facility('Gwen Thompson Briar Patch Park-',
                   street='22388 Belmont Ridge Rd. (east Brambleton)</span><span class="street-address">22404 Water Vista Dr.',
                   locality='Ashburn, VA ', postal='20148')
    [record] = parse_page(raw, URL_FAC, LCTX)
    assert record['title'] == 'Gwen Thompson Briar Patch Park'
    assert record['location_text'] == '22388 Belmont Ridge Rd., Ashburn, VA 20148'


def test_trailhead_is_an_activity():
    [record] = parse_page(facility('Evergreen Mills Trailhead', street='21332 Marcum Farm Court',
                                   locality='Leesburg, VA', postal='20175'), URL_FAC, LCTX)
    assert record['title'] == 'Evergreen Mills Trailhead'


@pytest.mark.parametrize('kwargs', [
    dict(name='Ashburn Park Pavilion'),                          # sub-area of a park
    dict(name='Ashburn Library'),                                # not an activity
    dict(name='Broad Run Stream Valley Park', street='Loudoun Reserve Drive'),  # no street number
    dict(name='Lake Park', locality='Arlington, VA', postal='22201'),          # outside the county
    dict(name='Lake Park', postal='22201'),                      # ZIP outside the county
    dict(name='Lake Park', cards=2),                             # ambiguous
])
def test_hcard_near_misses(kwargs):
    assert parse_page(facility(**kwargs), URL_FAC, LCTX) == []


# -- civicplus_subpages: in-content child lists and facility links ----------

def civicplus_directory():
    items = ''.join(f'''<li class="megaMenuItem widgetItem"><div class="widgetTitle">
        <a href="{href}">{text}</a></div><p class="widgetDesc"></p></li>''' for href, text in (
        ('/1285/Claude-Moore-Park', 'Claude Moore Park'),
        ('/Facilities/Facility/Details/Bles-Park-22', 'Bles Park'),
        ('https://www.example.org/elsewhere', 'Elsewhere Park')))
    return f'''<html><body><nav class="megaMenu"><a href="/9999/Jobs">Jobs</a></nav>
    <div id="page" class="moduleContentNew"><div class="pageContent cpGrid cpGrid24">
      <div class="widget editor"><p>See <a href="/Facilities/Facility/Details/Hanson-Park-186">Hanson Park</a>
      and <a href="/Facilities/Facility/Details/Ashburn-Park-Pavilion-189">Ashburn Park Pavilion</a>.</p></div>
      <nav class="widget dynamicSubpage widgetPages"><ol class="semanticList">{items}</ol></nav>
    </div></div></body></html>'''


def test_civicplus_in_content_links_are_followed_without_sub_areas():
    links = discover_links(civicplus_directory(), LDN + '5804/Regional-Parks', LCTX)
    assert links == [LDN + '1285/Claude-Moore-Park', LDN + 'Facilities/Facility/Details/Bles-Park-22',
                     LDN + 'Facilities/Facility/Details/Hanson-Park-186']
    assert parse_page(civicplus_directory(), LDN + '5804/Regional-Parks', LCTX) == []


def test_page_without_main_or_layout_template_is_still_unusable():
    with pytest.raises(ValueError, match='unusable_activity_page'):
        parse_page('<html><body><p>Parks</p></body></html>', LDN + '4136/Parks-Trails', LCTX)


# -- shared directory reader: FAQ and sentence headings are not activities --

def test_directory_drops_faq_and_sentence_titles():
    section = ('<h2>{0}</h2><p>925 Springvale Road<br/>Great Falls, VA 22066</p>')
    raw = fairfax_page(section.format('Turner Farm Park Observatory: Frequently Asked Questions')
                       + section.format('Planning your visit? Here is everything you need to know.')
                       + section.format('Turner Farm Park')
                       + section.format('Riverbend Park').replace('925 Springvale Road', '8700 Potomac Hills St.'))
    titles = [r['title'] for r in parse_page(raw, FFX + 'turner-farm', FCTX)]
    assert titles == ['Turner Farm Park', 'Riverbend Park']


def test_platform_fingerprints():
    assert templates.platform('<div class="pageContent cpGrid">') == 'civicplus'
    assert templates.platform('<script src="/wp-content/x.js">') == 'wordpress'
    assert templates.platform('<html data-drupal-selector="x">') == 'drupal'
    assert templates.platform('<html></html>') is None
