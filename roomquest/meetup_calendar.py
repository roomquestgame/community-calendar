"""Join public Meetup calendar venue facts to exact iCalendar occurrences."""
import json
import math
import re
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

GROUP_FEED = re.compile(r"https://www[.]meetup[.]com/([a-z0-9][a-z0-9-]{0,99})/events/ical/")


def calendar_page(feed_url):
    group = GROUP_FEED.fullmatch(feed_url)
    return f"https://www.meetup.com/{group[1]}/events/calendar/" if group else None


def _page_props(html):
    script = BeautifulSoup(html or "", "html.parser").find("script", id="__NEXT_DATA__")
    props = json.loads(script.string)["props"]["pageProps"] if script and script.string else {}
    return props if isinstance(props, dict) else {}


def _matches_occurrence(event, row, event_id):
    if not isinstance(event, dict) or event.get("id") != event_id:
        return False
    if str(event.get("eventUrl") or "").rstrip("/") != row["event_url"].rstrip("/"):
        return False
    try:
        start = datetime.fromisoformat(event["dateTime"])
        return start.tzinfo is not None and start == datetime.fromisoformat(row["starts_at"])
    except (KeyError, TypeError, ValueError):
        return False


def _publisher_coordinates(html, row, event_id, venue):
    event = _page_props(html).get("event")
    if not _matches_occurrence(event, row, event_id) or event.get("isOnline") is True:
        return None
    location = event.get("venue")
    keys = ("id", "name", "address", "city", "state", "country")
    if not isinstance(location, dict) or any(location.get(key) != venue.get(key) for key in keys):
        return None
    lat, lng = location.get("lat"), location.get("lng")
    if not all(type(value) in (int, float) and math.isfinite(value) for value in (lat, lng)):
        return None
    return (lat, lng) if -90 <= lat <= 90 and -180 <= lng <= 180 and (lat or lng) else None


def _utc_start(row):
    value = datetime.fromisoformat(row["starts_at"])
    if value.tzinfo is None:
        raise ValueError("Meeting start requires an explicit zone")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _record_point(member, event_id, anchor, anchor_id, venue, feed_url, coords):
    # Do not relabel the original ICS GEO. Keep separate, hashed publisher-detail
    # evidence only on the registered iCalendar staging path.
    semantics = member.get("source_semantics_v1")
    venue_id = str(venue.get("id") or "")
    if (not isinstance(semantics, dict) or semantics.get("version") != 1
            or semantics.get("is_all_day") is not False
            or semantics.get("source_latitude") is not None
            or semantics.get("source_longitude") is not None
            or semantics.get("original_uid") != f"event_{event_id}@meetup.com"
            or not GROUP_FEED.fullmatch(feed_url)
            or not re.fullmatch(r"[0-9]{1,30}", venue_id)):
        return
    try:
        proof = {
            "version": 1,
            "feed_url": feed_url,
            "event_id": event_id,
            "event_url": member["event_url"].rstrip("/"),
            "starts_at_utc": _utc_start(member),
            "anchor_event_id": anchor_id,
            "anchor_event_url": anchor["event_url"].rstrip("/"),
            "anchor_starts_at_utc": _utc_start(anchor),
            "venue_id": venue_id,
            "venue_name": member["venue_name"],
            "venue_address": member["venue_address"],
            "venue_city": member["venue_city"],
            "latitude": format(Decimal(str(coords[0])), "f"),
            "longitude": format(Decimal(str(coords[1])), "f"),
        }
    except (KeyError, TypeError, ValueError):
        return
    semantics["meetup_venue_point"] = proof


def apply_venues(records, feed_url, html, fetch_detail=None):
    """Keep ICS membership and identity. Only add event-specific street facts."""
    state = _page_props(html).get("__APOLLO_STATE__", {})
    if not isinstance(state, dict):
        return
    event_path = urlsplit(feed_url).path.removesuffix("ical/")
    venues = {}
    for row in records:
        if row.get("venue_address"):
            continue
        event_url = row.get("event_url") or ""
        match = re.fullmatch(r"https://www[.]meetup[.]com" + re.escape(event_path)
                            + r"([0-9]+)/?", event_url)
        if not match:
            continue
        event = state.get("Event:" + match[1])
        if not _matches_occurrence(event, row, match[1]) or event.get("isOnline") is not False:
            continue
        ref = event.get("venue")
        if not isinstance(ref, dict) or not isinstance(ref.get("__ref"), str) or not ref["__ref"].startswith("Venue:"):
            continue
        venue = state.get(ref["__ref"])
        if (not isinstance(venue, dict) or venue.get("__typename") != "Venue"
                or ref["__ref"] != "Venue:" + str(venue.get("id") or "")):
            continue
        name, address, city, region, country = (
            str(venue.get(key) or "").strip() for key in ("name", "address", "city", "state", "country"))
        if not name or not city or not re.match(r"^\d+[\w-]*\s+\S", address):
            continue
        if country and not re.fullmatch(r"[A-Za-z]{2}", country):
            continue
        row.update(venue_name=name[:200], venue_city=city[:100],
                   venue_address=", ".join(part for part in (address, city, region, country.upper()) if part)[:400])
        venues.setdefault(ref["__ref"], (venue, []))[1].append((row, match[1]))
    if fetch_detail is None:
        return
    # One independently verified detail is enough for the exact same Meetup
    # venue reference in the current calendar response. Keep the probe bounded.
    for venue, members in list(venues.values())[:2]:
        row, event_id = members[0]
        try:
            coords = _publisher_coordinates(fetch_detail(row["event_url"]), row, event_id, venue)
        except (TypeError, KeyError, ValueError):
            continue
        if coords:
            for member, member_id in members:
                semantics = member.get("source_semantics_v1")
                # Existing publisher GEO is authoritative, not the detail-page point.
                if isinstance(semantics, dict) and (semantics.get("source_latitude") is not None
                        or semantics.get("source_longitude") is not None):
                    continue
                member["lat"], member["lng"] = coords
                _record_point(member, member_id, row, event_id, venue, feed_url, coords)
                if member.get("reason") == "missing_verified_venue_geo":
                    member["reason"] = None

