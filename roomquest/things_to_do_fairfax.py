"""Reviewed reader for Fairfax County Park Authority facility pages.

Owner-approved (Ben, 2026-11-29) for evergreen-v2. Scope is deliberately narrow:

* host ``www.fairfaxcounty.gov`` under ``/parks/`` only, and only for a source
  whose verified locality is ``Fairfax County, VA``;
* the facility identity is the single page hero ``<h1>`` (live HTML) or the first
  ``#`` heading (retained publisher markdown);
* the address comes only from the facility's own Location block, whose name must
  match that identity, never from the page-wide contact card, footer or the
  Park Authority headquarters shown on department pages;
* the postal locality must be on the reviewed Fairfax County list below, the
  state must be VA/Virginia, and the ZIP must be a Northern Virginia ZIP.

The publisher address is the location claim. The target locality is only a
check. Anything that does not match returns no record; nothing here publishes.
"""
from hashlib import sha256
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from roomquest.things_to_do_localities import PROFILES
from roomquest.things_to_do_search import canonical_url

HOST = "www.fairfaxcounty.gov"
PREFIX = "https://www.fairfaxcounty.gov/parks/"
# USPS place names used for street addresses inside Fairfax County, reviewed
# 2026-11-29; a park address outside this list is held for review, not guessed.
# The list now lives in the shared locality profile (EVE-219).
POSTAL_LOCALITIES = PROFILES["fairfax-county-va"]["towns"]
ZIP = PROFILES["fairfax-county-va"]["zip"]
HINT = re.compile(r"\b(parks?|playgrounds?|trails?|gardens?|museums?|nature centers?|swimming|picnics?)\b", re.I)
ADDRESS = re.compile(
    r"(?P<street>\d{1,6}\s+[A-Za-z0-9 .'’-]{2,80}?)\s*\n\s*"
    r"(?P<city>[A-Za-z][A-Za-z .'-]{1,40}?)\s*,\s*(?:VA|Virginia)\s*,?\s*(?P<zip>\d{5}(?:-\d{4})?)\b")
# Both Location-node forms: /parks/<park>-location and /parks/<park>/location
# (EVE-219: Ellanor C. Lawrence, Frying Pan Farm and Green Spring use the latter).
LOCATION_LINK = re.compile(r"^/parks/[a-z0-9-]+(?:-|/)location$")
# Assets, location nodes, dated event pages and policy/hours/contact pages.
SKIP_PATH = re.compile(r"(?:^/parks/sites/|^/parks/contact/|[-/]location$|/events?$|/\d{6}$"
                       r"|/(?:rules|hours|operational-hours|holiday-hours)$|\.(?:pdf|jpe?g|png|docx?)$)", re.I)


ROOT = ".department-detail-rightcolumn"
# The page's own facility Location block belongs to parse_page, never to the
# directory reader; the HQ contact card sits outside ROOT.
EXCLUDE = ("article.location",)


def locality_ok(city, state, postal, context):
    """Directory-reader locality check: the reviewed Fairfax County postal list."""
    return state == "VA" and city.casefold() in POSTAL_LOCALITIES and bool(ZIP.match(postal or ""))


def applies(url, context):
    """True only for the reviewed Fairfax County parks scope."""
    value = canonical_url(url) if isinstance(url, str) else None
    return bool(value and urlsplit(value).hostname == HOST and value.startswith(PREFIX)
                and str(context.get("city", "")).casefold() == "fairfax county"
                and str(context.get("state", "")).casefold() == "va")


def _clean(value):
    return " ".join(value.replace(" ", " ").split())


def _address(text):
    """Return (location_text, quote) for exactly one reviewed address, else None."""
    found = {(_clean(m["street"]).rstrip(","), _clean(m["city"]), m["zip"]): _clean(m.group(0))
             for m in ADDRESS.finditer(text)}
    if len(found) != 1:
        return None
    (street, city, postal), quote = found.popitem()
    if city.casefold() not in POSTAL_LOCALITIES or not ZIP.match(postal):
        return None
    return f"{street}, {city}, VA {postal}", quote


def _names_match(title, location_name):
    """The Location block must name this facility or the park that contains it."""
    title, place = title.casefold(), location_name.casefold()
    return title == place or title.startswith(place + " ")


def _record(title, url, context, location, quote, method):
    return {"external_id": "web:sha256:" + sha256(url.encode()).hexdigest(),
            "title": title, "source_url": url, "extracted_from_url": url,
            "location_text": location, "source_key": context["source_key"],
            "evidence_level": "detail",
            "location_evidence": {"url": url, "method": method, "quote": quote}}


def parse_page(raw, url, context):
    if not applies(url, context) or len(raw.encode()) > 1_500_000:
        raise ValueError("invalid_activity_scope")
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.body
    # Department/list pages (page-node-type-page) show only headquarters.
    if body is None or "page-node-type-listing-page" not in (body.get("class") or []):
        return []
    heroes = soup.select("section#sub-hero h1")
    locations = soup.select("article.location")
    if len(heroes) != 1 or len(locations) != 1:
        return []
    title = _clean(heroes[0].get_text(" ", strip=True))
    if not title or len(title) > 300 or not HINT.search(title) or title.casefold() == "park authority":
        return []
    block = locations[0]
    names = [a for a in block.select("h3 a[href]") if LOCATION_LINK.match(a.get("href", ""))]
    if len(names) != 1:
        return []
    place = _clean(names[0].get_text(" ", strip=True))
    if not place.casefold().endswith(" location") or not _names_match(title, place[:-len(" location")]):
        return []
    # Text after the Location heading: street line, then "City, VA, ZIP".
    for tag in block.select("br"):
        tag.replace_with("\n")
    heading = names[0].find_parent("h3")
    # The facility's primary address is printed between the Location heading
    # and its "Link to Google Maps"; later lines may list other buildings
    # (E.C. Lawrence's pond shelter) and must not make the block ambiguous.
    parts = []
    for node in heading.next_siblings:
        if getattr(node, "name", None) == "a" and "google.com/maps" in node.get("href", ""):
            break
        parts.append(str(node) if isinstance(node, str) else node.get_text("\n"))
    text = "".join(parts)
    found = _address(text)
    if not found:
        return []
    return [_record(title, canonical_url(url), context, *found, "publisher_address")]


def discover_links(raw, url, context):
    """Facility links from the page's own content column only."""
    if not applies(url, context) or len(raw.encode()) > 1_500_000:
        raise ValueError("invalid_activity_scope")
    from roomquest.things_to_do_extract import in_scope
    soup = BeautifulSoup(raw, "html.parser")
    column = soup.select_one(".department-detail-rightcolumn")
    if column is None:
        return []
    for block in column.select("article.location"):
        block.decompose()
    links, own = [], canonical_url(url)
    for link in column.select("a[href]")[:500]:
        target = canonical_url(urljoin(url, link.get("href", "")))
        if (not target or target == own or target in links or not in_scope(target, context)
                or not target.startswith(PREFIX) or SKIP_PATH.search(urlsplit(target).path)):
            continue
        rest = target[len(PREFIX):]  # every path starts /parks/; judge only what follows
        if rest and HINT.search(link.get_text(" ", strip=True) + " " + rest):
            links.append(target)
        if len(links) == 40:
            break
    return links


MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.M)
MD_LOCATION = re.compile(r"^#{2,6}\s+\[([^\]]{1,300})\]\((/parks/[a-z0-9-]+(?:-|/)location)\)\s*$", re.M)


def extract_retained(metadata, url, context):
    """Same rules applied to retained publisher markdown for a reviewed URL."""
    if not applies(url, context) or metadata.get("raw_content_truncated") is True:
        return []
    raw = metadata.get("raw_content")
    if not isinstance(raw, str) or not raw or len(raw.encode()) > 100_000:
        return []
    first = next((m for m in MD_HEADING.finditer(raw) if m.group(1) == "#"), None)
    blocks = list(MD_LOCATION.finditer(raw))
    if first is None or len(blocks) != 1:
        return []
    title = _clean(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", first.group(2)))
    place = _clean(blocks[0].group(1))
    if (not title or len(title) > 300 or not HINT.search(title) or title.casefold() == "park authority"
            or not place.casefold().endswith(" location")
            or not _names_match(title, place[:-len(" location")])):
        return []
    # Only the lines that follow the Location heading, up to the next heading.
    tail = raw[blocks[0].end():]
    nxt = MD_HEADING.search(tail)
    section = re.sub(r"\[([^\]]+)\]\([^\n]*?\)", r"\1", tail[:nxt.start()] if nxt else tail)
    found = _address(section.replace(" ", " "))
    if not found:
        return []
    record = _record(title, canonical_url(url), context, *found, "retained_publisher_address")
    record["content_evidence"] = {"provider": "tavily", "request_id": metadata.get("request_id"),
                                  "truncated": metadata.get("raw_content_truncated", False)}
    return [record]
