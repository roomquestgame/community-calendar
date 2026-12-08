"""First-party venue verification and calendar discovery from DB-issued API leads.

This is NOT a general-purpose public crawler. Tickets only resolve short-lived,
publisher-provenance candidates already selected by Supabase. Each candidate
uses the existing bounded robots-aware transport, and the private backend owns
permanent website/feed registration.
"""
from html.parser import HTMLParser
from time import monotonic
from urllib.parse import urldefrag, urljoin, urlsplit, urlunsplit
import re

from roomquest.feed_registration import classify
from roomquest.venue_calendar_locator import CalendarSignals, find_calendar
from roomquest.preview_worker import (
    PreviewError, fetch_publisher, public_source_url, supabase_rpc,
)
from roomquest.publisher_pacing import capture_publisher_pacing

DENIALS = {"robots_denied", "publisher_http_401", "publisher_http_403"}
RETRIES = {"dns_unavailable", "robots_unavailable", "source_network_error",
           "source_fetch_deadline", "publisher_pacing_deferred",
           "publisher_rate_limited", "publisher_http_408", "publisher_http_429"}
# A ticketing directory or social site is not an independent venue website.
AGGREGATORS = {
    "eventbrite.com", "ticketmaster.com", "tixr.com", "facebook.com",
    "instagram.com", "yelp.com", "tripadvisor.com", "findlocal.community",
    "thingstodoapi.com", "meetup.com", "allevents.in", "seatgeek.com",
    "stubhub.com", "bandsintown.com", "songkick.com", "dice.fm",
}
PATHS = ("events", "calendar", "whatson", "upcoming", "event-calendar")
MAX_HTML = 3_000_000


def host(url):
    return (urlsplit(url).hostname or "").lower()


def aggregator(url):
    domain = host(url)
    return any(domain == value or domain.endswith("." + value)
               for value in AGGREGATORS)


def root(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, "/", "", ""))


def normalize(value):
    value = re.sub(r"(?<=\w)['’](?=\w)", "", str(value or "").casefold())
    return " ".join(re.findall(r"[a-z0-9]+", value))


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.ignore = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg", "noscript"):
            self.ignore += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg", "noscript") and self.ignore:
            self.ignore -= 1

    def handle_data(self, value):
        if not self.ignore and len(self.parts) < 25000:
            self.parts.append(value)

    def text(self):
        return normalize(" ".join(self.parts))


def find_city(address):
    # The publisher's own page must corroborate the venue. An API city/point
    # is not itself independent evidence of a first-party venue.
    chunks = [normalize(x) for x in (address or "").split(",")]
    return chunks[-2] if len(chunks) >= 3 else (
        chunks[-1].split()[0] if len(chunks) == 2 else "")


def name_forms(name):
    # Branch suffixes such as "(Plaza Midwood)" do not have to occur verbatim
    # in the official brewery's page title.
    variants = [normalize(name), normalize(re.sub(r"\([^)]{1,60}\)", "", name))]
    return [x for x in dict.fromkeys(variants) if len(x) >= 7]


def matches_publisher_domain_and_address(url, lead, text):
    """Confirm branded domains whose homepages use a short name or logo."""
    from roomquest.spektrix_discovery import _organization_domain

    website = lead.get("website")
    if lead.get("origin") != "discovery" or not website:
        return False
    domain = _organization_domain(host(website))
    if not domain or _organization_domain(host(url)) != domain:
        return False
    name = normalize(lead["name"]).removeprefix("the ")
    name = re.sub(r" (?:inc|incorporated|llc|ltd|limited|corp|corporation)$", "", name)
    if len(name.split()) < 2 or name.replace(" ", "") != domain.split(".")[0].replace("-", ""):
        return False
    parts = (lead.get("address") or "").split(",")
    if len(parts) < 3:
        return False
    street = normalize(re.split(r"\s+(?:suite|ste|unit|floor)\b|#", parts[0], 1, flags=re.I)[0])
    city = normalize(parts[1])
    page = " " + text + " "
    return (bool(re.match(r"^\d{1,6} [a-z]", street)) and bool(city)
            and f" {street} " in page and f" {city} " in page)


def venue_proof(page, url, lead):
    viewer = VisibleText()
    viewer.feed(page[:MAX_HTML])
    text = viewer.text()
    forms = name_forms(lead["name"])
    if not forms or not any(f in text for f in forms):
        return "name_and_street" if matches_publisher_domain_and_address(url, lead, text) else None
    address = lead.get("address") or ""
    match = re.search(r"\b(\d{1,6})(?:-[A-Za-z])?\s+([\w .'-]+)", address)
    if match:
        number = match.group(1)
        street_words = [x for x in normalize(match.group(2)).split()
                        if len(x) > 4 and x not in ("street", "avenue", "boulevard",
                                                     "drive", "road", "highway", "north",
                                                     "south", "east", "west")]
        if number in text.split() and street_words and street_words[0] in text:
            return "name_and_street"
    city = find_city(address)
    page_path = normalize(urlsplit(url).path)
    if city and city in text and any(form in page_path for form in forms):
        return "name_city_official_page"
    # A site directly publishing the linked event can establish its own
    # venue brand without copying FindLocal's venue facts permanently.
    event_url = lead.get("event_url") or ""
    website_hint = lead.get("website") or ""
    domain_words = normalize(host(url)).split()
    brand = forms[-1].split()[0]
    if (event_url and host(event_url) == host(url)
            and (not website_hint or host(website_hint) == host(url))
            and len(brand) >= 5 and brand in "".join(domain_words)):
        return "publisher_event_owner"
    return None


class FacilityLinks(HTMLParser):
    def __init__(self, website, names, city=""):
        super().__init__()
        self.city = city
        self.branch_calendars = set()
        self.website = website
        self.names = names
        self.matches = {}
        self.directories = {}
        self.target = None
        self.label = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        self.label = []
        self.target = None
        try:
            target = urldefrag(urljoin(self.website, dict(attrs).get("href") or "")).url
            if (target != self.website and public_source_url(target)
                    and host(target) == host(self.website)):
                self.target = target
        except ValueError:
            pass

    def handle_data(self, value):
        if self.target and len(self.label) < 10:
            self.label.append(value)

    def handle_endtag(self, tag):
        if tag == "a" and self.target:
            name = normalize(" ".join(self.label))
            path = normalize(urlsplit(self.target).path)
            if (self.city and f" {self.city} " in f" {name} "
                    and name.endswith((" events", " calendar", " schedule"))):
                self.branch_calendars.add(self.target)
            if name in self.names or any(path.endswith(form) for form in self.names):
                self.matches[self.target] = None
            if name in ("facilities", "recreation facilities", "our facilities", "explore facilities"):
                self.directories[self.target] = None
            self.target = None


def branch_google_calendars(website, html, lead, fetch, deadline):
    """Read embedded subscriptions only from the publisher's matching branch page."""
    from bs4 import BeautifulSoup

    parts = [normalize(part) for part in (lead.get("address") or "").split(",")]
    if len(parts) < 3 or not parts[1] or not re.match(r"^\d+\w* ", parts[0]):
        return None
    street, city = parts[:2]
    links = FacilityLinks(website, name_forms(lead["name"]), city)
    links.feed(html[:MAX_HTML])
    if len(links.branch_calendars) != 1:
        return None
    branch = next(iter(links.branch_calendars))
    try:
        page = fetch(branch, "text/html,application/xhtml+xml", respect_robots=True,
                     allowed_hosts=(host(website),), deadline_at=deadline)
    except PreviewError as exc:
        if str(exc) in DENIALS | {"publisher_http_404", "publisher_http_410"}:
            return None
        raise

    soup = BeautifulSoup(page[:MAX_HTML], "html.parser")
    for node in soup.select("nav, footer, aside, script, style, noscript, template"):
        node.decompose()
    # A common footer or navigation menu can list every branch. The location
    # in the page title and the address by the calendar must identify this one.
    if not any(f" {city} " in f" {normalize(h.get_text(' ', strip=True))} "
               for h in soup.select("h1")):
        return None
    content = (soup.select_one("main article, [role=main] article")
               or soup.select_one("main, article, [role=main]") or soup)
    text = " " + normalize(content.get_text(" ", strip=True)) + " "
    if f" {street} {city} " not in text:
        return None
    page_text = " " + normalize(soup.get_text(" ", strip=True)) + " "
    if not any(f" {name} " in page_text for name in links.names):
        return None
    signals = CalendarSignals(branch)
    signals.feed(str(content))
    calendars = google_calendar_feeds(signals.google_calendars, fetch, deadline)
    if calendars:
        return {"p_outcome": "verified", "p_website_url": branch, "p_proof": "name_and_street",
                "p_reason": "publisher_linked_google_ical", "p_feed_urls": calendars}
    return None


def google_calendar_feeds(candidates, fetch, deadline):
    feeds = []
    for endpoint in list(candidates)[:4]:
        try:
            body = fetch(endpoint, "text/calendar", respect_robots=True,
                         allowed_hosts=("calendar.google.com",), deadline_at=deadline,
                         calendar_subscription=True)
        except PreviewError as exc:
            if str(exc) in DENIALS | {"publisher_http_404", "publisher_http_410",
                                      "calendar_subscription_content_required", "invalid_ical",
                                      "single_event_page"}:
                continue
            if feeds:
                break
            raise
        checked = classify(endpoint, body, endpoint_only=True)
        if checked.get("p_type") == "ical" and checked.get("p_outcome") == "verified":
            # Empty exports and calendars with no dated VEVENT are not leads.
            if re.search(r"(?im)^BEGIN:VEVENT\s*$[\s\S]*?^DTSTART(?:[;:])", body):
                feeds.append(endpoint)
                if len(feeds) == 2:
                    break
    return feeds


def discover(lead, fetch=fetch_publisher, *, deadline_at=None, research=None):
    """A bounded first-party proof and at most one linked calendar-page check."""
    if not isinstance(lead, dict) or not lead.get("name"):
        return {"p_outcome": "review", "p_reason": "missing_venue_name"}
    evidence = lead.get("event_url") or ""
    explicit = lead.get("website") or ""
    if explicit and (not public_source_url(explicit) or aggregator(explicit)):
        return {"p_outcome": "review", "p_reason": "untrusted_venue_website"}
    if not explicit and (not public_source_url(evidence) or aggregator(evidence)):
        return {"p_outcome": "review", "p_reason": "official_venue_website_needed"}
    if not explicit:
        # A ticketing/publisher event URL is not necessarily owned by its venue.
        # Without a supplied venue website, require a matching brand in the
        # domain *before* attempting the site's home page.
        forms = name_forms(lead["name"])
        if not forms:
            return {"p_outcome": "review", "p_reason": "official_venue_website_needed"}
        brand_words = [word for word in forms[-1].split()
                       if len(word) >= 5]
        compact_host = re.sub(r"[^a-z0-9]", "", host(evidence))
        if not brand_words or not any(word in compact_host for word in brand_words):
            return {"p_outcome": "review", "p_reason": "official_venue_website_needed"}
    official = explicit or root(evidence)
    if not public_source_url(official) or aggregator(official):
        return {"p_outcome": "review", "p_reason": "official_venue_website_needed"}
    deadline = min(monotonic() + 34, deadline_at if deadline_at is not None else float("inf"))
    scope = (host(official),)
    try:
        html = fetch(official, "text/html,application/xhtml+xml", respect_robots=True,
                     allowed_hosts=scope, deadline_at=deadline)
    except PreviewError as exc:
        if lead.get("origin") != "discovery" or str(exc) not in (
                "redirect_blocked", "redirect_host_not_approved"):
            raise
        # A business profile may still point at the www alias. Inspect the
        # exact alternate hostname independently through the same transport.
        parts = urlsplit(official)
        domain = scope[0]
        alias = domain[4:] if domain.startswith("www.") else "www." + domain
        official = urlunsplit(parts._replace(netloc=alias))
        if not public_source_url(official) or aggregator(official):
            raise
        html = fetch(official, "text/html,application/xhtml+xml", respect_robots=True,
                     allowed_hosts=(alias,), deadline_at=deadline)
    proof = venue_proof(html, official, lead)
    discovery = lead.get("origin") == "discovery"
    if not proof and discovery:
        facilities = FacilityLinks(official, name_forms(lead["name"]))
        facilities.feed(html[:MAX_HTML])
        if not facilities.matches and len(facilities.directories) == 1:
            directory = next(iter(facilities.directories))
            try:
                listing = fetch(directory, "text/html,application/xhtml+xml",
                                respect_robots=True, allowed_hosts=(host(official),),
                                deadline_at=deadline)
            except PreviewError as exc:
                if str(exc) not in DENIALS | {"publisher_http_404", "publisher_http_410"}:
                    raise
            else:
                facilities = FacilityLinks(directory, name_forms(lead["name"]))
                facilities.feed(listing[:MAX_HTML])
        if len(facilities.matches) == 1:
            facility = next(iter(facilities.matches))
            try:
                page = fetch(facility, "text/html,application/xhtml+xml",
                             respect_robots=True, allowed_hosts=(host(official),),
                             deadline_at=deadline)
            except PreviewError as exc:
                if str(exc) not in DENIALS | {"publisher_http_404", "publisher_http_410"}:
                    raise
            else:
                proof = venue_proof(page, facility, lead)
                if proof:
                    official, html = facility, page
    if not proof:
        return {"p_outcome": "review", "p_reason": "publisher_identity_unverified"}
    providers = {"google": {}, "activenet": False}
    feed, finding = find_calendar(
        html, official, evidence, fetch, deadline,
        strict_probe_errors=research is not None or lead.get("origin") == "discovery",
        allow_linked_meetup=discovery, linked_providers=providers if discovery else None)
    if discovery and finding in ("none", "html_listing") and providers["google"]:
        calendars = google_calendar_feeds(providers["google"], fetch, deadline)
        if calendars:
            return {"p_outcome": "verified", "p_website_url": official,
                    "p_proof": proof, "p_reason": "publisher_linked_google_ical",
                    "p_feed_urls": calendars}
        if finding == "none":
            finding = "google_calendar_not_verified"
    if discovery and finding == "none" and providers["activenet"]:
        finding = "activenet_collection_unsupported"
    # Rover is deliberately dependency-injected. Ordinary production calls
    # remain unchanged until a dedicated durable admission/model adapter exists.
    if discovery and finding == "none" and urlsplit(official).path in ("", "/"):
        branch = branch_google_calendars(official, html, lead, fetch, deadline)
        if branch:
            return branch
    if finding == "none" and research is not None:
        researched = research(lead, official, html, fetch=fetch, deadline=deadline)
        status = researched.get("status") if isinstance(researched, dict) else None
        if status == "candidate":
            candidate = researched.get("url")
            kind = researched.get("kind")
            if (isinstance(candidate, str) and public_source_url(candidate)
                    and host(candidate) == host(official)
                    and kind in ("ical", "wordpress", "squarespace", "html_listing")):
                feed, finding = candidate, kind
        elif status == "retry":
            return {"p_outcome": "retry", "p_reason": researched["reason"]}
        elif status == "denied":
            finding = "access_denied"
    # The receiving registry independently checks the proposed endpoint.
    # Never supply an inferred URL that was not visited and validated.
    if finding == "access_denied":
        feed = None
    reason = {
        "ical": "reusable_ical",
        "linked_meetup_ical": "publisher_linked_meetup_ical",
        "wordpress": "reusable_wordpress",
        "squarespace": "reusable_squarespace",
        "html_listing": "html_listing_found",
        "none": "calendar_not_found",
        "activenet_collection_unsupported": "activenet_collection_unsupported",
        "google_calendar_not_verified": "google_calendar_not_verified",
        "access_denied": "calendar_access_denied",
        "multiple_feeds": "multiple_calendar_links",
    }.get(finding, "calendar_needs_review")
    return {"p_outcome": "verified", "p_website_url": official,
            "p_feed_url": feed if feed and (
                host(feed) == host(official) or finding == "linked_meetup_ical") else None,
            "p_proof": proof, "p_reason": reason}


def run(ticket, *, research=None, oidc_token=None, terminal=None):
    candidate = supabase_rpc("community_collector_claim_api_venue_discovery",
                             {"p_ticket": ticket}, timeout=6)
    if not candidate:
        return {"outcome": "idle"}
    stop_token = candidate.pop("workerStopToken", None)
    result = None
    try:
        result = _run_claimed(ticket, candidate, research, oidc_token)
        return result
    finally:
        if stop_token:
            # The HTTP reply can carry proof if an uncertain finish or explicit
            # stop acknowledgement could not be delivered to the database.
            if terminal is not None:
                terminal["workerStopToken"] = stop_token
            if result is None or result["outcome"] == "lease_expired":
                try:
                    supabase_rpc("community_collector_ack_venue_stop",
                                 {"p_ticket": ticket, "p_proof": stop_token}, timeout=4)
                except PreviewError:
                    pass


def _run_claimed(ticket, candidate, research, oidc_token):
    # The database, not caller input, determines exact canary eligibility.
    # Old database/collector releases remain compatible and no paid research
    # occurs on an ordinary lead or if task configuration is missing.
    if research is None and candidate.get("rover_eligible") is True:
        from roomquest import rover
        config = rover.configured(oidc_token=oidc_token)
        if config:
            def research(lead, website, html, *, fetch, deadline):
                return rover.research_clean_miss(
                    lead, website, html, ticket=ticket, fetch=fetch,
                    deadline=deadline,
                    admit=lambda claimed: supabase_rpc(
                        "community_collector_admit_rover_calendar",
                        {"p_ticket": claimed, "p_model": config["model"]},
                        timeout=4),
                    complete=lambda permit, system, payload, until:
                        rover.model_completion(config, permit, system,
                                               payload, until))
    with capture_publisher_pacing() as pacing:
        try:
            result = discover(candidate, research=research)
        except PreviewError as exc:
            reason = str(exc)
            if reason in DENIALS:
                result = {"p_outcome": "disabled", "p_reason": reason}
            elif pacing.get("wait_unbounded"):
                result = {"p_outcome": "review",
                          "p_reason": "publisher_wait_requires_review"}
            elif reason in RETRIES or re.fullmatch(r"publisher_http_5\d\d", reason):
                result = {"p_outcome": "retry", "p_reason": reason}
            else:
                result = {"p_outcome": "review",
                          "p_reason": reason if re.fullmatch(r"[a-z0-9_]{1,100}", reason)
                          else "publisher_check_failed"}
        except (ValueError, TypeError, KeyError):
            result = {"p_outcome": "review", "p_reason": "publisher_check_failed"}
    finish = ("community_collector_finish_google_venue_calendars" if "p_feed_urls" in result
              else "community_collector_finish_api_venue_discovery")
    receipt = supabase_rpc(finish, {"p_ticket": ticket, **result}, timeout=8)
    return {"outcome": receipt.get("status") if isinstance(receipt, dict)
            else "lease_expired"}
