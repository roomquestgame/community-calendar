"""Closed admission for explicitly supplied public iCalendar subscriptions.

The owner-approved feed-client policy is separate from HTML link traversal.
A URL shape is only a candidate: transport still checks access, DNS, pacing,
limits and the complete VCALENDAR body before any registration or staging.
No user type hint, arbitrary API route, or HTML response grants this mode.
"""
from collections import Counter
import ipaddress
import re
from urllib.parse import parse_qsl, unquote, urlsplit

from icalendar import Calendar


POLICY_VERSION = "published_ical_subscription_v1"
_PRIVATE_KEYS = frozenset((
    "token", "access_token", "auth", "authorization", "api_key", "apikey",
    "key", "secret", "password", "signature", "sig", "credential",
))
_EVENT_KEYS = frozenset(("eventid", "event_id", "eid", "tribe_event_id", "post_id"))
_PRIVATE_PATH = re.compile(r"(?:^|/)(?:admin|login|auth|account|private(?:-[^/]*)?|secret)(?:/|$)", re.I)
_EVENT_PATH = re.compile(r"/(?:event|events/(?:event|detail)|wp-json/tribe/events/v1/events)/[^/]+", re.I)


def is_calendar_subscription_url(url):
    """Recognize public subscription operations, never infer or generate one."""
    if not isinstance(url, str) or len(url) > 1000 or any(ord(c) < 33 for c in url):
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        if (parts.scheme != "https" or parts.username or parts.password or parts.fragment
                or parts.port not in (None, 443) or len(host) > 253
                or host.endswith((".local", ".internal", ".localhost", "."))
                or not re.fullmatch(r"[a-zA-Z0-9.-]+", host) or "." not in host
                or any(not label or len(label) > 63 for label in host.split("."))):
            return False
        try:
            ipaddress.ip_address(host)
            return False
        except ValueError:
            pass
        path = unquote(parts.path).lower()
        params = parse_qsl(parts.query, keep_blank_values=True)
        keys = {key.lower() for key, _ in params}
        if (_PRIVATE_PATH.search(path) or _EVENT_PATH.search(path)
                or keys & (_PRIVATE_KEYS | _EVENT_KEYS)
                or any(key.lower().startswith(("x-amz-", "x-goog-")) for key, _ in params)):
            return False
        # Preserve repeated selectors. Only an exact single export flag qualifies.
        ical = [value for key, value in params if key.lower() == "ical"]
        if ical and re.search(r"/events/[1-9][0-9]{2,}/?$", path):
            return False
        feed = [value for key, value in params if key.lower() == "feed"]
        from roomquest.apptegy_calendar import is_subscription as apptegy_subscription
        from roomquest.livewhale_subscription import is_subscription as livewhale_subscription
        return bool(
            apptegy_subscription(url) or livewhale_subscription(url)
            or path.endswith(".ics") or ical == ["1"]
            or path.rstrip("/") == "/events/feed/ical"
            or path.endswith("/ical_subscribe.php")
            or (path.endswith("/icalendar.aspx") and feed == ["calendar"])
            or path.rstrip("/").endswith(("/events/ical", "/calendar/ical", "/events/ical-feed"))
            or re.fullmatch(r"/api/feeds/ics/[^/]+/?", path)
        )
    except (ValueError, TypeError):
        return False


def valid_subscription_redirect(original, target):
    """Do not turn a feed download into cross-host or HTML/API discovery."""
    if not is_calendar_subscription_url(original) or not is_calendar_subscription_url(target):
        return False
    source, destination = urlsplit(original), urlsplit(target)
    return (source.hostname == destination.hostname
            and Counter(parse_qsl(source.query, keep_blank_values=True))
            == Counter(parse_qsl(destination.query, keep_blank_values=True)))


def validate_calendar_subscription(body):
    """Require one complete published calendar; never recover links from HTML."""
    if not isinstance(body, str):
        raise ValueError("calendar_subscription_content_required")
    value = body.lstrip("\ufeff \t\r\n")
    if not value.upper().startswith("BEGIN:VCALENDAR"):
        raise ValueError("calendar_subscription_content_required")
    if not value.rstrip().upper().endswith("END:VCALENDAR"):
        raise ValueError("invalid_ical")
    try:
        calendars = Calendar.from_ical(value, multiple=True)
        if (len(calendars) != 1 or calendars[0].name != "VCALENDAR"
                or str(calendars[0].get("VERSION")) != "2.0"
                or calendars[0].errors):
            raise ValueError("invalid_ical")
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError) as exc:
        raise ValueError("invalid_ical") from exc
    method = calendars[0].get("METHOD", "")
    if isinstance(method, list):
        raise ValueError("invalid_ical")
    if str(method).upper() in {
            "REQUEST", "REPLY", "CANCEL", "COUNTER", "DECLINECOUNTER"}:
        raise ValueError("single_event_page")
