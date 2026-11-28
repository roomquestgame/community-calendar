"""Collect missing TEC event bodies from the exact publisher occurrences.

Only the audited native calendar is enabled during rollout. A cold cache
needs a complete pass before staging. A timeout cannot replace a previously
verified narrative with an empty record.
"""
from datetime import datetime
from functools import partial
from hashlib import sha256
import json
from time import monotonic, time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from roomquest.event_description import description
from roomquest.mapsee_adapter import plain

AUDITED_FEEDS = {'https://peabodyheightsbrewery.com/wp-json/tribe/events/v1/events'}
EXTRACTION = 'tec_single_event_description_v1'


def matched_body(raw, row):
    soup = BeautifulSoup(raw, 'html.parser')
    canonical = soup.select('link[rel="canonical"][href]')
    bodies = soup.select('#tribe-events-content .tribe-events-single-event-description')
    if len(canonical) != 1 or canonical[0]['href'] != row['event_url'] or len(bodies) != 1:
        return None
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            graph = json.loads(script.get_text() or 'null')
        except ValueError:
            continue
        items = graph.get('@graph', [graph]) if isinstance(graph, dict) else graph
        for item in items if isinstance(items, list) else []:
            if (not isinstance(item, dict) or not isinstance(item.get('@type'), str)
                    or not item['@type'].endswith('Event')
                    or item.get('url') != row['event_url'] or plain(item.get('name')) != row['title']):
                continue
            try:
                start = datetime.fromisoformat(item['startDate'])
                published = datetime.fromisoformat(row['starts_at'])
            except (ValueError, KeyError, TypeError):
                continue
            if start.utcoffset() is not None and start == published:
                return description(str(bodies[0]))
    return None


def enrich(rows, source, fetch, deadline, memo=None):
    from roomquest.publisher_detail_cache import detail_cache
    from roomquest.preview_worker import PreviewError, robots_allowed, _robots_request_path
    cache = memo or partial(detail_cache, 'tec-event-details-v1')
    host = urlsplit(source['feed_url']).netloc
    key = source['feed_url']
    saved = cache(key)
    entries = {}
    pending = []
    candidates = []
    now = int(time())
    for row in rows:
        if row.get('description'):
            continue
        url = row['event_url']
        if urlsplit(url).netloc != host or not url.startswith('https://'):
            continue
        identity = sha256(json.dumps([row['id'], row['title'], url, row['starts_at']]).encode()).hexdigest()
        candidates.append((identity, row))
        old = saved.get(identity) if isinstance(saved, dict) else None
        if (isinstance(old, list) and len(old) == 2 and type(old[0]) is int
                and now < old[0] <= now + 96 * 3600 and isinstance(old[1], str) and len(old[1]) <= 12000):
            if not robots_allowed(host, _robots_request_path(url), deadline_at=deadline):
                raise PreviewError('robots_denied')
            entries[identity] = old
        else:
            pending.append((identity, row))
    added = False
    try:
        for identity, row in pending:
            if deadline is not None and monotonic() + 3 >= deadline:
                raise PreviewError('publisher_pacing_deferred')
            text = matched_body(fetch(row['event_url'], 'text/html'), row)
            if text is None:
                # A changed template or mismatched occurrence cannot certify
                # an empty event. Keep the previous published snapshot intact.
                raise PreviewError('publisher_detail_identity_changed')
            entries[identity] = [now + 96 * 3600, text]
            added = True
    finally:
        if added and len(json.dumps(entries).encode()) < 900000:
            cache(key, entries)
    for identity, row in candidates:
        entry = entries.get(identity)
        if not entry or not entry[1]:
            continue
        row['description'] = entry[1]
        row['registered_native_content'].update(description_field='description',
            description_evidence_url=row['event_url'], description_extraction=EXTRACTION)
        if 'collector_event_content_v1' in row:
            facts = row['collector_event_content_v1']['facts']
            facts['description'] = entry[1]
            facts.setdefault('publisher_details', {})['description_evidence_url'] = row['event_url']
