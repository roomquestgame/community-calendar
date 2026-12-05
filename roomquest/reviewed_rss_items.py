"""Finite, organizer-reviewed sessions for specific registered RSS sources."""
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from roomquest import registered_native_content as content
from roomquest.collection_window import collection_window
from roomquest.mapsee_adapter import plain, record

FEED = 'https://www.virginia.org/event/rss/'
SOURCE_KEY = 'municipal_b4375c74aa7a711d997168d4'


@lru_cache(maxsize=1)
def catalog():
    return json.loads(Path(__file__).with_name('virginia_reviewed_rss_items.json').read_text())


def enrolled(source):
    # Only a registered source claim receives the historical-link capability.
    # Registration probes never acquire reviewed discovery through a matching URL.
    return (source.get('source_key') == SOURCE_KEY and source.get('feed_url') == FEED
            and 'event_rss_previous_items_v1' in source)


def discovery(source, as_of):
    if not enrolled(source) or as_of < date(2026, 12, 5):
        return []
    return [item['url'] for item in catalog().values()
            if item.get('sessions') and date.fromisoformat(item['through_utc']) >= as_of]


def item_for(source, item_id):
    if enrolled(source) and collection_window().start.date() >= date(2026, 12, 5):
        return catalog().get(item_id)
    return None


def new_edition(item, event):
    # Discovery expires independently of the evidence gate. A perennial
    # record keeping the same disproved clock cannot re-enter via generic
    # RSS. A distinct publisher edition starting after the review can.
    through = date.fromisoformat(item['through_utc'])
    return (collection_window().start.date() > through and
            date.fromisoformat(event['startDate']) > through and
            event['startDate'] != item['publisher']['start'])


def publisher_schedule(event, data, labels):
    location = event['location']
    address = location.get('address') or {}
    if not isinstance(address, dict):
        return None
    return {
        'title': plain(event['name']), 'start': event['startDate'], 'end': event.get('endDate'),
        'dates': labels['dates'], 'time': labels['time'], 'recurrence': data.get('recurrence'),
        'venue': location.get('name'), 'street': address.get('streetAddress'),
        'city': address.get('addressLocality'), 'region': address.get('addressRegion'),
        'postal': address.get('postalCode'),
    }


def project(item, source, event, data, labels, url, item_id, categories):
    if not item['sessions']:
        return []
    narrative = data.get('description') or event.get('description') or ''
    if (publisher_schedule(event, data, labels) != item['publisher']
            or item.get('required_text', '') not in narrative):
        print(json.dumps({'event': 'reviewed_rss_schedule_changed', 'item': item_id}), flush=True)
        return []
    place = item['place']
    street = ', '.join((place['street'], place['city'], 'VA', place['postal']))
    point = None
    if place.get('publisher_point'):
        geo = event['location'].get('geo') or {}
        candidate = [geo.get('latitude'), geo.get('longitude')]
        # A moved or generic map marker must go through normal address review.
        if candidate == place['publisher_point']:
            point = candidate
    lat, lng = point if point else (None, None)
    if item.get('omit_description'):
        narrative = None
    tags = [plain(c['catName']) for c in data.get('categories') or []
            if isinstance(c, dict) and c.get('catName')]
    tags = list(dict.fromkeys([*tags, *categories]))
    rows = []
    for session in item['sessions']:
        for day in session['dates']:
            starts = datetime.fromisoformat(day + 'T' + session['start'])
            ends = None
            if session.get('end'):
                ends = datetime.fromisoformat(day + 'T' + session['end'])
                if session.get('ends_next_day'):
                    ends += timedelta(days=1)
            row = record(item['title'], starts.isoformat(), ends.isoformat() if ends else None,
                         place['venue'], street, place['city'], url, item_id, ', '.join(tags),
                         lat, lng, item['zone'], publisher_geo=bool(point), retain_until_end=True)
            if row is None:
                continue
            evidence = {'organizer_url': item['organizer'],
                        'publisher_occurrence_url': session.get('evidence', item['organizer'])}
            if item.get('attendance'):
                evidence['time_notes'] = item['attendance']
            row['timezone'] = item['zone']
            row['publisher_categories'] = tags
            content.retain_html_schedule(
                row, item['title'], starts, ends, local_clock=True, venue_name=place['venue'],
                venue_address=street, venue_city=place['city'], venue_region='VA',
                venue_postal_code=place['postal'], source_timezone=item['zone'],
                publisher_categories=tags, source_latitude=row['lat'], source_longitude=row['lng'],
                publisher_details=evidence, **({'audience': item['audience']} if item.get('audience') else {}))
            content.attach(row, source, description_value=narrative, image_value=event.get('image'),
                           evidence_url=url)
            rows.append(row)
    return rows


def remove_duplicate_aliases(source, records):
    """Suppress a reviewed alias only when the exact canonical occurrence exists."""
    if not enrolled(source):
        return records
    duplicates = set()
    for item_id, item in catalog().items():
        aliases = item.get('overlap_aliases', [])
        if not aliases:
            continue
        zone = ZoneInfo(item['zone'])
        for session in item['sessions']:
            for day in session['dates']:
                local = datetime.fromisoformat(day + 'T' + session['start']).replace(tzinfo=zone)
                starts_at = local.astimezone(timezone.utc).isoformat()
                if (item_id, starts_at) in records:
                    duplicates.update((alias, starts_at) for alias in aliases)
    return {key: row for key, row in records.items() if key not in duplicates}
