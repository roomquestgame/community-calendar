"""Read a branch's explicitly published driving address for a numbered range."""

import re
from urllib.parse import parse_qs, unquote_plus, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from roomquest.venue_resolver import words


def street_range(street):
    if not isinstance(street, str):
        return None
    match = re.fullmatch(r"([1-9][0-9]{0,5})-([1-9][0-9]{0,5}) ([A-Za-z0-9][A-Za-z0-9 .'’-]{1,95})", street)
    if match and 0 < int(match[2]) - int(match[1]) <= 20:
        return match.groups()
    return None


def locality(value):
    return re.sub(r"\bcourt house\b", "courthouse", words(value))


def named_range(facts):
    return (facts.get("venue_name") and street_range(facts.get("venue_address"))
            and facts.get("venue_city") and facts.get("venue_region") and facts.get("venue_postal_code"))


def range_matches(facts, place, street_key):
    name, street, city, state, postal = place
    if not named_range(facts) or not street_range(street):
        return False
    names = {words(name)}
    if words(name) == "main library " + words(city):
        names.add(words(city) + " library")
    return (words(facts["venue_name"]) in names
            and street_key(facts["venue_address"]) == street_key(street)
            and locality(facts["venue_city"]) == locality(city)
            and facts["venue_region"] == state and facts["venue_postal_code"] == postal
            and words(facts.get("venue_country")) in {"us", "usa", "united states", "united states of america"})


def directory_url(homepage, site):
    labels = {"library buildings", "library locations", "locations hours", "locations and hours",
              "branch locations", "branches and hours", "our locations"}
    links = set()
    for anchor in BeautifulSoup(homepage[:750_000], "html.parser").select('a[href]', limit=1200):
        if words(anchor.get_text(" ", strip=True)) not in labels:
            continue
        try:
            target = urlsplit(urljoin(site, anchor["href"]))
        except ValueError:
            continue
        if (target.scheme != "https" or target.netloc != urlsplit(site).netloc or target.query
                or not re.fullmatch(r"(?:/[\w-]+)+/?", target.path)):
            continue
        links.add(urlunsplit((target.scheme, target.netloc, target.path.rstrip("/") + "/", "", "")))
    return next(iter(links)) if len(links) == 1 else None


def search_address(href):
    try:
        target = urlsplit(href)
        if target.scheme != "https" or target.netloc not in {"www.google.com", "google.com"} or target.fragment:
            return None
        # The path AFTER the search term may contain a map camera. It supplies
        # neither the search address nor coordinates for the published event.
        match = re.fullmatch(r"/maps/search/([^/]+)(?:/.*)?", target.path)
        if match and not target.query:
            return unquote_plus(match[1])
        if target.path.rstrip("/") == "/maps/search":
            params = parse_qs(target.query, keep_blank_values=True)
            if set(params) == {"api", "query"} and params["api"] == ["1"] and len(params["query"]) == 1:
                return params["query"][0]
    except ValueError:
        pass
    return None


def address_text(text):
    return " ".join(text.casefold().replace(",", " ").split())


def entrance(page, place):
    _, street, city, state, postal = place
    start, end, name = street_range(street)
    expected_label = address_text(f"{street} {city} {state} {postal}")
    endpoints = {address_text(f"{n} {name} {city} {state} {postal}"): f"{n} {name}" for n in (start, end)}
    addresses = set()
    for anchor in page.select('a[href]', limit=1200):
        label = anchor.get_text(" ", strip=True)
        # A separately identified mailing address in the same link is not the entrance.
        label = re.sub(r"\bP\.?\s*O\.?\s+Box\s+[0-9]+\s*\(mailing address\)", "", label, flags=re.I)
        label = re.sub(r"\(street address\)", "", label, flags=re.I)
        if address_text(label) == expected_label:
            addresses.add(endpoints.get(address_text(search_address(anchor["href"]) or "")))
    return next(iter(addresses)) if len(addresses) == 1 else None
