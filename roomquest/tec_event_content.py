"""Retain TEC publisher facts before reviewed venue/display transformations.

This module maps facts only. PostgreSQL remains the sole canonical hash owner.
It does not change occurrence eligibility, clocks, identities or fetch behavior.
"""
from copy import deepcopy
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import math


def _text(value):
    from roomquest.mapsee_adapter import plain
    return plain(value) or None if isinstance(value, str) else None


def _instant(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip().replace('Z', '+00:00'))
    except ValueError:
        return None
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment.astimezone(timezone.utc)


def _point(venue):
    try:
        if any(type(venue.get(k)) is bool for k in ('geo_lat', 'geo_lng')):
            return None, None
        lat, lng = float(venue['geo_lat']), float(venue['geo_lng'])
        if not (math.isfinite(lat) and math.isfinite(lng)
                and -90 <= lat <= 90 and -180 <= lng <= 180) or (lat, lng) == (0, 0):
            return None, None
        return lat, lng
    except (KeyError, TypeError, ValueError):
        return None, None


def original_content(event, row):
    """Build an envelope for an already accepted, exactly identified row."""
    if not isinstance(event, dict) or str(event.get('id', '')) != str(row.get('id', '')):
        return None
    title = _text(event.get('title'))
    if not title:
        return None
    previous = row.get('collector_event_content_v1')
    facts = deepcopy(previous['facts']) if (isinstance(previous, dict)
        and previous.get('version') == 1 and previous.get('event_id') == row.get('id')
        and isinstance(previous.get('facts'), dict)) else {}
    from roomquest.event_description import description, MAX_EVENT_DESCRIPTION_CHARACTERS
    from roomquest.registered_native_content import image_candidate
    venue = event.get('venue') if isinstance(event.get('venue'), dict) else {}
    lat, lng = _point(venue)
    narrative = description(event.get('description'), limit=MAX_EVENT_DESCRIPTION_CHARACTERS)
    facts.update(title=title, description=narrative or None,
        event_url=_text(event.get('url')), publisher_status=_text(event.get('event_status')),
        source_timezone=_text(event.get('timezone')), venue_name=_text(venue.get('venue')),
        provider_venue_id=str(venue['id']) if venue.get('id') else None,
        venue_address=_text(venue.get('address')), venue_city=_text(venue.get('city')),
        venue_region=_text(venue.get('state') or venue.get('stateprovince') or venue.get('province')),
        venue_postal_code=_text(venue.get('zip')), venue_country=_text(venue.get('country')),
        source_latitude=lat, source_longitude=lng,
        source_image_url=image_candidate(event.get('image'), event.get('url') or ''),
        publisher_categories=[_text(term.get('name')) for key in ('categories', 'tags')
            for term in (event.get(key) or []) if isinstance(term, dict) and _text(term.get('name'))],
        cost_text=_text(event.get('cost')))
    details = facts.get('publisher_details')
    details = dict(details) if isinstance(details, dict) else {}
    all_day = event.get('all_day') in (True, 1, '1', 'true')
    if all_day:
        # TEC does not expose an exclusive local end. Retain its stated end
        # using the existing canonical source-end contract, never guess +1day.
        try:
            start_day = date.fromisoformat(str(event.get('start_date', ''))[:10])
        except ValueError:
            return None
        facts.update(is_all_day=True, all_day_start_date=start_day.isoformat(),
                     all_day_end_date_exclusive=None, starts_at_utc=None, ends_at_utc=None)
        facts.pop('starts_at_local', None); facts.pop('ends_at_local', None)
        details['all_day_source_end'] = _text(event.get('end_date'))
    elif not any(k in facts for k in ('starts_at_utc', 'starts_at_local')):
        facts['is_all_day'] = False
        # Keep a publisher's local clock independent of reviewed source-zone
        # corrections. A supplied IANA/UTC-aligned specialist mapping above
        # remains authoritative when it already exists.
        local = event.get('start_date')
        try:
            start = datetime.fromisoformat(local.replace('Z', '+00:00')) if isinstance(local, str) else None
            end_raw = event.get('end_date')
            end = datetime.fromisoformat(end_raw.replace('Z', '+00:00')) if isinstance(end_raw, str) else None
        except ValueError:
            return None
        if start is not None and start.tzinfo is None:
            if start.microsecond or (end is not None and (end.tzinfo is not None or end.microsecond)):
                return None
            facts.update(starts_at_local=start.isoformat(timespec='seconds'),
                         ends_at_local=end.isoformat(timespec='seconds') if end else None)
        else:
            start, end = _instant(event.get('utc_start_date')), _instant(event.get('utc_end_date'))
            if start is None or (event.get('utc_end_date') and end is None):
                return None
            facts.update(starts_at_utc=start.isoformat(), ends_at_utc=end.isoformat() if end else None)
    organizers = event.get('organizer') or event.get('organizers')
    if isinstance(organizers, dict):
        organizers = [organizers]
    people = sorted({(_text(p.get('organizer') or p.get('name')) or '', _text(p.get('url')) or '')
        for p in organizers if isinstance(p, dict)} - {('', '')}) if isinstance(organizers, list) else []
    if len(people) == 1:
        if people[0][0]: details['organizer_name'] = people[0][0]
        if people[0][1]: details['organizer_url'] = people[0][1]
    elif people:
        # Existing SQL contract accepts ordered publisher-detail values. Keep
        # parallel arrays in its established name/URL fields, avoiding a new
        # unsupported key while retaining each original publisher pair.
        details['organizer_name'] = [name or None for name, _ in people]
        details['organizer_url'] = [url or None for _, url in people]
    performers = event.get('performer') or event.get('performers')
    if isinstance(performers, (str, dict)): performers = [performers]
    if isinstance(performers, list):
        names = sorted({name for p in performers if (name := _text(p.get('name')) if isinstance(p, dict) else _text(p))})
        if names: details['performer_names'] = names
    for name in ('registration_required', 'is_free', 'children_welcome'):
        if type(event.get(name)) is bool: facts[name] = event[name]
    for name in ('registration_text', 'registration_urls', 'audience', 'attendance_mode', 'publisher_event_type'):
        value = event.get(name)
        if isinstance(value, str) and _text(value): facts[name] = [_text(value)] if name in ('registration_urls', 'audience') else _text(value)
        elif name in ('registration_urls', 'audience') and isinstance(value, list):
            facts[name] = sorted({text for item in value if (text := _text(item))})
    for name in ('standard_fee', 'extra_fee'):
        value = event.get(name)
        if type(value) in (int, float, str):
            try:
                if Decimal(str(value)).is_finite(): facts[name] = value
            except InvalidOperation:
                pass
    raw = event.get('description')
    if isinstance(raw, str) and len(raw) > MAX_EVENT_DESCRIPTION_CHARACTERS:
        full = description(raw, limit=len(raw))
        if len(full) > MAX_EVENT_DESCRIPTION_CHARACTERS:
            details['narrative_sha256'] = sha256(full.encode()).hexdigest()
    if details: facts['publisher_details'] = details
    return {'version': 1, 'event_id': str(row['id']), 'facts': facts}


def retain(rows, original_events):
    """Retain only uniquely matched original IDs; never alter published fields."""
    by_id = {}
    for event in original_events:
        if isinstance(event, dict): by_id.setdefault(str(event.get('id', '')), []).append(event)
    for row in rows:
        candidates = by_id.get(str(row.get('id', '')), [])
        if len(candidates) != 1:
            at = _instant(row.get('starts_at'))
            candidates = [e for e in candidates if at is not None and _instant(e.get('utc_start_date')) == at]
        # Explicit NULL is an existing supported no-evidence result. It stops
        # the generic mapper guessing from an already-enriched display row.
        row['collector_event_content_v1'] = original_content(candidates[0], row) if len(candidates) == 1 else None
