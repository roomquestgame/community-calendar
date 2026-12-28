"""South Florida county readers (owner request 2026-12-23).

Fixtures are synthetic, shaped like layouts observed on 2026-12-23:
discover.pbc.gov/parks (SharePoint 2013, no main/article) and
www.broward.org/parks/parklocations (Next.js + Sitecore server payload).
"""
import json

from roomquest import things_to_do_ai, things_to_do_worker
from roomquest.things_to_do_extract import discover_links, read_page

PBC = 'https://discover.pbc.gov/parks/'
PCTX = dict(parser='general', source_key='web:' + 'p' * 64, city='Palm Beach County', state='FL',
            locality_key='palm-beach-county-fl',
            url_prefixes=[PBC + 'pages/all-parks.aspx', PBC + 'Locations/'])
BRO = 'https://www.broward.org/parks/parklocations'
BCTX = dict(parser='general', source_key='web:' + 'b' * 64, city='Broward County', state='FL',
            locality_key='broward-county-fl', url_prefixes=[BRO])


def sharepoint(body):
    return f'''<!DOCTYPE html><html class="ms-isBot"><body>
    <div id="s4-workspace"><nav><a href="{PBC}Locations/Nav-Park.aspx">Nav Park</a></nav>
    <div id="DeltaPlaceHolderMain">{body}</div>
    <footer>301 North Olive Avenue, West Palm Beach, Florida 33401</footer></div></body></html>'''


A_Z = sharepoint(f'''<h1>Parks A-Z</h1><ul class="dfwp-column dfwp-list">
  <li class="dfwp-item"><div class="item link-item bullet"><a href="{PBC}Locations/Affron.aspx">Affron, Lake Worth</a></div></li>
  <li class="dfwp-item"><div class="item link-item bullet"><a href="/parks/Locations/Burt-Aaronson.aspx">Burt Aaronson South County Regional, west of Boca Raton</a></div></li>
  <li class="dfwp-item"><div class="item link-item bullet"><a href="https://www.pbcgov.org/erm/natural-areas/">Natural Areas</a></div></li>
  <li class="dfwp-item"><div class="item link-item bullet"><a href="{PBC}Publications/Regional_Info_Sheets.pdf">Info sheets</a></div></li>
</ul>''')


def park(title, entrance, amenities='<li>playground</li><li>picnic areas</li>'):
    return sharepoint(f'''<h1>{title.split()[0]}</h1><h1>\u200b\u200b{title}</h1>
    <a href="{PBC}pages/all-parks.aspx">Return to All Parks A-Z</a>
    <h3>ENTRANCE</h3><p>{entrance}</p><a href="https://maps.google.com/">Google Maps</a>
    <p>HOURS:<br/>Sunrise - Sunset</p><h3>AMENITIES</h3><ul>{amenities}</ul>
    <h3>INFORMATION</h3><p>dogs</p>''')


def test_pbc_parks_a_z_yields_park_pages_only():
    reading = read_page(A_Z, PBC + 'pages/all-parks.aspx', PCTX)
    assert reading.records == []
    links = discover_links(A_Z, PBC + 'pages/all-parks.aspx', PCTX)
    assert links == [PBC + 'Locations/Affron.aspx', PBC + 'Locations/Burt-Aaronson.aspx']


def test_pbc_park_page_reads_entrance_address_with_zip():
    raw = park('Affron Park', '4777 Serafica Drive<br/>Lake Worth, Florida 33461')
    reading = read_page(raw, PBC + 'Locations/Affron.aspx', PCTX)
    assert reading.template == 'pbc_sharepoint'
    [record] = reading.records
    assert record['title'] == 'Affron Park'
    assert record['location_text'] == '4777 Serafica Drive, Lake Worth, FL 33461'
    assert record['evidence_level'] == 'detail'
    assert record['description'].startswith('Amenities: playground')


def test_pbc_park_page_reads_one_line_entrance_without_zip():
    raw = park('Burt Aaronson South County Regional Park',
               '- 11500 Yamato Road, west of Boca Raton, Florida<br/>- 11200 Park Access Road, west of Boca Raton, Florida')
    [record] = read_page(raw, PBC + 'Locations/Burt-Aaronson.aspx', PCTX).records
    assert record['location_text'] == '11500 Yamato Road, Boca Raton, FL'


def test_pbc_rejects_town_outside_palm_beach_county():
    raw = park('Stray Park', '100 Main Street<br/>Fort Lauderdale, Florida 33301')
    assert read_page(raw, PBC + 'Locations/Stray.aspx', PCTX).records == []


def test_pbc_reader_ignores_other_hosts():
    from roomquest import things_to_do_templates as templates
    raw = park('Affron Park', '4777 Serafica Drive<br/>Lake Worth, Florida 33461')
    ctx = dict(PCTX, url_prefixes=['https://example.org/parks/'])
    page = templates.Page(raw, 'https://example.org/parks/Locations/Affron.aspx', ctx, lambda *_: True)
    assert templates.PalmBeachSharePoint().detect(page) is False
    assert templates.PalmBeachSharePoint().records(page) == []


def sitecore_page(parks):
    payload = json.dumps({"items": parks}, separators=(",", ":"))
    chunk = json.dumps('0:' + payload)[1:-1]
    return f'''<!DOCTYPE html><html><body><main><h1>Park Locations</h1><p>54 results</p></main>
    <script>self.__next_f.push([1,"{chunk}"])</script></body></html>'''


def sc(pid, name, address, description='<p>A park.</p>', amenities='Picnic Area, Playground'):
    jv = lambda v: {"jsonValue": {"value": v}}  # noqa: E731
    return {"id": pid, "parkName": jv(name), "city": jv(""), "address": jv(address),
            "amenities": jv(amenities), "description": jv(description)}


def test_broward_reads_every_park_record_in_the_payload():
    raw = sitecore_page([
        sc('A' * 32, 'Anne Kolb Nature Center', ' 751 Sheridan St., Hollywood, FL 33019'),
        sc('B' * 32, 'Boaters Park', ' 2450 S.W. 42nd St., Fort Lauderdale, FL 33312'),
        sc('C' * 32, 'Out Of County Park', ' 1 Main St., Miami, FL 33130'),
        sc('A' * 32, 'Anne Kolb Nature Center', ' 751 Sheridan St., Hollywood, FL 33019'),
    ])
    reading = read_page(raw, BRO, BCTX)
    assert reading.template == 'broward_park_locations'
    assert [r['title'] for r in reading.records] == ['Anne Kolb Nature Center', 'Boaters Park']
    first = reading.records[0]
    assert first['location_text'] == '751 Sheridan St., Hollywood, FL 33019'
    assert first['source_url'] == BRO
    assert first['description'] == 'A park. Amenities: Picnic Area, Playground'
    assert len({r['external_id'] for r in reading.records}) == 2


def test_broward_reader_is_capped_at_the_shared_page_limit():
    from roomquest.things_to_do_records import MAX_PAGE_RECORDS
    parks = [sc(f'{i:032X}', f'Park {i}', f' {100 + i} Main St., Davie, FL 33314') for i in range(MAX_PAGE_RECORDS + 10)]
    assert len(read_page(sitecore_page(parks), BRO, BCTX).records) == MAX_PAGE_RECORDS


def test_evergreen_v9_is_accepted():
    assert 'evergreen-v9' in things_to_do_worker.AUTONOMOUS_POLICIES
    assert 'evergreen-v9' in things_to_do_ai.AI_POLICIES
