"""Venue fields and duplicate removal for staged things-to-do records (EVE-219 v6).

Venue information is derived only from the record's own title and location
text, which already came from the publisher page. Nothing here fetches, guesses
or adds a fact the page did not state; an underivable venue stays absent.
"""
import re

# Shared page and save limits (2026-12-23). One page may yield at most
# MAX_PAGE_RECORDS activities. The database saves each activity through the
# category trigger (~80 ms a row) inside the collector's 3 s statement limit, so
# the worker saves a large page in FINISH_BATCH-sized "stage" calls under the
# same lease and sends the last batch with "finish". Every reader inherits this:
# a reader only decides what is on the page, never how it is saved.
# Raised from 60 to 150 (owner request 2026-12-28, Boston's one-page park table):
# 150 records are 9 stage batches and a finish; the database allows 10 stages.
MAX_PAGE_RECORDS = 150
FINISH_BATCH = 15
# Record continuation (owner request 2026-12-31, Austin's ~380-park table): a
# reader may find up to READ_LIMIT records on one page. Each claim saves the
# next MAX_PAGE_RECORDS of them, in page order, and reports where the next
# slice starts; the database keeps that offset on the page and queues it again
# at once, so a long one-page directory is read in slices across claims.
READ_LIMIT = 3000

PLACE = re.compile(r"\b(park|parks|garden|gardens|nature center|center|centre|farm|preserve|museum|"
                   r"library|sportsplex|complex|fields?|lake|plantation|estate|store|area|"
                   r"recreation center|community center|heritage area)\b", re.I)
AT = re.compile(r"^.+?\s+at\s+(?:the\s+)?(.{3,200})$", re.I)
INSIDE = re.compile(r"\((?:in|at|within)\s+(?:the\s+)?([^()]{3,200})\)", re.I)
# One house number, shared by every reader and check (owner request 2026-12-29):
# plain digits ("1479"), a Queens-style hyphenated number or a range ("4-44",
# "95-111"), and a capital letter written onto the number ("1A", "19P").
# Ordinals ("2nd Avenue") and route numbers ("Route 117") are not house numbers.
HOUSE_NUMBER = r"\d{1,6}(?:-\d{1,6})?[A-Z]?"
STREET = re.compile(r"^\s*(" + HOUSE_NUMBER + r"\s+[^,]{2,120})")
# A route number written in brackets after a street (owner request 2026-12-29):
# "712 Kitchawan Rd. (Route 134), Ossining" (Westchester County Parks),
# "(Rte. 9A)", "(Rt 6)", "(NY-22)", "(NY Route 100)", "(US-1)", "(US Route 9W)",
# "(State Route 17)", "(SR 28)", "(County Road 5)", "(CR 11)", "(Hwy 41)",
# "(Route 35 North)". It names the same road, so every reader drops it before
# matching an address; any other bracket ("(rear entrance)", "(Exit 5)") stays.
_ROUTE_WORD = r"(?i:route|rte\.?|rt\.?|highway|hwy\.?|road|rd\.?)"
_ROUTE_PREFIX = r"(?:[A-Z]{2}|U\.S\.|(?i:state|county|interstate))"
ROUTE_ALIAS = re.compile(
    r"[ \t]*\(\s*(?:" + _ROUTE_PREFIX + r"[ \t-]*" + _ROUTE_WORD + r"?|" + _ROUTE_WORD + r")"
    r"[ \t-]*\d{1,4}[A-Z]?(?:[ \t]+(?i:north|south|east|west|[NSEW]))?\s*\)")


def drop_route_alias(text):
    """Text with bracketed route numbers removed: "712 Kitchawan Rd. (Route 134), Ossining"
    -> "712 Kitchawan Rd., Ossining". Shared by every address reader."""
    return ROUTE_ALIAS.sub("", text) if isinstance(text, str) else text


def norm(value):
    value = str(value or "").casefold().replace("&", " and ")
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    return re.sub(r"^the ", "", value)


def street(value):
    match = re.match(r"^(\d+ [a-z0-9]+(?: [a-z0-9]+)?)", norm(value))
    return match.group(1) if match else None


def derive_venue(title):
    """The named place an activity belongs to, or None when the title does not say."""
    if not isinstance(title, str) or not title.strip():
        return None
    title = " ".join(title.split())
    inside = INSIDE.search(title)
    if inside:
        return inside.group(1).strip()
    at = AT.match(title)
    if at:
        return at.group(1).strip()
    if PLACE.search(title):
        return title
    return None


def annotate(records, method="template"):
    """Add venue/address fields from the record itself; keep existing values."""
    for record in records:
        record.setdefault("extraction_method", method)
        if not record.get("venue_name"):
            venue = derive_venue(record.get("title"))
            if venue:
                record["venue_name"] = venue
        if not record.get("street_address"):
            match = STREET.match(record.get("location_text") or "")
            if match:
                record["street_address"] = match.group(1).strip()
    return records


def dedupe(records):
    """One record per place on a page: same title at the same location or street."""
    out, seen = [], set()
    for record in records:
        title = norm(record.get("title"))
        keys = {(title, norm(record.get("location_text")))}
        road = street(record.get("location_text"))
        if road:
            keys.add((title, road))
        if keys & seen:
            continue
        seen |= keys
        out.append(record)
    return out


def covered_links(links, records):
    """Links whose place a listing record on this page already holds in full (2026-12-26).

    A directory card that gives a place's name, its own page and a street
    address is a complete activity. Fetching that page again costs one of the
    window's new-page reservations and adds nothing, so such links are left
    out of the page's discovered links. Pagination and other links stay.
    """
    from roomquest.things_to_do_search import canonical_url
    done = {canonical_url(r.get("source_url") or "") for r in records
            if r.get("evidence_level") == "listing" and r.get("street_address")
            and r.get("source_url") and r.get("source_url") != r.get("extracted_from_url")}
    done.discard(None)
    return [link for link in links if canonical_url(link) not in done]
