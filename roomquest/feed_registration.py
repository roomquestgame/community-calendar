"""Classify a publisher calendar using the same bounded transport as its collector."""
from html.parser import HTMLParser
import json
import re
from time import monotonic
from urllib.parse import parse_qs, urldefrag, urljoin, urlsplit

from icalendar import Calendar
from roomquest import event_rss, localist_registration, provider_registration, openactive, wildlife_trusts, failte_ireland
from roomquest.registration_formats import collection_evidence, document_kind, extraction_hold, probe, scoped_endpoint

from roomquest.preview_worker import PreviewError, fetch_publisher, public_source_url, supabase_rpc
from roomquest.publisher_pacing import capture_publisher_pacing
from roomquest.registration_auto_defer import auto_defer_nonactionable
from roomquest.wordpress_capabilities import publisher_linked_ical_subscription
from roomquest.calendar_subscription import POLICY_VERSION, is_calendar_subscription_url, validate_calendar_subscription

ACCEPT = 'text/calendar, application/json, application/xml, text/xml, text/html;q=0.8'
DENIALS = {'robots_denied', 'publisher_http_401', 'publisher_http_403'}
RETRYABLE = {'dns_unavailable', 'robots_unavailable', 'source_fetch_deadline', 'source_network_error',
             'publisher_pacing_deferred', 'publisher_rate_limited', 'publisher_http_408', 'publisher_http_429'}

# Reviewed publisher navigation, not a guess based on a shared domain suffix.
# Each destination must still occur in the submitted page and pass the normal
# robots-aware fetch, collection detection and independent endpoint registration.
PUBLISHER_CALENDAR_PAGES = {
    'https://www.algonquinarts.org/': 'https://www.algonquinarts.org/calendar.php',
    'https://www.boplex.com/our-venues/bojangles-coliseum': 'https://www.boplex.com/events',
    'https://www.boplex.com/our-venues/ovens-auditorium': 'https://www.boplex.com/events',
    'https://www.morgan.edu/': 'https://events.morgan.edu/',
    'https://mainejewishmuseum.org/': 'https://mainejewishmuseum.org/programs-and-events/',
    'https://residentculturebrewing.com/location/plaza-midwood/':
        'https://residentculturebrewing.com/events/?fwp_event_location=plaza-midwood',
}

STATE_THEATRE_SUBMITTED = 'https://statetheatreportland.com/events'
STATE_THEATRE_CALENDAR = 'https://statetheatreportland.com/calendar/'


def reviewed_stale_calendar_page(url, body):
    """Correct one reviewed stale plugin URL without guessing site paths."""
    if url != STATE_THEATRE_SUBMITTED:
        return None
    lowered = body.lower()
    if (re.search(r'<body[^>]+class=["\'][^"\']*\bpage-events\b', body, re.I)
            and 'wp-content/plugins/events-manager/' in lowered
            and re.search(r'>\s*no events\s*<', body, re.I)
            and 'statetheatreportland.com' in lowered):
        return STATE_THEATRE_CALENDAR
    return None


def is_tec_collection(url):
    parts = urlsplit(url)
    route = parse_qs(parts.query).get('rest_route', [''])[0]
    return parts.path.rstrip('/').endswith('/wp-json/tribe/events/v1/events') or route.rstrip('/') == '/tribe/events/v1/events'


def is_event_export(url):
    parts = urlsplit(url)
    keys = {key.lower() for key in parse_qs(parts.query)}
    return bool({'eventid', 'event_id', 'eid', 'tribe_event_id'} & keys or
                re.search(r'/(?:event|events/(?:event|detail)|wp-json/tribe/events/v1/events)/[^/]+', parts.path, re.I)
                or ('ical' in keys and re.search(r'/events/[1-9][0-9]{2,}/?$', parts.path, re.I)))

def _wrapped_ical_subscription(page_url, wrapper):
    """Decode a publisher-linked Google Calendar subscription, not an event.

    Google Calendar's public subscribe URL contains the publisher's original
    webcal:// URL in the cid query parameter. It is *not* the feed itself.
    Only an exact single value hosted by the current publisher may be used.
    Existing robots/SSRF/collection checks still apply to the recovered URL.
    """
    try:
        parts = urlsplit(wrapper)
        if parts.hostname not in ('calendar.google.com', 'www.google.com') or parts.path != '/calendar/render':
            return None
        values = parse_qs(parts.query).get('cid', [])
        if len(values) != 1:
            return None
        raw = values[0]
        if not raw.lower().startswith('webcal://') or len(raw) > 1000:
            return None
        candidate = 'https://' + raw[len('webcal://'):]
        parsed = urlsplit(candidate)
        if (parsed.hostname != urlsplit(page_url).hostname or parsed.username or parsed.password
                or not public_source_url(candidate) or is_event_export(candidate)):
            return None
        return candidate
    except ValueError:
        return None


class CalendarLinks(HTMLParser):
    def __init__(self, url):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.links = {}
        self.wrapped_links = {}
        self.calendar_pages = set()
        self.publisher_calendar_pages = set()
        self.growthzone_details = set()

    def handle_starttag(self, tag, attributes):
        if tag not in ('link', 'a', 'input', 'iframe'):
            return
        attrs = dict(attributes)
        if tag == 'iframe':
            from roomquest.linked_google_calendar import subscriptions
            raw = attrs.get('src') or ''
            # Only a real embedded calendar, never a single-event link or
            # arbitrary script text. Existing selector/ambiguity checks apply.
            try:
                embedded_calendar = urlsplit(raw).path == '/calendar/embed'
            except ValueError:
                embedded_calendar = False
            if embedded_calendar:
                for target in subscriptions(raw):
                    self.wrapped_links[target] = 'ical'
            return
        raw = (attrs.get('href') if tag != 'input' else attrs.get('value')) or ''
        if not raw:
            return
        webcal = raw.lower().startswith('webcal://')
        raw = 'https://' + raw[9:] if webcal else raw
        url = urldefrag(urljoin(self.url, raw)).url
        if not public_source_url(url) or url == self.url or is_event_export(url):
            return
        parts = urlsplit(url)
        if tag == 'a':
            subscription = _wrapped_ical_subscription(self.url, url)
            if subscription:
                self.wrapped_links[subscription] = 'ical'
        if (tag == 'a' and parts.hostname == urlsplit(self.url).hostname
                and not parts.query and re.fullmatch(
                    r'/events/details/[a-z0-9][a-z0-9-]*-[1-9][0-9]*', parts.path, re.I)):
            self.growthzone_details.add(url)
        query = parse_qs(parts.query)
        if tag == 'a' and PUBLISHER_CALENDAR_PAGES.get(self.url) == url:
            self.publisher_calendar_pages.add(url)
        if (tag == 'a' and parts.hostname == urlsplit(self.url).hostname and not parts.query
                and parts.path.rstrip('/').rsplit('/', 1)[-1].lower() in
                ('events', 'calendar', 'events-calendar', 'event-calendar', 'upcoming-events', 'calendar.aspx')):
            self.calendar_pages.add(url)
        if is_tec_collection(url):
            self.links[url] = 'wordpress'
        elif (webcal or attrs.get('type') == 'text/calendar' or parts.path.lower().endswith('.ics')
              or is_calendar_subscription_url(url)
              or query.get('ical') == ['1']
              or publisher_linked_ical_subscription(url)
              or (parts.path.lower().endswith('/icalendar.aspx')
              and query.get('feed') == ['calendar']) or parts.path.lower().endswith('/ical_subscribe.php')):
            self.links[url] = 'ical'


def growthzone_calendar_candidate(url, body):
    """Evidence-gated, same-host native endpoint candidate; never a verified feed.

    The public Events Calendar must actually link at least two separate
    GrowthZone-style details. Its canonical unfiltered /events page alone can
    suggest /api/events; the caller must fetch and validate XML, permissions,
    source-specific timezone and the full provider collection before admitting it.
    """
    parts = urlsplit(url)
    if (parts.path.rstrip('/').lower() != '/events' or parts.query or parts.fragment
            or not re.search(r'\bEvents Calendar\b', body, re.I)):
        return None
    parser = CalendarLinks(url)
    parser.feed(body)
    if len(parser.growthzone_details) < 2:
        return None
    return urljoin(url, '/api/events')


def review(reason, collector=None):
    return {'p_outcome': 'review', 'p_reason': reason, 'p_type': collector}


def classify(url, payload, hint=None, endpoint_only=False, venue_website=False):
    # Some calendars publish their whole feed at /event/rss/. The manifest
    # proves collection scope; the existing detail traversal proves the events.
    try:
        rss_details = event_rss.manifest(url, payload)
    except ValueError as exc:
        return extraction_hold('html', exc)
    if rss_details is not None:
        if len(rss_details) < 2:
            return review('collection_scope_unverified', 'html')
        return review('event_rss_detail_check_required', 'html')
    if is_event_export(url) or re.search(r'/api/2/events/[^/]+', urlsplit(url).path):
        return review('single_event_page')
    body = payload.lstrip('\ufeff \t\r\n')
    if body.upper().startswith('BEGIN:VCALENDAR'):
        try:
            calendar = Calendar.from_ical(body)
            if (calendar.name != 'VCALENDAR' or str(calendar.get('VERSION')) != '2.0'
                    or not body.rstrip().upper().endswith('END:VCALENDAR')):
                return review('invalid_ical', 'ical')
        except (ValueError, KeyError, TypeError, IndexError):
            return review('invalid_ical', 'ical')
        if str(calendar.get('METHOD', '')).upper() in {'REQUEST', 'REPLY', 'CANCEL', 'COUNTER', 'DECLINECOUNTER'}:
            return review('single_event_page', 'ical')
        return {'p_outcome': 'verified', 'p_endpoint': url, 'p_type': 'ical'}
    if localist_registration.is_api(url):
        try:
            canonical = localist_registration.endpoint(url)
            envelope = json.loads(body)
        except ValueError as exc:
            return review('localist_filter_unverified' if str(exc) == 'localist_filter_unverified' else 'invalid_localist_collection', 'localist')
        if not isinstance(envelope, dict) or not isinstance(envelope.get('page'), dict) or not isinstance(envelope.get('events'), list):
            return review('invalid_localist_collection', 'localist')
        return {'p_outcome': 'verified' if canonical == url else 'discovered', 'p_type':'localist', 'p_endpoint':canonical}
    if body.startswith(('{', '[')):
        try:
            obj = json.loads(body)
        except (ValueError, RecursionError):
            return review('invalid_json')
        if is_tec_collection(url) and isinstance(obj, dict) and isinstance(obj.get('events'), list):
            events = obj['events']
            if events:
                valid = all(isinstance(event, dict) and event.get('id') and event.get('title')
                            and (event.get('start_date') or event.get('utc_start_date')) for event in events)
            else:
                valid = type(obj.get('total')) is int and obj['total'] == 0
            if valid:
                return {'p_outcome': 'verified', 'p_endpoint': url, 'p_type': 'wordpress'}
            return review('invalid_wordpress_calendar', 'wordpress')
        return collection_evidence(url, body, obj) or review('unrecognized_json')
    if not body.startswith('<'):
        return review('no_reusable_calendar')
    if document_kind(body) == 'xml':
        return review('xml_adapter_needed')
    # A directly submitted Spektrix client landing URL already carries the
    # provider and exact client slug. Preserve that deterministic identity
    # instead of downgrading the source to generic HTML. This is recognition
    # only; normal access, registration and collection safeguards remain.
    from roomquest.spektrix_discovery import submitted_website
    spektrix = submitted_website(url)
    if spektrix:
        return {
            'p_outcome': 'discovered',
            'p_endpoint': spektrix['api_base'] + '/events',
            'p_type': 'spektrix',
        }
    # Tockify publishes the calendar identity in its standard embed and a
    # public publisher-wide ICS subscription. Discover that canonical feed;
    # the ordinary ICS verifier still fetches and validates it before source
    # creation, so an embed marker alone never registers a source.
    from roomquest.tockify_provider import subscription as tockify_subscription
    tockify = tockify_subscription(body)
    if tockify:
        return {'p_outcome': 'discovered', 'p_endpoint': tockify, 'p_type': 'ical'}
    # VenuePilot's standard embed publishes its exact account identity and
    # read-only GraphQL server. The provider collector independently verifies
    # and reads that collection before registration succeeds.
    from roomquest.venuepilot_provider import subscription as venuepilot_subscription
    venuepilot = venuepilot_subscription(body)
    if venuepilot:
        return {'p_outcome': 'discovered', 'p_endpoint': venuepilot, 'p_type': 'venuepilot'}
    parser = CalendarLinks(url)
    parser.feed(body)
    if not endpoint_only:
        from roomquest.livewhale_subscription import subscription as livewhale_subscription
        livewhale = livewhale_subscription(url, body)
        if livewhale:
            return {'p_outcome': 'discovered', 'p_endpoint': livewhale, 'p_type': 'ical'}
    stale_destination = reviewed_stale_calendar_page(url, body)
    if not endpoint_only and stale_destination:
        return {'calendar_page': stale_destination}
    # A provider's homepage can contain SEO event summaries as well as its
    # actual calendar link. Prefer the latter and run the same native collector
    # at the destination; never register the homepage summary as the feed.
    if not endpoint_only:
        from roomquest import tickera_provider, ticketweb_event_discovery
        for adapter, module in (('event_discovery', ticketweb_event_discovery),
                                ('tickera', tickera_provider)):
            destination = module.calendar_destination(url, body)
            if destination:
                # Discovery creates an endpoint receipt, not an approved source.
                # Verify its native collection on that receipt's ordinary claim,
                # rather than spending both request budgets in this attempt.
                return {'p_outcome': 'discovered', 'p_type': adapter,
                        'p_endpoint': destination}
    evidence = collection_evidence(url, body)
    if evidence and (evidence['p_outcome'] == 'verified' or (not endpoint_only and evidence['p_outcome'] == 'discovered') or evidence.get('p_reason') in ('single_event_page','localist_filter_unverified')):
        return evidence
    if endpoint_only:
        return evidence if evidence and evidence['p_outcome'] == 'review' else review('no_reusable_calendar')
    from roomquest.libcal_registration import subscription
    libcal = subscription(url, body)
    if libcal:
        parser.links[libcal] = 'ical'
    from roomquest.sugar_calendar_subscription import subscription as sugar_subscription
    sugar = sugar_subscription(url, body)
    if sugar:
        parser.links[sugar] = 'ical'
    # A monthly/weekly/daily calendar export is not evidence of a complete
    # recurring source. Never silently choose it over a publisher-wide feed.
    # For example, a TEC /events/month/?ical=1 export can contain only past
    # records from one displayed month, even while its page shows many events.
    period_links = {target for target, kind in parser.links.items()
                    if kind == 'ical' and re.search(
                        r'/(?:month|week|day)(?:/|$)', urlsplit(target).path, re.I)}
    links = {target: kind for target, kind in parser.links.items()
             if target not in period_links and scoped_endpoint(url, target)}
    if not links and period_links:
        return review('calendar_period_scope_unverified', 'ical')
    # Prefer a first-party subscription when one is explicitly present. Google
    # Calendar links are merely subscription wrappers; never create two source
    # identities for equivalent direct and wrapped calendar choices.
    if not links:
        links = {target: kind for target, kind in parser.wrapped_links.items()
                 if scoped_endpoint(url, target)}
    if (parser.links or parser.wrapped_links) and not links:
        return evidence or review('calendar_filter_unverified', 'html')
    if len(links) > 1 and hint:
        preferred = {url: kind for url, kind in links.items() if kind == hint}
        if preferred:
            links = preferred
    if not links and len(parser.publisher_calendar_pages) == 1:
        return {'calendar_page': next(iter(parser.publisher_calendar_pages))}
    # A publisher's unfiltered /upcoming-events landing page can explicitly
    # link its one full /events index. The target is fetched and independently
    # checked; never broaden a query-filtered or venue-scoped calendar.
    if (not links and not urlsplit(url).query
            and urlsplit(url).path.rstrip('/') == '/upcoming-events'
            and len(parser.calendar_pages) == 1
            and urlsplit(next(iter(parser.calendar_pages))).path.rstrip('/') == '/events'
            and scoped_endpoint(url, next(iter(parser.calendar_pages)))):
        return {'calendar_page': next(iter(parser.calendar_pages))}
    if (not links and venue_website and urlsplit(url).path in ('', '/')
            and len(parser.calendar_pages) == 1
            and scoped_endpoint(url, next(iter(parser.calendar_pages)))):
        return {'calendar_page': next(iter(parser.calendar_pages))}
    if len(links) != 1:
        return review('multiple_calendar_links', 'html') if links else evidence or review('no_reusable_calendar')
    endpoint, kind = next(iter(links.items()))
    return {'p_outcome': 'discovered', 'p_endpoint': endpoint, 'p_type': kind}


def recover_html_feed(listing_url, listing_body, deadline):
    """Only promote an actually fetched, normalized, reusable publisher feed.

    The existing locator is capped at four extra same-host requests, observes
    robots and publisher pacing, and may probe a documented TEC route only
    when the HTML proves that CMS. It never publishes or grants source rights.
    """
    from roomquest.venue_calendar_locator import find_calendar
    from roomquest.registered_html_calendar import CALENDAR_NAMES

    if document_kind(listing_body) == 'xml':
        return None

    # A venue or department can be encoded in the path rather than a query.
    # Exploratory navigation/API recovery cannot prove that path's scope maps
    # to a publisher-wide feed. Explicit feeds and reviewed navigation were
    # already handled by classify; keep this fallback to root collections.
    path = [part for part in urlsplit(listing_url).path.split('/') if part]
    if path and (len(path) != 1 or path[0].lower() not in
                 CALENDAR_NAMES | {'calendar.aspx', 'calendar.php'}):
        return None

    responses = {}

    def fetch(target, accept, **kwargs):
        # The original submitted selectors are authoritative. An unfiltered
        # feed cannot silently replace a calendar scoped to one venue.
        if (urlsplit(target).hostname != urlsplit(listing_url).hostname
                or not scoped_endpoint(listing_url, target)):
            raise PreviewError('calendar_filter_unverified')
        body = fetch_publisher(target, accept, **kwargs)
        responses[target] = body
        return body

    endpoint, kind = find_calendar(listing_body, listing_url, None, fetch, deadline,
                                   require_unique_calendar_page=True)
    if (kind not in {'ical', 'wordpress', 'squarespace'}
            or endpoint not in responses
            or not scoped_endpoint(listing_url, endpoint)):
        return None
    checked = classify(endpoint, responses[endpoint], endpoint_only=True)
    if (checked.get('p_outcome') != 'verified' or checked.get('p_type') != kind
            or not probe(endpoint, responses[endpoint], kind)):
        return None
    return {'p_outcome': 'discovered', 'p_endpoint': endpoint, 'p_type': kind}


def verify_html_calendar(listing_url, listing_body, deadline, *, continuation=None):
    """Probe the exact same linked-detail adapter used by scheduled collection."""
    from roomquest import registered_html_calendar, forestry_england
    from roomquest.registered_native_content import CAPABILITY, HTML_CAPABILITY
    from roomquest.registration_formats import source_key, extraction_hold

    if not registered_html_calendar.supports_listing(listing_url, listing_body):
        return None
    source = {'source_key': source_key(listing_url), 'feed_url': listing_url,
              'kind': 'html', 'platform_adapter': 'html',
              CAPABILITY: 1, HTML_CAPABILITY: 1}

    def fetch_detail(target, accept):
        from roomquest.registered_html_scope import transport_hosts
        try:
            return fetch_publisher(target, accept, respect_robots=True,
                                   deadline_at=deadline,
                                   allowed_hosts=transport_hosts(source, target))
        except PreviewError as exc:
            if event_rss.RSS_PATH.search(urlsplit(listing_url).path):
                event_rss.log_transport_error(target, 'detail', exc)
            raise

    try:
        if continuation is not None and not forestry_england.owns_url(listing_url):
            return continuation(listing_url, listing_body)
        records = registered_html_calendar.collect(
            source, fetch_detail, deadline_at=deadline, listing=listing_body)
        # A fully checked official Forestry venue calendar remains a reusable
        # source while empty. Other HTML publishers retain the event-evidence
        # requirement; failed/incomplete Forestry captures still reach review.
        if not records and not forestry_england.owns_url(listing_url):
            return review('no_extractable_events', 'html')
        from roomquest.registered_native_content import validate_record
        for row in records:
            validate_record(row, source)
    except PreviewError:
        raise
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        return extraction_hold('html', exc)
    return {'p_outcome': 'verified', 'p_endpoint': listing_url,
            'p_type': 'html', 'p_reason': registered_html_calendar.VERSION}


def _checkpoint_registration(candidate, ticket, pacing, deadline, *, listing=None, resume=False):
    """Use the original receipt's leased checkpoint, never create a source early."""
    from roomquest import registered_html_checkpoint as capture, registered_html_calendar
    from roomquest.registration_formats import source_key, extraction_hold
    from roomquest.registered_native_content import CAPABILITY, HTML_CAPABILITY
    url = candidate['url']
    source = {'source_key': source_key(url), 'feed_url': url, 'kind': 'html',
              'platform_adapter': 'html', CAPABILITY: 1, HTML_CAPABILITY: 1,
              capture.CAPABILITY: 1}
    from roomquest.registered_html_scope import transport_hosts
    try:
        saved = capture.read(source, 'registration', ticket, supabase_rpc)
        from roomquest.bibliocommons import supports_feed_url
        if resume and saved['checkpoint'] is None and not supports_feed_url(url):
            return None  # Expired capture: repeat normal guarded discovery.
        if not resume and saved['checkpoint'] is not None:
            raise PreviewError('fetch_checkpoint_invalid_response')
        chunk = capture.collect_and_save(source,
            lambda target, accept: fetch_publisher(
                target, accept, respect_robots=True, deadline_at=deadline - 8,
                allowed_hosts=transport_hosts(source, target)),
            supabase_rpc, pacing, category='registration', ticket=ticket,
            deadline_at=deadline - 8, listing=listing, saved=saved)
    except PreviewError:
        raise
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        if str(exc) == 'collection_deadline' and event_rss.RSS_PATH.search(urlsplit(url).path):
            # The claim budget expired before the next complete detail. Use
            # the same retry result as a deadline enforced during its fetch.
            raise PreviewError('source_fetch_deadline') from exc
        if str(exc) in ('fetch_checkpoint_context_missing', 'fetch_checkpoint_invalid_response',
                        'publisher_wait_requires_review'):
            raise PreviewError(str(exc)) from exc
        return extraction_hold('html', exc)
    if not chunk['complete']:
        return {'p_outcome': 'retry', 'p_reason': capture.PENDING,
                'p_retry_seconds': max(1, pacing['crawl_delay_seconds'],
                                       pacing['retry_after_seconds'])}
    if not chunk['events']:
        return review('no_extractable_events', 'html')
    return {'p_outcome': 'verified', 'p_endpoint': url, 'p_type': 'html',
            'p_reason': registered_html_calendar.VERSION}


def register(ticket, *, terminal=None):
    args = {'p_ticket': ticket}
    candidate = supabase_rpc('community_collector_claim_registration', args, timeout=6)
    if not candidate:
        return {'outcome': 'idle'}
    proof = candidate.pop('workerStopToken', None)
    result = None
    try:
        result = _register_claimed(ticket, candidate)
        return result
    finally:
        if proof:
            if terminal is not None:
                terminal['workerStopToken'] = proof
            if result is None or result.get('outcome') == 'lease_expired':
                try:
                    supabase_rpc('community_collector_ack_registration_stop',
                                 {'p_ticket': ticket, 'p_proof': proof}, timeout=4)
                except PreviewError:
                    pass


def _register_claimed(ticket, candidate):
    args = {'p_ticket': ticket}
    url = candidate['url']
    from roomquest import liberty_calendar, registered_listings
    from roomquest.registration_formats import source_key, extraction_hold
    with capture_publisher_pacing() as pacing:
        body = None  # Fetch failure can occur before a response was collected.
        recognized_provider = recognized_endpoint = None
        # endpoint_only is server evidence of an existing parent discovery,
        # not a user-provided hint. Retain that identity on transport failure.
        if candidate.get('endpoint_only') and candidate.get('type_hint') in ('event_discovery', 'tickera'):
            recognized_provider, recognized_endpoint = candidate['type_hint'], url
        try:
            deadline = monotonic() + 35
            from roomquest import registered_html_checkpoint as capture
            durable = capture.enabled(candidate)
            from roomquest.bibliocommons import supports_feed_url
            if durable and (candidate.get('html_capture_pending') is True or supports_feed_url(url)):
                result = _checkpoint_registration(candidate, ticket, pacing, deadline, resume=True)
                if result is not None:
                    result = auto_defer_nonactionable(result)
                    recorded = supabase_rpc('community_collector_finish_registration',
                        {**args, **result}, timeout=8)
                    return {'outcome': result['p_outcome'] if recorded else 'lease_expired'}
            def check(target, endpoint_only=False, venue_website=False):
                nonlocal recognized_provider, recognized_endpoint
                if is_calendar_subscription_url(target):
                    body = fetch_publisher(target, 'text/calendar', respect_robots=True,
                        calendar_subscription=True, deadline_at=deadline,
                        allowed_hosts=(urlsplit(target).hostname,))
                    # Keep this branch closed even when transport is replaced
                    # in a test or future adapter. No HTML/provider recovery.
                    try:
                        validate_calendar_subscription(body)
                    except ValueError as exc:
                        return review(str(exc), 'ical'), None
                    result = classify(target, body, endpoint_only=True)
                    if result.get('p_outcome') == 'verified':
                        result['p_reason'] = POLICY_VERSION
                    return result, body
                def fetch(resource, accept, **options):
                    return fetch_publisher(resource, accept, respect_robots=True, deadline_at=deadline,
                                           allowed_hosts=(urlsplit(target).hostname,),
                                           **options,
                                           **({'follow_redirects': False} if target == liberty_calendar.ORIGINAL else {}))
                initial_options = ({'allowed_hosts': (urlsplit(target).hostname,)}
                                   if target != candidate['url'] else {})
                if target == liberty_calendar.ORIGINAL:
                    initial_options.update(allowed_hosts=liberty_calendar.ALLOWED_HOSTS, follow_redirects=False)
                if target in wildlife_trusts.CATALOG_URLS:
                    return review('national_catalog_requires_regional_sources', 'html'), None
                if openactive.profile(target) or target in wildlife_trusts.URLS:
                    # Registration verifies protocol identity and complete RSS
                    # discovery. It does not publish an RPDE bootstrap/detail
                    # prefix as a successful event snapshot.
                    body = fetch(target, ('text/html' if target == openactive.BETTER
                                         else 'application/json' if openactive.profile(target) else ACCEPT))
                    family = 'jsonld' if openactive.profile(target) else 'html'
                    try:
                        source = {'feed_url': target, 'source_key': source_key(target)}
                        if family == 'jsonld':
                            openactive.probe(source, fetch, body=body, deadline_at=deadline)
                        else:
                            wildlife_trusts.probe(source, fetch, listing=body, deadline_at=deadline)
                        result = {'p_outcome': 'verified', 'p_endpoint': target, 'p_type': family}
                        if family == 'html':
                            from roomquest.registered_native_content import HTML_VERSION
                            result['p_reason'] = HTML_VERSION
                        return result, body
                    except (ValueError, KeyError, TypeError) as exc:
                        return extraction_hold(family, exc), body
                from roomquest import patternchess
                if target == patternchess.URL:
                    try:
                        records = patternchess.collect(patternchess.registration_source(), fetch)
                        if records:
                            return {'p_outcome': 'verified', 'p_endpoint': target, 'p_type': 'jsonld',
                                    'p_reason': patternchess.VERSION}, None
                        return review('no_extractable_events', 'jsonld'), None
                    except PreviewError:
                        raise
                    except (ValueError, TypeError, KeyError, OverflowError) as exc:
                        return extraction_hold('jsonld', exc), None
                if failte_ireland.is_source(target):
                    body = fetch(target, failte_ireland.ACCEPT)
                    try:
                        records = failte_ireland.collect(
                            failte_ireland.registration_source(), fetch, body=body, deadline_at=deadline)
                        if records:
                            return {'p_outcome': 'verified', 'p_endpoint': target, 'p_type': 'jsonld',
                                    'p_reason': failte_ireland.VERSION}, body
                        return review('no_extractable_events', 'jsonld'), body
                    except PreviewError:
                        raise
                    except (ValueError, KeyError, TypeError, OverflowError) as exc:
                        return extraction_hold('jsonld', exc), body
                adapter = provider_registration.family(target)
                body = None
                if not adapter:
                    try:
                        body = fetch_publisher(target, event_rss.accept(target, ACCEPT),
                            respect_robots=True, deadline_at=deadline, **initial_options)
                    except PreviewError as exc:
                        if event_rss.RSS_PATH.search(urlsplit(target).path):
                            event_rss.log_transport_error(target, 'index', exc)
                        raise
                if (adapter is None and event_rss.RSS_PATH.search(urlsplit(target).path)
                        and document_kind(body) == 'xml'):
                    # Embedded item descriptions are not provider landing pages.
                    return classify(target, body, candidate.get('type_hint'), endpoint_only, venue_website), body
                adapter = adapter or provider_registration.family(target, body)
                if adapter:
                    if adapter in ('event_discovery', 'tickera'):
                        recognized_provider, recognized_endpoint = adapter, target
                    try:
                        config = provider_registration.read_profile(target, adapter, supabase_rpc)
                        records = provider_registration.collect(target, adapter, fetch, deadline=deadline,
                                                                profile=config, body=body,
                                                                registration_probe=True)
                        if records:
                            return {'p_outcome':'verified', 'p_endpoint':target, 'p_type':adapter}, body
                        return review('no_extractable_events', adapter), body
                    except PreviewError as exc:
                        if adapter == 'spektrix':
                            code = str(exc).strip("'\\\\\\\"")
                            print(json.dumps({
                                'event': 'spektrix_registration_unavailable',
                                'error_code': code if re.fullmatch(
                                    r'[a-z][a-z0-9_]{1,70}', code)
                                    else 'noncanonical_preview_error',
                            }, separators=(',', ':')))
                        raise
                    except (KeyError, ValueError, TypeError, OverflowError, AttributeError) as exc:
                        code = str(exc).strip("'\\\"")
                        if adapter in ('event_discovery', 'tickera'):
                            print(json.dumps({
                                'event': 'provider_registration_extraction_hold',
                                'adapter': adapter,
                                'error_type': type(exc).__name__,
                                'error_code': code if re.fullmatch(r'[a-z][a-z0-9_]{1,70}', code)
                                else 'noncanonical_provider_error',
                            }, separators=(',', ':')))
                        return extraction_hold(adapter, exc), body
                    except Exception as exc:
                        if adapter == 'spektrix':
                            code = str(exc).strip("'\\\"")
                            print(json.dumps({
                                'event': 'spektrix_registration_failed',
                                'error_type': type(exc).__name__,
                                'error_code': code if re.fullmatch(
                                    r'[a-z][a-z0-9_]{1,70}', code)
                                    else 'noncanonical_provider_error',
                            }, separators=(',', ':')))
                        raise
                return classify(target, body, candidate.get('type_hint'), endpoint_only, venue_website), body

            result, body = check(url, candidate.get('endpoint_only', False),
                                 candidate.get('verified_venue_website', False))
            # This exact publisher embeds an active native calendar alongside
            # an empty legacy WordPress plugin. Verify the displayed calendar
            # before subscription discovery can choose that unrelated feed.
            from roomquest import morristown_imgoing
            if (type(candidate.get('registered_html_calendar_version')) is int
                    and candidate['registered_html_calendar_version'] == 1
                    and not candidate.get('endpoint_only')
                    and body and morristown_imgoing.supports_listing(url, body)):
                continuation = (lambda target, listing: _checkpoint_registration(
                    candidate, ticket, pacing, deadline, listing=listing)
                    ) if durable and url == candidate['url'] else None
                result = verify_html_calendar(url, body, deadline,
                                              continuation=continuation)
                if result is None:
                    result = review('morristown_imgoing_scope_unverified', 'html')
            # Retain the category while following the explicitly advertised
            # CivicPlus subscription index. The normal child verifies the ICS.
            if (not candidate.get('endpoint_only') and body
                    and result.get('p_outcome') == 'review'
                    and result.get('p_reason') == 'no_reusable_calendar'):
                from roomquest.civicplus_subscription import discover
                endpoint = discover(url, body, lambda target, accept: fetch_publisher(
                    target, accept, respect_robots=True, deadline_at=deadline,
                    allowed_hosts=(urlsplit(url).hostname,)))
                if endpoint:
                    result = {'p_outcome': 'discovered', 'p_type': 'ical',
                              'p_endpoint': endpoint}
            # Known native WordPress/Squarespace feeds take precedence over
            # SEO event summaries too, not only over failed HTML extraction.
            # Reuse the existing bounded discovery and collection verification.
            if (not candidate.get('endpoint_only') and body
                    and result.get('p_outcome') == 'verified'
                    and result.get('p_type') == 'jsonld'):
                from roomquest.wordpress_capabilities import wordpress_fingerprints
                if ('the-events-calendar' in wordpress_fingerprints(body)
                        or 'squarespace' in body.lower()):
                    recovered = recover_html_feed(url, body, deadline)
                    if recovered:
                        result = recovered
            if (type(candidate.get('registered_html_calendar_version')) is int
                    and candidate['registered_html_calendar_version'] == 1
                    and not candidate.get('endpoint_only')
                    and result.get('p_outcome') == 'review'
                    and result.get('p_reason') in {'html_adapter_needed', 'no_reusable_calendar',
                                                  'collection_scope_unverified'}):
                from roomquest.registered_html_calendar import calendar_destination
                destination = calendar_destination(url, body)
                if destination and scoped_endpoint(url, destination):
                    result = {'calendar_page': destination}
            if 'calendar_page' in result:
                url = result['calendar_page']
                result, body = check(url)
                if result['p_outcome'] == 'verified':
                    result = (dict(result, p_outcome='discovered') if probe(url, body, result['p_type'])
                              else review('no_extractable_events', result['p_type']))
                result.setdefault('p_endpoint', url)
            if url in registered_listings.URLS and result.get('p_outcome') == 'review':
                def fetch_detail(target, accept):
                    return fetch_publisher(target, accept, respect_robots=True, deadline_at=deadline,
                                           allowed_hosts=registered_listings.allowed_hosts(url),
                                           **({'follow_redirects': False} if url == liberty_calendar.ORIGINAL else {}))
                try:
                    records = registered_listings.collect({'source_key': source_key(url), 'feed_url': url}, fetch_detail,
                                                          listing=body, deadline_at=deadline)
                    # A complete recurring snapshot can be empty after its last
                    # dated event. Initial registration still needs an event.
                    if not records:
                        raise ValueError('no_extractable_events')
                    result = {'p_outcome': 'verified' if url == candidate['url'] else 'discovered',
                              'p_type': 'html', 'p_endpoint': url}
                except PreviewError:
                    raise
                except (ValueError, KeyError, TypeError) as exc:
                    result = extraction_hold('html', exc)
            # GrowthZone calendars expose event-detail links on their public
            # listing, while the reusable XML lives at a separate first-party
            # endpoint. Verify that endpoint using the *existing* provider
            # collector, not a new HTML parser or a guessed timezone. Keep the
            # original review hold on a denied, incomplete or unprofiled feed.
            if (not candidate.get('endpoint_only') and body
                    and ((result.get('p_outcome') == 'review'
                          and result.get('p_reason') in {'html_adapter_needed', 'no_reusable_calendar'})
                         or (result.get('p_outcome') == 'verified'
                             and result.get('p_type') == 'jsonld'))
                    and body.lstrip().lstrip(chr(0xfeff)).lstrip().startswith('<')
                    and document_kind(body) != 'xml'):
                growthzone_endpoint = growthzone_calendar_candidate(url, body)
                if growthzone_endpoint:
                    try:
                        native_result, _ = check(growthzone_endpoint, endpoint_only=True)
                    except PreviewError:
                        # A blocked discovered endpoint is not an invitation to
                        # bypass publisher policy or disable the accessible page.
                        pass
                    else:
                        if (native_result.get('p_outcome') == 'verified'
                                and native_result.get('p_type') == 'growthzone'):
                            result = {'p_outcome': 'discovered',
                                      'p_endpoint': growthzone_endpoint,
                                      'p_type': 'growthzone'}
            if (not candidate.get('endpoint_only') and body
                    and (url == candidate['url'] or (
                        candidate.get('verified_venue_website')
                        and urlsplit(url).hostname == urlsplit(candidate['url']).hostname
                        and scoped_endpoint(candidate['url'], url)))
                    and body.lstrip().lstrip(chr(0xfeff)).lstrip().startswith('<')
                    and document_kind(body) != 'xml'
                    and result.get('p_outcome') == 'review'
                    and result.get('p_reason') in {
                        'html_adapter_needed', 'no_reusable_calendar',
                        'multiple_calendar_links', 'squarespace_collection_unverified',
                    }):
                recovered = recover_html_feed(url, body, deadline)
                if recovered:
                    result = recovered
            if (type(candidate.get('registered_html_calendar_version')) is int
                    and candidate['registered_html_calendar_version'] == 1
                    and body and result.get('p_outcome') == 'review'
                    and (result.get('p_reason') == 'event_rss_detail_check_required'
                         or (body.lstrip().lstrip(chr(0xfeff)).lstrip().startswith('<')
                             and document_kind(body) != 'xml'
                             and result.get('p_reason') in {'html_adapter_needed',
                                 'no_reusable_calendar', 'collection_scope_unverified'}
                             or (result.get('p_reason') == 'eventbrite_linked_events_adapter_needed'
                                 and url == 'https://caminorealcs.org/mental-health-first-aid')))):
                from roomquest import registered_event_search
                if (durable and url != candidate['url']
                        and scoped_endpoint(candidate['url'], url)
                        and registered_event_search.supports_listing(url, body)):
                    # The original homepage receipt cannot own a different
                    # calendar's fetch checkpoint. Hand the evidenced endpoint
                    # to the existing child receipt; its ordinary claim still
                    # verifies every page/detail before creating any source.
                    verified_html = {'p_outcome': 'discovered', 'p_endpoint': url,
                                     'p_type': 'html'}
                else:
                    continuation = (lambda target, listing: _checkpoint_registration(
                        candidate, ticket, pacing, deadline, listing=listing)
                        ) if durable and url == candidate['url'] else None
                    verified_html = verify_html_calendar(url, body, deadline,
                                                         continuation=continuation)
                if verified_html:
                    result = verified_html
                    if url != candidate['url'] and result['p_outcome'] == 'verified':
                        result = dict(result, p_outcome='discovered')
            if result.get('p_type') == 'localist' and result['p_outcome'] == 'verified':
                try:
                    records = localist_registration.collect(url, lambda target, accept: fetch_publisher(
                        target, accept, respect_robots=True, deadline_at=deadline, allowed_hosts=(urlsplit(url).hostname,)))
                    if not records:
                        result = review('no_extractable_events', 'localist')
                except PreviewError:
                    raise
                except (ValueError, TypeError, KeyError, OverflowError) as exc:
                    result = extraction_hold('localist', exc)
            if result['p_outcome'] == 'verified' and not probe(url, body, result['p_type']):
                result = review('no_extractable_events', result['p_type'])
        except PreviewError as exc:
            reason = str(exc)
            if reason in DENIALS:
                result = {'p_outcome': 'disabled', 'p_reason': reason}
            elif pacing['wait_unbounded']:
                result = review('publisher_wait_requires_review')
            elif reason in RETRYABLE or re.fullmatch(r'publisher_http_5[0-9]{2}', reason):
                result = {'p_outcome': 'retry', 'p_reason': reason,
                          'p_retry_seconds': max(pacing['retry_after_seconds'], pacing['crawl_delay_seconds'])}
            else:
                result = review(reason if re.fullmatch(r'[a-z0-9_]{1,100}', reason) else 'publisher_check_failed')
        except Exception as exc:
            if provider_registration.family(url) == 'spektrix':
                code = str(exc).strip("'\\\"")
                print(json.dumps({
                    'event': 'spektrix_registration_failed',
                    'phase': 'workflow',
                    'error_type': type(exc).__name__,
                    'error_code': code if re.fullmatch(
                        r'[a-z][a-z0-9_]{1,70}', code)
                        else 'noncanonical_provider_error',
                }, separators=(',', ':')))
            raise
    if url != candidate['url']:
        result.setdefault('p_endpoint', url)
    # Annotate *only* the unsupported HTML result after all existing native,
    # subscribed-feed and complete HTML collector recovery has been attempted.
    # Fingerprints must never displace a working supported collector.
    if (not candidate.get('endpoint_only') and isinstance(body, str)
            and result.get('p_outcome') == 'review'
            and result.get('p_reason') in {'html_adapter_needed', 'no_reusable_calendar'}):
        from roomquest.calendar_profile_signals import annotate_unsupported
        result = annotate_unsupported(result, body)
    # Native adapters also surface local transport waits as ValueError. Those
    # pass through extraction_hold rather than the PreviewError handler above.
    # Preserve the observed publisher wait in either path; no parser success or
    # manual-review decision follows from a pacing deferral.
    if (result.get('p_outcome') == 'review'
            and result.get('p_reason') == 'publisher_pacing_deferred'):
        if pacing['wait_unbounded']:
            result = review('publisher_wait_requires_review')
        else:
            result = {**result, 'p_outcome': 'retry',
                      'p_retry_seconds': max(pacing['retry_after_seconds'],
                                             pacing['crawl_delay_seconds'])}
    # Do not label a source as requiring human review just because it is
    # empty or lacks a supported extraction adapter today.
    result = auto_defer_nonactionable(result)
    if (result.get('p_outcome') in ('review', 'retry', 'disabled')
            and recognized_provider is not None and recognized_endpoint == url):
        # A validated native display contract remains identified even when its
        # collection is denied, unavailable, empty or incomplete. This metadata
        # never changes the failure decision or creates/approves a source.
        result.setdefault('p_type', recognized_provider)
        result.setdefault('p_endpoint', recognized_endpoint)
    try:
        recorded = supabase_rpc('community_collector_finish_registration', {**args, **result}, timeout=8)
        return {'outcome': result['p_outcome'] if recorded else 'lease_expired'}
    except Exception as exc:
        if provider_registration.family(url) == 'spektrix':
            code = str(exc).strip("'\\\"")
            print(json.dumps({
                'event': 'spektrix_registration_failed',
                'phase': 'receipt',
                'error_type': type(exc).__name__,
                'error_code': code if re.fullmatch(
                    r'[a-z][a-z0-9_]{1,70}', code)
                    else 'noncanonical_provider_error',
            }, separators=(',', ':')))
        raise


