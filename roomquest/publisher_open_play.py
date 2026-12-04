"""Confirm on-site open-play sessions against a publisher's public hours."""

import re
from datetime import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from bs4 import BeautifulSoup

from roomquest.venue_discovery import venue_proof

DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
HOURS = re.compile(
    r"\b(" + "|".join(DAYS) + r")\s+"
    r"(\d{1,2})\s*:\s*(\d{2})\s*(am|pm)?\s*[-–—]\s*"
    r"(\d{1,2})\s*:\s*(\d{2})\s*(am|pm)\b", re.I,
)
OPEN_PLAY = re.compile(r"\b(?:free|open) play\b[^.!?]{0,160}\b(?:during|throughout) (?:our )?open hours\b", re.I)


def _hour(hour, minute, period):
    hour, minute = int(hour), int(minute)
    if 1 <= hour <= 12 and minute < 60:
        return time(hour % 12 + (12 if period.lower() == "pm" else 0), minute)
    return None


def open_play_candidates(html, url, publisher, source, pending):
    """The site must confirm both the location and the advertised activity hours."""
    if not all(publisher.get(key) for key in ("name", "address", "website")):
        return
    lead = {**publisher, "origin": "discovery"}
    if venue_proof(html, url, lead) != "name_and_street":
        return
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.select("script,style,noscript"):
        tag.decompose()
    text = " ".join(soup.stripped_strings)
    if not OPEN_PLAY.search(text):
        return
    hours = {}
    for match in HOURS.finditer(text):
        weekday, start_hour, start_minute, start_period, end_hour, end_minute, end_period = match.groups()
        start = _hour(start_hour, start_minute, start_period or end_period)
        end = _hour(end_hour, end_minute, end_period)
        if start is not None and end is not None and start < end:
            hours.setdefault(DAYS.index(weekday.lower()), set()).add((start, end))
    feed_url = source.get("feed_url") or source.get("url")
    for key, row in pending.items():
        title, instant = key
        if title != "open play" or row.get("description") or row.get("event_url") != feed_url:
            continue
        try:
            local = instant.astimezone(ZoneInfo(row.get("timezone") or source.get("timezone")))
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            continue
        slots = hours.get(local.weekday(), set())
        if len(slots) == 1 and local.time() == next(iter(slots))[0]:
            yield key, (publisher["name"], publisher["address"]), url
