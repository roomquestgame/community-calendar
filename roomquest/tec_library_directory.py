"""Match an occurrence's named library to its publisher's first-party directory."""

import json
import re
from urllib.parse import urlsplit, urlunsplit

from bs4 import BeautifulSoup

from roomquest.forward_geocoder import canonical
from roomquest.venue_resolver import json_nodes, structured_address, words


# Keep the house number, directions, units and street suffix in the comparison.
ORDINALS = dict(zip("first second third fourth fifth sixth seventh eighth ninth tenth".split(),
                    "1st 2nd 3rd 4th 5th 6th 7th 8th 9th 10th".split()))
CONFLICT = re.compile(
    r"\b(?:virtual|webinar|zoom|off[- ]?site|field trip|system[- ]wide|all branches|"
    r"cancelled|canceled|postponed|online event|online only|via telephone|no longer|"
    r"moved (?:from|to)|relocated|instead of|not (?:be |being )?held at)\b", re.I)
MEETING = r"(?:join us at|meet(?:s|ing)? at|held (?:at|in)|take[s]? place at|location|venue) (?:the )?"
GENERIC = {"library", "main", "branch", "public", "the", "county", "system", "all", "central"}


def site_url(feed):
    parts = urlsplit(feed)
    site = parts.path.split("/wp-json/", 1)[0] if "/wp-json/" in parts.path else parts.path
    if site.endswith("/index.php"):
        site = site.removesuffix("/index.php")
    return urlunsplit((parts.scheme, parts.netloc, site.rstrip("/") + "/", "", ""))


def directory(html, site):
    soup = BeautifulSoup(html[:750_000], "html.parser")
    places = set()
    for script in soup.select('script[type="application/ld+json"]', limit=32):
        try:
            data = json.loads(script.string or script.get_text())
            for parent in json_nodes(data):
                owner = parent.get("url")
                if (parent.get("@type") != "Library" or not isinstance(owner, str)
                        or owner.rstrip("/") != site.rstrip("/")):
                    continue
                departments = parent.get("department", [])
                if not isinstance(departments, list) or len(departments) > 100:
                    continue
                for branch in [parent, *departments]:
                    if not isinstance(branch, dict) or branch.get("@type") != "Library":
                        continue
                    address = branch.get("address")
                    name = branch.get("name")
                    if not isinstance(name, str) or not 3 <= len(name) <= 150 or not structured_address(address):
                        continue
                    street, city, state, postal = (address.get(key) for key in
                        ("streetAddress", "addressLocality", "addressRegion", "postalCode"))
                    if (all(isinstance(v, str) and 0 < len(v) <= 120 for v in (street, city, state, postal))
                            and re.fullmatch(r"[A-Z]{2}", state) and re.fullmatch(r"\d{5}(?:-\d{4})?", postal)):
                        places.add((name, street.strip(" ,"), city, state, postal))
        except (ValueError, TypeError, RecursionError):
            continue
    return places


def street_key(street):
    return [ORDINALS.get(token, token) for token in canonical(street).split()]


def branch_label(name):
    return " ".join(w for w in words(name).split() if w not in GENERIC)


def candidate(row):
    facts = row.get("collector_event_content_v1", {}).get("facts", {})
    if not facts or row.get("lat") is not None or row.get("lng") is not None:
        return False
    if facts.get("venue_name"):
        return not (facts.get("venue_address") and facts.get("venue_city") and facts.get("venue_region"))
    # A nonempty but unnamed original place cannot be replaced by a branch.
    venue_fields = ("provider_venue_id", "venue_address", "venue_city", "venue_region",
                    "venue_postal_code", "venue_country")
    return not row.get("venue_name") and not any(facts.get(k) for k in venue_fields)


def same_occurrence_place(row, place):
    name, street, city, state, postal = place
    facts = row["collector_event_content_v1"]["facts"]
    location = facts.get("venue_name")
    if location:
        # Complete only missing components. An explicit, different publisher value wins.
        return (words(name) == words(location)
                and (not facts.get("venue_address") or street_key(facts["venue_address"]) == street_key(street))
                and (not facts.get("venue_city") or words(facts["venue_city"]) == words(city))
                and (not facts.get("venue_region") or words(facts["venue_region"]) == words(state))
                and (not facts.get("venue_postal_code") or facts["venue_postal_code"] == postal)
                and (not facts.get("venue_country") or words(facts["venue_country"]) in
                     {"us", "usa", "united states", "united states of america"}))
    label = branch_label(name)
    if not label:
        return False
    title = words((row.get("title") or "").replace("@", " at "))
    text = words(row.get("description"))
    # Place language specific to this event. A pickup location, organizer's name,
    # city, or category alone does not establish where an event takes place.
    variants = {words(name), label + " library", label + " branch", label + " branch library"}
    # Some directories distinguish the Main Library with a following town.
    if re.match(r"^main library\s+[—–-]\s+", name, re.I):
        variants.add("main library")
    suffix = "(?:" + "|".join(re.escape(v) for v in variants) + r")\b"
    if re.search(r"\b" + MEETING + suffix, text) or re.search(r"\b(?:at|in) (?:the )?" + suffix, title):
        return True
    categories = {words(category) for category in facts.get("publisher_categories", [])}
    return bool(label in categories and (
        re.search(r"\bat (?:the )?" + suffix + r" and join us\b", text)
        or (any(title.startswith(v + " ") for v in variants)
            and not re.search(r"\b(?:at|venue|location|meet at|held in)\b", title + " " + text))))


def enrich(rows, source, fetch):
    site = site_url(source["feed_url"])
    pending = [row for row in rows if candidate(row)
               and urlsplit(row.get("event_url") or "").netloc == urlsplit(site).netloc
               and not CONFLICT.search((row.get("title") or "") + " " + (row.get("description") or ""))]
    if not pending:
        return
    if "library" not in words(source.get("publisher_name")).split() and not any(
            "library" in words(row.get(field)).split() for row in pending
            for field in ("venue_name", "title", "description")):
        return
    from roomquest.preview_worker import PreviewError
    try:
        places = directory(fetch(site, "text/html"), site)
    except PreviewError as exc:
        if str(exc) in {"robots_denied", "publisher_http_404", "publisher_http_403", "redirect_host_not_approved"}:
            return
        raise  # A temporary network failure cannot replace a previous complete snapshot.
    for row in pending:
        matches = [place for place in places if same_occurrence_place(row, place)]
        if len(matches) != 1:
            continue
        name, street, city, state, postal = matches[0]
        row["venue_name"] = row.get("venue_name") or name
        row["venue_city"] = city
        row["venue_address"] = f"{street}, {city}, {state} {postal}"
        row["occurrence_venue_evidence"] = {"url": site, "method": "publisher_library_directory"}
