"""Count calendar-feed (iCal) and API sources a page points to (owner request 2026-12-29).

Discovery only: the collector notes that a page links to an iCal feed or a
machine-readable API, so the owner can see how many such sources each metro
area has. Nothing found here is fetched, parsed, queued or stored as a URL.
Each source is reduced to a SHA-256 of its normalised address (APIs by
service, so one site's API counts once however many pages link to it), which lets the
database count distinct sources per metro area without keeping the address.

Reusable on any page from any site; no site-specific rules.
"""
from hashlib import sha256
import re
from urllib.parse import parse_qsl, urljoin, urlsplit

from bs4 import BeautifulSoup

MAX_PER_KIND = 20

# iCalendar: .ics files, webcal: links, and the export switches common calendar
# software uses ("?ical=1" The Events Calendar, "outputformat=ics", "format=ical",
# CivicPlus "iCalendar.aspx", Google Calendar's /ical/ path).
ICAL_PATH = re.compile(r"(?:\.ics$|\.ical$|/ical(?:/|$)|/icalendar(?:\.aspx)?$|/ics(?:/|$)|/calendar\.ics)", re.I)
ICAL_QUERY = re.compile(r"^(?:ical|ics|icalendar)$|^(?:format|output|outputformat|type|feed|export)$", re.I)
ICAL_VALUE = re.compile(r"^(?:1|true|ical|ics|icalendar)$", re.I)
ICAL_TYPE = re.compile(r"text/calendar", re.I)

# APIs: WordPress REST, ArcGIS REST/Feature/Map services, Socrata, CKAN,
# OpenAPI/Swagger, calendar platform APIs (Trumba, Localist, LibCal, Tockify),
# JSON/GeoJSON endpoints, and an "/api/" path segment.
API_PATH = re.compile(
    r"(?:/wp-json(?:/|$)|/arcgis/rest/services|/(?:Feature|Map)Server(?:/|$)|/resource/[a-z0-9]{4}-[a-z0-9]{4}\.json"
    r"|/api/3/action/|/swagger(?:\.json|/|$)|/openapi(?:\.json|\.ya?ml)?$|\.geojson$|\.json$|/api(?:/v\d+)?(?:/|$))", re.I)
API_HOST = re.compile(r"(?:^|\.)(?:api\.trumba\.com|api\.tockify\.com)$", re.I)
API_QUERY = re.compile(r"^(?:f|format|output|outputformat|alt)$", re.I)
API_VALUE = re.compile(r"^(?:json|geojson|pjson)$", re.I)
API_TYPE = re.compile(r"application/(?:[\w.+-]+\+)?json", re.I)
API_REL = re.compile(r"^https://api\.w\.org/?$", re.I)


def _absolute(href, base):
    if not isinstance(href, str):
        return None
    href = href.strip()
    if href.lower().startswith("webcal://"):
        href = "https://" + href[9:]
    if href.lower().startswith(("mailto:", "tel:", "javascript:", "data:", "#")):
        return None
    try:
        value = urljoin(base, href)
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    # Normalised for counting only: scheme-insensitive, host lower-case, no fragment.
    query = "&".join(f"{k}={v}" for k, v in sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return f"{parts.hostname.lower()}{parts.path or '/'}" + (f"?{query}" if query else "")


# One API per service, not per page (owner request 2026-12-30). WordPress puts
# a per-page /wp-json/wp/v2/pages/<id> and oEmbed link on every page; those are
# the site's one REST API. Plugin namespaces (/wp-json/tribe/events/v1/) are
# separate services. ArcGIS counts per Feature/Map service, Socrata per dataset,
# CKAN per site, and a generic /api/ path per its version root.
WP_CORE = re.compile(r"^(/(?:[^/]+/)*?wp-json)(?:/(?:wp/v\d+|oembed/[\d.]+)(?:/.*)?)?/?$", re.I)
WP_NAMESPACE = re.compile(r"^(/(?:[^/]+/)*?wp-json/(?:[^/]+/){1,2}?v\d+(?:\.\d+)?)(?:/.*)?$", re.I)
ARCGIS_SERVICE = re.compile(r"^(.*?/arcgis/rest/services/.+?/(?:Feature|Map)Server)(?:/.*)?$", re.I)
SOCRATA = re.compile(r"^(/resource/[a-z0-9]{4}-[a-z0-9]{4}\.json)$", re.I)
CKAN = re.compile(r"^(.*?/api/3/action)/", re.I)
API_ROOT = re.compile(r"^(.*?/api(?:/v\d+)?)(?:/.*)?$", re.I)


def service_address(href, base, what):
    """Normalised address used for counting: per site API for 'api', per feed for 'ical'."""
    address = _absolute(href, base)
    if not address or what != "api":
        return address
    host, _, rest = address.partition("/")
    path = "/" + rest.split("?", 1)[0]
    for pattern, slash in ((WP_CORE, True), (WP_NAMESPACE, True), (ARCGIS_SERVICE, False), (CKAN, True), (SOCRATA, False)):
        m = pattern.match(path)
        if m:
            return host + m.group(1) + ("/" if slash else "")
    m = API_ROOT.match(path)
    if m and "/api" in path.lower():
        return host + m.group(1) + "/"
    return host + path


def kind(href, base, link_type="", rel=""):
    """'ical', 'api' or None for one link."""
    raw = (href or "").strip().lower()
    try:
        parts = urlsplit(urljoin(base, (href or "").strip()))
    except ValueError:
        return None
    query = parse_qsl(parts.query, keep_blank_values=True)
    if (raw.startswith("webcal:") or ICAL_TYPE.search(link_type or "") or ICAL_PATH.search(parts.path)
            or any(ICAL_QUERY.match(k) and (ICAL_VALUE.match(v) or (k.lower() in ("ical", "ics", "icalendar") and v == ""))
                   for k, v in query)):
        return "ical"
    if (API_TYPE.search(link_type or "") or API_REL.match(rel or "") or API_HOST.search(parts.hostname or "")
            or API_PATH.search(parts.path) or any(API_QUERY.match(k) and API_VALUE.match(v) for k, v in query)):
        return "api"
    return None


def discover_feeds(raw, url):
    """{"ical": [sha256, ...], "api": [sha256, ...]}: distinct sources this page links to."""
    found = {"ical": [], "api": []}
    if not isinstance(raw, str) or not raw:
        return found
    try:
        soup = BeautifulSoup(raw, "html.parser")
    except Exception:
        return found
    seen = set()
    for node in soup.find_all(["a", "link"], href=True):
        rel = " ".join(node.get("rel") or []) if node.name == "link" else ""
        what = kind(node["href"], url, node.get("type", ""), rel)
        if not what:
            continue
        address = service_address(node["href"], url, what)
        if not address or (what, address) in seen or len(found[what]) >= MAX_PER_KIND:
            continue
        seen.add((what, address))
        found[what].append(sha256(address.encode("utf-8")).hexdigest())
    return found
