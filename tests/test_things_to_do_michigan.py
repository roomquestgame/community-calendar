"""Oakland and Macomb County, MI readers (owner request 2026-12-23).

Fixtures are synthetic, shaped like layouts observed on 2026-12-23:
www.oaklandcountymi.gov parks-trails (Sitefinity "Facility Directory" in a
Next.js server payload) and CivicPlus /Facilities directories in Macomb County.
"""
import json

from roomquest import things_to_do_ai, things_to_do_localities as localities, things_to_do_worker
from roomquest.things_to_do_extract import discover_links, read_page
from roomquest.things_to_do_templates import NONRECREATION

OAK = 'https://www.oaklandcountymi.gov/community/oakland-county-parks/parks-trails'
OCTX = dict(parser='general', source_key='web:' + 'o' * 64, city='Waterford', state='MI',
            locality_key='oakland-county-mi', url_prefixes=[OAK])


def facility(fid, title, street, city, zipcode, slug, display=True, thumb=True):
    item = {"Id": fid, "LastModified": "2026-09-03T15:00:47Z", "UrlName": slug, "Title": title,
            "FacilityAddress2": "", "FacilityAddress": street, "State": "MI", "ZIPCode": zipcode,
            "Display": display, "City": city, "Latitude": "42.8", "Longitude": "-83.1",
            "FacilityDetails": "<p>Trails and a beach.</p>" if slug == "addison-oaks" else ""}
    if thumb:
        item["ThumbnailImage"] = [{"Id": "x", "Url": f"https://cdn.oaklandcountymi.gov/img/{slug}.jpg"}]
    return item


def sitefinity_page(items, views):
    nav = {"children": [{"Id": "n" + str(i), "Title": t, "ViewUrl": v, "children": []}
                        for i, (t, v) in enumerate(views)]}
    payload = ('68:["$","$L6a",null,' + json.dumps({"nav": nav}, separators=(",", ":"))[:-1]
               + ',"facilities":' + json.dumps(items, separators=(",", ":")) + '}]\n')
    chunk = json.dumps(payload)[1:-1]
    return (f'<!DOCTYPE html><html><body><main><h1>Parks &amp; Trails</h1></main>'
            f'<script>self.__next_f.push([1,"{chunk}"])</script></body></html>')


ITEMS = [
    facility("5a7861b4-82b9-4883-8909-7d994429a5ac", "Addison Oaks", "1480 West Romeo Road",
             "Leonard", "48367", "addison-oaks"),
    facility("39ca9639-9d1a-4011-93bb-019e6cb1448d", "Red Oaks Waterpark", "1455 E. Thirteen Mile Road",
             "Madison Heights", "48071", "red-oaks-waterpark", thumb=False),
    facility("d596c305-b6e3-4a50-bb4b-019e6cb14492", "Hidden Facility", "1 Main Street",
             "Waterford", "48328", "hidden", display=False),
    facility("53fb5fa0-84f5-4249-ae27-019e6cb14494", "Out Of County", "100 Main Street",
             "Detroit", "48226", "out-of-county"),
]
VIEWS = [("Addison Oaks", "/community/oakland-county-parks/parks-trails/addison-oaks"),
         ("Red Oaks Waterpark", "/community/oakland-county-parks/parks-trails/red-oaks/red-oaks-waterpark")]


def test_sitefinity_directory_reads_each_facility_in_the_county():
    reading = read_page(sitefinity_page(ITEMS, VIEWS), OAK, OCTX)
    assert reading.template == 'sitefinity_facility_directory'
    assert [r['title'] for r in reading.records] == ['Addison Oaks', 'Red Oaks Waterpark']
    first, second = reading.records
    assert first['location_text'] == '1480 West Romeo Road, Leonard, MI 48367'
    assert first['source_url'] == OAK + '/addison-oaks'
    assert first['extracted_from_url'] == OAK
    assert first['description'] == 'Trails and a beach.'
    assert first['image_url'] == 'https://cdn.oaklandcountymi.gov/img/addison-oaks.jpg'
    assert first['location_evidence']['method'] == 'publisher_facility_record'
    assert second['source_url'] == OAK + '/red-oaks/red-oaks-waterpark'
    assert 'image_url' not in second and 'description' not in second
    assert len({r['external_id'] for r in reading.records}) == 2


def test_sitefinity_link_outside_scope_falls_back_to_the_page():
    views = [("Addison Oaks", "/elsewhere/addison-oaks")]
    reading = read_page(sitefinity_page(ITEMS[:1], views), OAK, OCTX)
    assert reading.records[0]['source_url'] == OAK


def test_michigan_profiles_split_shared_zip_ranges():
    oak, mac = localities.PROFILES['oakland-county-mi'], localities.PROFILES['macomb-county-mi']
    assert localities.address_ok('Shelby Township', 'MI', '48316', {'locality_key': 'macomb-county-mi'})
    assert not localities.address_ok('Shelby Township', 'MI', '48316', {'locality_key': 'oakland-county-mi'})
    assert localities.address_ok('Rochester Hills', 'MI', '48307', {'locality_key': 'oakland-county-mi'})
    assert not localities.address_ok('Detroit', 'MI', '48226', {'locality_key': 'oakland-county-mi'})
    assert oak['zip'].match('48367') and not oak['zip'].match('48316')
    assert mac['zip'].match('48045') and not mac['zip'].match('48328')


def test_city_directories_skip_government_buildings():
    for name in ('Fire Station 2', '41A District Court', 'City Hall', 'Board Chambers',
                 'Department of Public Works'):
        assert NONRECREATION.search(name), name
    for name in ('Civic Center Park', 'Budd Park', 'Tennis Courts', 'Arboretum', 'Library'):
        assert not NONRECREATION.search(name), name


def test_civicplus_directory_leads_leave_out_government_buildings():
    site = 'https://www.clintontownship.com'
    ctx = dict(parser='general', source_key='web:' + 'c' * 64, city='Clinton Township', state='MI',
               locality_key='macomb-county-mi', url_prefixes=[site + '/Facilities'])
    raw = f'''<html><body><!-- CivicPlus --><div class="pageContent"><main><h1>Facilities</h1>
      <a href="/Facilities/Facility/Details/Arboretum-6">Arboretum</a>
      <a href="/Facilities/Facility/Details/Board-Chambers-19">Board Chambers</a>
      <a href="/Facilities/Facility/Details/Budd-Park-7">Budd Park</a>
      <a href="/Facilities/Facility/Details/Fire-Station-1-2">Fire Station 1</a>
    </main></div></body></html>'''
    links = discover_links(raw, site + '/Facilities', ctx)
    assert site + '/Facilities/Facility/Details/Arboretum-6' in links
    assert site + '/Facilities/Facility/Details/Budd-Park-7' in links
    assert not any('Board-Chambers' in x or 'Fire-Station' in x for x in links)


def test_evergreen_v10_is_accepted():
    assert 'evergreen-v10' in things_to_do_worker.AUTONOMOUS_POLICIES
    assert 'evergreen-v10' in things_to_do_ai.AI_POLICIES
