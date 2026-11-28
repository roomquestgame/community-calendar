"""Collect missing TEC event bodies from the exact publisher occurrences.

Only the audited native calendar is enabled during rollout. A cold cache
needs a complete pass before staging. A timeout cannot replace a previously
verified narrative with an empty record.
"""
from datetime import datetime
import json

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


def _attach(row, text):
    row['description'] = text
    row['registered_native_content'].update(description_field='description',
        description_evidence_url=row['event_url'], description_extraction=EXTRACTION)
    if 'collector_event_content_v1' in row:
        facts = row['collector_event_content_v1']['facts']
        facts['description'] = text
        facts.setdefault('publisher_details', {})['description_evidence_url'] = row['event_url']


def enrich(rows, source, fetch, deadline, memo=None):
    from roomquest.publisher_detail_cache import enrich_occurrences
    enrich_occurrences(rows, source, fetch, deadline, extract=matched_body,
                       namespace='tec-event-details-v1', apply=_attach, memo=memo)
