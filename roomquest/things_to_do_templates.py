"""Reusable page templates for Things To Do (EVE-219, owner-approved 2026-12-13).

Instead of one reader per publisher, a page is matched against a registry of
layout templates. Each template has:

* ``detect(page)``  - cheap structural check: could this layout be here?
* ``records(page)`` - activities, each with its own publisher address;
* ``leads(page)``   - detail pages worth visiting (optional).

``read()`` tries the templates that detect the page, in registry order, and
returns the first template's records with the template name and a platform
fingerprint. ``extra_leads()`` adds links only a layout template can see to
the existing link logic. Phase 2 will remember the winning template per
source; nothing here is stored yet.

Every template keeps the existing rules: reviewed URL scope, footer/header
/navigation stripped, the publisher's own address as the location claim, the
target locality only as a check (``things_to_do_localities``), dated pages
treated as events, and records staged privately for human review.
There is no AI step: a page no template can read produces nothing.
"""
from dataclasses import dataclass, field
import json
import re
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from roomquest import things_to_do_directory as directory
from roomquest import things_to_do_fairfax as fairfax
from roomquest import things_to_do_localities as localities
from roomquest.things_to_do_search import canonical_url

from roomquest.things_to_do_records import (HOUSE_NUMBER, MAX_PAGE_RECORDS, READ_LIMIT as MAX_RECORDS,
                                             drop_route_alias)

TYPES = {"Park", "Playground", "Museum", "TouristAttraction", "PublicSwimmingPool"}
BAD = re.compile(r"\b(access denied|captcha|page not found|sign in to continue|403 forbidden)\b", re.I)
# Rentable or internal parts of a park: they share the park's address and are
# not separate activities (same rule as Fairfax picnic shelters in v3).
SUBAREA = re.compile(r"\b(pavilions?|shelters?|gazebos?|lodge|rooms?|suites?|classrooms?)\b", re.I)
# City facility directories also list government buildings. These are never
# things to do, so their pages are not fetched (2026-12-23, Michigan window).
NONRECREATION = re.compile(r"\b(fire\s+station|police|(?:district|circuit|county)\s+court|courthouse|city\s+hall"
                           r"|township\s+hall|(?:board|council)\s+chambers|public\s+works|dpw"
                           r"|water\s+treatment|wastewater|treasurer|clerk'?s?\s+office)\b", re.I)
# Template-level activity words: the shared hint plus trailheads.
ACTIVITY = re.compile(directory.HINT.pattern.replace("|greenways?)", "|greenways?|trailheads?|natural areas?)"), re.I)
LEGACY_HINT = re.compile(r"\b(park|playground|trail|garden|museum|nature center|dog park|swimming|picnic)\b", re.I)


@dataclass
class Page:
    raw: str
    url: str
    context: dict
    in_scope: object

    def soup(self):
        """A fresh parse: several templates remove nodes from their copy."""
        return BeautifulSoup(self.raw, "html.parser")


@dataclass
class Reading:
    records: list = field(default_factory=list)
    template: str = None
    platform: str = None
    total: int = 0
    next_offset: int = None


def platform(raw):
    """Coarse CMS fingerprint from markup only (no extra requests)."""
    head = raw[:400_000]
    if "cpGrid" in head or "/DocumentCenter/" in head or "CivicPlus" in head:
        return "civicplus"
    if "OpenCities" in head or "granicus" in head.casefold():
        return "granicus"
    if 'name="Generator" content="Drupal' in head or "drupal-settings-json" in head or "data-drupal-" in head:
        return "drupal"
    if "/wp-content/" in head or "/wp-includes/" in head:
        return "wordpress"
    if "static1.squarespace.com" in head or "Squarespace" in head[:20_000]:
        return "squarespace"
    return None


def _text(value, limit=12000):
    if not isinstance(value, str):
        return None
    value = " ".join(BeautifulSoup(value, "html.parser").get_text(" ", strip=True).split())
    return value if 0 < len(value) <= limit else None


def _nodes(value, depth=0):
    if depth > 8:
        return
    if isinstance(value, list):
        for item in value[:80]:
            yield from _nodes(item, depth + 1)
    elif isinstance(value, dict):
        yield value
        for key in ("@graph", "mainEntity", "itemListElement", "item"):
            if key in value:
                yield from _nodes(value[key], depth + 1)


def _clean(value):
    return " ".join(str(value).replace("\xa0", " ").split())


class Template:
    name = "template"

    def detect(self, page):
        return True

    def records(self, page):
        return []

    def leads(self, page):
        return []


class JsonLdPlace(Template):
    """schema.org Park/Museum/... on the page that names this very page."""
    name = "jsonld_place"

    def detect(self, page):
        return "application/ld+json" in page.raw

    def records(self, page):
        soup, url, context = page.soup(), page.url, page.context
        city, state = context.get("city"), context.get("state")
        out, seen = [], set()
        for script in soup.select('script[type="application/ld+json"]')[:20]:
            if len(script.get_text()) > 100_000:
                continue
            try:
                nodes = list(_nodes(json.loads(script.get_text())))[:100]
            except (ValueError, RecursionError):
                continue
            for node in nodes:
                kinds = node.get("@type", [])
                kinds = [kinds] if isinstance(kinds, str) else kinds
                if not isinstance(kinds, list) or not all(isinstance(t, str) for t in kinds):
                    continue
                if "Event" in kinds or node.get("startDate") or not TYPES.intersection(kinds):
                    continue
                title = _text(node.get("name"), 300)
                address = node.get("address")
                if not title or not isinstance(address, dict):
                    continue
                # Target locality is a check, never the source of a location claim.
                if (str(address.get("addressLocality", "")).casefold() != str(city).casefold()
                        or str(address.get("addressRegion", "")).casefold() != str(state).casefold()):
                    continue
                node_url = node.get("url")
                if node_url is not None and not isinstance(node_url, str):
                    continue
                source = canonical_url(urljoin(url, node_url or url))
                if source != canonical_url(url):
                    continue  # an index's organization/other facility is not this page
                identity = node.get("@id")
                identity = urljoin(url, identity) if isinstance(identity, str) else source
                if canonical_url(identity) != source:
                    continue
                external_id = directory.url_identity(identity)
                if external_id in seen:
                    continue
                seen.add(external_id)
                candidate = {"external_id": external_id, "title": title, "source_url": source,
                             "extracted_from_url": url, "location_text": f"{city}, {state}",
                             "source_key": context["source_key"], "evidence_level": "detail",
                             "location_evidence": {"url": url, "method": "publisher_address"}}
                for dest, key, limit in (("description", "description", 12000),
                                         ("availability_text", "openingHours", 6000)):
                    value = _text(node.get(key), limit)
                    if value:
                        candidate[dest] = value
                out.append(candidate)
                if len(out) >= MAX_RECORDS:
                    return out
        return out


class ParkHub(Template):
    """A park/facility page with one Location block naming that facility.

    Layout variants are data, not new readers. The reviewed Fairfax County
    Park Authority variant accepts both ``/parks/<park>-location`` and
    ``/parks/<park>/location`` Location links.
    """
    name = "park_hub"

    def detect(self, page):
        return fairfax.applies(page.url, page.context)

    def records(self, page):
        return fairfax.parse_page(page.raw, page.url, page.context)


class HCardAddress(Template):
    """Facility page whose address is an hCard ``.adr`` block (CivicPlus
    Facilities module and many municipal CMSs): one facility, one address."""
    name = "hcard_address"

    def detect(self, page):
        return 'class="adr"' in page.raw or "street-address" in page.raw

    def records(self, page):
        soup = page.soup()
        for junk in soup.select(", ".join(directory.STRIP)):
            junk.decompose()
        cards = soup.select(".adr")
        if len(cards) != 1:
            return []
        card = cards[0]
        streets = [_clean(x.get_text(" ")) for x in card.select(".street-address")]
        locality = _clean(card.select_one(".locality").get_text(" ")) if card.select_one(".locality") else ""
        region = _clean(card.select_one(".region").get_text(" ")) if card.select_one(".region") else ""
        postal = _clean(card.select_one(".postal-code").get_text(" ")) if card.select_one(".postal-code") else ""
        if not streets or not locality:
            return []
        # CivicPlus prints "Town, VA" inside .locality; others use .region.
        match = re.match(r"^(?P<town>[A-Za-z][A-Za-z .'-]{1,40}?)\s*(?:,\s*(?P<state>[A-Za-z ]{2,20}))?$", locality)
        if not match:
            return []
        state = directory._state(region or match["state"] or "")
        town = match["town"].strip()
        street = re.sub(r"\s*\([^)]*\)\s*$", "", drop_route_alias(streets[0])).rstrip(",")  # first entrance
        if not state or not re.match(r"^" + HOUSE_NUMBER + r"\s+\S", street):
            return []
        if not localities.address_ok(town, state, postal, page.context):
            return []
        # The facility name is the heading that opens the address section.
        section = card.find_parent(["div", "section", "article", "aside"]) or card
        heading = section.find(["h1", "h2", "h3", "h4"])
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        if not title or not ACTIVITY.search(title) or SUBAREA.search(title):
            return []
        url = canonical_url(page.url)
        quote = _clean(card.get_text(" "))
        return [{"external_id": directory.url_identity(url), "title": title, "source_url": url,
                 "extracted_from_url": url, "location_text": f"{street}, {town}, {state} {postal}".strip(),
                 "source_key": page.context["source_key"], "evidence_level": "detail",
                 "location_evidence": {"url": url, "method": "publisher_hcard_address", "quote": quote}}]


# A street address written into a sentence: "... at 5709 Providence Road, ...",
# "... located at 1398 General Booth Boulevard". Street suffix required, so
# "at 1,422 acres" or "at 5 p.m." never match.
SENTENCE_STREET = re.compile(
    r"\b(?:located\s+)?at\s+(?P<number>" + HOUSE_NUMBER + r")\s+(?P<name>(?:[A-Z0-9][\w.'’-]*\s+){0,5}?)"
    r"(?P<suffix>Road|Rd|Street|St|Avenue|Ave|Drive|Dr|Boulevard|Blvd|Lane|Ln|Way|Parkway|Pkwy|Court|Ct"
    r"|Highway|Hwy|Turnpike|Tpke|Pike|Trail|Trl|Place|Pl|Circle|Cir|Loop|Terrace|Ter)\b\.?")
MAPS_LINK = re.compile(r"(?:google\.[a-z.]+/maps|maps\.google\.|maps\.apple\.com|bing\.com/maps"
                       r"|arcgis\.com/apps/(?:mapviewer|webappviewer|instant)|openstreetmap\.org/(?:search|#map|\?))", re.I)
DIRECTIONS = re.compile(r"^(?:google\s+|get\s+)?directions\s+to\s+", re.I)
TEMPLATE_SLOT = re.compile(r"</?template\b[^>]*>", re.I)


class PlaceAddressSentence(Template):
    """A place's own page that names its street in a sentence (2026-12-28).

    Not tied to one site. Many park pages open with a sentence such as
    "Nestled in the heart of Kempsville at 5709 Providence Road, Woodstock
    Park is ..." and print the full postal address only in a directions link
    or contact list beside it. A sentence alone has no town or ZIP, so it is
    never enough: the record needs exactly one full local address on the page
    (directions link, ``<address>`` or contact text) whose street number and
    first street word match the sentence. The page heading is the place name;
    the sentence and the full address are both kept as evidence. First seen on
    Virginia Beach Parks & Recreation (parks.virginiabeach.gov).
    """
    name = "place_address_sentence"

    def detect(self, page):
        return "<h1" in page.raw and bool(SENTENCE_STREET.search(page.raw))

    def records(self, page):
        # Vue/Alpine pages put their hero inside <template> slots, whose text
        # BeautifulSoup keeps out of get_text(); drop the slot tags first.
        soup = BeautifulSoup(TEMPLATE_SLOT.sub("", page.raw), "html.parser")
        meta = soup.find("meta", attrs={"name": "description"})
        meta_text = _clean(meta.get("content", "")) if meta else ""
        for junk in soup.select(", ".join(directory.STRIP)):
            junk.decompose()
        root = soup.select_one("main, [role=main], article")
        if root is None or root.select_one("time[datetime]"):
            return []
        heading = root.find("h1")
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        if not title or not ACTIVITY.search(title) or SUBAREA.search(title):
            return []
        # The sentence: the first paragraphs after the heading, then the page description.
        lead = [_clean(p.get_text(" ")) for p in heading.find_all_next("p", limit=4)]
        sentence = None
        for text in lead + [meta_text]:
            match = SENTENCE_STREET.search(text)
            if match:
                sentence = (match, text)
                break
        if not sentence:
            return []
        match, sentence_text = sentence
        # Full addresses the page prints: directions links first, then <address>.
        candidates = []
        for a in root.find_all("a", href=True):
            label = _clean(a.get("title", ""))
            if MAPS_LINK.search(a["href"]) or DIRECTIONS.match(label):
                candidates.append(DIRECTIONS.sub("", label) if DIRECTIONS.match(label) else _clean(a.get_text(" ")))
        candidates += [_clean(x.get_text(", ")) for x in root.find_all("address")]
        found = directory.address(" | ".join(c for c in candidates if c), page.context, locality=localities.address_ok)
        if not found:
            return []
        location, quote = found
        street = location.split(",")[0]
        first = (match["name"].split() or [match["suffix"]])[0].casefold()
        if not street.startswith(match["number"] + " ") or first not in street.casefold():
            return []
        url = canonical_url(page.url)
        return [{"external_id": directory.url_identity(url), "title": title, "source_url": url,
                 "extracted_from_url": url, "location_text": location,
                 "source_key": page.context["source_key"], "evidence_level": "detail",
                 "description": sentence_text[:1500],
                 "location_evidence": {"url": url, "method": "publisher_address_sentence",
                                       "quote": f"{match.group(0).strip()} | {quote}"}}]


TABLE_NAME_HEAD = re.compile(r"^(?:(?:park|playground|facility|location|site|place)s?\s*)?name$|^(?:park|playground|facility)s?$", re.I)
TABLE_ADDRESS_HEAD = re.compile(r"^(?:street\s+)?address(?:es)?$", re.I)
TABLE_NOTES_HEAD = re.compile(r"facilit|amenit|features", re.I)
# One street address and nothing else: "379 Chestnut Hill Avenue", "95-111 Clarendon Street".
TABLE_STREET = re.compile(
    r"^" + HOUSE_NUMBER + r"\s+(?:[A-Za-z0-9.'’-]+\s+){0,5}?"
    r"(?:Road|Rd|Street|St|Avenue|Ave|Drive|Dr|Boulevard|Blvd|Lane|Ln|Way|Parkway|Pkwy|Court|Ct"
    r"|Highway|Hwy|Place|Pl|Circle|Cir|Terrace|Ter|Square|Sq|Row|Wharf|Plaza|Pike|Turnpike)\.?"
    # Quadrant cities (2027-01-01, Albuquerque: "9709 Layton NE") print the
    # street name and quadrant without a suffix; a suffix may still come first.
    r"(?:\s+(?:NE|NW|SE|SW))?$"
    r"|^" + HOUSE_NUMBER + r"\s+(?:[A-Za-z0-9.'’-]+\s+){1,5}?(?:NE|NW|SE|SW)$", re.I)

# A house number: a word of digits, a range such as 95-111, or 19P. A cell with
# two ("420 West Street 260 West Street") names two places, so it is skipped.
TABLE_NUMBER = re.compile(r"(?<![\w-])" + HOUSE_NUMBER + r"(?![\w-])")

class AddressTable(Template):
    """A city's own table of places: a name column and a street-address column.

    The rows give a street but no town, state or ZIP, so this reader runs only
    for a source with a reviewed locality profile whose own city is on that
    profile: the town is the source's city and the state the profile's, never
    the page's. A cell holding anything but one street ("Opposite 34 Hull St.",
    two addresses) is skipped, names must read as an activity, and a page needs
    at least three such rows. Geocoding then checks each address.
    """
    name = "address_table"

    def detect(self, page):
        found = localities.profile(page.context)
        city = str(page.context.get("city", "")).strip()
        return bool(found and city and localities.town_ok(page.context, city, found["state"])
                    and "<table" in page.raw)

    def records(self, page):
        soup = page.soup()
        root = soup.select_one("main, [role=main], article, #content, #main-content")
        if root is None:
            return []
        for junk in root.select(", ".join(directory.STRIP)):
            junk.decompose()
        state = localities.profile(page.context)["state"]
        city = _clean(str(page.context.get("city", "")))
        rows = []
        for table in root.find_all("table"):
            # The header is the thead, or the first of the table's first rows whose
            # cells name the place and address columns. Austin (2026-12-31) opens
            # each letter group with a "B" row and repeats "Park Name | Address".
            candidates = [[_clean(th.get_text(" ")) for th in table.select("thead th")]] if table.select("thead th") else []
            candidates += [[_clean(c.get_text(" ")) for c in tr.find_all(["th", "td"])] for tr in table.find_all("tr")[:5]]
            heads = next((h for h in candidates if any(TABLE_NAME_HEAD.match(x) for x in h)
                          and any(TABLE_ADDRESS_HEAD.match(x) for x in h)), [])
            name_i = next((i for i, h in enumerate(heads) if TABLE_NAME_HEAD.match(h)), None)
            addr_i = next((i for i, h in enumerate(heads) if TABLE_ADDRESS_HEAD.match(h)), None)
            if name_i is None or addr_i is None:
                continue
            notes_i = next((i for i, h in enumerate(heads) if TABLE_NOTES_HEAD.search(h)), None)
            body = table.find("tbody") or table
            for tr in body.find_all("tr"):
                # A row may name its place in a row header (``<th scope="row">``,
                # 2027-01-01 Albuquerque); header and data cells share the columns.
                cells = tr.find_all(["th", "td"]) if tr.find("td") else []
                if len(cells) <= max(name_i, addr_i):
                    continue
                rows.append((cells[name_i], drop_route_alias(_clean(cells[addr_i].get_text(" "))),
                             _clean(cells[notes_i].get_text(" ")) if notes_i is not None and notes_i < len(cells) else ""))
        out, ids = [], set()
        for name_cell, street, notes in rows:
            title = _clean(name_cell.get_text(" "))
            # A cell may hold the full address ("14501 Lippincott St. Austin, Texas 78725");
            # then its own town is used, checked against the profile.
            full = directory.address(street, page.context, locality=localities.address_ok) if street else None
            if (not title or TABLE_NAME_HEAD.match(title) or not ACTIVITY.search(title) or SUBAREA.search(title)
                    or not (full or TABLE_STREET.match(street))
                    or (not full and len(TABLE_NUMBER.findall(street)) > 1)):
                continue
            link = name_cell.find("a", href=True)
            target = directory.crawl_url(link["href"], page.url) if link else None
            if target and page.in_scope(target, page.context):
                source, identity = target, directory.url_identity(target)
            else:
                source, identity = page.url, directory.item_identity(page.url, directory.norm_title(title))
            if identity in ids:
                continue
            ids.add(identity)
            record = {"external_id": identity, "title": title[:300], "source_url": source,
                      "extracted_from_url": page.url,
                      "location_text": full[0] if full else f"{street.rstrip('.')}, {city}, {state}",
                      "source_key": page.context["source_key"], "evidence_level": "listing",
                      "location_evidence": {"url": page.url, "method": "listing_address_table",
                                            "quote": f"{title} | {street}"}}
            if notes:
                record["description"] = f"Facilities: {notes}"[:500]
            out.append(record)
            if len(out) >= MAX_RECORDS:
                break
        return out if len(out) >= 3 else []


ADDRESS_CLASS = re.compile(r"(?:^|[-_])(?:address|adr|location-address)(?:$|[-_])", re.I)
ADDRESS_LABEL = re.compile(r"^(?:directions|address|location|park address|getting here)\s*:\s*", re.I)


class PlaceAddressBlock(Template):
    """A place's own page: its ``h1`` names the place and the page body holds
    exactly one full local address, in an address block (``<address>`` or an
    element whose class names an address, as ``c-address`` on NY State Parks)
    or on a labelled line ("Directions: 1A Croton Point Avenue, Croton-on-Hudson,
    NY 10520", Westchester County Parks). Header, footer and navigation are
    removed first, so a site-wide office address never counts.
    """
    name = "place_address_block"

    def detect(self, page):
        return "<h1" in page.raw and ("address" in page.raw.lower() or ":" in page.raw)

    def records(self, page):
        soup = page.soup()
        root = soup.select_one("main, [role=main], article, #content, #main-content")
        if root is None or root.select_one("time[datetime]"):
            return []
        for junk in root.select(", ".join(directory.STRIP)):
            junk.decompose()
        heading = root.find("h1") or soup.find("h1")
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        if not title or not ACTIVITY.search(title) or SUBAREA.search(title):
            return []
        texts = []
        for node in root.find_all(True):
            classes = " ".join(node.get("class") or [])
            if node.name == "address" or any(ADDRESS_CLASS.search(c) for c in (node.get("class") or [])):
                if not node.find_parent(lambda p: p is not node and (p.name == "address" or any(
                        ADDRESS_CLASS.search(c) for c in (p.get("class") or [])))):
                    # Keep <br> breaks: the street and the town are often on separate lines.
                    lines = [_clean(x) for x in node.get_text("\n").splitlines()]
                    texts.append("\n".join(x for x in lines if x))
        for node in root.find_all(["li", "p", "div", "dd", "span"]):
            if node.find(["li", "p", "div", "dd"]):
                continue
            line = _clean(node.get_text(" "))
            if ADDRESS_LABEL.match(line):
                texts.append(ADDRESS_LABEL.sub("", line))
        if not texts:
            return []
        found = directory.address(" | ".join(texts), page.context, locality=localities.address_ok)
        if not found:
            return []
        location, quote = found
        url = canonical_url(page.url)
        record = {"external_id": directory.url_identity(url), "title": title, "source_url": url,
                  "extracted_from_url": url, "location_text": location,
                  "source_key": page.context["source_key"], "evidence_level": "detail",
                  "location_evidence": {"url": url, "method": "publisher_address_block", "quote": quote}}
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and _clean(meta.get("content", "")):
            record["description"] = _clean(meta["content"])[:500]
        return [record]


# A place's page whose URL sits under a park directory ("/parks/highbanks/",
# "/parks-and-trails/blendon-woods/", "/find-a-park/chaparral-park") names a park
# even when its heading has no place word (Metro Parks: "Highbanks").
PARK_PARENT = re.compile(r"/(?:parks?|parks-and-trails|parks-trails|parks-and-recreation/parks|find-a-park"
                         r"|park-directory|our-parks|parks-facilities|preserves?|nature-preserves|reservations"
                         r"|metro-parks|state-parks|county-parks)/[^/?#]+/?$", re.I)
MAIN_ENTRANCE = re.compile(r"\b(?:main|primary|park) (?:entrance|entry|address|gate)\b|^main\b", re.I)
MAX_ENTRANCES = 5
# Listing headings, never one place: "Find a Park", "Parks & Trails", "All Locations".
# "All" and "Our" start a listing only with a listing noun ("All Locations",
# "Our Parks"); "All-American Park" and "All Saints Park" are places.
LISTING_TITLE = re.compile(r"^(?:find|search|explore|browse|view)\b"
                           r"|^(?:all|our|list of)\s(?:\S+\s+){0,3}(?:parks|locations|facilities|places|trails|amenities)\b"
                           r"|\b(?:parks|locations|facilities|places|trails|directory)\s*$", re.I)


def _place_key(value):
    return re.sub(r"[^a-z0-9]+", " ", _clean(value).casefold()).strip()


def place_title_ok(title, url):
    """A place's own heading: a place word, or a short name on a park-directory URL."""
    if not title or SUBAREA.search(title) or NONRECREATION.search(title):
        return False
    if ACTIVITY.search(title):
        return True
    return len(title) <= 60 and bool(PARK_PARENT.search(urlsplit(url).path)) and not directory.NOISY_TITLE.search(title)


class PlaceMapLink(Template):
    """A place's own page whose full address is the text of a map link (2026-12-29).

    Not tied to one site. Many park pages print the address only as a link to
    a map: Columbus Recreation and Parks ("215 W Long St, Columbus, OH 43215"
    linking to Google Maps), Cobb County, GA ("3322 Roswell Road<br>Marietta,
    GA 30068" linking to ArcGIS) and Scottsdale ("5401 N. Hayden Road<br>
    Scottsdale, AZ 85250" in a "Park Information" card). The ``h1`` names the
    place (see ``place_title_ok``); header, footer and navigation are removed.

    Several entrances (owner request 2026-12-30, Metro Parks "Highbanks" lists
    the park, Dragonfly Day Camp and a second lot): a link may start with a
    name line before the street. With two to five distinct local addresses the
    one named like the page (or "Main entrance") is used, else the first in
    page order. More than five map links is a listing, left to the directory
    readers.
    """
    name = "place_map_link"

    def detect(self, page):
        return "<h1" in page.raw and bool(MAPS_LINK.search(page.raw))

    def records(self, page):
        soup = page.soup()
        root = soup.select_one("main, [role=main], article, #content, #main-content") or soup.body
        if root is None or root.select_one("time[datetime]"):
            return []
        for junk in root.select(", ".join(directory.STRIP)):
            junk.decompose()
        heading = root.find("h1") or soup.find("h1")
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        if not place_title_ok(title, page.url):
            return []
        entrances = []  # (label, location, quote) in page order, distinct locations
        for a in root.find_all("a", href=True):
            if not MAPS_LINK.search(a["href"]):
                continue
            lines = [x for x in (_clean(x) for x in a.get_text("\n").splitlines()) if x]
            label = ""
            if lines and not re.match(r"^" + HOUSE_NUMBER + r"\s", lines[0]):
                label, lines = lines[0], lines[1:]
            text = "\n".join(lines)
            if not text or not re.match(r"^" + HOUSE_NUMBER + r"\s", text):
                continue
            found = directory.address(text, page.context, locality=localities.address_ok)
            if found and found[0] not in {e[1] for e in entrances}:
                entrances.append((label, found[0], found[1]))
        if not entrances or len(entrances) > MAX_ENTRANCES:
            return []
        method = "publisher_map_link"
        chosen = entrances[0]
        if len(entrances) > 1:
            if LISTING_TITLE.search(title):
                return []
            named = [e for e in entrances if e[0] and (_place_key(e[0]) == _place_key(title)
                                                         or MAIN_ENTRANCE.search(e[0]))]
            chosen = named[0] if named else entrances[0]
            method = "publisher_map_link_main_entrance" if named else "publisher_map_link_first_entrance"
        _, location, quote = chosen
        url = canonical_url(page.url)
        record = {"external_id": directory.url_identity(url), "title": title, "source_url": url,
                  "extracted_from_url": url, "location_text": location,
                  "source_key": page.context["source_key"], "evidence_level": "detail",
                  "location_evidence": {"url": url, "method": method, "quote": quote}}
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and _clean(meta.get("content", "")):
            record["description"] = _clean(meta["content"])[:500]
        return [record]


class HeadingAddress(Template):
    """A place's own page whose ``h1`` sits in a header block with one address
    element beside it (2026-12-30, City of Las Vegas): ``<h1>Heritage Park</h1>``
    then ``<div class="address">908 N. Las Vegas Blvd., 89101</div>`` in the same
    hero container. Not tied to one site: it anchors on the heading and an
    element whose class names an address, within three levels of the heading,
    so it may read pages without ``<main>``. Exactly one such element with one
    local address (full or, on a profiled source, short) must be there; header,
    footer and navigation are removed first.
    """
    name = "heading_address"

    def detect(self, page):
        return "<h1" in page.raw and "address" in page.raw.lower()

    def records(self, page):
        soup = page.soup()
        root = soup.body or soup
        # The page's own title header (``<header><h1>Park</h1></header>`` inside
        # a hero, 2027-01-01 Seattle) is kept when it holds no navigation; the
        # site banner and other layout chrome are still removed.
        first = root.find("h1")
        keep = {id(p) for p in (first.parents if first else ()) if p.name == "header"
                and not p.find(["nav", "ul", "form"]) and not p.find(attrs={"role": "navigation"})}
        for junk in root.select(", ".join(directory.LAYOUT_STRIP)):
            if id(junk) not in keep and not any(id(p) in keep for p in junk.parents):
                junk.decompose()
        heading = root.find("h1")
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        if not place_title_ok(title, page.url) or LISTING_TITLE.search(title):
            return []
        block, nodes = heading, []
        for _ in range(3):
            block = block.parent
            if block is None or block.name in ("body", "html", "[document]"):
                return []
            nodes = [n for n in block.find_all(True) if n.name == "address" or any(
                ADDRESS_CLASS.search(c) for c in (n.get("class") or []))]
            nodes = [n for n in nodes if not any(p in nodes for p in n.parents)]
            if nodes:
                break
            # A hero block followed by its own address strip (2027-01-01, Seattle
            # Parks: ``<div class="banner"><h1>..</h1></div><section class=
            # "locationDetail"><address>..``): the next sibling, when it holds
            # no heading and is not the main content, belongs to the hero.
            strip = block.find_next_sibling(True)
            if (strip is not None and strip.name not in ("main", "article")
                    and not strip.find(["h1", "h2", "main", "article"])):
                nodes = [n for n in [strip] + strip.find_all(True) if n.name == "address" or any(
                    ADDRESS_CLASS.search(c) for c in (n.get("class") or []))]
                nodes = [n for n in nodes if not any(p in nodes for p in n.parents)]
                if nodes:
                    break
        if len(nodes) != 1 or nodes[0].select_one("time[datetime]"):
            return []
        lines = [x for x in (_clean(x) for x in nodes[0].get_text("\n").splitlines()) if x]
        found = directory.address("\n".join(lines), page.context, locality=localities.address_ok)
        if not found:
            return []
        location, quote = found
        url = canonical_url(page.url)
        record = {"external_id": directory.url_identity(url), "title": title, "source_url": url,
                  "extracted_from_url": url, "location_text": location,
                  "source_key": page.context["source_key"], "evidence_level": "detail",
                  "location_evidence": {"url": url, "method": "publisher_heading_address", "quote": quote}}
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and _clean(meta.get("content", "")):
            record["description"] = _clean(meta["content"])[:500]
        return [record]


class AddressHeadingSection(Template):
    """A place's own page with an "Address" section (2026-12-30, Ottawa County
    Parks, MI): the ``h1`` names the place and an ``h2``-``h4`` heading reading
    "Address", "Location" or "Park Address" is followed, before the next
    heading, by the street and "Town, ST ZIP". A definition-list label works
    the same way (Olmsted Parks Conservancy: ``<dt>Location</dt><dd>...</dd>``). Not tied to one site; it may
    read pages without ``<main>`` (Divi pages have none). Exactly one such
    section with one local address; header, footer and navigation are removed.
    """
    name = "address_heading_section"

    def detect(self, page):
        return "<h1" in page.raw and bool(re.search(r"<(?:h[2-4]|dt)[^>]*>\s*(?:<[^>]+>\s*)*(?:park |street )?(?:address|location)\s*:?\s*<", page.raw, re.I))

    def records(self, page):
        soup = page.soup()
        root = soup.select_one("main, [role=main], article") or soup.body or soup
        # The page heading may sit in a hero <header> (Olmsted Parks): read it first.
        heading = root.find("h1") or soup.find("h1")
        title = _clean(heading.get_text(" "))[:300].rstrip(" -–—,:") if heading else ""
        for junk in root.select(", ".join(directory.LAYOUT_STRIP)):
            junk.decompose()
        if not place_title_ok(title, page.url) or LISTING_TITLE.search(title):
            return []
        found = []
        for label in root.find_all(["h2", "h3", "h4", "dt"]):
            if not ADDRESS_LABEL_TEXT.match(_clean(label.get_text(" "))):
                continue
            lines = []
            if label.name == "dt":
                # <dt>Location</dt><dd>Cherokee Park, 745 Cochran Hill Rd, Louisville, KY 40206</dd>
                dd = label.find_next_sibling(["dd", "dt"])
                if dd is not None and dd.name == "dd":
                    lines = [x for x in (_clean(x) for x in dd.get_text("\n").splitlines()) if x]
            for nxt in (() if label.name == "dt" else label.next_elements):
                if getattr(nxt, "name", None) in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    break
                if isinstance(nxt, str) and getattr(nxt, "name", None) is None and not label in nxt.parents:
                    text = _clean(nxt)
                    if text:
                        lines.append(text)
                    if len(lines) >= 4:
                        break
            where = directory.address("\n".join(lines), page.context, locality=localities.address_ok)
            if where and where[0] not in {f[0] for f in found}:
                found.append(where)
        if len(found) != 1:
            return []
        location, quote = found[0]
        url = canonical_url(page.url)
        record = {"external_id": directory.url_identity(url), "title": title, "source_url": url,
                  "extracted_from_url": url, "location_text": location,
                  "source_key": page.context["source_key"], "evidence_level": "detail",
                  "location_evidence": {"url": url, "method": "publisher_address_heading", "quote": quote}}
        meta = soup.find("meta", attrs={"name": "description"})
        if meta and _clean(meta.get("content", "")):
            record["description"] = _clean(meta["content"])[:500]
        return [record]


MAX_SECTION_TITLE = 80
ADDRESS_LABEL_TEXT = re.compile(r"^(?:physical |park |street |site |property )?address\s*:?$|^location\s*:?$", re.I)


class LabelledAddressSections(Template):
    """One page listing several places, each a heading then a labelled address (2026-12-30).

    Owner request: Gastonia's City Parks page (no ``<main>``) gives every park
    as a heading ("All American Park"), some description, then "Physical
    Address:" and the street and town on the next lines. Not tied to one site:
    the label may be "Address:", "Physical/Park/Street Address:" or
    "Location:". Each label takes the nearest heading before it as the place
    name; a page needs two or more such places (a single place is left to the
    place-address-block reader). "Mailing Address" is never used.
    """
    name = "labelled_address_sections"

    def detect(self, page):
        return len(re.findall(r"(?:address|location)\s*:", page.raw, re.I)) >= 2

    def records(self, page):
        soup = page.soup()
        root = soup.select_one("main, [role=main], article, #content, #main-content") or soup.body
        if root is None:
            return []
        for junk in root.select(", ".join(directory.STRIP)):
            junk.decompose()
        url = canonical_url(page.url)
        out, seen = [], set()
        for node in root.find_all(string=True):
            if not ADDRESS_LABEL_TEXT.match(_clean(node)):
                continue
            lines = []
            for nxt in node.next_elements:
                if getattr(nxt, "name", None) in ("h1", "h2", "h3", "h4", "h5", "h6"):
                    break
                if isinstance(nxt, str) and getattr(nxt, "name", None) is None:
                    text = _clean(nxt)
                    if not text or nxt is node:
                        continue
                    if ADDRESS_LABEL_TEXT.match(text) or text.endswith(":"):
                        break
                    lines.append(text)
                    if len(lines) >= 3:
                        break
            found = directory.address("\n".join(lines), page.context, locality=localities.address_ok)
            title = ""
            # The nearest short heading names the place. A heading that is a
            # sentence or paragraph (Gastonia's "Lighted outdoor facilities
            # operate independently when scheduled. ...") is passed over.
            for heading in node.find_all_previous(["h1", "h2", "h3", "h4", "h5", "h6"], limit=4):
                text = _clean(heading.get_text(" ")).rstrip(" -–—,:")
                if text and len(text) <= MAX_SECTION_TITLE and not directory.NOISY_TITLE.search(text):
                    title = text
                    break
            if not found or not title or not ACTIVITY.search(title) or SUBAREA.search(title):
                continue
            key = _place_key(title)
            if key in seen:
                continue
            seen.add(key)
            location, quote = found
            out.append({"external_id": directory.item_identity(url, "labelled-address:" + key),
                        "title": title, "source_url": url, "extracted_from_url": url,
                        "location_text": location, "source_key": page.context["source_key"],
                        "evidence_level": "listing",
                        "location_evidence": {"url": url, "method": "publisher_labelled_address", "quote": quote}})
        return out if len(out) >= 2 else []


class HtmlDetail(Template):
    """Reviewed detail scope: one ``<address>`` in the main article."""
    name = "html_detail"

    def detect(self, page):
        return page.context.get("html_detail_reviewed") is True

    def records(self, page):
        soup, url, context = page.soup(), page.url, page.context
        city, state = context.get("city"), context.get("state")
        main = soup.select_one("main, article")
        if not main:
            return []
        title = _text(str(main.find("h1")), 300) if main.find("h1") else None
        address = main.find("address")
        location = _text(str(address), 600) if address else None
        if (title and LEGACY_HINT.search(title) and location
                and re.search(r"\b" + re.escape(city) + r"\b", location, re.I)
                and re.search(r"\b" + re.escape(state) + r"\b", location, re.I)
                and not main.select_one("time[datetime]")):
            return [{"external_id": directory.url_identity(url), "title": title, "source_url": url,
                     "extracted_from_url": url, "location_text": location,
                     "source_key": context["source_key"], "evidence_level": "detail"}]
        return []


class Directory(Template):
    """Cards, headed sections and accordion panels, each with an address (v3)."""
    name = "directory"

    def __init__(self, root=None, exclude=(), locality=None):
        self.root, self.exclude, self.locality = root, exclude, locality

    def records(self, page):
        return directory.records(page.raw, page.url, page.context, root_selector=self.root,
                                 exclude=self.exclude, locality=self.locality or localities.address_ok,
                                 in_scope=page.in_scope)


def _title_case(value):
    """'BAILEY'S CROSSROADS' -> "Bailey's Crossroads" (str.title breaks apostrophes)."""
    return re.sub(r"[A-Za-z]+(?:['’][A-Za-z]+)?", lambda m: m.group(0).capitalize(), value)


def _singular(heading):
    """List heading as an activity noun: 'Off-Leash Dog Parks' -> 'Off-Leash Dog Park'."""
    return re.sub(r"\b(Park|Garden|Playground|Preserve)s\b", r"\1", _clean(heading))


ENTRY_ADDRESS = re.compile(
    r"^(?:address\s*:\s*)?(?P<street>\d{1,6}\s+[A-Za-z0-9 .'’#-]{2,80}?)\s*,\s*"
    r"(?P<town>[A-Za-z][A-Za-z .'-]{1,40}?)\.?$", re.I)
NAME_LINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &.'’/()-]{1,78}$")
STREET_START = re.compile(r"^(?:address\s*:\s*)?" + HOUSE_NUMBER + r"\s+\S", re.I)
PAREN_LINE = re.compile(r"^\([^)]{1,80}\)$")


class NameTownList(Template):
    """Plain-text lists of "Name" then "street, Town" (no state or ZIP).

    Only for sources with a reviewed locality profile: the town must be on that
    list and the state comes from the profile, never from the page. At least
    two entries are required, so a lone facility page is left to others.
    """
    name = "name_town_list"

    def __init__(self, root=None):
        self.root = root

    def detect(self, page):
        return localities.profile(page.context) is not None

    def records(self, page):
        soup = page.soup()
        root = (soup.select_one(self.root) if self.root else None) or \
            soup.select_one("main, [role=main], article, #content, #main-content")
        if root is None:
            return []
        for junk in root.select(", ".join(directory.STRIP)):
            junk.decompose()
        state = localities.profile(page.context)["state"]
        # Headings stay in the text but are marked: some lists put each entry
        # name (h4) and address (h5) in headings, others sit under a heading.
        for heading in root.find_all(["h1", "h2", "h3", "h4", "h5"]):
            heading.insert_before("\n\x01" + _clean(heading.get_text(" ")) + "\n")
            heading.decompose()
        for br in root.find_all("br"):
            br.replace_with("\n")
        lines = [(drop_route_alias(_clean(x).lstrip("\x01")), _clean(x).startswith("\x01"))
                 for x in root.get_text("\n").splitlines()]
        lines = [x for x in lines if x[0]]
        links = {}
        for a in root.find_all("a", href=True):
            target = directory.crawl_url(a["href"], page.url)
            if target and not directory.ASSET.search(urlsplit(target).path):
                links.setdefault(_clean(a.get_text(" ")).casefold(), target)

        def entry_at(i):
            """(name, address match) when line i opens an entry."""
            line = lines[i][0]
            j = i + 1
            if j < len(lines) and PAREN_LINE.match(lines[j][0]):
                j += 1
            m = ENTRY_ADDRESS.match(lines[j][0]) if j < len(lines) else None
            if m and NAME_LINE.match(line) and not ENTRY_ADDRESS.match(line):
                return line, m
            return None

        entries, heading = [], None
        for i, (line, is_heading) in enumerate(lines):
            found = entry_at(i)
            if found:
                if localities.town_ok(page.context, found[1]["town"], state):
                    entries.append((found[0], found[1], heading))
                continue
            # A list title is a heading that is neither an entry, nor an
            # address, nor directly followed by a street line.
            following = lines[i + 1][0] if i + 1 < len(lines) else ""
            if (is_heading and not STREET_START.match(line) and not STREET_START.match(following)
                    and not (i > 0 and entry_at(i - 1)) and directory.HINT.search(line)):
                heading = line
        if len(entries) < 2:
            return []
        out, ids = [], set()
        for name, m, heading in entries:
            display = _title_case(name) if name.isupper() else name
            if heading:
                # Every entry of a list is that list's activity ("Equestrian
                # Trails at Frying Pan Park"), never a duplicate of the park.
                title = f"{_singular(heading)} at {display}"
            elif directory.HINT.search(display):
                title = display
            else:
                continue
            street = _clean(m["street"]).rstrip(" ,")
            town = _clean(m["town"])
            link = links.get(name.casefold())
            if link and page.in_scope(link, page.context):
                source, identity = link, directory.url_identity(link)
            else:
                source, identity = page.url, directory.item_identity(page.url, directory.norm_title(title))
            if identity in ids:
                continue
            ids.add(identity)
            out.append({"external_id": identity, "title": title[:300], "source_url": source,
                        "extracted_from_url": page.url, "location_text": f"{street}, {town}, {state}",
                        "source_key": page.context["source_key"], "evidence_level": "listing",
                        "location_evidence": {"url": page.url, "method": "listing_name_town",
                                              "quote": f"{name} / {m.group(0)}"}})
            if len(out) >= MAX_RECORDS:
                break
        return out


class CivicPlusSubpages(Template):
    """CivicPlus content links that the generic readers cannot see.

    * the page's own child list in ``nav.widgetPages`` inside the page content
      (the generic readers strip every ``nav``);
    * in-content links to the Facilities module (``/Facilities/Facility/Details/``),
      whose pages carry the facility's hCard address.

    Sub-areas such as pavilions and shelters are not followed.
    """
    name = "civicplus_subpages"

    def detect(self, page):
        return platform(page.raw) == "civicplus" and (
            "widgetPages" in page.raw or "/Facilities/Facility/Details/" in page.raw)

    def leads(self, page):
        soup = page.soup()
        out = []
        anchors = (soup.select(".pageContent nav.widgetPages li.widgetItem .widgetTitle a[href]")
                   + soup.select('.pageContent a[href*="/Facilities/Facility/Details/"]'))
        for a in anchors:
            target = directory.crawl_url(a["href"].strip(), page.url)
            if (target and target != page.url and target not in out
                    and page.in_scope(target, page.context)
                    and not SUBAREA.search(_clean(a.get_text(" ")) + " " + urlsplit(target).path.replace("-", " "))
                    and not NONRECREATION.search(_clean(a.get_text(" ")) + " " + urlsplit(target).path.replace("-", " "))
                    and not directory.ASSET.search(urlsplit(target).path)):
                out.append(target)
            if len(out) >= directory.MAX_LEADS:
                break
        return out


# -- South Florida county publishers (owner request 2026-12-23) ---------------

PBC_HOSTS = frozenset({"discover.pbc.gov", "discover.pbcgov.org"})
PBC_DETAIL = re.compile(r"^/parks/Locations/[A-Za-z0-9-]{1,80}\.aspx$", re.I)
PBC_ENTRANCE = re.compile(r"^entrances?\s*:?$", re.I)
PBC_STREET = re.compile(
    r"^(?:[A-Za-z][A-Za-z &/'’-]{1,40}:\s*)?(?P<street>\d{1,6}\s+[A-Za-z0-9 .'’#/-]{2,80}?)\s*"
    r"(?:,\s*(?:(?:north|south|east|west)\s+of\s+)?(?P<town>[A-Za-z][A-Za-z .'-]{1,40}?)\s*,\s*"
    r"(?P<state>Florida|FL)\.?(?:\s+(?P<zip>\d{5}))?)?\s*$", re.I)
PBC_TOWN = re.compile(
    r"^(?:(?:north|south|east|west)\s+of\s+)?(?P<town>[A-Za-z][A-Za-z .'-]{1,40}?)\s*,\s*"
    r"(?P<state>Florida|FL)\.?(?:\s+(?P<zip>\d{5}))?$", re.I)
ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\ufeff]")


def _pbc_root(page):
    if urlsplit(page.url).hostname not in PBC_HOSTS:
        return None
    root = page.soup().select_one("#DeltaPlaceHolderMain")
    if root is None:
        return None
    for junk in root.select(", ".join(directory.STRIP)):
        junk.decompose()
    return root


class PalmBeachSharePoint(Template):
    """Palm Beach County Parks (discover.pbc.gov, SharePoint 2013).

    The pages have no ``main``/``article``: content sits in
    ``#DeltaPlaceHolderMain``. The Parks A-Z page lists every park as a link
    to ``/parks/Locations/<Park>.aspx``; each park page prints its name in an
    ``h1`` and its address under ENTRANCE(S), sometimes without a ZIP
    ("11500 Yamato Road, west of Boca Raton, Florida"). The town is checked
    against the reviewed Palm Beach County profile.
    """
    name = "pbc_sharepoint"

    def detect(self, page):
        return urlsplit(page.url).hostname in PBC_HOSTS and "DeltaPlaceHolderMain" in page.raw

    def records(self, page):
        if not PBC_DETAIL.match(urlsplit(page.url).path):
            return []
        root = _pbc_root(page)
        if root is None:
            return []
        for br in root.find_all("br"):
            br.replace_with("\n")
        lines = [_clean(ZERO_WIDTH.sub("", x)) for x in root.get_text("\n").splitlines()]
        lines = [x for x in lines if x]
        found = None
        for i, line in enumerate(lines):
            if not PBC_ENTRANCE.match(line):
                continue
            for j in range(i + 1, min(i + 8, len(lines))):
                m = PBC_STREET.match(lines[j].lstrip("-– "))
                if not m:
                    continue
                town, zip_ = m["town"], m["zip"]
                quote = lines[j]
                if not town and j + 1 < len(lines):
                    t = PBC_TOWN.match(lines[j + 1])
                    if t:
                        town, zip_, quote = t["town"], t["zip"], lines[j] + " / " + lines[j + 1]
                if town:
                    found = (_clean(m["street"]).rstrip(" ,"), _clean(town), zip_, quote)
                break
            break
        if not found:
            return []
        street, town, zip_, quote = found
        ok = (localities.address_ok(town, "FL", zip_, page.context) if zip_
              else localities.town_ok(page.context, town, "FL"))
        if not ok:
            return []
        headings = [_clean(ZERO_WIDTH.sub("", h.get_text(" "))) for h in root.find_all(["h1", "h2"])]
        headings = [h for h in headings if h and ACTIVITY.search(h) and not SUBAREA.search(h)]
        if not headings:
            return []
        title = max(headings, key=len)[:300]
        url = canonical_url(page.url)
        record = {"external_id": directory.url_identity(url), "title": title, "source_url": url,
                  "extracted_from_url": url,
                  "location_text": f"{street}, {town}, FL {zip_}" if zip_ else f"{street}, {town}, FL",
                  "source_key": page.context["source_key"], "evidence_level": "detail",
                  "location_evidence": {"url": url, "method": "publisher_entrance_address", "quote": quote}}
        try:
            start = next(i for i, x in enumerate(lines) if x.casefold() == "amenities")
            stop = next((i for i, x in enumerate(lines) if i > start and x.casefold() == "information"),
                        len(lines))
            amenities = " ".join(lines[start + 1:stop]).replace(" ,", ",")
            if amenities:
                record["description"] = ("Amenities: " + amenities)[:1500]
        except StopIteration:
            pass
        return [record]

    def leads(self, page):
        root = _pbc_root(page)
        if root is None:
            return []
        out = []
        for a in root.select(".dfwp-item a[href], .link-item a[href]"):
            target = directory.crawl_url(a["href"], page.url)
            if (target and target != page.url and target not in out
                    and urlsplit(target).hostname in PBC_HOSTS
                    and PBC_DETAIL.match(urlsplit(target).path)
                    and page.in_scope(target, page.context)):
                out.append(target)
            if len(out) >= directory.MAX_LEADS:
                break
        return out


BROWARD_HOST = "www.broward.org"
NEXT_PUSH = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
# A Next.js server payload keeps long text in separate "<id>:T<hex length>,"
# chunks; a field holding such text reads "$<id>". These helpers decode the
# payload once and resolve those references, for every Next.js reader.
NEXT_TEXT_CHUNK = re.compile(r'(?:^|\n)([0-9a-f]{1,6}):T([0-9a-f]{1,6}),')
NEXT_REF = re.compile(r'\$([0-9a-f]{1,6})')


def _next_payload(raw):
    try:
        return "".join(json.loads('"' + chunk + '"') for chunk in NEXT_PUSH.findall(raw))
    except ValueError:
        return None


def _next_texts(payload):
    texts = {}
    for m in NEXT_TEXT_CHUNK.finditer(payload):
        size = int(m.group(2), 16)
        if size > 200_000:
            continue
        texts[m.group(1)] = payload[m.end():m.end() + size].encode("utf-8")[:size].decode("utf-8", "ignore")
    return texts


def _next_ref(value, texts):
    """A field's own text, or the text chunk its "$<id>" reference names."""
    if isinstance(value, str):
        m = NEXT_REF.fullmatch(value)
        if m:
            return texts.get(m.group(1))
    return value

BROWARD_PARK = re.compile(r'\{"id":"([0-9A-Fa-f]{32})","parkName"')


def _jv(obj, key):
    """Sitecore ``{"key": {"jsonValue": {"value": ...}}}`` field as text."""
    value = obj.get(key)
    value = value.get("jsonValue", {}).get("value") if isinstance(value, dict) else None
    return value if isinstance(value, str) else None


class BrowardParkLocations(Template):
    """Broward County Parks' Park Locations page (Next.js + Sitecore).

    Every park is a record in the page's own server payload
    (``self.__next_f.push``) with name, address and description; the cards'
    "View Details" buttons have no links, so the records stay on this page.
    """
    name = "broward_park_locations"

    def detect(self, page):
        return (urlsplit(page.url).hostname == BROWARD_HOST
                and '\\"parkName\\":{\\"jsonValue\\"' in page.raw)

    def records(self, page):
        payload = _next_payload(page.raw)
        if payload is None:
            return []
        texts = _next_texts(payload)
        url = canonical_url(page.url)
        decoder, out, seen = json.JSONDecoder(), [], set()
        for m in BROWARD_PARK.finditer(payload):
            if m.group(1) in seen:
                continue
            try:
                park, _ = decoder.raw_decode(payload, m.start())
            except ValueError:
                continue
            seen.add(m.group(1))
            title = _text(_jv(park, "parkName"), 300)
            street = _jv(park, "address")
            if not title or not street:
                continue
            found = directory.address(_clean(street), page.context, locality=localities.address_ok)
            if not found:
                continue
            location, quote = found
            record = {"external_id": directory.item_identity(url, "broward-park:" + m.group(1).upper()),
                      "title": title, "source_url": url, "extracted_from_url": url,
                      "location_text": location, "source_key": page.context["source_key"],
                      "evidence_level": "listing",
                      "location_evidence": {"url": url, "method": "publisher_park_record", "quote": quote}}
            description = _text(_next_ref(_jv(park, "description"), texts), 4000)
            amenities = _text(_next_ref(_jv(park, "amenities"), texts), 1500)
            if description or amenities:
                record["description"] = " ".join(filter(None, [
                    description, "Amenities: " + amenities if amenities else None]))[:6000]
            out.append(record)
            if len(out) >= MAX_RECORDS:
                break
        return out


SITEFINITY_FACILITY = re.compile(r'\{"Id":"[0-9a-f-]{36}","LastModified":')


class SitefinityFacilityDirectory(Template):
    """A Sitefinity "Facility Directory" list (Oakland County Parks, 2026-12-23).

    The page's own server payload (``self.__next_f.push``) carries every
    facility with its street address, city, state, ZIP and photo. A facility's
    link is its own ``ViewUrl`` from the same payload's page tree, when present.
    """
    name = "sitefinity_facility_directory"

    def detect(self, page):
        return '\\"FacilityAddress\\":' in page.raw and '\\"facilities\\":[' in page.raw

    def records(self, page):
        payload = _next_payload(page.raw)
        if payload is None:
            return []
        texts = _next_texts(payload)
        url = canonical_url(page.url)
        base = urlsplit(url)
        views = {}
        for view in re.findall(r'"ViewUrl":"(/[^"]{1,300})"', payload):
            views.setdefault(view.rstrip("/").rsplit("/", 1)[-1], view)
        decoder, out, seen = json.JSONDecoder(), [], set()
        for m in SITEFINITY_FACILITY.finditer(payload):
            try:
                item, _ = decoder.raw_decode(payload, m.start())
            except ValueError:
                continue
            if not isinstance(item, dict) or "FacilityAddress" not in item or item.get("Id") in seen:
                continue
            seen.add(item.get("Id"))
            if item.get("Display") is False:
                continue
            title = _text(item.get("Title"), 300)
            street = _clean(item.get("FacilityAddress") or "")
            city, state, postal = (_clean(item.get(k) or "") for k in ("City", "State", "ZIPCode"))
            if not title or not street or not city or not state:
                continue
            found = directory.address(f"{street}, {city}, {state} {postal}".strip(), page.context,
                                      locality=localities.address_ok)
            if not found:
                continue
            location, quote = found
            slug = str(item.get("UrlName") or "")
            view = views.get(slug)
            link = canonical_url(f"{base.scheme}://{base.netloc}{view}") if view else None
            source = link if link and page.in_scope(link, page.context) else url
            record = {"external_id": directory.item_identity(url, "sitefinity-facility:" + str(item["Id"])),
                      "title": title, "source_url": source, "extracted_from_url": url,
                      "location_text": location, "source_key": page.context["source_key"],
                      "evidence_level": "listing",
                      "location_evidence": {"url": url, "method": "publisher_facility_record", "quote": quote}}
            details = _text(_next_ref(item.get("FacilityDetails"), texts), 6000)
            if details:
                record["description"] = details
            thumbs = item.get("ThumbnailImage")
            image = thumbs[0].get("Url") if isinstance(thumbs, list) and thumbs and isinstance(thumbs[0], dict) else None
            if isinstance(image, str) and image.startswith("https://") and len(image) <= 2000:
                record["image_url"] = image
            out.append(record)
            if len(out) >= MAX_RECORDS:
                break
        return out


NEXT_ACCORDIONS = re.compile(r'\{"__typename":"ParagraphAccordions"')
ACRES = re.compile(r"\s*\(\s*[\d.,]+\s*acres?\s*\)\s*$", re.I)


class NextAccordionDirectory(Template):
    """Any Drupal + Next.js page whose accordion lists places (2026-12-25).

    Not tied to one site: it detects the ``ParagraphAccordions`` block in the
    page's server payload, so any city or county site built this way is read
    once it is seeded with a locality profile. First seen on Birmingham, AL's
    City Parks page. Each accordion item is a title and a body holding the
    street address; a body may be a "$<id>" text-chunk reference. An item
    becomes a record only when its body has exactly one street address inside
    the source's locality, so FAQ or reservation items are skipped.
    """
    name = "next_accordion_directory"

    def detect(self, page):
        return '\\"__typename\\":\\"ParagraphAccordions\\"' in page.raw

    def records(self, page):
        payload = _next_payload(page.raw)
        if payload is None:
            return []
        texts = _next_texts(payload)
        url = canonical_url(page.url)
        decoder, out, seen = json.JSONDecoder(), [], set()
        for m in NEXT_ACCORDIONS.finditer(payload):
            try:
                block, _ = decoder.raw_decode(payload, m.start())
            except ValueError:
                continue
            for item in block.get("textItems") or []:
                if not isinstance(item, dict) or item.get("id") in seen:
                    continue
                seen.add(item.get("id"))
                title = ACRES.sub("", _clean(item.get("title") or ""))[:300]
                body = item.get("body")
                body = _next_ref(body.get("processed") if isinstance(body, dict) else None, texts)
                if not title or not isinstance(body, str):
                    continue
                text = _clean(BeautifulSoup(body, "html.parser").get_text(", "))
                found = directory.address(text, page.context, locality=localities.address_ok)
                if not found:
                    continue
                location, quote = found
                out.append({"external_id": directory.item_identity(url, "accordion-item:" + str(item.get("id") or title)),
                            "title": title, "source_url": url, "extracted_from_url": url,
                            "location_text": location, "source_key": page.context["source_key"],
                            "evidence_level": "listing",
                            "location_evidence": {"url": url, "method": "publisher_accordion_item", "quote": quote}})
                if len(out) >= MAX_RECORDS:
                    return out
        return out


MAP_HEADING = re.compile(r"^h[2-5]$")


class MapMarkerDirectory(Template):
    """Places drawn as map markers with their own name, address and link (2026-12-25).

    Not tied to one site: it reads any element that carries ``data-lat`` and
    ``data-lng`` and holds a heading (or a ``.h2``-``.h5`` block), a street
    address and, optionally, a link to the place's own page. This is the
    WordPress ACF Google Maps pattern (``.acf-map .marker``); first seen on
    Prince George's County Parks (pgparks.com) Park Finder, whose park pages
    carry the same single marker. A marker becomes a record only when it has
    exactly one street address inside the source's locality. Its own page,
    when in scope, is the record's identity, so the Finder card and the park
    page merge into one activity.
    """
    name = "map_marker_directory"

    def detect(self, page):
        return "data-lat=" in page.raw and "data-lng=" in page.raw and 'class="marker"' in page.raw

    def records(self, page):
        soup = BeautifulSoup(page.raw, "html.parser")
        url = canonical_url(page.url)
        markers = [m for m in soup.select("[data-lat][data-lng]") if not m.find(attrs={"data-lat": True})]
        out, seen = [], set()
        for marker in markers:
            head = marker.find(MAP_HEADING) or marker.select_one(".h2, .h3, .h4, .h5")
            title = _clean(head.get_text(" ")) if head else ""
            if not title or len(title) > 200:
                continue
            body = [_clean(node.get_text(", ")) for node in marker.find_all(["p", "address"])]
            found = directory.address(" | ".join(body), page.context, locality=localities.address_ok)
            if not found:
                continue
            location, quote = found
            link = None
            for a in marker.find_all("a", href=True):
                href = canonical_url(urljoin(url, a["href"]))
                if href and href != url and page.in_scope(href, page.context):
                    link = href
                    break
            if link:
                identity = directory.url_identity(link)
            elif len(markers) == 1:
                identity = directory.url_identity(url)  # a place's own page
            else:
                identity = directory.item_identity(url, "map-marker:" + title.casefold())
            if identity in seen:
                continue
            seen.add(identity)
            source = link or url
            record = {"external_id": identity, "title": title[:300], "source_url": source,
                      "extracted_from_url": url, "location_text": location,
                      "source_key": page.context["source_key"], "evidence_level": "listing",
                      "location_evidence": {"url": url, "method": "publisher_map_marker", "quote": quote,
                                            "coordinates": [marker.get("data-lat"), marker.get("data-lng")]}}
            amenities = [img.get("title") or img.get("alt") for img in marker.select(".amt_row img, ul img")]
            amenities = [_clean(a) for a in amenities if a]
            if amenities:
                record["description"] = ("Amenities: " + ", ".join(dict.fromkeys(amenities)))[:1500]
            out.append(record)
            if len(out) >= MAX_RECORDS:
                break
        return out


FAIRFAX_TEMPLATES = (ParkHub(), Directory(fairfax.ROOT, fairfax.EXCLUDE, fairfax.locality_ok),
                     NameTownList(fairfax.ROOT))
GENERAL_TEMPLATES = (BrowardParkLocations(), SitefinityFacilityDirectory(), NextAccordionDirectory(), MapMarkerDirectory(), PalmBeachSharePoint(), JsonLdPlace(), HCardAddress(),
                     PlaceAddressSentence(), AddressTable(), PlaceAddressBlock(), PlaceMapLink(), LabelledAddressSections(), HeadingAddress(), AddressHeadingSection(), HtmlDetail(), Directory(), NameTownList(), CivicPlusSubpages())
STRUCTURAL = ("hcard_address", "civicplus_subpages", "pbc_sharepoint", "sitefinity_facility_directory",
              "next_accordion_directory", "map_marker_directory",
              # Anchors on its own structure (an h1 plus exactly one map-link address),
              # so it may read pages without <main>/<article> (Columbus uses #content).
              "place_map_link", "labelled_address_sections",
              # An h1 with one address element beside it (City of Las Vegas has no <main>).
              "heading_address",
              # An h1 plus one "Address" section heading (Ottawa County Parks, Divi, no <main>).
              "address_heading_section")


def read(raw, url, context, in_scope):
    """Run the registry. Raises the same ValueError codes as before."""
    page = Page(raw, url, context, in_scope)
    if in_scope(url, context) and fairfax.applies(url, context):
        chain = FAIRFAX_TEMPLATES
    else:
        if not in_scope(url, context) or len(raw.encode()) > 1_500_000:
            raise ValueError("invalid_activity_scope")
        soup = page.soup()
        main = soup.select_one("main, article")
        if main is not None and BAD.search(main.get_text(" ", strip=True)[:500]):
            raise ValueError("unusable_activity_page")
        if main is None:
            # Without a main article, only layout templates that anchor on
            # their own structure may read the page.
            chain = tuple(t for t in GENERAL_TEMPLATES if t.name in STRUCTURAL and t.detect(page))
            # A listing of its own child pages (City of Las Vegas) is an index:
            # no records here, its child links are followed.
            if not chain and len(directory.child_links(raw, url, context, in_scope=in_scope)) < 3:
                raise ValueError("unusable_activity_page")
        else:
            chain = GENERAL_TEMPLATES
        if not context.get("city") or not context.get("state"):
            raise ValueError("unverified_locality_context")
    reading = Reading(platform=platform(raw))
    offset = context.get("record_offset") or 0
    offset = offset if type(offset) is int and 0 <= offset <= MAX_RECORDS else 0
    for template in chain:
        if template.detect(page):
            found = [r for r in template.records(page)
                     if not NONRECREATION.search(str(r.get("title", "")))][:MAX_RECORDS]
            if found:
                # One claim saves MAX_PAGE_RECORDS records; the rest of a long
                # page is read from next_offset by the following claim.
                reading.records = found[offset:offset + MAX_PAGE_RECORDS]
                reading.template, reading.total = template.name, len(found)
                if len(found) > offset + MAX_PAGE_RECORDS:
                    reading.next_offset = offset + MAX_PAGE_RECORDS
                break
    return reading


def extra_leads(raw, url, context, in_scope):
    """Leads only layout templates can see (added to the existing link logic)."""
    page = Page(raw, url, context, in_scope)
    out = []
    for template in (CivicPlusSubpages(), PalmBeachSharePoint()):
        if template.detect(page):
            out.extend(link for link in template.leads(page) if link not in out)
    return out
