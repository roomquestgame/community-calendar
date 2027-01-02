"""Directory-style evergreen pages: many activities from one publisher page.

Owner-approved batch (2026-11-30, evergreen-v3). Runs only after the reviewed
single-facility readers (Fairfax, JSON-LD, HTML detail fallback) found nothing,
and only inside the source's reviewed URL scope. It recognises:

* repeating cards (3+ structurally identical siblings with a title and a link);
* headed sections and accordion panels that each carry their own address;
* pagination ("next" / numbered pages) of the same directory;
* several activities sharing one publisher URL, each with its own identity.

A record needs its own complete street address that passes the locality check
(the publisher address is the location claim; the target locality is only a
check). Everything else becomes a lead (a detail page to visit) or nothing.
Sitewide navigation, headers, footers, breadcrumbs and asides are removed first
so a headquarters/contact card can never become an activity. Records stay
private staging candidates; nothing here publishes.
"""
from hashlib import sha256
import re
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from roomquest import things_to_do_localities as localities
from roomquest.things_to_do_search import canonical_url

from roomquest.things_to_do_records import (HOUSE_NUMBER, MAX_PAGE_RECORDS, READ_LIMIT as MAX_RECORDS,
                                             drop_route_alias)

MAX_LEADS = 150  # links reported per page; the window admits at most 80 new pages
MAX_INDEX = 5  # next-page links reported per page; the database allows 15 index pages per source
MAX_CARD_TEXT = 1500
# A place named "... Reservation" (Blue Mountain Reservation, Ward Pound Ridge
# Reservation; owner request 2026-12-29). Only as a proper name: capitalised
# words, then singular "Reservation", case-sensitive. Bookings never count:
# "Shelter Reservations", "Make a Reservation", "Online Reservation".
RESERVATION_PLACE = (r"(?-i:(?<![\w'’.-])(?!(?:Shelter|Picnic|Pavilion|Facility|Facilities|Field|Room|Online|Group"
                     r"|Camping|Campsite|Boat|Court|Event|Party|Park|Pool|Your|Our|New|Cancel)\s)"
                     r"[A-Z][a-z][\w'’.-]*\s+Reservation(?!s)(?!\s+(?:Form|Fee|Policy|Request|System|Calendar)))")
HINT = re.compile(
    r"\b(parks?|playgrounds?|trails?|gardens?|museums?|nature (?:center|centre)s?|dog parks?"
    r"|(?:recreation|rec|community|aquatics?) (?:center|centre)s?|pools?|swimming|picnic"
    r"|fields?|courts?|golf|marinas?|beach(?:es)?|arboretums?|farms?|lakes?|preserves?"
    r"|skate ?parks?|splash pads?|spray ?grounds?|" + RESERVATION_PLACE
    # Owner request 2026-12-30: named sports complexes are places (Cobb County's
    # "Al Bishop Softball Complex", "Hubert Soccer Complex"); a bare "complex" is not.
    + r"|(?:sports?|athletic|softball|soccer|baseball|football|tennis|aquatics?|recreation"
    r"|equestrian|swim(?:ming)?|ball ?field) complex(?:es)?|greenways?)\b", re.I)
# Headings that are not activity names: FAQs, questions and full sentences.
NOISY_TITLE = re.compile(r"frequently asked|\bfaqs?\b|[.?!]$|^(?:\S+\s+){12,}\S", re.I)
# Dated listings are events, not evergreen activities.
EVENTISH = re.compile(
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b"
    r"|\b\d{1,2}/\d{1,2}/\d{2,4}\b|\bregister (?:now|today)\b", re.I)
STATE_NAMES = dict(pair.split(":") for pair in (
    "AL:alabama AK:alaska AZ:arizona AR:arkansas CA:california CO:colorado CT:connecticut "
    "DE:delaware DC:district-of-columbia FL:florida GA:georgia HI:hawaii ID:idaho IL:illinois "
    "IN:indiana IA:iowa KS:kansas KY:kentucky LA:louisiana ME:maine MD:maryland "
    "MA:massachusetts MI:michigan MN:minnesota MS:mississippi MO:missouri MT:montana "
    "NE:nebraska NV:nevada NH:new-hampshire NJ:new-jersey NM:new-mexico NY:new-york "
    "NC:north-carolina ND:north-dakota OH:ohio OK:oklahoma OR:oregon PA:pennsylvania "
    "RI:rhode-island SC:south-carolina SD:south-dakota TN:tennessee TX:texas UT:utah "
    "VT:vermont VA:virginia WA:washington WV:west-virginia WI:wisconsin WY:wyoming").split())
_STATE_CODE = {name.replace("-", " "): code for code, name in STATE_NAMES.items()}
ADDRESS = re.compile(
    r"(?<![\w-])(?P<street>" + HOUSE_NUMBER + r"[ \t]+[A-Za-z0-9 .'’#-]{2,80}?)\s*(?:,|\n)\s*"
    # The comma before the state may be missing when the state is a two-letter
    # code ("Lewis Center OH  43035", Metro Parks); a spelled-out state keeps it.
    r"(?P<city>[A-Za-z][A-Za-z .'-]{1,40}?)(?:\s*,\s*|[ \t]+(?=[A-Z]{2}[ \t,]))(?P<state>[A-Za-z]{2}|[A-Za-z][A-Za-z ]{3,19}?)\s*,?\s*"
    r"(?P<zip>\d{5}(?:-\d{4})?)\b")
TRACKING = re.compile(r"^(?:utm_[a-z_]+|fbclid|gclid|dclid|msclkid|mc_[ce]id|_ga|_gl"
                      r"|s?sid|sessionid|phpsessid|jsessionid|cfid|cftoken)$", re.I)
ASSET = re.compile(r"\.(?:pdf|jpe?g|png|gif|svg|webp|docx?|xlsx?|pptx?|zip|ics|mp[34])$", re.I)
NEXT_TEXT = re.compile(r"^(?:next(?: page)?|more results|older|[›»>]|next\s*[›»>])$", re.I)
PAGE_QUERY = re.compile(r"^(?:page|pg|p|paged|start|offset)$", re.I)
# OpenCities list views (City of Orlando, 2026-12-31) page with
# ?dlv_<list name>=(pageindex=2): the key varies, the value is fixed.
PAGE_VALUE = re.compile(r"^\(pageindex=\d{1,3}\)$", re.I)
PAGE_PATH = re.compile(r"/page/(\d{1,3})/?$")
STRIP = ("nav", "header", "footer", "aside", "script", "style", "noscript", "form", "iframe",
         "[role=navigation]", "[role=banner]", "[role=contentinfo]", ".breadcrumb",
         ".breadcrumbs", "#breadcrumbs", ".skip-link", ".pagination", ".pager")
# ASP.NET/DNN sites (City of Las Vegas) wrap the whole page in one <form>;
# readers that work without <main> keep forms and remove only layout chrome.
LAYOUT_STRIP = tuple(x for x in STRIP if x != "form")
ACCORDION = ".accordion-item, .accordion__item, .collapsible-item, .panel.panel-default"


def crawl_url(href, base):
    """Canonical in-run URL: no fragment, no tracking/session parameters."""
    if not isinstance(href, str) or href.startswith(("mailto:", "tel:", "javascript:")):
        return None
    value = canonical_url(urljoin(base, href.strip()))
    if not value:
        return None
    parts = urlsplit(value)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), ""))


# A document base (2027-01-01, Seattle Parks): ``<base href="/">`` makes the
# relative link "parks/parks/12th-ave-square-park" resolve against the site
# root, not the page's folder. Only a same-host base is honoured; the page's
# relative links are rewritten against it and the tag removed, so every reader
# resolves links as a browser would.
BASE_TAG = re.compile(r"<base\b[^>]*\bhref\s*=\s*([\"'])(?P<href>[^\"'<>]*)\1[^>]*>", re.I)
RELATIVE_HREF = re.compile(r"(\bhref\s*=\s*)([\"'])(?P<href>(?![a-z][a-z0-9+.-]*:|/|#)[^\"'<>]*)\2", re.I)


def apply_base(raw, url):
    if not isinstance(raw, str) or "<base" not in raw[:200_000].lower():
        return raw
    match = BASE_TAG.search(raw[:200_000])
    if not match:
        return raw
    base = urljoin(url, match["href"].strip())
    if urlsplit(base).scheme not in ("http", "https") or urlsplit(base).netloc.lower() != urlsplit(url).netloc.lower():
        return raw
    head, rest = raw[:match.start()], raw[match.end():]
    rest = RELATIVE_HREF.sub(lambda m: f"{m.group(1)}{m.group(2)}{urljoin(base, m['href'].strip())}{m.group(2)}", rest)
    return head + rest


def norm_title(value):
    value = " ".join(str(value).replace("\xa0", " ").split())
    value = re.sub(r"\s+location$", "", value, flags=re.I)
    return value.casefold()


def item_identity(page_url, key):
    """Stable identity for one of several activities on the same publisher URL."""
    return "web:sha256:" + sha256((page_url + "\n" + key).encode()).hexdigest()


def url_identity(url):
    """Same identity a single-facility reader gives that page (merges card+detail)."""
    return "web:sha256:" + sha256(url.encode()).hexdigest()


def default_locality(city, state, postal, context):
    want_state = str(context.get("state", "")).strip().upper()
    want_city = str(context.get("city", "")).strip().casefold()
    extra = {str(x).casefold() for x in context.get("postal_localities", []) if isinstance(x, str)}
    return bool(want_state and state == want_state and postal
                and (city.casefold() == want_city or city.casefold() in extra))


def _clean(value):
    return " ".join(value.replace("\xa0", " ").split())


def _state(value):
    value = _clean(value)
    if len(value) == 2:
        return value.upper() if value.upper() in STATE_NAMES else None
    return _STATE_CODE.get(value.casefold())


def address(text, context, locality=None):
    """(location_text, quote) for exactly one distinct, local address; else None."""
    locality = locality or default_locality
    found = {}
    for m in ADDRESS.finditer(drop_route_alias(text)):
        state = _state(m["state"])
        if not state:
            continue
        key = (_clean(m["street"]).rstrip(","), _clean(m["city"]), state, m["zip"])
        found[key] = _clean(m.group(0))
    if not found:
        return short_address(text, context)
    if len(found) != 1:
        return None
    (street, city, state, postal), quote = found.popitem()
    if not locality(city, state, postal, context):
        return None
    return f"{street}, {city}, {state} {postal}", quote


# Short local addresses (2026-12-30, Las Vegas / Grand Rapids / Orlando): city
# sites often print only part of an address. Read only for sources with a
# reviewed locality profile, and only when the page has no full address:
#   "2230 Eastern Ave NE, Grand Rapids, Michigan United States of America"
#       (no ZIP: the town must be on the profile's list, in its state);
#   "512 East Washington Street, Orlando 32801" (no state: listed town + profile ZIP);
#   "908 N. Las Vegas Blvd., 89101" (street and ZIP: the profile's ``zip_towns``
#       names the one USPS town for that ZIP range).
_SEG_END = r"(?=\s*(?:$|[|\n;]))"
_STREET = r"(?<![\w-])(?P<street>" + HOUSE_NUMBER + r"[ \t]+[A-Za-z0-9 .'’#-]{2,80}?)\s*,\s*"
SHORT_NO_ZIP = re.compile(_STREET + r"(?P<city>[A-Za-z][A-Za-z .'-]{1,40}?)\s*,\s*"
                          r"(?P<state>[A-Za-z]{2}|[A-Za-z][A-Za-z ]{3,19}?)"
                          r"(?:\s+(?:United States(?: of America)?|USA|U\.S\.A\.?))?\.?" + _SEG_END)
SHORT_NO_STATE = re.compile(_STREET + r"(?P<city>[A-Za-z][A-Za-z .'-]{1,40}?)[ \t]+(?P<zip>\d{5})(?:-\d{4})?" + _SEG_END)
SHORT_ZIP_ONLY = re.compile(_STREET + r"(?P<zip>\d{5})(?:-\d{4})?" + _SEG_END)


def short_address(text, context):
    """(location_text, quote) for one short local address on a profiled source."""
    profile = localities.profile(context)
    if not profile:
        return None
    text = drop_route_alias(text).replace("\xa0", " ")
    state_code = profile["state"]
    found = {}
    for m in SHORT_NO_ZIP.finditer(text):
        city = _clean(m["city"])
        if _state(m["state"]) == state_code and city.casefold() in profile["towns"]:
            found[(_clean(m["street"]).rstrip(","), city.title() if city.islower() else city, "")] = _clean(m.group(0))
    for m in SHORT_NO_STATE.finditer(text):
        city = _clean(m["city"])
        if city.casefold() in profile["towns"] and profile["zip"].match(m["zip"]):
            found[(_clean(m["street"]).rstrip(","), city, m["zip"])] = _clean(m.group(0))
    for m in SHORT_ZIP_ONLY.finditer(text):
        town = localities.zip_town(context, m["zip"])
        if town:
            found[(_clean(m["street"]).rstrip(","), town, m["zip"])] = _clean(m.group(0))
    if len(found) != 1:
        return None
    (street, city, postal), quote = found.popitem()
    return (f"{street}, {city}, {state_code} {postal}".rstrip(), quote)


def _root(soup, selector=None, exclude=()):
    root = soup.select_one(selector) if selector else None
    root = root or soup.select_one("main, [role=main], article, #content, #main-content")
    if root is None:
        return None
    for junk in root.select(", ".join(STRIP + tuple(exclude))):
        junk.decompose()
    return root


def _text(node):
    return "\n".join(line for line in (_clean(x) for x in node.get_text("\n").splitlines()) if line)


def _eventish(node, text):
    return node.select_one("time[datetime]") is not None or bool(EVENTISH.search(text))


def _signature(node):
    return node.name, tuple(sorted(node.get("class") or []))


def _title_of(node):
    heading = node.find(["h2", "h3", "h4", "h5"])
    if heading and _clean(heading.get_text(" ")):
        return _clean(heading.get_text(" "))[:300]
    link = node.find("a", href=True)
    if link and len(_clean(link.get_text(" "))) >= 3:
        return _clean(link.get_text(" "))[:300]
    return None


def _slug(url):
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].replace("-", " ").replace("_", " ")


def _cards(root, page_url, context):
    """Yield (title, link_or_None, node) for each member of each card list."""
    seen = set()
    for parent in [root] + root.find_all(True, limit=4000):
        children = [c for c in parent.find_all(True, recursive=False)]
        if len(children) < 3:
            continue
        groups = {}
        for child in children:
            groups.setdefault(_signature(child), []).append(child)
        for members in groups.values():
            if len(members) < 3:
                continue
            rows = []
            for node in members:
                text = _text(node)
                title = _title_of(node)
                if not title or len(text) > MAX_CARD_TEXT:
                    continue
                link = None
                for a in node.find_all("a", href=True):
                    target = crawl_url(a["href"], page_url)
                    if target and target != page_url and not ASSET.search(urlsplit(target).path):
                        link = target
                        break
                rows.append((title, link, node, text))
            if len(rows) < 3 or sum(1 for r in rows if r[1]) < 3:
                continue
            # A card list is a directory of activities when most entries say so.
            # Judge the title and the link's own last path segment only: section
            # prefixes such as /parks/ would otherwise match every link.
            if sum(1 for r in rows if HINT.search(r[0]) or (r[1] and HINT.search(_slug(r[1])))) * 2 < len(rows):
                continue
            for title, link, node, text in rows:
                key = (norm_title(title), link)
                if key not in seen:
                    seen.add(key)
                    yield title, link, node, text


def _blocks(root):
    """Yield (title, anchor, node_or_None, text) for headed sections and accordion panels."""
    for heading in root.find_all(["h2", "h3"]):
        level = int(heading.name[1])
        parts = []
        for sib in heading.next_siblings:
            name = getattr(sib, "name", None)
            if name in ("h1", "h2") or (name == "h3" and level == 3):
                break
            if name == "h3" and level == 2:
                break
            parts.append(sib.get_text("\n") if name else str(sib))
        text = "\n".join(line for line in (_clean(x) for x in "\n".join(parts).splitlines()) if line)
        # Sections are checked for dates through their own text only; the
        # heading's container may hold unrelated event teasers.
        yield _clean(heading.get_text(" "))[:300], heading.get("id"), None, text
    for details in root.find_all("details"):
        summary = details.find("summary")
        if summary:
            title = _clean(summary.get_text(" "))[:300]
            summary.extract()
            yield title, details.get("id"), details, _text(details)
    for trigger in root.select("[aria-controls]"):
        panel = root.find(id=trigger.get("aria-controls"))
        if panel is not None:
            yield _clean(trigger.get_text(" "))[:300], panel.get("id"), panel, _text(panel)
    for item in root.select(ACCORDION):
        title = _title_of(item) or ""
        yield title, item.get("id"), item, _text(item)


def _record(title, source_url, external_id, page_url, context, location, quote, method):
    return {"external_id": external_id, "title": title, "source_url": source_url,
            "extracted_from_url": page_url, "location_text": location,
            "source_key": context["source_key"], "evidence_level": "listing",
            "location_evidence": {"url": page_url, "method": method, "quote": quote}}


def records(raw, page_url, context, *, root_selector=None, exclude=(), locality=None, in_scope=None):
    """Activities named on a directory/listing page, each with its own identity."""
    root = _root(BeautifulSoup(raw, "html.parser"), root_selector, exclude)
    if root is None:
        return []
    found, ids, titles = [], set(), set()

    def add(record):
        if NOISY_TITLE.search(record["title"]):
            return  # a FAQ heading or a sentence is not an activity name (EVE-219)
        if record["external_id"] not in ids and len(found) < MAX_RECORDS:
            ids.add(record["external_id"])
            titles.add(norm_title(record["title"]))
            found.append(record)

    # 1. Cards: an address on the card makes a record. A card that links to
    # its own in-scope page shares that page's identity, so the later detail
    # capture updates this record instead of creating a duplicate.
    for title, link, node, text in _cards(root, page_url, context):
        if _eventish(node, text):
            continue
        where = address(text, context, locality)
        if not where:
            continue
        if link and (in_scope is None or in_scope(link, context)):
            add(_record(title, link, url_identity(link), page_url, context, *where, "listing_card_address"))
        else:
            add(_record(title, page_url, item_identity(page_url, norm_title(title)),
                        page_url, context, *where, "listing_card_address"))
    # 2./4. Sections and accordion panels. Split only when two or more
    # separately addressed activities exist; one addressed section is the
    # page's own facility, which the single-facility readers own.
    blocks = {}
    for title, anchor, node, text in _blocks(root):
        if (not title or norm_title(title) in titles or not HINT.search(title)
                or (node is not None and _eventish(node, text)) or EVENTISH.search(text)):
            continue  # a card already produced this activity, or not an activity
        where = address(text, context, locality)
        if where:
            # One activity may be reachable as a heading and as its panel.
            blocks.setdefault(norm_title(title), (title, anchor, where))
    if len(blocks) >= 2:
        for title, anchor, where in blocks.values():
            key = "#" + anchor if anchor else norm_title(title)
            add(_record(re.sub(r"\s+Location$", "", title, flags=re.I), page_url,
                        item_identity(page_url, key), page_url, context, *where, "listing_section_address"))
    return found


def leads(raw, page_url, context, *, root_selector=None, exclude=(), in_scope=None):
    """Detail-page links from card lists, in page order."""
    root = _root(BeautifulSoup(raw, "html.parser"), root_selector, exclude)
    if root is None:
        return []
    out = []
    for _, link, _, _ in _cards(root, page_url, context):
        if link and link not in out and (in_scope is None or in_scope(link, context)):
            out.append(link)
        if len(out) >= MAX_LEADS:
            break
    return out


def child_links(raw, page_url, context, *, in_scope=None):
    """Links to the page's own child pages, for listings without <main> (2026-12-30).

    City of Las Vegas lists its parks as links from /Residents/Parks-Facilities
    to /Residents/Parks-Facilities/Heritage-Park on a page with no <main> or
    <article>. A child page is one more path segment under the listing's own
    path on the same host; header, footer, navigation and asides are removed
    first, so site menus never count.
    """
    soup = BeautifulSoup(raw, "html.parser")
    body = soup.body or soup
    for junk in body.select(", ".join(LAYOUT_STRIP)):
        junk.decompose()
    here = urlsplit(page_url)
    base = here.path.rstrip("/").casefold() + "/"
    out = []
    for a in body.find_all("a", href=True):
        target = crawl_url(a["href"], page_url)
        if not target or target == page_url or target in out:
            continue
        there = urlsplit(target)
        rest = there.path.casefold()[len(base):].strip("/") if there.path.casefold().startswith(base) else ""
        if (there.netloc != here.netloc or not rest or "/" in rest or there.query or rest in ("feed", "rss", "page")
                or ASSET.search(there.path) or (in_scope is not None and not in_scope(target, context))):
            continue
        out.append(target)
        if len(out) >= MAX_LEADS:
            break
    return out


def index_links(raw, page_url, context, *, in_scope=None):
    """Following pages of the same directory (rel=next, "Next", numbered)."""
    soup = BeautifulSoup(raw, "html.parser")
    here = urlsplit(page_url)
    out = []

    def keep(href):
        target = crawl_url(href, page_url)
        if not target or target == page_url or target in out or len(out) >= MAX_INDEX:
            return
        there = urlsplit(target)
        if there.netloc != here.netloc or (in_scope is not None and not in_scope(target, context)):
            return
        same_path = there.path == here.path and any(
            PAGE_QUERY.match(k) or PAGE_VALUE.match(v) for k, v in parse_qsl(there.query))
        paged = PAGE_PATH.search(there.path) and (
            PAGE_PATH.sub("", there.path).rstrip("/") == PAGE_PATH.sub("", here.path).rstrip("/"))
        if same_path or paged or rel_next:
            out.append(target)

    rel_next = True
    for tag in soup.select('link[rel~="next"][href], a[rel~="next"][href]'):
        keep(tag["href"])
    rel_next = False
    for a in soup.find_all("a", href=True):
        label = _clean(a.get_text(" ")) or _clean(a.get("aria-label", ""))
        if NEXT_TEXT.match(label) or re.search(r"\bnext\b", a.get("aria-label", ""), re.I):
            keep(a["href"])
        elif label.isdigit():
            keep(a["href"])
    return out


def client_only_accordion(raw):
    """True when accordion triggers point at panels whose content is not in the HTML."""
    soup = BeautifulSoup(raw, "html.parser")
    triggers = soup.select("[aria-controls]")
    if not triggers:
        return False
    empty = 0
    for trigger in triggers:
        panel = soup.find(id=trigger.get("aria-controls"))
        if panel is None or not _clean(panel.get_text(" ")):
            empty += 1
    return empty == len(triggers) and HINT.search(" ".join(_clean(t.get_text(" ")) for t in triggers)) is not None
