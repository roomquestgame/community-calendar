"""Bounded detail links from an approved RSS source's previous accepted events."""
from datetime import date
from hashlib import sha256
from urllib.parse import unquote, urlsplit

from roomquest import event_rss, reviewed_rss_items


def previous_items(feed, hints, as_of):
    """Freeze valid same-host item URLs; historical records supply no event facts."""
    if not isinstance(hints, list) or len(hints) > 120:
        raise ValueError('event_rss_prior_item_limit')
    feed_parts = urlsplit(feed)
    items = {}
    total = 0
    for entry in hints:
        if not isinstance(entry, dict) or set(entry) != {'url', 'through'}:
            raise ValueError('event_rss_prior_item_invalid')
        url, through = entry['url'], entry['through']
        if not isinstance(url, str) or not isinstance(through, str):
            raise ValueError('event_rss_prior_item_invalid')
        parts = urlsplit(url)
        item = event_rss.ITEM_PATH.fullmatch(parts.path)
        total += len(url.encode())
        if (len(url) > 1200 or parts.scheme != 'https' or parts.netloc != feed_parts.netloc
                or parts.username or parts.password or parts.query or parts.fragment or not item
                or any(c.isspace() for c in url) or '\\' in unquote(parts.path)
                or any(segment in ('.', '..') for segment in unquote(parts.path).split('/'))
                or any(ord(c) < 32 for c in unquote(parts.path))):
            raise ValueError('event_rss_prior_item_invalid')
        last = date.fromisoformat(through)
        if last.isoformat() != through:
            raise ValueError('event_rss_prior_item_invalid')
        if last >= as_of:
            if item[1] in items and items[item[1]] != url:
                raise ValueError('event_rss_prior_identity_conflict')
            items[item[1]] = url
    if total > 40000 or (hints and not event_rss.RSS_PATH.search(feed_parts.path)):
        raise ValueError('event_rss_prior_item_limit')
    return [items[key] for key in sorted(items)]


def claimed_items(source, as_of):
    if source.get('event_rss_previous_items_overflow_v1'):
        raise ValueError('event_rss_prior_item_limit')
    return previous_items(source['feed_url'], source.get('event_rss_previous_items_v1', []), as_of)


def capture_items(source, previous, opening):
    # The saved source-history prefix keeps its order across parser releases.
    # Append only the edition-reviewed URLs active on the capture's opening day.
    return [*previous, *supplementary(previous, reviewed_rss_items.discovery(source, opening))]


def supplementary(fresh, previous):
    ids = {event_rss.ITEM_PATH.fullmatch(urlsplit(url).path)[1] for url in fresh}
    return [url for url in previous if event_rss.ITEM_PATH.fullmatch(urlsplit(url).path)[1] not in ids]


def page_response(page):
    """Only authenticated exact-detail 404/410 receipts can end an absent item."""
    if not isinstance(page, dict) or not isinstance(page.get('url'), str) or not isinstance(page.get('body'), str):
        raise ValueError('html_calendar_capture_invalid')
    if set(page) == {'url', 'body'}:
        return page['body']
    if (set(page) == {'url', 'body', 'http_status'} and page['body'] == ''
            and type(page['http_status']) is int and page['http_status'] in (404, 410)):
        from roomquest.preview_worker import MissingPublisherPage
        return MissingPublisherPage(page['url'], page['http_status'])
    raise ValueError('html_calendar_capture_invalid')


def page_digest(page):
    response = page_response(page)
    body = response if isinstance(response, str) else f"RSS detail HTTP {response.status}: {response.url}"
    return sha256(body.encode()).hexdigest()


def advance(stream, response):
    return stream.send(response) if isinstance(response, str) else stream.throw(response)
