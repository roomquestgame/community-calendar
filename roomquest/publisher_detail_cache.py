"""Bounded runtime cache for occurrence-bound publisher evidence."""
from functools import partial
from hashlib import sha256
from time import time, monotonic
from urllib.parse import urlsplit
import json
import asyncio
import hashlib
import logging
import os

logger = logging.getLogger(__name__)


def detail_cache(namespace, feed, entries=None, *, ttl=96 * 3600):
    # One bounded cache operation per feed. Network failure leaves the primary calendar usable.
    if not os.environ.get('VERCEL'):
        return {}
    async def access():
        from vercel.cache.aio import get_cache
        cache = get_cache(namespace=namespace)
        key = hashlib.sha256(feed.encode()).hexdigest()
        if entries is None:
            return await cache.get(key)
        await cache.set(key, entries, {'ttl': ttl})

    try:
        return asyncio.run(asyncio.wait_for(access(), timeout=1.5)) or {}
    except Exception:
        logger.info('publisher_detail_cache_unavailable namespace=%s', namespace)
        return {}


def enrich_occurrences(rows, source, fetch, deadline, *, extract, namespace, apply, memo=None):
    from roomquest.preview_worker import PreviewError, robots_allowed, _robots_request_path
    cache = memo or partial(detail_cache, namespace)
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
            text = extract(fetch(row['event_url'], 'text/html'), row)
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
        apply(row, entry[1])
