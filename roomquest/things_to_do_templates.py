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

MAX_RECORDS = 40
TYPES = {"Park", "Playground", "Museum", "TouristAttraction", "PublicSwimmingPool"}
BAD = re.compile(r"\b(access denied|captcha|page not found|sign in to continue|403 forbidden)\b", re.I)
# Rentable or internal parts of a park: they share the park's address and are
# not separate activities (same rule as Fairfax picnic shelters in v3).
SUBAREA = re.compile(r"\b(pavilions?|shelters?|gazebos?|lodge|rooms?|suites?|classrooms?)\b", re.I)
# Template-level activity words: the shared hint plus trailheads.
ACTIVITY = re.compile(directory.HINT.pattern.replace("|greenways?)", "|greenways?|trailheads?)"), re.I)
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
        street = re.sub(r"\s*\([^)]*\)\s*$", "", streets[0]).rstrip(",")  # first entrance
        if not state or not re.match(r"^\d{1,6}\s+\S", street):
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
STREET_START = re.compile(r"^(?:address\s*:\s*)?\d{1,6}\s+\S", re.I)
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
        lines = [(_clean(x).lstrip("\x01"), _clean(x).startswith("\x01"))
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
                    and not directory.ASSET.search(urlsplit(target).path)):
                out.append(target)
            if len(out) >= directory.MAX_LEADS:
                break
        return out


FAIRFAX_TEMPLATES = (ParkHub(), Directory(fairfax.ROOT, fairfax.EXCLUDE, fairfax.locality_ok),
                     NameTownList(fairfax.ROOT))
GENERAL_TEMPLATES = (JsonLdPlace(), HCardAddress(), HtmlDetail(), Directory(), NameTownList(),
                     CivicPlusSubpages())
STRUCTURAL = ("hcard_address", "civicplus_subpages")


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
            if not chain:
                raise ValueError("unusable_activity_page")
        else:
            chain = GENERAL_TEMPLATES
        if not context.get("city") or not context.get("state"):
            raise ValueError("unverified_locality_context")
    reading = Reading(platform=platform(raw))
    for template in chain:
        if template.detect(page):
            found = template.records(page)
            if found:
                reading.records, reading.template = found[:MAX_RECORDS], template.name
                break
    return reading


def extra_leads(raw, url, context, in_scope):
    """Leads only layout templates can see (added to the existing link logic)."""
    page = Page(raw, url, context, in_scope)
    out = []
    for template in (CivicPlusSubpages(),):
        if template.detect(page):
            out.extend(link for link in template.leads(page) if link not in out)
    return out
