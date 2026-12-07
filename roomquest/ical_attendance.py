"""Retain explicit publisher attendance evidence; never supply virtual coordinates."""
import re
from urllib.parse import urlsplit


def explicit_libcal_remote(item):
    url=urlsplit(str(item.get('URL','')))
    categories=item.get('CATEGORIES',[])
    categories=categories if isinstance(categories,list) else [categories]
    labels={str(label).strip().casefold() for group in categories
            for label in getattr(group,'cats',[group])}
    # LibCal defaults JSON-LD to Offline even for blank-location, explicitly
    # categorized LSC virtual sessions. Require the publisher's own label AND
    # session platform link, not a topical mention of online/virtual in prose.
    return bool(url.scheme=='https' and re.fullmatch(r'[a-z0-9-]+\.libcal\.com',url.netloc)
        and re.fullmatch(r'/event/[0-9]+',url.path) and not url.query and not url.fragment
        and re.fullmatch(r'LibCal-[0-9]+-[0-9]+',str(item.get('UID','')))
        and 'virtual author talks' in labels
        and str(item.get('SUMMARY','')).strip().casefold().startswith('virtual author talk with ')
        and not str(item.get('LOCATION','')).strip() and item.get('GEO') is None
        and re.search(r'https://libraryc\.org/[a-zA-Z0-9-]+/[0-9]+\b',str(item.get('DESCRIPTION','')))
        and 'library speakers consortium' in str(item.get('DESCRIPTION','')).casefold())
