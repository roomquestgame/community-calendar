"""Join public Meetup calendar venue facts to exact iCalendar occurrences."""
import json
import re
from datetime import datetime
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

GROUP_FEED = re.compile(r"https://www[.]meetup[.]com/([a-z0-9][a-z0-9-]{0,99})/events/ical/")


def calendar_page(feed_url):
    group = GROUP_FEED.fullmatch(feed_url)
    return f"https://www.meetup.com/{group[1]}/events/calendar/" if group else None


def apply_venues(records, feed_url, html):
    """Keep ICS membership and identity. Only add event-specific street facts."""
    script = BeautifulSoup(html, "html.parser").find("script", id="__NEXT_DATA__")
    if not script or not script.string:
        return
    state = json.loads(script.string)["props"]["pageProps"]["__APOLLO_STATE__"]
    event_path = urlsplit(feed_url).path.removesuffix("ical/")
    for row in records:
        if row.get("venue_address"):
            continue
        event_url = row.get("event_url") or ""
        match = re.fullmatch(r"https://www[.]meetup[.]com" + re.escape(event_path)
                            + r"([0-9]+)/?", event_url)
        if not match:
            continue
        event = state.get("Event:" + match[1])
        if not isinstance(event, dict) or event.get("id") != match[1] or event.get("isOnline") is not False:
            continue
        if str(event.get("eventUrl") or "").rstrip("/") != event_url.rstrip("/"):
            continue
        try:
            source_start = datetime.fromisoformat(event["dateTime"])
            if source_start.tzinfo is None or source_start != datetime.fromisoformat(row["starts_at"]):
                continue
        except (KeyError, TypeError, ValueError):
            continue
        ref = event.get("venue")
        if not isinstance(ref, dict) or not isinstance(ref.get("__ref"), str) or not ref["__ref"].startswith("Venue:"):
            continue
        venue = state.get(ref["__ref"])
        if not isinstance(venue, dict) or venue.get("__typename") != "Venue":
            continue
        name, address, city, region, country = (
            str(venue.get(key) or "").strip() for key in ("name", "address", "city", "state", "country"))
        if not name or not city or not re.match(r"^\d+[\w-]*\s+\S", address):
            continue
        if country and not re.fullmatch(r"[A-Za-z]{2}", country):
            continue
        row.update(venue_name=name[:200], venue_city=city[:100],
                   venue_address=", ".join(part for part in (address, city, region, country.upper()) if part)[:400])
