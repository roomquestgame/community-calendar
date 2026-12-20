"""Reviewed Grand Island library export, using its declared calendar clock.

The official subscription at /o/gipl/events exports finite floating timestamps
and one America/Chicago VTIMEZONE, but no X-WR-TIMEZONE or event TZIDs.
This is not a generic interpretation of otherwise-floating RFC 5545 values.
"""
from hashlib import md5

URL = ('https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/25933/'
       'cms/events/generate_ical?filter_ids&section_ids')
KEY = 'municipal_' + md5(('feed_registration:' + URL).encode()).hexdigest()[:24]
ZONE = 'America/Chicago'


def prepare_calendar(calendar, source):
    if ((source.get('feed_url') or source.get('url')) != URL
            or source.get('source_key') != KEY):
        return False
    zones = calendar.walk('VTIMEZONE')
    if (str(calendar.get('PRODID', '')) != 'icalendar-ruby' or len(zones) != 1
            or str(zones[0].get('TZID', '')) != ZONE
            or calendar.get('X-WR-TIMEZONE') not in (None, ZONE)):
        raise ValueError('thrillshare_calendar_timezone_contract_changed')
    if any(key in event for event in calendar.walk('VEVENT')
           for key in ('RRULE', 'RDATE', 'EXDATE', 'RECURRENCE-ID', 'EXRULE')):
        raise ValueError('thrillshare_finite_calendar_contract_changed')
    # The existing normalizer performs DST ambiguity/nonexistence checks and
    # leaves explicit TZIDs, UTC values and DATE-only notices unchanged.
    calendar['X-WR-TIMEZONE'] = ZONE
    calendar.subcomponents = [component for component in calendar.subcomponents
                              if component.name != 'VEVENT' or not str(
                                  component.get('SUMMARY', '')).strip().casefold().startswith('library closed:')]
    return True
