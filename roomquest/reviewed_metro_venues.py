"""Exact source/venue address completions; the ordinary geocoder owns points.

Reviewed 2026-12-19 against publisher contact pages:
https://www.mercedtheatre.org/location
https://italoamericanlodgemerced.wordpress.com/contact-us/
https://trahc.org/event/beginner-social-dance-2/
"""
from hashlib import md5

MERCED = 'https://mercedcountyevents.com/events'
TRAHC = 'https://trahc.org/calendar/?ical=1'
PROFILES = {
    MERCED: {
        'Merced Theatre': ('Merced Theatre, Merced, CA', '301 W Main St, Merced, CA 95340', 'Merced'),
        'Italo Lodge': ('Italo Lodge, Merced, CA', '1351 W 18th Street, Merced, CA 95340', 'Merced'),
    },
    TRAHC: {
        'TRAHC’s ArtSpace at 518 Pine, 518 Pine St, Texarkana, 75501, United States':
            ('', '518 Pine Street, Texarkana, TX 75501', 'Texarkana'),
    },
}


def complete_address(row, source):
    url = source.get('url', source.get('feed_url'))
    if url not in PROFILES:
        return
    expected = 'municipal_' + md5(('feed_registration:' + url).encode()).hexdigest()[:24]
    if source.get('source_key') != expected:
        return
    profile = PROFILES[url].get(row.get('venue_name'))
    if profile is None:
        return
    partial, full, city = profile
    if (row.get('venue_address') or '') not in ('', partial):
        return
    if (row.get('venue_city') or '') not in ('', city):
        return
    if row.get('lat') is not None or row.get('lng') is not None:
        return
    row.update(venue_address=full, venue_city=city)
