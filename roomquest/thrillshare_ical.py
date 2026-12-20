"""Reviewed Grand Island closure notices are not public event occurrences.

Provider URL recognition, clocks and street parsing use the shared Apptegy and
US address adapters. This filter changes no timestamps, identities or venues.
"""
from roomquest.registration_formats import source_key

URL = ('https://thrillshare-cmsv2.services.thrillshare.com/api/v4/o/25933/'
       'cms/events/generate_ical?filter_ids&section_ids')
KEY = source_key(URL)


def without_closure_notices(rows, source):
    if ((source.get('feed_url') or source.get('url')) != URL
            or source.get('source_key') != KEY):
        return rows
    return [row for row in rows if not str(row.get('title', '')).strip()
            .casefold().startswith('library closed:')]
