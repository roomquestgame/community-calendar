"""Bounded general-source extraction. All results remain review candidates."""
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from roomquest import things_to_do_directory as directory
from roomquest import things_to_do_fairfax as fairfax
from roomquest.things_to_do_search import canonical_url

TYPES = {"Park", "Playground", "Museum", "TouristAttraction", "PublicSwimmingPool"}
HINT = re.compile(r"\b(park|playground|trail|garden|museum|nature center|dog park|swimming|picnic)\b", re.I)


def in_scope(url, context):
    value = canonical_url(url)
    if not value or value != url.split("#")[0]:
        return False
    prefixes = context.get("url_prefixes", [])
    return any(value == prefix or value.startswith(prefix.rstrip("/") + "/")
               or _listing_page(value, prefix)
               for prefix in prefixes if canonical_url(prefix))


# A listing paginated by query string (Drupal views ``?page=N`` and the like)
# stays inside its prefix: only the page number may follow it (2026-12-26).
LISTING_PAGE = re.compile(r"\?(?:page|pg|paged)=\d{1,4}")


def _listing_page(value, prefix):
    return "?" not in prefix and value.startswith(prefix) and bool(LISTING_PAGE.fullmatch(value[len(prefix):]))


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


def read_page(raw, url, context):
    """Records plus the template that produced them (EVE-219 registry)."""
    from roomquest import things_to_do_templates as templates
    raw = directory.apply_base(raw, url)
    reading = templates.read(raw, url, context, in_scope)
    if (not reading.records and not fairfax.applies(url, context)
            and directory.client_only_accordion(raw) and not discover_links(raw, url, context)):
        raise ValueError("accordion_content_not_in_html")
    return reading


def parse_page(raw, url, context):
    reading = read_page(raw, url, context)
    # Record continuation: the worker reads this after parsing and reports it.
    if isinstance(context, dict) and reading.next_offset is not None:
        context["_next_record_offset"] = reading.next_offset
    return reading.records


# Links reported from one page. The database admits at most 80 new pages per
# window (owner 2026-12-31); links it already knows do not count, so a listing
# reports up to 150 and the unread ones are not crowded out by known pages.
MAX_LINKS = 150


def discover_links(raw, url, context):
    raw = directory.apply_base(raw, url)
    if in_scope(url, context) and fairfax.applies(url, context):
        found = directory.leads(raw, url, context, root_selector=fairfax.ROOT,
                                exclude=fairfax.EXCLUDE, in_scope=in_scope)
        for link in fairfax.discover_links(raw, url, context):
            if link not in found:
                found.append(link)
        pages = set(index_links(raw, url, context))
        return [link for link in found
                if link not in pages and not fairfax.SKIP_PATH.search(urlsplit(link).path)][:MAX_LINKS]
    if not in_scope(url, context) or len(raw.encode()) > 1_500_000:
        raise ValueError("invalid_activity_scope")
    soup = BeautifulSoup(raw, "html.parser")
    # Card-list links first, then reviewed JSON-LD items that live on their
    # own pages, then keyword-matched content links. Pagination is separate.
    pages = set(index_links(raw, url, context))
    links = [link for link in directory.leads(raw, url, context, in_scope=in_scope) if link not in pages]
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
            target = node.get("url") if isinstance(node.get("url"), str) else None
            if not isinstance(kinds, list) or not TYPES.intersection(k for k in kinds if isinstance(k, str)) or not target:
                continue
            target = directory.crawl_url(target, url)
            if target and target != url and target not in links and target not in pages and in_scope(target, context):
                links.append(target)
    for link in soup.select("main a[href], article a[href]")[:500]:
        target = directory.crawl_url(link.get("href", ""), url)
        if (target and target != url and target not in links and target not in pages and in_scope(target, context)
                and HINT.search(link.get_text(" ", strip=True) + " " + urlsplit(target).path)):
            links.append(target)
        if len(links) >= MAX_LINKS:
            break
    # Listings without <main>/<article>: the page's own child pages (2026-12-30).
    if soup.select_one("main, article") is None:
        for target in directory.child_links(raw, url, context, in_scope=in_scope):
            if len(links) >= MAX_LINKS:
                break
            if target not in links and target not in pages:
                links.append(target)
    # Layout templates (EVE-219): child lists that the generic readers strip,
    # such as CivicPlus's in-content nav.widgetPages.
    from roomquest import things_to_do_templates as templates
    for target in templates.extra_leads(raw, url, context, in_scope):
        if len(links) >= MAX_LINKS:
            break
        if target not in links and target not in pages:
            links.append(target)
    # Government buildings listed beside parks are never things to do.
    links = [link for link in links
             if not templates.NONRECREATION.search(urlsplit(link).path.replace("-", " "))]
    return links[:MAX_LINKS]


def index_links(raw, url, context):
    """Following pages of the same directory; the database caps them per source."""
    if not in_scope(url, context) or len(raw.encode()) > 1_500_000:
        raise ValueError("invalid_activity_scope")
    raw = directory.apply_base(raw, url)
    return directory.index_links(raw, url, context, in_scope=in_scope)
