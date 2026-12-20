"""Keep Sugar Calendar's copied UIDs separate by explicit event-page identity."""
from copy import deepcopy
from hashlib import sha256
import re
from urllib.parse import urlsplit

REVIEWED_FEEDS = frozenset({'https://warrenpl.org/events/ics/'})


def normalize(calendar, source, now):
    """Return a bounded archive with stable (publisher UID, event URL) identity.

    Sugar duplicates a UID when an editor copies an event to a new public page.
    An event URL alone is not unique either: multiple sessions can share it.
    Always use the pair, even when a given snapshot has no collision, so expiry
    of a copied event cannot change the surviving event's identity. Revisions
    and recurrence exceptions within the same pair remain together unchanged.
    """
    from roomquest.registration_formats import source_key
    url = source.get('url', '')
    if not isinstance(url, str) or url not in REVIEWED_FEEDS:
        return calendar
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
            or parsed.path != '/events/ics/' or source.get('source_key') != source_key(url)
            or not re.fullmatch(r'-//NONSGML WPForms//NONSGML Sugar Calendar Feeds v[0-9.]+//EN',
                                str(calendar.get('PRODID', '')))):
        return calendar
    result = deepcopy(calendar)
    events = result.walk('VEVENT')
    masters = {}
    for event in events:
        uid, target = str(event.get('UID', '')), str(event.get('URL', ''))
        page = urlsplit(target)
        if (not uid or len(uid) > 200 or page.scheme != 'https'
                or page.netloc != parsed.netloc or page.username or page.password
                or page.query or page.fragment
                or not re.fullmatch(r'/events/[a-zA-Z0-9_-]+/', page.path)):
            raise ValueError('sugar_event_identity_unverified')
        if 'RECURRENCE-ID' not in event:
            masters.setdefault(uid, set()).add(target)
    for event in events:
        uid, target = str(event['UID']), str(event['URL'])
        # A moved exception must still identify its exact series page. Do not
        # invent an association when one copied UID names several public pages.
        if 'RECURRENCE-ID' in event and target not in masters.get(uid, set()):
            raise ValueError('sugar_recurrence_identity_unverified')
        event['UID'] = 'sugar-' + sha256((uid + '\n' + target).encode()).hexdigest()
        if 'X-EVENTQUEST-ORIGINAL-UID' not in event:
            event.add('X-EVENTQUEST-ORIGINAL-UID', uid)
        # This reviewed publisher leaves STATUS:CONFIRMED on explicitly
        # cancelled events. Reuse ordinary ICS cancellation semantics only
        # for an unambiguous whole-title prefix, never incidental mentions.
        if re.match(r'^CANCEL(?:L)?ED:', str(event.get('SUMMARY', '')).strip(), re.I):
            event['STATUS'] = 'CANCELLED'
    # This existing proof preserves ongoing events, moved exceptions, unknown
    # durations and ambiguous revisions. It never discards a live UID group.
    from roomquest.ics_adapter import _prune_expired_until_groups
    return _prune_expired_until_groups(result, now, google_archive=True)
