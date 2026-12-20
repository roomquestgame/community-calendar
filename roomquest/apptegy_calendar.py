"""Public Apptegy/Thrillshare iCalendar export contract, independent of tenant.

The published export supplies one VTIMEZONE but omits TZID on finite event
times. Use that explicit IANA clock only for this provider's export operation.
No organisation IDs, cities, guessed time zones or network requests are used.
"""
import re
from urllib.parse import parse_qsl, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def is_subscription(url):
    try:
        p = urlsplit(url)
        params = parse_qsl(p.query, keep_blank_values=True, max_num_fields=20)
        return bool(p.scheme == 'https'
                    and p.netloc == 'thrillshare-cmsv2.services.thrillshare.com'
                    and not p.fragment
                    and re.fullmatch(r'/api/v4/o/[1-9][0-9]*/cms/events/generate_ical', p.path)
                    and len({k for k, _ in params}) == len(params)
                    and all(k in {'filter_ids', 'section_ids'}
                            and re.fullmatch(r'(?:[0-9]+(?:,[0-9]+)*)?', v)
                            for k, v in params))
    except (ValueError, TypeError):
        return False


def declared_timezone(calendar, source):
    from roomquest.registration_formats import source_key
    url = source.get('feed_url') or source.get('url') or ''
    if (not is_subscription(url) or source.get('source_key') != source_key(url)
            or str(calendar.get('PRODID', '')) != 'icalendar-ruby'):
        return None
    zones = calendar.walk('VTIMEZONE')
    if len(zones) != 1 or isinstance(zones[0].get('TZID'), list):
        raise ValueError('calendar_timezone_unresolved')
    name = str(zones[0].get('TZID', '')).strip()
    try:
        ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError('calendar_timezone_unresolved') from None
    return name
