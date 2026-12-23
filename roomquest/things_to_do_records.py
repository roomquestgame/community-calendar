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
MAX_PAGE_RECORDS = 60
FINISH_BATCH = 15

PLACE = re.compile(r"\b(park|parks|garden|gardens|nature center|center|centre|farm|preserve|museum|"
                   r"library|sportsplex|complex|fields?|lake|plantation|estate|store|area|"
                   r"recreation center|community center|heritage area)\b", re.I)
AT = re.compile(r"^.+?\s+at\s+(?:the\s+)?(.{3,200})$", re.I)
INSIDE = re.compile(r"\((?:in|at|within)\s+(?:the\s+)?([^()]{3,200})\)", re.I)
STREET = re.compile(r"^\s*(\d{1,6}\s+[^,]{2,120})")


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
