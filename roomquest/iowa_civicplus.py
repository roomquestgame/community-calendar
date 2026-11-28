"""Read matched CivicPlus event details on the existing ICS lane."""
from datetime import datetime, timezone
import asyncio
import hashlib
import json
import os
from time import monotonic, time
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from bs4 import BeautifulSoup
import logging

from roomquest.publisher_evidence import optional_description

logger = logging.getLogger(__name__)

KEY = 'independence_ia_library_family'
FEED = 'https://independenceia.gov/common/modules/iCalendar/iCalendar.aspx?catID=26&feed=calendar'


def enrich(records, source, fetch, deadline):
    if source.get('source_key') != KEY or source.get('feed_url') != FEED:
        raise ValueError('unregistered_civicplus_source')
    if len(records) > 20:
        raise ValueError('source_detail_limit')
    result = []
    for record in records:
        html = fetch(record['event_url'], 'text/html', respect_robots=True, deadline_at=deadline)
        soup = BeautifulSoup(html, 'html.parser')
        names = soup.select('[itemprop="name"] h2')
        descriptions = soup.select('div[itemprop="description"]')
        starts = soup.select('[itemprop="startDate"]')
        addresses = soup.select('[itemprop="PostalAddress"], [itemtype="http://schema.org/PostalAddress"]')
        if len(names) != 1 or names[0].get_text(' ', strip=True) != record['title']:
            raise ValueError('publisher_detail_identity_conflict')
        if len(starts) != 1:
            raise ValueError('publisher_detail_schedule_missing')
        value = starts[0].get('content') or starts[0].get_text(strip=True)
        local = datetime.fromisoformat(value).replace(tzinfo=ZoneInfo('America/Chicago'))
        if local.astimezone(timezone.utc) != datetime.fromisoformat(record['starts_at']):
            raise ValueError('publisher_detail_schedule_conflict')
        if len(descriptions) > 1 or len(addresses) != 1:
            raise ValueError('publisher_detail_structure_changed')
        address = addresses[0]
        fields = [address.select_one(f'[itemprop="{key}"]') for key in
                  ('streetAddress', 'addressLocality', 'addressRegion', 'postalCode')]
        if not all(fields):
            raise ValueError('publisher_detail_address_missing')
        street, city, state, zipcode = [f.get_text(' ', strip=True) for f in fields]
        # The detail's actual event address replaces no verified point.
        record['venue_address'] = f'{street}, {city}, {state} {zipcode}'
        record['venue_city'] = city
        # CivicPlus sometimes concatenates its real room label and address in
        # LOCATION. Remove only a suffix whose street matches this event's
        # verified PostalAddress; keep the original room/library wording.
        label = record.get('venue_name', '')
        marker = ' - ' + street
        if marker.casefold() in label.casefold():
            record['venue_name'] = label[:label.casefold().index(marker.casefold())].strip()
        summary = record['description'].replace(record['event_url'], '').strip()
        narrative = ''
        if descriptions:
            for element in descriptions[0].select('script,style,[hidden]'):
                element.decompose()
            narrative = '\n'.join(p.strip() for p in descriptions[0].get_text('\n', strip=True).splitlines() if p.strip())
        narrative = optional_description(KEY, record['id'], narrative)
        record['description'] = (summary + '\n\n' + narrative).strip()[:12000]
        from roomquest.mycountyparks import cancelled
        if cancelled(record['title'], record['description']):
            logger.warning('ics_record_withheld source=%s uid=%s reason=publisher_cancelled',
                           KEY, record['id'])
            continue
        result.append(record)
    return result


def _detail_cache(feed, entries=None):
    # One bounded cache operation per feed. Network failure leaves the primary calendar usable.
    if not os.environ.get('VERCEL'):
        return {}
    async def access():
        from vercel.cache.aio import get_cache
        cache = get_cache(namespace='civicplus-event-details-v1')
        key = hashlib.sha256(feed.encode()).hexdigest()
        if entries is None:
            return await cache.get(key)
        await cache.set(key, entries, {'ttl': 96 * 3600})

    try:
        return asyncio.run(asyncio.wait_for(access(), timeout=1.5)) or {}
    except Exception:
        logger.info('civicplus_detail_cache_unavailable')
        return {}


def _apply_detail(row, url, narrative):
    if not narrative:
        return
    primary = (row.get('description') or '').removesuffix(url).strip()
    if not primary or primary.casefold() in narrative.casefold():
        row['description'] = narrative
    elif narrative.casefold() not in primary.casefold():
        combined = primary + '\n\n' + narrative
        if len(combined) <= 12000:
            row['description'] = combined


def enrich_missing_descriptions(records, source, fetch, deadline):
    """Match a CivicPlus event permalink to the exact calendar occurrence."""
    from roomquest.event_description import description
    from roomquest.ics_adapter import civicplus_detail_url
    from roomquest.preview_worker import PreviewError, _robots_request_path, robots_allowed

    feed = source['feed_url']
    origin = urlsplit(feed)
    if origin.path.casefold() != '/common/modules/icalendar/icalendar.aspx':
        return
    candidates = []
    for row in records:
        if row.get('civic_notice'):
            continue
        url = row.get('event_url')
        if not url or civicplus_detail_url(url, row['id'].split('__', 1)[0], feed) != url:
            continue
        # Some CivicPlus exports send a short teaser followed by the exact
        # event permalink. Keep its facts when the event page expands on it.
        primary = (row.get('description') or '').strip()
        if primary and (not primary.endswith(url) or len(primary.removesuffix(url).strip()) > 200):
            continue
        identity = [url, row['title'], row['starts_at'], row.get('timezone') or source.get('timezone')]
        key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
        candidates.append((key, url, row))
    if not candidates:
        return
    now = int(time())
    cached = _detail_cache(feed)
    retained = {}
    pending = []
    for key, url, row in candidates:
        entry = cached.get(key) if isinstance(cached, dict) else None
        if (isinstance(entry, list) and len(entry) == 2 and isinstance(entry[0], int)
                and now < entry[0] <= now + 96 * 3600 and isinstance(entry[1], str)
                and len(entry[1]) <= 12000):
            try:
                permitted = robots_allowed(origin.netloc, _robots_request_path(url), deadline_at=deadline)
            except PreviewError:
                permitted = False
            if permitted:
                _apply_detail(row, url, entry[1])
                retained[key] = entry
        else:
            pending.append((key, url, row))
    pages = {}
    updated = False
    for key, url, row in sorted(pending, key=lambda item: bool(item[2].get('description'))):
        if url not in pages:
            if len(pages) >= 20 or (deadline is not None and monotonic() + 2 >= deadline):
                continue
            try:
                html = fetch(url, 'text/html', respect_robots=True, deadline_at=deadline,
                             allowed_hosts=(origin.hostname,))
            except PreviewError as exc:
                # An inaccessible optional detail must not discard the primary calendar.
                logger.info('civicplus_detail_unavailable source=%s reason=%s', source.get('source_key'), exc)
                if str(exc) in ('publisher_http_404', 'publisher_http_410'):
                    pages[url] = []
                    continue
                break
            soup = BeautifulSoup(html, 'html.parser')
            pages[url] = soup.select('[itemscope][itemtype$="/Event"]')
        for event in pages[url]:
            name = event.select_one('[itemprop="name"] h2')
            start = event.select_one('[itemprop="startDate"]')
            body = event.select_one('div[itemprop="description"]')
            if not (name and start and body) or name.get_text(' ', strip=True) != row['title']:
                continue
            try:
                when = datetime.fromisoformat(start.get('content') or start.get_text(strip=True))
                instant = datetime.fromisoformat(row['starts_at'])
                if when.tzinfo is None:
                    zone_name = row.get('timezone') or source.get('timezone')
                    if not zone_name or instant.tzinfo is None:
                        continue
                    zone = ZoneInfo(zone_name)
                    if when.replace(tzinfo=zone, fold=0).utcoffset() != when.replace(tzinfo=zone, fold=1).utcoffset():
                        continue
                    matches = when == instant.astimezone(zone).replace(tzinfo=None)
                else:
                    matches = when == instant
            except (ValueError, ZoneInfoNotFoundError):
                continue
            if matches:
                narrative = description(str(body))
                _apply_detail(row, url, narrative)
                retained[key] = [now + (96 if narrative else 4) * 3600, narrative]
                updated = True
                break
    if updated:
        # Keep one entry below the runtime cache item ceiling, including JSON escaping.
        bounded = {}
        size = 2
        for key, value in retained.items():
            size += len(json.dumps({key: value}).encode()) + 1
            if size > 900_000:
                break
            bounded[key] = value
        _detail_cache(feed, bounded)
