"""Bounded runtime cache for occurrence-bound publisher evidence."""
import asyncio
import hashlib
import logging
import os

logger = logging.getLogger(__name__)


def detail_cache(namespace, feed, entries=None):
    # One bounded cache operation per feed. Network failure leaves the primary calendar usable.
    if not os.environ.get('VERCEL'):
        return {}
    async def access():
        from vercel.cache.aio import get_cache
        cache = get_cache(namespace=namespace)
        key = hashlib.sha256(feed.encode()).hexdigest()
        if entries is None:
            return await cache.get(key)
        await cache.set(key, entries, {'ttl': 96 * 3600})

    try:
        return asyncio.run(asyncio.wait_for(access(), timeout=1.5)) or {}
    except Exception:
        logger.info('publisher_detail_cache_unavailable namespace=%s', namespace)
        return {}
