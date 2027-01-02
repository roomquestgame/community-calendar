"""Owner request 2027-01-01 (batch 3: Portland, Seattle, Albuquerque, San Antonio):
document base links, hero title headers with an address strip, and
row-header tables with quadrant streets."""
from roomquest import things_to_do_directory as directory
from roomquest.things_to_do_extract import discover_links, read_page


def ctx(key, city, state, prefix):
    return {"source_key": "web:test", "parser": "general", "city": city, "state": state,
            "locality_key": key, "url_prefixes": [prefix]}


SEA = ctx("seattle-metro-wa", "Seattle", "WA", "https://www.seattle.gov/parks/")
ABQ = ctx("albuquerque-metro-nm", "Albuquerque", "NM", "https://www.cabq.gov/parksandrecreation/")


def test_relative_links_resolve_against_a_same_host_base():
    raw = ('<html><head><base href="/" /></head><body><main>'
           + "".join(f'<a href="parks/parks/park-{i}">Park {i}</a>' for i in range(3))
           + '<a href="/parks/about">About</a><a href="#top">Top</a></main></body></html>')
    links = discover_links(raw, "https://www.seattle.gov/parks/allparks", SEA)
    assert "https://www.seattle.gov/parks/parks/park-0" in links
    assert not any("/parks/parks/parks/" in link for link in links)


def test_an_other_host_base_is_ignored():
    raw = '<base href="https://evil.test/"><a href="x">x</a>'
    assert directory.apply_base(raw, "https://www.seattle.gov/parks/a") == raw


def seattle(address="564 12th Ave., Seattle, WA 98122"):
    return ("<html><head><base href='/'></head><body><header class='site'><nav><ul><li>Home</li></ul></nav></header>"
            "<div class='banner__featureImage contained'><header aria-labelledby='page_title'>"
            "<h1 id='page_title'>12th Ave Square Park</h1></header></div>"
            "<section class='contained locationDetail'><ul><li><address class='location'>"
            f"<a href='https://goo.gl/maps/x'>{address}</a></address></li></ul></section>"
            "<main class='content park'><p>A small park.</p></main>"
            "<footer>Mailing Address: 100 Dexter Ave N, Seattle WA, 98109</footer></body></html>")


def test_hero_title_header_with_a_following_address_strip():
    url = "https://www.seattle.gov/parks/parks/12th-ave-square-park"
    reading = read_page(seattle(), url, SEA)
    assert reading.template == "heading_address"
    [record] = reading.records
    assert record["title"] == "12th Ave Square Park"
    assert record["location_text"] == "564 12th Ave., Seattle, WA 98122"


def test_address_strip_outside_the_profile_is_dropped():
    url = "https://www.seattle.gov/parks/parks/12th-ave-square-park"
    assert read_page(seattle("564 12th Ave., Portland, OR 97201"), url, SEA).records == []


def test_row_header_table_with_quadrant_streets():
    rows = "".join(f'<tr><th scope="row">{n}</th><td>{a}</td></tr>' for n, a in (
        ("Academy Hills Park", "9709 Layton NE"), ("Alamosa Park", "1100 Bataan SW"),
        ("Altura Park", "4200 Hannette NE"), ("Pinon Pointe Park", "Button Quail and Las Ventanas NW"),
        ("Garfield Park", "3501 6th NW &amp; Fitzgerald")))
    raw = ("<main><table><thead><tr><th>Park Name</th><th>Address</th></tr></thead>"
           f"<tbody>{rows}</tbody></table></main>")
    url = "https://www.cabq.gov/parksandrecreation/parks/city-parks/park-addresses"
    reading = read_page(raw, url, ABQ)
    assert reading.template == "address_table"
    assert [r["location_text"] for r in reading.records] == [
        "9709 Layton NE, Albuquerque, NM", "1100 Bataan SW, Albuquerque, NM", "4200 Hannette NE, Albuquerque, NM"]


def test_blocked_redirect_reports_its_location():
    # Portland Parks 2027-01-01: /parks/find-park answers 301 -> /parks/search.
    # The worker never follows it; it reports the address so the database can
    # admit it as a separate, robots-checked page.
    from contextlib import ExitStack
    from unittest.mock import Mock, patch
    import pytest
    from roomquest import preview_worker as w
    response = Mock(status_code=301, encoding="utf-8")
    response.headers = {"Location": "/parks/search", "Content-Type": "text/html"}
    session = Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock(return_value=False)
    session.get.return_value = response
    patches = [patch.object(w.requests, "Session", return_value=session), patch.object(w, "validate_public_dns"),
               patch.object(w, "robots_allowed", return_value=True), patch.object(w, "pace_publisher"),
               patch.object(w, "activity_before_request"), patch.object(w, "current_snapshot")]
    with ExitStack() as stack:
        for item in patches:
            stack.enter_context(item)
        with pytest.raises(w.PreviewError, match="^redirect_blocked$") as caught:
            w.fetch_publisher("https://www.portland.gov/parks/find-park", "text/html", respect_robots=True,
                              allowed_hosts=("www.portland.gov",), follow_redirects=False)
    assert caught.value.redirect_to == "https://www.portland.gov/parks/search"
    response.close.assert_called_once()
