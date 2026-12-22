"""Bounded publisher-detail fallback for a self-contained venue/date HTML card.

Uses one exact event-title heading, a named venue linked to the publisher's
location page, a same-date clock and the matching official venue address.
The date in the permalink must agree with the displayed month/day. Multi-date
programs with no individually verifiable start are deliberately not generated.
"""
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from roomquest.mapsee_adapter import record
from roomquest.registered_native_content import attach, retain_html_schedule

# Verified civil-time jurisdictions, independent of publisher/URL. Texas
# spans multiple time zones: do not infer a zone from its state alone.
LOCALITY_ZONES = {
    ('amarillo', 'TX'): 'America/Chicago',
    ('canyon', 'TX'): 'America/Chicago',
}


def read(source, soup, url):
    path = urlsplit(url).path
    match = re.fullmatch(r'/event/[a-z0-9-]+-(20[0-9]{2}-[01][0-9]-[0-3][0-9])/?', path)
    if not match:
        return None
    names = soup.select('main h2.fl-heading')
    venues = soup.select('main a.event-info-location[href]')
    date_widgets = [x for x in soup.select('main .fl-module-html')
                    if re.match(r'^[A-Z][a-z]+\s+\d{1,2}\b', x.get_text(' ', strip=True))]
    if len(names) != 1 or len(venues) != 1 or len(date_widgets) != 1:
        return None
    name = names[0].get_text(' ', strip=True)
    venue = venues[0].get_text(' ', strip=True)
    location_link = urlsplit(venues[0]['href'])
    if (not name or not venue or location_link.hostname != urlsplit(url).hostname
            or not location_link.path.startswith('/location/')):
        return None

    # The exact day, not merely the URL, must be written on the detail page.
    text = date_widgets[0].get_text(' ', strip=True)
    date_prefix = re.match(
        r'^([A-Z][a-z]+)\s+(\d{1,2})(?:,\s*(20\d{2}))?\s+(\d{1,2}:\d{2}\s*[ap]m)\s*-\s*'
        r'(\d{1,2}:\d{2}\s*[ap]m)$', text, re.I)
    if not date_prefix:
        # A multi-month or recurring program does not provide individual dates.
        if re.search(r'\s-\s+[A-Z][a-z]+\s+\d{1,2}', text):
            return []
        return None
    try:
        first_day = datetime.strptime(
            (date_prefix[3] or match[1][:4]) + ' ' + date_prefix[1] + ' ' + date_prefix[2],
            '%Y %B %d').date()
    except ValueError:
        return None
    if first_day.isoformat() != match[1]:
        return None

    # Resolve the ONE matching venue's publisher-written footer address.
    matches = []
    for heading in soup.select('footer h2.fl-heading, footer h3.fl-heading, footer h4.fl-heading, h5.fl-heading'):
        if heading.get_text(' ', strip=True).casefold() != venue.casefold():
            continue
        col = heading.find_parent(class_='fl-col')
        if col:
            addresses = col.select('address.location-address')
            if len(addresses) == 1:
                matches.append(addresses[0])
    if len(matches) != 1:
        return None
    # A separate locality line is unambiguous even when the venue is
    # branded "City Taproom". Preserve the established single-line format
    # only where the venue text itself exactly identifies the locality.
    parts = list(matches[0].stripped_strings)
    address = None
    if len(parts) == 2:
        city = re.fullmatch(r"([A-Za-z][A-Za-z .'-]*),\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)",
                            parts[1])
        if city and re.match(r'^\d+\s+\S', parts[0]):
            address = (parts[0], city[1], city[2], city[3])
    if address is None:
        flat = re.fullmatch(r'(.+?)\s+' + re.escape(venue)
                            + r',\s*([A-Z]{2})\s+(\d{5}(?:-\d{4})?)',
                            matches[0].get_text(' ', strip=True), re.I)
        if flat:
            address = (flat[1], venue, flat[2], flat[3])
    if not address:
        return None
    street, city_name, state, zip_code = address
    zone = ('America/New_York' if state == 'VA' else
            LOCALITY_ZONES.get((city_name.casefold(), state)))
    if not zone:
        return None
    clock = ZoneInfo(zone)
    try:
        begins = datetime.combine(first_day, datetime.strptime(
            date_prefix[4].replace(' ', '').upper(), '%I:%M%p').time()).replace(tzinfo=clock)
        ends = datetime.combine(first_day, datetime.strptime(
            date_prefix[5].replace(' ', '').upper(), '%I:%M%p').time()).replace(tzinfo=clock)
        if (begins.utcoffset() != begins.replace(fold=1).utcoffset()
                or ends.utcoffset() != ends.replace(fold=1).utcoffset()
                or begins.astimezone(timezone.utc).astimezone(clock) != begins
                or ends.astimezone(timezone.utc).astimezone(clock) != ends
                or ends <= begins):
            return None
    except ValueError:
        return None
    row = record(name, begins.isoformat(), ends.isoformat(), venue,
                 ', '.join((street, city_name, state + ' ' + zip_code)),
                 city_name, url, url + '#event')
    if row is None:
        return []
    bodies = soup.select('main .fl-module-cp-content-builder')
    narrative = bodies[0].get_text(' ', strip=True) if len(bodies) == 1 else None
    retain_html_schedule(row, name, begins, ends, local_clock=True, venue_name=venue)
    attach(row, source, description_value=narrative, evidence_url=url)
    return [row]
