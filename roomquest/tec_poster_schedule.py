"""Remove a copied schedule heading when the dated event poster confirms the current occurrence."""

import calendar
from datetime import date, datetime
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.event_description import description


MONTHS = {label.lower(): month for month in range(1, 13)
          for label in (calendar.month_name[month], calendar.month_abbr[month])}
MONTH_PATTERN = "|".join(MONTHS)
POSTER_DATE = re.compile(rf"\b({MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", re.I)
OLD_HEADING = re.compile(
    rf"(?P<weekday>\w+),?\s+(?P<month>{MONTH_PATTERN})\s+(?P<day>\d{{1,2}})"
    r"\s+at\s+(?P<start>\d{1,2}:\d{2})\s*(?P<start_half>[ap]m)?\s*[–—-]\s*"
    r"(?P<end>\d{1,2}:\d{2})\s*(?P<end_half>[ap]m)", re.I)


def cleaned_description(row, original_html, matched_alt):
    """Only called with an event-specific poster already verified for this occurrence and venue."""
    if not isinstance(matched_alt, str) or not isinstance(original_html, str):
        return None
    dates = POSTER_DATE.findall(matched_alt)
    if len(dates) != 1 or re.search(r"\d", POSTER_DATE.sub("", matched_alt)):
        return None
    facts = row.get("collector_event_content_v1", {}).get("facts", {})
    try:
        zone = ZoneInfo(facts["source_timezone"])
        start, end = (datetime.fromisoformat(facts[key]) for key in ("starts_at_utc", "ends_at_utc"))
        if start.utcoffset() is None or end.utcoffset() is None:
            return None
        start, end = start.astimezone(zone), end.astimezone(zone)
    except (KeyError, TypeError, ValueError, ZoneInfoNotFoundError):
        return None
    month, day = dates[0]
    if start.date() != end.date() or (MONTHS[month.lower()], int(day)) != (start.month, start.day):
        return None

    body = BeautifulSoup(original_html, "html.parser")
    headings = body.find_all(["h1", "h2", "h3", "h4", "h5", "h6"], limit=2)
    if len(headings) != 1:
        return None
    heading = headings[0]
    previous = heading.find_previous_sibling()
    if previous is None or previous.name != "p" or previous.get_text(strip=True):
        return None
    images = previous.find_all("img", limit=2)
    if len(images) != 1 or images[0].get("alt", "").strip() != matched_alt.strip():
        return None
    if previous.find_previous_sibling() is not None or heading.find_next_sibling("p") is None:
        return None

    old = OLD_HEADING.fullmatch(" ".join(heading.stripped_strings))
    if not old:
        return None
    try:
        old_date = date(start.year, MONTHS[old["month"].lower()], int(old["day"]))
        if old_date > start.date():
            old_date = old_date.replace(year=start.year - 1)
        old_start = datetime.strptime(old["start"] + (old["start_half"] or old["end_half"]), "%I:%M%p").time()
        old_end = datetime.strptime(old["end"] + old["end_half"], "%I:%M%p").time()
    except ValueError:
        return None
    if (not 0 < (start.date() - old_date).days <= 56
            or old_date.strftime("%A").casefold() != old["weekday"].casefold()
            or (old_start, old_end) != (start.time(), end.time())
            or description(original_html) != row.get("description")):
        return None
    heading.decompose()
    return description(str(body)) or None
