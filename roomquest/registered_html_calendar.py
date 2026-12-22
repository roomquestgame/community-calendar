"""Bounded publisher listings whose linked details contain Event JSON-LD.

Registration and recurring collection use the same extractor. A listing is not
accepted merely because it links to one event: it must establish calendar scope,
and every selected detail must complete within the bounded snapshot. No guessed
URLs, browser execution, vendor venue facts, or partial-success prefix is used.
"""
from copy import deepcopy
from collections import Counter
from datetime import datetime
import json
import re
from time import monotonic
from urllib.parse import parse_qsl, urlencode, urldefrag, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from roomquest import event_rss, event_rss_continuity, jsonld_adapter, reviewed_rss_items
from roomquest.registration_formats import document_kind, source_key

VERSION = 'registered_html_jsonld_v1'
CAPABILITY = 'registered_html_calendar_version'
LISTING_ACCEPT = 'text/html,application/xhtml+xml'
MAX_HTML_BYTES = 3_000_000
MAX_DETAILS = 40
# Listing traversal stays all-or-nothing: a page beyond this cap remains a
# technical hold, never a truncated authoritative snapshot. Extend the
# complete-navigation headroom for standard WordPress archives without
# raising per-run detail fetches or the registration's 35-second deadline.
MAX_LISTING_PAGES = 8
MAX_NODES = 5000
MAX_EVENTS = 500

CALENDAR_NAMES = {
    'events', 'calendar', 'shows', 'concerts', 'performances', 'upcoming-events',
    'events-calendar', 'event-calendar', 'whats-on', 'whatson', 'schedule',
    'music-and-events',
}
INDEX_SEGMENTS = {
    'calendar', 'category', 'categories', 'tag', 'tags', 'page', 'month',
    'week', 'day', 'past', 'upcoming', 'all', 'venues', 'locations',
    # /whats-on/ frequently contains nested filtering/category pages.
    # They are not single event detail pages and may show unrelated cards.
    'events', 'shows', 'exhibitions', 'collections', 'festivals',
    'filters', 'past-events', 'view-past-events',
}
# Venue event sections vary by publisher. The collection path itself is
# not a detail; only a non-index child can be followed as a candidate.
DETAIL_PATH = re.compile(
    r'/(?:events?|shows?|performances?|concerts?|whats-on|whatson|live-events)/(.+)', re.I)
COLLECTION_HEADING = re.compile(
    r'^(?:(?:all|upcoming|our|current)\s+)?(?:events|shows|concerts|performances)'
    r'(?:\s+(?:calendar|schedule|listing))?$|^event calendar$|^what[’\']?s on$', re.I)
COLLECTION_SELECTOR = (
    '.view-indiecommerce-event-list, .upcoming-events, '
    '[itemtype="https://schema.org/ItemList"], '
    '[itemtype="http://schema.org/ItemList"]'
)
PAGINATION_LABEL = re.compile(
    r'^(?:next(?:\s+(?:page|month))?|(?:load|show|view|see)\s+more(?:\s+events)?'
    r'|more\s+(?:events|shows|performances)|older\s+events)\s*[›»→]*$', re.I)


def _fail(reason):
    raise ValueError(reason)


def _html(payload):
    if not isinstance(payload, str) or not payload.lstrip('\ufeff \t\r\n').startswith('<'):
        _fail('html_calendar_payload_invalid')
    if len(payload.encode('utf-8')) > MAX_HTML_BYTES:
        _fail('html_calendar_payload_limit')
    if document_kind(payload) == 'xml':
        _fail('html_calendar_payload_invalid')
    return BeautifulSoup(payload, 'html.parser')


def _public_url(value, base):
    from roomquest.registered_native_content import native_url
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        value = urldefrag(urljoin(base, value.strip())).url
        if not native_url(value) or urlsplit(value).hostname != urlsplit(base).hostname:
            return None
    except (ValueError, TypeError):
        return None
    return value


def _url_key(value):
    """Treat a trailing slash as equivalent; never erase a query selector."""
    parts = urlsplit(urldefrag(value).url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip('/') or '/', parts.query, ''))


def _is_detail(value):
    match = DETAIL_PATH.search(urlsplit(value).path)
    if not match:
        return False
    pieces = [part.lower() for part in match[1].split('/') if part]
    if not pieces or pieces[0] in INDEX_SEGMENTS:
        return False
    # Published year/month calendar navigation is not an individual event.
    if all(re.fullmatch(r'\d{1,4}', part) for part in pieces):
        return False
    return True


def _event(node):
    return isinstance(node, dict) and any(
        kind.endswith('Event') or kind in {'Festival', 'Hackathon', 'CourseInstance', 'EventSeries'}
        for kind in jsonld_adapter.types(node))


def _document(payload):
    class DetailBlocks(jsonld_adapter.Blocks):
        def handle_endtag(self, tag):
            try:
                super().handle_endtag(tag)
            except json.JSONDecodeError as exc:
                # Some publisher narratives contain literal line breaks inside
                # otherwise valid JSON strings. Do not repair identity, dates,
                # keys or any other structured field in this HTML-specific path.
                if not self.active or not exc.msg.startswith('Invalid control character'):
                    raise
                from roomquest.registered_page_event import description_only_controls
                parsed = json.loads(''.join(self.parts), strict=False)
                if not description_only_controls(parsed):
                    raise
                self.blocks.append(parsed)
                self.active = False

    reader = DetailBlocks()
    reader.feed(payload)
    reader.close()
    if reader.active:
        _fail('html_calendar_jsonld_invalid')
    nodes = []

    def visit(value, depth=0):
        if depth > 30 or len(nodes) >= MAX_NODES:
            _fail('html_calendar_jsonld_limit')
        if isinstance(value, dict):
            nodes.append(value)
            for child in value.values():
                if isinstance(child, (dict, list)):
                    visit(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                visit(child, depth + 1)

    visit(reader.blocks)
    return nodes


def _content(soup):
    return soup.find('main') or soup.find(attrs={'role': 'main'}) or soup.body or soup


def _navigation(node, root):
    return any(parent is not root and parent.name in {'header', 'footer', 'nav', 'aside', 'form'}
               for parent in node.parents)


def _links(url, soup):
    root = _content(soup)
    links = {}
    for anchor in root.select('a[href]'):
        if _navigation(anchor, root):
            continue
        link = _public_url(anchor.get('href'), url)
        if not link or _url_key(link) == _url_key(url):
            continue
        if _is_detail(link):
            # Publisher taxonomy links rendered in the calendar's filter
            # control are not individual events. Require both the explicit
            # filter container and the exact calendar/platform/slug shape.
            if (re.fullmatch(r'/(?:events|whats-on|whatson)/platform/[^/]+/?',
                             urlsplit(link).path, re.I)
                    and any('filters' in (parent.get('class') or [])
                            for parent in anchor.parents if parent is not root
                            and getattr(parent, 'attrs', None))):
                continue
            links.setdefault(_url_key(link), link)
    # An ItemList's explicit item URLs are structured calendar links even when
    # the publisher does not use /event/ in its permalink paths.
    try:
        nodes = _document(str(soup))
    except (ValueError, TypeError, KeyError, RecursionError):
        nodes = []
    for node in nodes:
        if 'ItemList' not in jsonld_adapter.types(node):
            continue
        entries = node.get('itemListElement')
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            item = entry.get('item', entry)
            raw = item if isinstance(item, str) else (
                item.get('url') or item.get('@id') if isinstance(item, dict) else None)
            link = _public_url(raw, url)
            if link and _url_key(link) != _url_key(url):
                links.setdefault(_url_key(link), link)
    return list(links.values())


def _single_page(url, soup):
    if _is_detail(url):
        return True
    if soup.find('meta', attrs={'property': 'og:type', 'content': re.compile(r'^event(?:\.event)?$', re.I)}):
        return True
    try:
        for node in _document(str(soup)):
            if _event(node):
                link = _public_url(node.get('url') or node.get('@id'), url)
                if link and _url_key(link) == _url_key(url):
                    return True
    except (ValueError, TypeError, KeyError, RecursionError):
        pass
    return False


def _calendar_destinations(url, soup):
    basename = urlsplit(url).path.rstrip('/').rsplit('/', 1)[-1].lower()
    if basename in CALENDAR_NAMES:
        return []
    links = {}
    for node in soup.select('a[href]'):
        link = _public_url(node.get('href'), url)
        if not link or _url_key(link) == _url_key(url):
            continue
        name = urlsplit(link).path.rstrip('/').rsplit('/', 1)[-1].lower()
        if name in CALENDAR_NAMES:
            links.setdefault(_url_key(link), link)
    return list(links.values())


def calendar_destination(url, body):
    """One actually linked full calendar can supersede homepage highlights.

    Query selectors remain distinct; two different calendar destinations are
    ambiguous. The caller fetches the returned URL under its normal same-host,
    robots and registration-deadline protections before considering acceptance.
    """
    try:
        if _public_url(url, url) != url:
            return None
        # A venue/subsite path may belong to a larger operator. Its navigation
        # can point at the operator-wide calendar and lose the venue's scope.
        if urlsplit(url).path not in ('', '/'):
            return None
        soup = _html(body)
        if _single_page(url, soup):
            return None
        links = _calendar_destinations(url, soup)
        return links[0] if len(links) == 1 else None
    except (ValueError, TypeError, KeyError, RecursionError):
        return None


def _listing_shape(url, soup, links, *, collection_url=None):
    if _single_page(url, soup):
        return False
    # A landing page may show only featured events. If it points to a separate
    # calendar, its visible highlights cannot certify the calendar's scope.
    if not collection_url and _calendar_destinations(url, soup):
        return False
    root = _content(soup)
    heading = any(COLLECTION_HEADING.fullmatch(node.get_text(' ', strip=True))
                  for node in root.select('h1,h2,h3') if not _navigation(node, root))
    basename = urlsplit(collection_url or url).path.rstrip('/').rsplit('/', 1)[-1].lower()
    collection = root.select_one(COLLECTION_SELECTOR) is not None
    if not collection:
        try:
            collection = any('ItemList' in jsonld_adapter.types(node)
                             for node in _document(str(soup)))
        except (ValueError, TypeError, KeyError, RecursionError):
            pass
    # A clear calendar path can contain one current event. A homepage must
    # explicitly show a calendar section with multiple distinct event details.
    return bool(links) and (
        collection or (basename in CALENDAR_NAMES and (heading or len(links) >= 2))
        or (heading and len(links) >= 2))


def _venue_program_cards(url, soup):
    """An individual venue can publish its complete programme beside its street address."""
    if urlsplit(url).path in ('', '/'):
        return None
    headings = _content(soup).select('h2#whats-on.whats-on')
    if len(headings) != 1 or not COLLECTION_HEADING.fullmatch(headings[0].get_text(' ', strip=True)):
        return None
    programme = headings[0].find_next_sibling()
    if not programme or not programme.select_one('article.upcoming-week') or _single_page(url, soup):
        return None
    location = programme.find_next_sibling()
    if not location or location.get('id') != 'map':
        return None
    label = location.find('h2', recursive=False)
    if not label or not re.fullmatch(r"where it[’']s on", label.get_text(' ', strip=True), re.I):
        return None
    addresses = [block.get_text(' ', strip=True) for block in location.find_all('p', recursive=False)
                 if block.get_text(' ', strip=True)]
    if len(addresses) != 1:
        _fail('html_calendar_venue_address_unverified')
    venue, _, address = addresses[0].partition(',')
    if not venue.strip() or not address.strip():
        _fail('html_calendar_venue_address_unverified')
    cards = programme.find_all('article', recursive=False)
    if not cards or len(cards) != len(programme.find_all('article')):
        _fail('html_calendar_scope_unverified')
    details = {}
    for card in cards:
        titles = card.select('header.event-header h3.entry-title a[href]')
        times = card.select('.event-datetimes li')
        if 'upcoming-week' not in card.get('class', []) or len(titles) != 1 or len(times) != 1:
            _fail('html_calendar_detail_identity_conflict')
        anchor = titles[0]
        href = _public_url(anchor['href'], url)
        title = anchor.get_text(' ', strip=True)
        if not href or not title or not re.fullmatch(r'/event-detail/[^/]+/?', urlsplit(href).path):
            _fail('html_calendar_detail_identity_conflict')
        shown = ' '.join(times[0].get_text(' ', strip=True).split())
        try:
            stamp = datetime.strptime(shown, '%A %d/%m/%Y %I:%M %p')
        except ValueError:
            _fail('html_calendar_schedule_unverified')
        if shown.split(' ', 1)[0].casefold() != stamp.strftime('%A').casefold():
            _fail('html_calendar_schedule_unverified')
        evidence = {'title': title, 'date': stamp.date().isoformat(), 'clock': stamp.strftime('%H:%M'),
                    'venue_name': venue.strip(), 'address': address.strip()}
        if href in details and details[href] != evidence:
            _fail('html_calendar_detail_identity_conflict')
        details[href] = evidence
    return details


def supports_listing(url, body):
    """Read-only scope evidence; final acceptance still runs every detail."""
    from roomquest import morristown_imgoing
    if morristown_imgoing.supports_listing(url, body):
        return True
    from roomquest import yavapai_arts
    if yavapai_arts.supports_listing(url, body):
        return True
    from roomquest import camino_eventbrite
    if camino_eventbrite.supports_listing(url, body):
        return True
    try:
        rss_details = event_rss.manifest(url, body)
    except ValueError:
        return False
    if rss_details is not None:
        return len(rss_details) >= 2
    from roomquest import forestry_england
    if forestry_england.owns_url(url):
        return forestry_england.supports_listing(url, body)
    from roomquest import registered_event_search
    if registered_event_search.supports_listing(url, body):
        return True
    try:
        if _public_url(url, url) != url:
            return False
        soup = _html(body)
        return bool(_venue_program_cards(url, soup)) or _listing_shape(url, soup, _links(url, soup))
    except (ValueError, TypeError, KeyError, RecursionError):
        return False


def _page_in_scope(target, collection_url):
    """A published next link may change only an ordinary page selector."""
    if not target:
        return False
    base, page = urlsplit(collection_url), urlsplit(target)
    if (base.scheme, base.netloc) != (page.scheme, page.netloc):
        return False
    base_path = base.path.rstrip('/') or '/'
    page_path = page.path.rstrip('/') or '/'
    base_query = parse_qsl(base.query, keep_blank_values=True)
    page_query = parse_qsl(page.query, keep_blank_values=True)
    if page_path == base_path:
        keys = {'page', 'paged'}
        selectors = [(key, value) for key, value in page_query if key in keys]
        return (len(selectors) == 1 and re.fullmatch(r'[1-9][0-9]{0,4}', selectors[0][1]) is not None
                and Counter((k, v) for k, v in page_query if k not in keys)
                == Counter((k, v) for k, v in base_query if k not in keys))
    return (base_path.rsplit('/', 1)[-1].lower() in CALENDAR_NAMES
            and re.fullmatch(re.escape(base_path) + r'/page/[1-9][0-9]{0,4}', page_path) is not None
            and Counter(page_query) == Counter(base_query))


def _loadomatic_pagination(soup, url, collection_url, previous_pages):
    """Read one exact server-rendered LoadOMatic page contract.

    Ten4/Craft listings publish their current canonical URL and finite page
    count in the page itself.  The browser library then requests the ordinary
    ``page`` selector.  Accept only that unfiltered, same-origin declaration;
    any missing, conflicting, filtered or over-budget configuration retains the
    existing pagination review hold.
    """
    roots = soup.select('.loadomatic')
    if not roots:
        return None
    if len(roots) != 1:
        _fail('html_calendar_pagination_ambiguous')
    # Ten4 emits the listing wrapper and its pager as siblings under <main>.
    # Bind the contract by requiring one wrapper, one pager container and one
    # direct trigger across the complete server-rendered page.
    element_containers = soup.select('.loadomatic__elements')
    triggers = soup.select('.loadomatic__elements > button.loadomatic__trigger')
    if (len(triggers) != 1
            or len(element_containers) != 1
            or not PAGINATION_LABEL.fullmatch(triggers[0].get_text(' ', strip=True))):
        _fail('html_calendar_pagination_needed')
    pattern = re.compile(
        r'\b[A-Za-z_$][\w$]*[.]buildLoadOMatic\(\s*\{\s*'
        r"loadUrl\s*:\s*'([^']+)'\s*,\s*"
        r'currentPage\s*:\s*([1-9][0-9]{0,4})\s*,\s*'
        r'totalPages\s*:\s*([1-9][0-9]{0,4})\s*,\s*'
        r"extraQuery\s*:\s*''\s*\}\s*,\s*false\s*\)\s*;?",
        re.S)
    configs = []
    for script in soup.select('script'):
        configs.extend(pattern.findall(script.string or ''))
    if len(configs) != 1 or not collection_url:
        _fail('html_calendar_pagination_needed')
    declared_url, current_raw, total_raw = configs[0]
    current, total = int(current_raw), int(total_raw)
    if total > MAX_LISTING_PAGES or current > total or current != len(previous_pages) + 1:
        _fail('html_calendar_pagination_needed')
    declared = _public_url(declared_url, url)
    if not declared or _url_key(declared) != _url_key(url):
        _fail('html_calendar_pagination_scope_conflict')
    base = urlsplit(collection_url)
    base_query = parse_qsl(base.query, keep_blank_values=True)
    if any(key in {'page', 'paged'} for key, _ in base_query):
        _fail('html_calendar_pagination_scope_conflict')

    def page_url(number):
        if number == 1:
            return collection_url
        query = urlencode([*base_query, ('page', str(number))])
        return urlunsplit((base.scheme, base.netloc, base.path, query, ''))

    expected = page_url(current)
    if _url_key(expected) != _url_key(url):
        _fail('html_calendar_pagination_scope_conflict')
    required = {_url_key(page_url(number)) for number in range(2, total + 1)}
    return (page_url(current + 1) if current < total else None), required


def _hnm_ajax_pagination(soup, url, collection_url, previous_pages):
    """Read the HNM theme's declared, unfiltered WordPress AJAX pager.

    The theme publishes its same-origin AJAX endpoint in an inline JSON object
    and a single numbered Load More control. Subsequent responses use the same
    exact endpoint and either declare the next sequential page or omit the
    pager to prove the terminal page. No hostname or publisher is privileged.
    """
    triggers = soup.select('.paginate > a.btn-load[data-container][data-next-page]')
    if not triggers:
        return None
    if len(triggers) != 1 or not collection_url:
        _fail('html_calendar_pagination_ambiguous')
    trigger = triggers[0]
    if (trigger.get('href') not in ('', None)
            or not PAGINATION_LABEL.fullmatch(trigger.get_text(' ', strip=True))):
        _fail('html_calendar_pagination_needed')
    container = trigger.get('data-container', '')
    if (not re.fullmatch(r'[A-Za-z][\w-]{0,80}', container)
            or len(soup.select('.' + container)) != 1):
        _fail('html_calendar_pagination_needed')
    try:
        declared_next = int(trigger['data-next-page'])
    except (TypeError, ValueError):
        _fail('html_calendar_pagination_needed')
    if declared_next < 2 or declared_next > MAX_LISTING_PAGES:
        _fail('html_calendar_pagination_needed')

    collection = urlsplit(collection_url)
    current = urlsplit(url)
    if (collection.scheme, collection.netloc) != (current.scheme, current.netloc) \
            or collection.query or collection.fragment:
        _fail('html_calendar_pagination_scope_conflict')
    endpoint = urlunsplit((collection.scheme, collection.netloc,
                           '/wp-admin/admin-ajax.php', '', ''))
    if _url_key(url) == _url_key(collection_url):
        configs = []
        pattern = re.compile(r'\bvar\s+HNM\s*=\s*', re.I)
        for script in soup.select('script:not([src])'):
            raw = script.string or ''
            match = pattern.search(raw)
            if match:
                try:
                    configs.append(json.JSONDecoder().raw_decode(raw[match.end():])[0])
                except (ValueError, TypeError):
                    _fail('html_calendar_pagination_needed')
        theme_scripts = []
        for script in soup.select('script[src]'):
            target = _public_url(script.get('src'), url)
            if target and urlsplit(target).path.endswith(
                    '/wp-content/themes/horniman-theme/assets/js/main.min.js'):
                theme_scripts.append(target)
        if (len(configs) != 1 or not isinstance(configs[0], dict)
                or len(theme_scripts) != 1
                or configs[0].get('ajaxurl') != endpoint
                or configs[0].get('baseurl') != urlunsplit(
                    (collection.scheme, collection.netloc, '', '', ''))
                or declared_next != 2 or previous_pages):
            _fail('html_calendar_pagination_needed')
    else:
        query = parse_qsl(current.query, keep_blank_values=True)
        if (current.path != '/wp-admin/admin-ajax.php'
                or query != [('action', 'getEvents'),
                             ('page', str(len(previous_pages) + 1))]
                or declared_next != len(previous_pages) + 2):
            _fail('html_calendar_pagination_scope_conflict')
    next_url = endpoint + '?' + urlencode(
        [('action', 'getEvents'), ('page', str(declared_next))])
    return next_url, {_url_key(next_url)}, trigger


def _pagination(soup, url, *, collection_url=None, previous_pages=()):
    from roomquest import bibliocommons
    biblio = bibliocommons.pagination(soup, url, collection_url, previous_pages)
    if biblio is not None:
        return biblio
    root = _content(soup)
    # A FacetWP template with an otherwise empty client-side pager can be
    # certified complete only when its publisher preload says there is exactly
    # one page and its rendered card count equals the full declared total.
    if root.select_one('#events-feed .facetwp-pager'):
        configs = []
        for script in soup.select('script'):
            raw = script.string or ''
            match = re.search(r'\b(?:window[.])?FWP_JSON\s*=\s*', raw)
            if match:
                try:
                    configs.append(json.JSONDecoder().raw_decode(raw[match.end():])[0])
                except (ValueError, TypeError):
                    _fail('html_calendar_pagination_needed')
        if len(configs) != 1 or not isinstance(configs[0], dict):
            _fail('html_calendar_pagination_needed')
        pager = configs[0].get('preload_data', {}).get('settings', {}).get('pager', {})
        visible = len(root.select('#events-feed .facetwp-template[data-name="events"] .excerpt-box'))
        if (not isinstance(pager, dict) or pager.get('page') != 1
                or pager.get('total_pages') != 1
                or type(pager.get('total_rows')) is not int
                or pager['total_rows'] != visible or not visible):
            _fail('html_calendar_pagination_needed')
    # FacetWP renders these controls client-side. A captured Swallow Hill page
    # had empty pager divs while its preload declared 45 rows over 5 pages; lack
    # of visible buttons does not make the initial 9 a complete calendar.
    if root.select_one('.facetwp-facet[data-type="pager"],.facetwp-type-pager'):
        _fail('html_calendar_pagination_needed')
    previous = {_url_key(page) for page in previous_pages}
    forward = {}
    required = set()
    loadomatic = _loadomatic_pagination(soup, url, collection_url, previous_pages)
    if loadomatic is not None:
        next_page, declared_pages = loadomatic
        required.update(declared_pages)
        if next_page:
            forward[_url_key(next_page)] = next_page
    hnm_ajax = _hnm_ajax_pagination(soup, url, collection_url, previous_pages)
    if hnm_ajax is not None:
        next_page, declared_pages, _ = hnm_ajax
        required.update(declared_pages)
        forward[_url_key(next_page)] = next_page
    for node in soup.select('a[rel],link[rel]'):
        rel = node.get('rel') or []
        if isinstance(rel, str):
            rel = rel.split()
        relations = {value.lower() for value in rel}
        if not {'next', 'prev'}.intersection(relations) or not node.get('href'):
            continue
        target = _public_url(node['href'], url)
        if 'prev' in relations:
            if not target or _url_key(target) not in previous:
                _fail('html_calendar_pagination_needed')
        if 'next' in relations:
            if not collection_url:
                _fail('html_calendar_pagination_needed')
            if target and _url_key(target) in previous | {_url_key(url)}:
                _fail('html_calendar_pagination_cycle')
            if not _page_in_scope(target, collection_url):
                _fail('html_calendar_pagination_scope_conflict')
            forward.setdefault(_url_key(target), target)
    if len(forward) > 1:
        _fail('html_calendar_pagination_ambiguous')
    # Only a real numbered pagination navigation with exactly one declared
    # current page can identify a next-page URL without rel=next.
    for pager in root.select('nav.pagination,nav[aria-label*="pagination" i]'):
        active = pager.select('[aria-current="page"]')
        if not active:
            # An unlinked numbered span within a genuine numbered pager may
            # identify the current page, unlike a random nav number.
            active = [node for node in pager.select('.pagination > li > span')
                      if node.get_text(' ', strip=True).isdigit()]
        if len(active) != 1 or not active[0].get_text(' ', strip=True).isdigit():
            continue
        current_number = int(active[0].get_text(' ', strip=True))
        if current_number != len(previous_pages) + 1:
            _fail('html_calendar_pagination_scope_conflict')
        next_links = []
        for node in pager.select('a[href]'):
            label = node.get_text(' ', strip=True)
            if label.isdigit() and int(label) == current_number + 1:
                target = _public_url(node['href'], url)
                if not target or not collection_url or not _page_in_scope(target, collection_url):
                    _fail('html_calendar_pagination_scope_conflict')
                next_links.append(target)
        if len(set(next_links)) > 1:
            _fail('html_calendar_pagination_ambiguous')
        if next_links:
            forward.setdefault(_url_key(next_links[0]), next_links[0])
    if len(forward) > 1:
        _fail('html_calendar_pagination_ambiguous')
    for node in root.select('a[href],button,[role="button"]'):
        label = node.get('aria-label') or node.get_text(' ', strip=True)
        classes = ' '.join(node.get('class') or [])
        marker = classes + ' ' + str(node.get('id') or '')
        target = _public_url(node.get('href'), url)
        supported = bool(target and _url_key(target) in forward)
        disabled = node.has_attr('disabled') or node.get('aria-disabled') == 'true'
        dynamic_more = (re.search(r'load[-_]?more|show[-_]?more', marker, re.I)
                        or node.has_attr('data-offset') and PAGINATION_LABEL.fullmatch(label.strip()))
        if loadomatic is not None and node.name == 'button':
            if 'loadomatic__trigger' in (node.get('class') or []):
                continue
            if ('pagination__button' in (node.get('class') or [])
                    and node.find_parent('ul', class_='pagination')):
                target = _public_url(node.get('data-url'), url)
                if not target or _url_key(target) not in previous:
                    _fail('html_calendar_pagination_needed')
                continue
        if hnm_ajax is not None and node is hnm_ajax[2]:
            continue
        # Carbonhouse initially disables its offset-backed Load More button
        # while JavaScript initializes. Disabled does not prove the final page.
        if dynamic_more and (disabled or not supported):
            _fail('html_calendar_pagination_needed')
        if disabled:
            continue
        pagination = any(re.search(r'\b(?:pagination|pager)\b', ' '.join(parent.get('class') or []), re.I)
                         for parent in node.parents if getattr(parent, 'attrs', None))
        if (PAGINATION_LABEL.fullmatch(label.strip()) and (not _navigation(node, root) or pagination)
                or re.search(r'(?:load[-_]?more|show[-_]?more)', classes, re.I)):
            if not supported:
                _fail('html_calendar_pagination_needed')
        if pagination and node.get('aria-current') != 'page':
            if not node.get('href') or not target:
                _fail('html_calendar_pagination_needed')
            # Treat /events?page=1 as the publisher's already visited
            # canonical /events root, preserving all original query selectors.
            first_page = urlsplit(collection_url or '')
            candidate_page = urlsplit(target)
            if (collection_url and _url_key(collection_url) in previous
                    and candidate_page.scheme == first_page.scheme
                    and candidate_page.netloc == first_page.netloc
                    and candidate_page.path.rstrip('/') == first_page.path.rstrip('/')
                    and Counter((k, v) for k, v in parse_qsl(candidate_page.query)
                                if k != 'page') == Counter(parse_qsl(first_page.query))
                    and [v for k, v in parse_qsl(candidate_page.query) if k == 'page'] == ['1']):
                continue
            if _url_key(target) not in previous | {_url_key(url)}:
                if not collection_url or not _page_in_scope(target, collection_url):
                    _fail('html_calendar_pagination_needed')
                required.add(_url_key(target))
    return next(iter(forward.values()), None), required


def _rockhouse_archive(url, soup):
    """Recognize the complete, unfiltered Rockhouse archive List widget.

    Reviewed public frontend dependencies on 2026-11-22 use `rhp_paged` for
    this widget; search-suggestion pagination and WordPress SEO head links are
    separate. The captured native archive is fully rendered, with explicit
    month/year groups and no widget pager/loader. Ignore document-level SEO
    pagination only while every part of this narrow platform contract holds.
    """
    if not soup.select_one('#isEventsArchivePage,#rhp-events-pg-template,.generalView .rhpSingleEvent'):
        return None

    def invalid():
        _fail('html_calendar_rockhouse_scope_unverified')

    parsed = urlsplit(url)
    flags = soup.select('input#isEventsArchivePage')
    widgets = soup.select('#rhp-events-pg-template')
    canonical = soup.select('link[rel="canonical"]')
    if (parsed.path.rstrip('/') != '/events' or parsed.query
            or len(flags) != 1 or flags[0].get('value', '').casefold() != 'true'
            or len(widgets) != 1 or len(canonical) != 1
            or not (target := _public_url(canonical[0].get('href'), url))
            or _url_key(target) != _url_key(url)):
        invalid()
    widget = widgets[0]
    views = widget.select('.generalView')
    if len(views) != 1:
        invalid()
    for selector in ('.eventDesktopView', '.eventMobileView'):
        values = widget.select(selector)
        if len(values) != 1 or values[0].get('value', '').casefold() != 'list':
            invalid()
    filters = widget.select('.filterValInput,#rhpSearchText,#rhp_bar_rhp_gen,#rhp_bar_rhp_month,'
                            '#rhp_bar_rhp_venue,#rhp_bar_rhp_performer,#rhp-bar-just-announced,'
                            '#rhp-bar-feature')
    if not filters or any(node.get('value') not in ('', '0') for node in filters):
        invalid()
    search = widget.select('#rhp_bar_search_box')
    if len(search) != 1 or search[0].get('value', ''):
        invalid()
    if widget.select_one('[name="rhp_paged"],#rhp_paged'):
        _fail('html_calendar_pagination_needed')
    # Default checkbox attributes are cleared by the reviewed frontend before
    # applying query filters; the hidden values and empty URL query own scope.
    for node in widget.select('a[href]'):
        if any(key == 'rhp_paged' for key, _ in parse_qsl(urlsplit(node['href']).query)):
            _fail('html_calendar_pagination_needed')
    for node in widget.find_all(True):
        marker = ' '.join(node.get('class') or []) + ' ' + str(node.get('id') or '')
        if re.search(r'pagination|pager|load[-_]?more|infinite', marker, re.I):
            _fail('html_calendar_pagination_needed')

    from roomquest.mapsee_adapter import plain
    current_month = None
    links = {}
    cards = []
    for node in views[0].children:
        if not getattr(node, 'name', None):
            continue
        classes = node.get('class') or []
        if 'rhp-events-list-separator-month' in classes:
            try:
                current_month = datetime.strptime(plain(node.get_text(' ', strip=True)), '%B %Y')
            except ValueError:
                invalid()
        elif 'rhpSingleEvent' in classes:
            cards.append(node)
            titles = node.select('a#eventTitle[href]')
            dates = node.select('.singleEventDate')
            if current_month is None or len(titles) != 1 or len(dates) != 1:
                invalid()
            link = _public_url(titles[0]['href'], url)
            if not link or not _is_detail(link):
                invalid()
            label = plain(dates[0].get_text(' ', strip=True))
            try:
                day = datetime.strptime(label + ' ' + str(current_month.year), '%a, %b %d %Y')
                if (day.month != current_month.month
                        or day.strftime('%a').casefold() != label.split(',')[0].casefold()):
                    invalid()
            except ValueError:
                invalid()
            identity = _url_key(link)
            facts = (plain(titles[0].get_text(' ', strip=True)), day.date())
            if identity in links and links[identity][1] != facts:
                invalid()
            links.setdefault(identity, (link, facts))
        else:
            invalid()
    if (not cards or len(cards) != len(views[0].select('.rhpSingleEvent'))
            or set(links) != {_url_key(link) for link in _links(url, widget)}):
        invalid()
    return widget, [value[0] for value in links.values()]


def _canonical(soup, url):
    canonicals = {_public_url(node.get('href'), url)
                  for node in soup.select('link[rel="canonical"]')}
    if canonicals and (None in canonicals or any(_url_key(value) != _url_key(url) for value in canonicals)):
        _fail('html_calendar_detail_identity_conflict')


def _without_events(value):
    if isinstance(value, dict):
        if _event(value):
            return None
        return {key: trimmed for key, child in value.items()
                if (trimmed := _without_events(child)) is not None}
    if isinstance(value, list):
        return [trimmed for child in value if (trimmed := _without_events(child)) is not None]
    return value


def _description(soup, original, row):
    """A reviewed Rockhouse event block can supply its missing native narrative.

    The Event's explicit offset remains the clock authority. Visible heading,
    calendar date, and Show time must independently agree before this precise
    event-body container can be used; site metadata/navigation is never a body.
    """
    value = original.get('description')
    if value is not None and (not isinstance(value, str) or value.strip()):
        return value, 'description'
    sections = soup.select('#RhpEventsSingle .singleEventDetails')
    if not sections:
        return value, 'description'
    if len(sections) != 1:
        _fail('html_calendar_description_ambiguous')
    section = sections[0]
    bodies = section.select('.singleEventDescription')
    if not bodies:
        return value, 'description'
    if len(bodies) != 1:
        _fail('html_calendar_description_ambiguous')
    # _canonical already checked URL agreement. Requiring a canonical as well
    # as exact Event URL prevents an unbound copy of a Rockhouse body elsewhere.
    if len(soup.select('link[rel="canonical"]')) != 1:
        _fail('html_calendar_description_identity_conflict')
    from roomquest.mapsee_adapter import plain
    from roomquest.rockhouse import DAY, SHOW, show_date
    headings = section.select('h1')
    days = section.select('.eventStDate')
    clocks = section.select('.eventDoorStartDate')
    if (len(headings) != 1 or len(days) != 1 or len(clocks) != 1
            or plain(headings[0].get_text(' ', strip=True)).casefold()
            != plain(row['title']).casefold()):
        _fail('html_calendar_description_identity_conflict')
    try:
        begins = datetime.fromisoformat(original['startDate'].replace('Z', '+00:00'))
        if begins.tzinfo is None or begins.utcoffset() is None:
            raise ValueError
        day_match = DAY.search(plain(days[0].get_text(' ', strip=True)))
        day = show_date(day_match, begins.date(), begins.date()) if day_match else None
        show = SHOW.search(plain(clocks[0].get_text(' ', strip=True)))
        if day is None or show is None:
            raise ValueError
        hour, minute, half = show.groups()
        if not 1 <= int(hour) <= 12:
            raise ValueError
        if (begins.hour, begins.minute, begins.second, begins.microsecond) != (
                int(hour) % 12 + (12 if half.casefold() == 'p' else 0), int(minute or 0), 0, 0):
            raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError):
        _fail('html_calendar_description_identity_conflict')
    body = str(bodies[0])
    if plain(bodies[0].get_text(' ', strip=True)).casefold() == plain(row['title']).casefold():
        return None, 'description'
    return body, 'rockhouse_event_description'



def _cambridge_featured_image(source, soup, url, title):
    """Use only an unambiguous same-event upload on the approved Eventin site.

    Other HTML publishers and pages keep their existing JSON-LD-only behavior.
    A missing image remains missing rather than selecting site chrome.
    """
    if (source.get('feed_url') != 'https://cambridgeppf.org/events-list/'
            or urlsplit(url).hostname != 'cambridgeppf.org'
            or not urlsplit(url).path.startswith('/etn/')):
        return None
    root = soup.find('main')
    if root is None:
        return None

    def words(value):
        return re.findall(r'[a-z0-9]+', (value or '').casefold())

    if not any(words(node.get_text(' ', strip=True)) == words(title)
               for node in root.select('h1')):
        return None
    meaningful = [term for term in words(title)
                  if len(term) >= 4 and term not in {'with', 'from', 'this', 'that'}]
    if len(meaningful) < 2:
        return None
    from roomquest.registered_native_content import image_candidate
    matches = set()
    for img in root.select('img[src]')[:35]:
        if img.find_parent(['aside', 'nav', 'footer', 'header']):
            continue
        candidate = _public_url(img.get('src', ''), url)
        if not candidate or '/wp-content/uploads/' not in urlsplit(candidate).path:
            continue
        if not image_candidate(candidate, url):
            continue
        filename = urlsplit(candidate).path.rsplit('/', 1)[-1].rsplit('.', 1)[0]
        parts = words(filename)
        if sum(any(a[:4] == b[:4] for b in parts if len(b) >= 4)
               for a in meaningful) < 2:
            continue
        matches.add(candidate)
    return next(iter(matches)) if len(matches) == 1 else None


def _detail(source, payload, url, *, listing_evidence=None):
    soup = _html(payload)
    # WordPress themes frequently publish precise custom fields but only a
    # generic WebPage graph. Read or explicitly exclude those structures
    # before the generic Event-identity fallbacks interpret unrelated graphs.
    from roomquest.wordpress_visible_event import read as wordpress_event
    wordpress_rows = wordpress_event(source, soup, url, listing=listing_evidence)
    # A selected programme/category alias may redirect to its canonical season
    # page. It emits nothing, so no event identity is accepted from that alias.
    if wordpress_rows == []:
        return []
    _canonical(soup, url)
    if wordpress_rows is not None:
        return wordpress_rows
    nodes = _document(payload)
    candidates = []
    references = []
    images = {}
    for node in nodes:
        if _event(node):
            link = _public_url(node.get('url') or node.get('@id'), url)
            if link and _url_key(link) == _url_key(url):
                candidates.append(node)
        elif node.get('@id') and len(node) > 1:
            clean = _without_events(node)
            references.append(clean)
            identity = node['@id']
            prior = images.get(identity)
            if prior is None or jsonld_adapter.definition_contains(node, prior):
                images[identity] = node
    # BiblioCommons publishes exact UTC indexes and branch timezone beside
    # its naive Event JSON-LD. Corroborate both before the generic clock path.
    from roomquest import bibliocommons
    biblio = bibliocommons.detail_candidates(soup, url, candidates)
    if biblio is not None:
        candidates = biblio
    # An explicit Event URL proves page identity but does not make a naive
    # publisher clock timezone-aware. Reuse the same independently displayed
    # schedule proof used for otherwise unidentified Events before the ordinary
    # JSON-LD parser rejects that clock. Exact offset timestamps stay on the
    # established path.
    if len(candidates) == 1 and biblio is None:
        from roomquest.registered_page_event import (
            LOCAL_STAMP, UTC_STAMP, candidates as page_candidates)
        raw = candidates[0].get('startDate')
        if isinstance(raw, str) and (LOCAL_STAMP.fullmatch(raw) or UTC_STAMP.fullmatch(raw)):
            repaired = page_candidates(nodes, soup, url, _event, _public_url, _url_key)
            if repaired is not None:
                candidates = repaired
    if not candidates:
        from roomquest.registered_page_event import multiple_candidates
        repaired = multiple_candidates(nodes, soup, url, _event, _public_url, _url_key)
        if repaired is not None:
            candidates = repaired
    if not candidates:
        from roomquest.registered_date_only_clock import date_only_event_with_clock
        completed = date_only_event_with_clock(nodes, soup, url, _event)
        if completed == []:
            return []  # Explicitly variable performance times; do not invent one.
        if completed:
            candidates.append(completed)
        elif any(_event(node) for node in nodes):
            from roomquest.registered_page_event import candidates as page_candidates
            matched = page_candidates(nodes, soup, url, _event, _public_url, _url_key)
            if matched is None:
                _fail('html_calendar_detail_identity_conflict')
            candidates.extend(matched)
        else:
            from roomquest.registered_venue_event_card import read as read_venue_card
            outcome = read_venue_card(source, soup, url)
            if outcome is not None:
                return outcome
            from roomquest.registered_event_microdata import parse_event_microdata
            try:
                return parse_event_microdata(source, soup, url)
            except ValueError as error:
                if str(error) != 'html_calendar_event_jsonld_missing':
                    raise
                # Reuse exact publisher-labeled Date/Time/Where facts when
                # neither JSON-LD nor Event microdata exists. Ambiguous
                # calendars still retain their original technical hold.
                from roomquest.registered_visible_event import read as visible_event
                outcome = visible_event(source, soup, url)
                if outcome is not None:
                    return outcome
                raise
    if len(candidates) > MAX_EVENTS:
        _fail('html_calendar_event_limit')

    def image_value(value):
        if isinstance(value, dict) and set(value) == {'@id'}:
            return images.get(value['@id'], value)
        if isinstance(value, list):
            return [image_value(item) for item in value[:5]]
        return value

    records = []
    for original in candidates:
        event = deepcopy(original)
        # Resolve page-local Event IDs against their actual fetched document.
        # Two /event/... pages commonly both publish the local ID '#event'.
        identity = event.get('@id') or event.get('url')
        if not isinstance(identity, str) or not identity:
            _fail('html_calendar_event_identity_missing')
        identity = urljoin(url, identity)
        if len(identity) > 180:
            _fail('html_calendar_event_identity_limit')
        event['@id'] = identity
        # Candidate matching already established exact identity apart from a
        # trailing slash/fragment. Bind the record to the document fetched so
        # its native-content evidence names that same actual publisher URL.
        event['url'] = url
        # Parse only this detail's matching Event, retaining local Place/Image
        # references. Sidebar recommendations are not part of this occurrence.
        for key, value in list(event.items()):
            if isinstance(value, (dict, list)):
                event[key] = _without_events(value)
        graph = json.dumps({'@graph': [event, *references]})
        rows = jsonld_adapter.parse(graph, url, retain_original=True)
        for row in rows:
            if _url_key(row['event_url']) != _url_key(url):
                _fail('html_calendar_detail_identity_conflict')
            from roomquest.reviewed_metro_venues import complete_address
            complete_address(row, source)
            from roomquest.registered_native_content import attach
            description_value, description_field = _description(soup, original, row)
            extra = ({'description_field': description_field}
                     if description_field != 'description' else {})
            primary_image = image_value(original.get('image'))
            from roomquest.registered_native_content import image_candidate
            if not image_candidate(primary_image, url):
                primary_image = _cambridge_featured_image(source, soup, url, row['title'])
            attach(row, source, description_value=description_value,
                   image_value=primary_image, evidence_url=url, **extra)
            records.append(row)
    return records


def compact_structured_detail(source, url, payload):
    """Keep oversized Events Manager detail receipts replay-equivalent.

    Never trim the listing or a speculative/visible schedule. Exact structured
    event identity, full venue evidence and the ordinary parser's entire output
    must survive the trim; otherwise retain the original capture unchanged.
    """
    if (url == source.get('feed_url') or not _is_detail(url)
            or len(payload) < 64_000
            or '/wp-content/plugins/events-manager/' not in payload):
        return payload
    try:
        from roomquest import registered_html_spektrix
        from roomquest.registered_publisher_venue import contact_link, CONTACT_LABELS, _key
        from roomquest.wordpress_visible_event import read as wordpress_event
        soup = _html(payload)
        if (not soup.select_one('script[id="events-manager-js-extra"]')
                or registered_html_spektrix.supports_listing(source['feed_url'], payload)
                or wordpress_event(source, soup, url) is not None
                or soup.select_one('.event-detail-box, header.entry-header .eventdates')):
            return payload
        # Only pages with their own explicit Event URL and offset-aware
        # schedule may dispense with the visible HTML. Do not derive dates.
        events = [node for node in _document(payload) if _event(node)
                  and (link := _public_url(node.get('url') or node.get('@id'), url))
                  and _url_key(link) == _url_key(url)]
        if not events or any(
                not isinstance(node.get('startDate'), str)
                or not re.search(r'(?:Z|[+-]\d{2}:\d{2})$', node['startDate'])
                for node in events):
            return payload
        before = _detail(source, payload, url)
        if not before or any(not row.get('venue_address') for row in before):
            return payload
        tags = soup.select('link[rel~="canonical"], meta[property], script[type="application/ld+json"]')
        contacts = [node for node in soup.select('a[href]')
                    if _key(node.get_text(' ', strip=True)) in CONTACT_LABELS]
        candidate = ('<html><head>' + ''.join(map(str, tags)) + '</head><body>'
                     + ''.join(map(str, contacts)) + '</body></html>')
        if (len(candidate) >= len(payload)
                or contact_link(_html(candidate), url) != contact_link(soup, url)
                or _detail(source, candidate, url) != before):
            return payload
        return candidate
    except (ValueError, TypeError, KeyError):
        # The already-validated original response is always the fallback.
        return payload


def _registered_url(source):
    from roomquest.registered_native_content import CAPABILITY as native_capability
    url = source.get('feed_url')
    if (not isinstance(url, str) or _public_url(url, url) != url
            or source.get('source_key') != source_key(url)
            or source.get('kind') != 'html' or source.get('platform_adapter') != 'html'
            or type(source.get(CAPABILITY)) is not int or source[CAPABILITY] != 1
            or type(source.get(native_capability)) is not int or source[native_capability] != 1):
        _fail('unregistered_html_calendar')

    return url


def _deadline_check(deadline_at):
    if deadline_at is not None and monotonic() >= deadline_at:
        _fail('collection_deadline')


def _detail_error(url, exc):
    reason = str(exc)
    print(json.dumps({'event': 'registered_html_calendar_detail_error', 'url': url,
                      'reason': reason if re.fullmatch(r'[a-z][a-z0-9_]{1,70}', reason)
                      else 'html_calendar_detail_invalid'}, sort_keys=True), flush=True)


def _merge_occurrences(records, detail_rows):
    for row in detail_rows:
        key = (row['id'], row['starts_at'])
        if key in records and records[key] != row:
            _fail('conflicting_event_occurrence')
        records[key] = row
        if len(records) > MAX_EVENTS:
            _fail('html_calendar_event_limit')


def _request_stream(source, url, *, deadline_at, page_limit, detail_limit, total_limit=None, previous_rss=()):
    """One parser and traversal for both ordinary and checkpointed collectors.

    Yield only the exact next publisher-evidenced URL/Accept pair. The caller
    supplies the successful response through send(); it owns guarded transport,
    leases, pacing and receipt persistence. Return records only at completion.
    """
    def check_deadline():
        _deadline_check(deadline_at)

    check_deadline()
    links = {}
    detail_evidence = {}
    pages = []
    inventories = set()
    required_pages = set()
    current = url
    contact_links = {}
    payload = yield (url, event_rss.accept(url, LISTING_ACCEPT))
    rss_details = event_rss.listings(url, payload)
    if previous_rss and rss_details is None:
        _fail('event_rss_prior_index_unverified')
    if rss_details is not None:
        from roomquest.preview_worker import MissingPublisherPage
        carried = event_rss_continuity.supplementary(rss_details, previous_rss)
        rss_details.update((target, []) for target in carried)
        if len(rss_details) > detail_limit:
            _fail('html_calendar_detail_limit')
        if total_limit is not None and len(rss_details) + 1 > total_limit:
            _fail('html_calendar_request_limit')
        records = {}
        for detail_url, categories in rss_details.items():
            check_deadline()
            try:
                body = yield (detail_url, 'text/html,application/ld+json')
            except MissingPublisherPage as exc:
                if detail_url not in carried or exc.url != detail_url or exc.status not in (404, 410):
                    raise
                continue
            check_deadline()
            try:
                rows = event_rss.parse_detail(source, body, detail_url, categories=categories,
                                              carried=detail_url in carried)
                _merge_occurrences(records, rows)
            except ValueError as exc:
                _detail_error(detail_url, exc)
                raise
        records = reviewed_rss_items.remove_duplicate_aliases(source, records)
        return sorted(records.values(), key=lambda row: (row['starts_at'], row['id']))

    # Retain only the first bounded listing response. Publisher calendars often
    # carry their own venue address in the shared header/footer even when they
    # do not expose a uniquely labelled Contact/Visit link. Binding still uses
    # the same strict single-address and exact venue-identity checks below.
    from roomquest import camino_eventbrite
    if camino_eventbrite.supports_listing(url, payload):
        return (yield from camino_eventbrite.stream(
            source, url, payload, deadline_at=deadline_at,
            detail_limit=detail_limit, total_limit=total_limit))
    from roomquest import morristown_imgoing
    if morristown_imgoing.supports_listing(url, payload):
        return (yield from morristown_imgoing.stream(
            source, url, payload, deadline_at=deadline_at,
            detail_limit=detail_limit, total_limit=total_limit))
    from roomquest import yavapai_arts
    if yavapai_arts.supports_listing(url, payload):
        return (yield from yavapai_arts.stream(
            source, url, payload, deadline_at=deadline_at,
            detail_limit=detail_limit, total_limit=total_limit))
    publisher_listing_payload = payload
    from roomquest import registered_event_search
    if registered_event_search.supports_listing(url, payload):
        return (yield from registered_event_search.stream(
            source, url, payload, deadline_at=deadline_at,
            detail_limit=detail_limit, total_limit=total_limit))
    # A custom Wix CMS list is often only the first "Load more" prefix.  The
    # specialist traversal requires the publisher's complete dynamic sitemap
    # and typed collection records, while remaining inside this same durable
    # fetch/checkpoint/staging path.
    from roomquest import wix_custom_collection
    if wix_custom_collection.supports_listing(url, payload):
        return (yield from wix_custom_collection.stream(
            source, url, payload, deadline_at=deadline_at))
    # A branded Spektrix API is followed only when this exact publisher page
    # advertises one same-organization v3 base.  It remains inside the shared
    # HTML checkpoint rather than creating a provider-specific queue/worker.
    from roomquest import registered_html_spektrix
    if registered_html_spektrix.supports_listing(url, payload):
        return (yield from registered_html_spektrix.stream(
            source, url, payload, deadline_at=deadline_at))
    while True:
        check_deadline()
        soup = _html(payload)
        from roomquest.registered_publisher_venue import contact_identity, contact_link
        for candidate in contact_link(soup, current):
            contact_links.setdefault(contact_identity(candidate), candidate)
        from roomquest.wordpress_visible_event import listing_evidence
        venue_cards = _venue_program_cards(current, soup)
        evidence_by_url = venue_cards if venue_cards is not None else listing_evidence(soup, current)
        for target, evidence in evidence_by_url.items():
            prior = detail_evidence.get(_url_key(target))
            if prior is not None and prior != evidence:
                _fail('html_calendar_detail_identity_conflict')
            detail_evidence[_url_key(target)] = evidence
        observed = list(venue_cards) if venue_cards is not None else _links(current, soup)
        if venue_cards is None and not _listing_shape(current, soup, observed, collection_url=url if pages else None):
            _fail('html_calendar_scope_unverified')
        archive = _rockhouse_archive(current, soup)
        navigation = soup
        if archive:
            navigation, observed = archive
        next_page, required = _pagination(navigation, current, collection_url=url, previous_pages=pages)
        inventory = frozenset(_url_key(link) for link in observed)
        if inventory in inventories:
            _fail('html_calendar_pagination_stalled')
        inventories.add(inventory)
        for link in observed:
            links.setdefault(_url_key(link), link)
        if len(links) > detail_limit:
            _fail('html_calendar_detail_limit')
        pages.append(current)
        if total_limit is not None and len(pages) + len(links) > total_limit:
            _fail('html_calendar_request_limit')
        visited = {_url_key(page) for page in pages}
        required_pages.update(required)
        if not next_page:
            if not required_pages.issubset(visited):
                _fail('html_calendar_pagination_needed')
            break
        if _url_key(next_page) in visited:
            _fail('html_calendar_pagination_cycle')
        if len(pages) >= page_limit:
            _fail('html_calendar_pagination_limit')
        check_deadline()
        if total_limit is not None and len(pages) + len(links) >= total_limit:
            _fail('html_calendar_request_limit')
        payload = yield (next_page, 'text/html,application/xhtml+xml')
        current = next_page
    records = {}
    for detail_url in links.values():
        check_deadline()
        body = yield (detail_url, 'text/html,application/ld+json')
        check_deadline()
        # Some publishers advertise their branded Spektrix v3 base only on
        # event details, beside the performance web components, rather than on
        # the calendar index.  The detail is already an exact publisher-
        # evidenced URL inside this traversal, so use the same guarded adapter
        # before the generic JSON-LD parser rejects the page.  The checkpoint
        # expands transport scope only after persisting and hashing this body.
        from roomquest import registered_html_spektrix
        if registered_html_spektrix.supports_listing(url, body):
            return (yield from registered_html_spektrix.stream(
                source, url, body, deadline_at=deadline_at))
        from roomquest.registered_publisher_venue import contact_identity, contact_link
        for candidate in contact_link(_html(body), detail_url):
            contact_links.setdefault(contact_identity(candidate), candidate)
        try:
            detail_rows = _detail(source, body, detail_url,
                                  listing_evidence=detail_evidence.get(_url_key(detail_url)))
        except ValueError as error:
            _detail_error(detail_url, error)
            raise
        _merge_occurrences(records, detail_rows)
        check_deadline()
    rows = sorted(records.values(), key=lambda row: (row['starts_at'], row['id']))
    if any(not str(row.get('venue_address') or '').strip() for row in rows):
        from roomquest.registered_publisher_venue import apply as publisher_venue
        completed = publisher_venue(rows, publisher_listing_payload, url)
        if completed is not None:
            rows = completed
    if any(not str(row.get('venue_address') or '').strip() for row in rows):
        if len(contact_links) != 1:
            return rows
        contact_url = next(iter(contact_links.values()))
        if total_limit is not None and len(pages) + len(links) + 1 > total_limit:
            _fail('html_calendar_request_limit')
        check_deadline()
        contact_body = yield (contact_url, 'text/html,application/xhtml+xml')
        check_deadline()
        completed = publisher_venue(rows, contact_body, contact_url)
        if completed is not None:
            rows = completed
    return rows



def resume_capture(source, captured_pages, *, deadline_at=None, previous_rss=()):
    """Replay a shared, already authenticated ordered fetch-only prefix once.

    Returns (stream, next_request, records). When next_request is not None,
    records is None; send the exact successful body to stream after the ordinary
    transport/receipt checks. StopIteration.value is the complete projection.
    At claim restore the shared checkpoint owner must first verify source,
    context, lease, expiry, CAS revision, response hashes and byte ceilings.
    This function performs no network, storage, staging or publication. Use
    the existing shared task/expanded-body bounds, not an independent queue.
    """
    from roomquest.feedzilla_pagination_checkpoint import MAX_TASKS
    from roomquest.national_feed_checkpoint import MAX_EXPANDED
    from roomquest import forestry_england

    url = _registered_url(source)
    # The reviewed Forestry path has a distinct collection contract.
    if forestry_england.owns_url(url):
        _fail('html_calendar_capture_unsupported')
    if not isinstance(captured_pages, list) or len(captured_pages) > MAX_TASKS:
        _fail('html_calendar_capture_invalid')
    size = 0
    for page in captured_pages:
        event_rss_continuity.page_response(page)
        body_size = len(page['body'].encode('utf-8'))
        size += body_size
        if body_size > MAX_HTML_BYTES or size > MAX_EXPANDED:
            _fail('html_calendar_capture_limit')
    stream = _request_stream(source, url, deadline_at=deadline_at,
                             page_limit=MAX_TASKS, detail_limit=MAX_TASKS, total_limit=MAX_TASKS, previous_rss=previous_rss)
    request = next(stream)
    for i, page in enumerate(captured_pages):
        _deadline_check(deadline_at)
        if page['url'] != request[0]:
            _fail('html_calendar_capture_order_conflict')
        try:
            request = event_rss_continuity.advance(stream, event_rss_continuity.page_response(page))
        except StopIteration as finished:
            if i + 1 != len(captured_pages):
                _fail('html_calendar_capture_order_conflict')
            return None, None, finished.value
    return stream, request, None


def collect(source, fetch, *, deadline_at=None, listing=None):
    """Complete one bounded registered listing; never return a partial prefix."""
    url = _registered_url(source)
    _deadline_check(deadline_at)
    payload = listing if listing is not None else fetch(url, event_rss.accept(url, LISTING_ACCEPT))
    from roomquest import forestry_england
    if forestry_england.owns_url(url):
        return forestry_england.collect(source, fetch, deadline_at=deadline_at, listing=payload)
    from roomquest.collection_window import collection_window
    from roomquest.preview_worker import MissingPublisherPage
    opening = collection_window().start.date()
    previous = event_rss_continuity.claimed_items(source, opening)
    targets = event_rss_continuity.capture_items(source, previous, opening)
    stream = _request_stream(source, url, deadline_at=deadline_at, previous_rss=targets,
                             page_limit=MAX_LISTING_PAGES,
                             detail_limit=MAX_DETAILS + len(reviewed_rss_items.discovery(source, opening)))
    request = next(stream)
    while True:
        try:
            request = event_rss_continuity.advance(stream, payload)
        except StopIteration as finished:
            return finished.value
        _deadline_check(deadline_at)
        try:
            payload = fetch(*request)
        except MissingPublisherPage as exc:
            if exc.url != request[0] or exc.url not in targets:
                raise
            payload = exc

