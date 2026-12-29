from roomquest.things_to_do_extract import read_page


def ctx(key, city, state, prefix):
    return {"source_key": "web:test", "parser": "general", "city": city, "state": state,
            "locality_key": key, "url_prefixes": [prefix]}


def test_columbus_google_maps_link():
    # Columbus Recreation and Parks, as published 2026-12-29.
    raw = ("<html><body><header><a href='https://www.google.com/maps?q=90+W+Broad'>90 W Broad St, Columbus, OH 43215</a></header>"
           "<div id='content'><h1> Alexander Park </h1><div class='acf-50'><h3>General Information</h3>"
           "<div class='park-item-wrap'><div class='text'><a href='https://www.google.com/maps/search/?api=1&query=215 W Long St, Columbus Oh 43215'"
           " title='Link to 215 W Long St, Columbus, OH 43215'>215 W Long St, Columbus, OH 43215</a></div></div>"
           "<div class='park-item-wrap'><div class='text'>(614) 645-3300</div></div></div></div>"
           "<footer>1111 E Broad St, Columbus, OH 43205</footer></body></html>")
    reading = read_page(raw, "https://columbusrecparks.com/parks/alexander-park/",
                        ctx("columbus-metro-oh", "Columbus", "OH", "https://columbusrecparks.com/parks/"))
    assert reading.template == "place_map_link"
    [record] = reading.records
    assert record["title"] == "Alexander Park"
    assert record["location_text"] == "215 W Long St, Columbus, OH 43215"
    assert record["location_evidence"]["method"] == "publisher_map_link"


def test_cobb_arcgis_link_with_line_break():
    raw = ("<html><body><main><article><h1>East Cobb Park</h1><p>A 13-acre park.</p></article>"
           "<div><div>Address and Hours</div><a href='https://www.arcgis.com/apps/mapviewer/index.html?find=3322%20Roswell%20Road'>"
           "3322 Roswell Road<br/>Marietta,  GA 30068</a><a href='tel:770-528-8860'>770-528-8860</a></div></main>"
           "<footer><p>100 Cherokee Street Marietta, GA 30090</p></footer></body></html>")
    [record] = read_page(raw, "https://www.cobbcounty.org/parks/find-park/east-cobb-park",
                         ctx("atlanta-metro-ga", "Marietta", "GA", "https://www.cobbcounty.org/parks/")).records
    assert record["title"] == "East Cobb Park"
    assert record["location_text"] == "3322 Roswell Road, Marietta, GA 30068"


def test_scottsdale_card_and_listing_left_to_others():
    detail = ("<html><body><main><h1>Chaparral Park</h1><div class='card'><div class='card-header'>Park Information</div>"
              "<p class='card-text'><a href='https://www.google.com/maps/place/5401%20N.%20Hayden%20Road'>5401 N. Hayden Road<br>"
              "Scottsdale, AZ 85250</a></p></div></main></body></html>")
    c = ctx("phoenix-metro-az", "Scottsdale", "AZ", "https://www.scottsdaleaz.gov/parks/")
    [record] = read_page(detail, "https://www.scottsdaleaz.gov/parks/find-a-park/chaparral-park", c).records
    assert record["location_text"] == "5401 N. Hayden Road, Scottsdale, AZ 85250"
    listing = ("<html><body><main><h1>Find a Park</h1>"
               "<a href='https://www.google.com/maps/place/1'>5401 N. Hayden Road<br>Scottsdale, AZ 85250</a>"
               "<a href='https://www.google.com/maps/place/2'>4707 N. Hayden Road<br>Scottsdale, AZ 85251</a></main></body></html>")
    reading = read_page(listing, "https://www.scottsdaleaz.gov/parks/find-a-park", c)
    assert reading.template != "place_map_link"


def test_address_outside_the_metro_is_refused():
    raw = ("<html><body><main><h1>Lake Park</h1><a href='https://maps.google.com/?q=x'>12 Main St<br>Dayton, OH 45402</a>"
           "</main></body></html>")
    reading = read_page(raw, "https://columbusrecparks.com/parks/lake-park/",
                        ctx("columbus-metro-oh", "Columbus", "OH", "https://columbusrecparks.com/parks/"))
    assert not reading.records
