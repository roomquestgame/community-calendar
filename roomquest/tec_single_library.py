"""Verify an event's own invitation to one publisher-operated library building."""

import json
import re

from bs4 import BeautifulSoup

from roomquest.ical_venue_address import complete_us_street
from roomquest.venue_resolver import json_nodes, words


# Require the occurrence title to identify the advertised activity. Registration,
# pickup, background mentions and syndicated invitations are not event locations.
_INVITATION = re.compile(
    r"(?:^|[.!?]\s+)join us for (?:an? |the )?(?P<subject>[\w &’'\-]{2,90}?)"
    r" at the library(?=[.!?]|$)", re.I)
_TITLE_AT_LIBRARY = re.compile(r"^(?P<subject>.+?) (?:at|@) the library[.!?]?$", re.I)
_GENERIC = set("the a an to for of and with at our library s event program class series".split())
_CONFLICT = re.compile(
    r"\b(?:online|virtual|webinar|remote|zoom|off[- ]?site|field trip|system[- ]wide|"
    r"branch(?:es)?|outside|outdoors?|tour|pickup|pick[- ]?up|drop[- ]?off|"
    r"cancelled|canceled|postponed|rescheduled|moved|relocated|instead|except|other location|"
    r"not (?:held |meeting |taking place )?at|venue\s*:|location\s*:|\d+\s+[\w ]+\s(?:road|street|avenue)\b)", re.I)
_OTHER_AT = re.compile(r"\b(?:at (?!\d{1,2}(?::\d{2})?\b)|held (?:in|on)|meet(?:ing)? (?:in|on))", re.I)
_BRANCH_NAV = re.compile(r"\b(?:branch(?:es)?|locations|bookmobiles?|satellite librar(?:y|ies)|library system|library district)\b", re.I)
_VISIT = {"visit us", "visit the library", "visit our library", "library address", "library location"}


def hosts_here(row):
    facts = row.get("collector_event_content_v1", {}).get("facts", {})
    if (row.get("venue_name") or row.get("venue_address") or row.get("lat") is not None
            or row.get("lng") is not None or any(facts.get(key) for key in
                ("provider_venue_id", "venue_name", "venue_address", "venue_city",
                 "venue_region", "venue_country", "venue_postal_code"))):
        return False
    title, narrative = row.get("title") or "", row.get("description") or ""
    if (re.search(r"\b(?:tickets?|registration|no|closed|closure)\b", title, re.I)
            or _CONFLICT.search(title + " " + narrative)):
        return False
    title_claim = _TITLE_AT_LIBRARY.fullmatch(title)
    invitation = _INVITATION.search(narrative)
    if not title_claim and not invitation:
        return False
    title_words = set(words(title_claim.group("subject") if title_claim else title).split()) - _GENERIC
    if not title_words or (invitation and not title_words.intersection(words(invitation.group("subject")).split())):
        return False
    remaining = _TITLE_AT_LIBRARY.sub("", title) + " " + _INVITATION.sub("", narrative)
    return not _OTHER_AT.search(remaining)


def homepage_identifies_library(soup, site, name):
    # Registered category claims carry the feed URL, but omit its display label.
    # Require matching first-party page branding in addition to the exact
    # structured owner and visitor address. A generic "Public Library" cannot
    # establish that a third-party or partner organization owns the homepage.
    canonical = {tag.get("href") for tag in soup.select('link[rel~="canonical"]')}
    if canonical != {site}:
        return False
    labels = [tag.get("content", "") for tag in soup.select('meta[property="og:site_name"]')]
    if soup.title:
        labels.append(soup.title.get_text(" ", strip=True))
    owner = words(name).split()
    generic = {"the", "public", "library", "county", "city", "regional", "community",
               "memorial", "town", "village", "district", "central", "main", "of"}
    for label in labels:
        tokens = words(label).split()
        if ("library" not in tokens or not any(len(t) > 2 and t not in generic for t in tokens)
                or tokens != owner[-len(tokens):]):
            return False
    return bool(labels)


def single_library_place(homepage, site, publisher, places):
    """Require one owner Library record and an independently visible visitor address."""
    if len(places) != 1 or len(homepage) > 750_000:
        return None
    place, = places
    name, street, city, state, postal = place
    if ((publisher and words(name) != words(publisher)) or "library" not in words(name).split()
            or _BRANCH_NAV.search(name)):
        return None
    soup = BeautifulSoup(homepage, "html.parser")
    if not publisher and not homepage_identifies_library(soup, site, name):
        return None
    if any(_BRANCH_NAV.search(link.get_text(" ", strip=True) + " " + words(link.get("href", "").split("?", 1)[0]))
           for link in soup.select("a[href],h1,h2,h3,h4,h5,h6")):
        return None
    owners = []
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            nodes = json_nodes(json.loads(script.string or script.get_text()))
            for node in nodes:
                if node.get("@type") == "Library":
                    owners.append(node)
        except (TypeError, ValueError, RecursionError):
            return None
    if len(owners) != 1:
        return None
    owner = owners[0]
    if (owner.get("url", "") != site or words(owner.get("name")) != words(name)
            or any(owner.get(key) for key in ("department", "subOrganization", "branchOf", "parentOrganization"))):
        return None
    expected = words(f"{street}, {city}, {state} {postal}")
    addresses = []
    for heading in soup.select("h1,h2,h3,h4,h5,h6"):
        if words(heading.get_text(" ", strip=True)) not in _VISIT:
            continue
        block = heading.find_next_sibling()
        if block is None:
            return None
        text = block.get_text(" ", strip=True)
        if len(text) > 220:
            return None
        address = re.sub(r"\s+(?:get directions|directions|view map)[\s→»›]*$", "", text,
                         flags=re.I).strip()
        addresses.append(words(complete_us_street(address)))
    return place if addresses and set(addresses) == {expected} else None
