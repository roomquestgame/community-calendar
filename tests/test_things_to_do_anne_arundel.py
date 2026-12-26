from roomquest import things_to_do_localities as localities
from roomquest.things_to_do_extract import in_scope

LISTING = "https://www.aacounty.org/recreation-parks/parks/community-parks"
CONTEXT = {"url_prefixes": [LISTING]}


def test_query_string_listing_pages_stay_in_scope():
    assert in_scope(LISTING + "?page=3", CONTEXT)
    assert in_scope(LISTING + "?page=24", CONTEXT)
    assert in_scope(LISTING + "/bay-head-park", CONTEXT)


def test_other_queries_and_lookalike_paths_stay_out_of_scope():
    assert not in_scope(LISTING + "?page=3&search=x", CONTEXT)
    assert not in_scope(LISTING + "?search=x", CONTEXT)
    assert not in_scope(LISTING + "x?page=3", CONTEXT)
    assert not in_scope(LISTING + "?page=", CONTEXT)


def test_maryland_county_profiles():
    aa = localities.PROFILES["anne-arundel-county-md"]
    balt = localities.PROFILES["baltimore-county-md"]
    assert "glen burnie" in aa["towns"] and aa["zip"].match("21061") and aa["zip"].match("20776")
    assert "towson" in balt["towns"] and balt["zip"].match("21286") and not balt["zip"].match("21061")
