"""Publisher-evidenced Google Calendar subscriptions."""
from base64 import urlsafe_b64decode
from binascii import Error as Base64Error
from urllib.parse import parse_qs, quote, unquote, urlsplit
import re

GOOGLE_HOSTS = {"calendar.google.com", "www.google.com"}
CALENDAR_ID = re.compile(r"[A-Za-z0-9._+\-]{1,160}@[A-Za-z0-9.\-]{1,120}")
PUBLIC_PATH = re.compile(r"/calendar/ical/([^/]+)/public/basic[.]ics")


def _decode(value):
    try:
        return urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode("ascii")
    except (ValueError, Base64Error):
        return ""


def subscriptions(link):
    """Use exact Google calendar links. Ignore individual-event exports."""
    try:
        url = urlsplit(link)
        if (url.scheme != "https" or url.netloc.lower() not in GOOGLE_HOSTS
                or url.fragment):
            return ()
        direct = PUBLIC_PATH.fullmatch(url.path)
        params = parse_qs(url.query, max_num_fields=64)
        if direct and not url.query:
            values = [unquote(direct[1])]
        elif url.path == "/calendar/embed":
            values = [v if CALENDAR_ID.fullmatch(v) else _decode(v)
                      for v in params.get("src", ())]
        elif url.path == "/calendar/event":
            # This is the organizer's published Google event detail link. Its
            # calendar identity is only usable after probing the public feed.
            values = []
            for event in params.get("eid", ()):
                parts = _decode(event).split()
                if len(parts) == 2:
                    value = parts[1]
                    values.append(value[:-2] + "@group.calendar.google.com"
                                  if value.endswith("@g") else value)
        else:
            return ()
    except (ValueError, TypeError):
        return ()
    return tuple(dict.fromkeys(
        "https://calendar.google.com/calendar/ical/" + quote(value, safe="") + "/public/basic.ics"
        for value in values if CALENDAR_ID.fullmatch(value)
    ))
