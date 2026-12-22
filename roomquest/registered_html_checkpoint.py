"""Fetch-only continuation over the existing private checkpoint contract.

The same registered HTML parser handles intake and refresh. No network,
credentials, source writes, stage receipts or publication are owned here.
"""
from datetime import date, timedelta
from hashlib import sha256
from time import monotonic
from urllib.parse import urlsplit

from roomquest import event_rss, event_rss_continuity
from roomquest import feedzilla_pagination_checkpoint as progress
from roomquest import national_feed_checkpoint as codec
from roomquest.registered_html_calendar import _detail_error, resume_capture, _registered_url
from roomquest.registered_native_content import validate_record
from roomquest.publisher_pacing import pacing_rpc_fields

CAPABILITY = 'registered_html_checkpoint_version'
PENDING = 'html_calendar_capture_continue'
MAX_REQUESTS = 8
CONTEXT_VERSION = 1


def enabled(source):
    return type(source.get(CAPABILITY)) is int and source[CAPABILITY] == 1


def _biblio_robots_snapshot(source):
    from roomquest.bibliocommons import supports_feed_url
    if not supports_feed_url(source.get('feed_url')):
        return None
    from roomquest.preview_worker import _checkpoint_robots_snapshot
    return _checkpoint_robots_snapshot(source)


def context_hash(source):
    from roomquest.incremental_snapshot import fingerprint, parser_context
    return fingerprint({'version': CONTEXT_VERSION,
                        'parser': parser_context(source),
                        'source_key': source['source_key'],
                        'feed_url': source['feed_url'],
                        'adapter': 'html'})


# BEGIN EVE159_PREDECESSOR_CONTEXT
def _dispatch_predecessor_context(source):
    """Recognize captures from the immediately preceding dispatcher-only release.

    This is NOT a hash bypass. Reconstruct the previous package fingerprint
    using only these two reviewed, reversible control-flow edits. Every other
    deployed source/config file and dependency version must still match the
    captured fingerprint. Old response bytes are replayed by the current
    complete traversal and ordinary native record validator.
    """
    from hashlib import sha1
    from importlib.metadata import PackageNotFoundError, version
    from pathlib import Path
    from roomquest.incremental_snapshot import fingerprint

    def strip_block(data, name, replacement=b''):
        # Markers are full lines, not arbitrary substrings in code or text.
        lines = data.splitlines(keepends=True)
        start = [i for i, line in enumerate(lines)
                 if line.strip() == ('# BEGIN ' + name).encode()]
        end = [i for i, line in enumerate(lines)
               if line.strip() == ('# END ' + name).encode()]
        if len(start) != 1 or len(end) != 1 or start[0] >= end[0]:
            raise ValueError('invalid_dispatch_compatibility')
        return b''.join(lines[:start[0]]) + replacement + b''.join(lines[end[0]+1:])

    def git_blob(data):
        return sha1(('blob %d\0' % len(data)).encode() + data).hexdigest()

    try:
        package = Path(__file__).resolve().parent
        root = package.parent
        paths = [p for p in package.rglob('*')
                 if p.is_file() and p.suffix in ('.py', '.json')
                 and 'catalogs' not in p.relative_to(package).parts]
        paths.extend(p for p in (root / 'scripts/combine_ics.py',
                                 root / 'scrapers/growthzone.py',
                                 root / 'scrapers/lib/jsonld.py',
                                 root / 'scrapers/lib/base.py',
                                 root / 'scrapers/lib/utils.py',
                                 root / 'scrapers/lib/tribe_events.py',
                                 root / 'source_priority.json',
                                 root / 'requirements.txt') if p.is_file())
        digest = sha256()
        restored = set()
        for path in sorted(paths):
            name = path.relative_to(root).as_posix()
            data = path.read_bytes()
            if name == 'roomquest/category_worker.py':
                data = strip_block(data, 'EVE159_DISPATCH_CONTEXT')
                if git_blob(data) != '14f449eb0e9a4d5de30fd53c7ba6f1bc7f392300':
                    return None
                restored.add(name)
            elif name == 'roomquest/registered_html_checkpoint.py':
                data = strip_block(data, 'EVE159_PREDECESSOR_CONTEXT')
                data = strip_block(data, 'EVE159_PREDECESSOR_DECODE',
                                   b'        state = _decode(source, checkpoint, context, at=at)\n')
                if git_blob(data) != 'e2be0a2b358916d6633643920858b637f373b268':
                    return None
                restored.add(name)
            digest.update(name.encode('utf-8') + b'\0')
            digest.update(data)
            digest.update(b'\0')
        if len(restored) != 2:
            return None
        for dependency in ('icalendar', 'recurring-ical-events', 'python-dateutil',
                           'beautifulsoup4', 'feedparser', 'lxml', 'tzdata', 'x-wr-timezone'):
            try:
                installed = version(dependency)
            except PackageNotFoundError:
                installed = 'absent'
            digest.update((dependency + '=' + installed + '\0').encode('utf-8'))
        return fingerprint({'version': CONTEXT_VERSION, 'parser': digest.hexdigest(),
                            'source_key': source['source_key'],
                            'feed_url': source['feed_url'], 'adapter': 'html'})
    except (OSError, ValueError, KeyError, TypeError):
        return None


# END EVE159_PREDECESSOR_CONTEXT
def _source(source):
    if not enabled(source):
        raise ValueError('html_calendar_capture_not_admitted')
    url = _registered_url(source)
    from roomquest import forestry_england
    if forestry_england.owns_url(url):
        raise ValueError('html_calendar_capture_unsupported')
    return url


def _decode(source, checkpoint, context, *, at=None):
    state = codec.decode(source, checkpoint, at=at)
    if (set(state) - {'previous_rss'} != {'started_at', 'events', 'context', 'progress', 'pages'}
            or state['events'] != [] or not isinstance(state['context'], str)):
        raise ValueError('html_calendar_capture_invalid')
    if state['context'] != context:
        raise ValueError('html_calendar_capture_context_changed')
    plan = progress.validate(state['progress'], source_key=source['source_key'],
                             feed_url=source['feed_url'], adapter='html', at=at)
    source_host = urlsplit(source['feed_url']).hostname
    allowed = plan['allowed_hosts']
    pages = state['pages']
    branded_scope = False
    if (type(pages) is list and pages and len(allowed) == 2
            and allowed[0] == source_host):
        api_host = allowed[1]
        first_api = next((i for i, task in enumerate(plan['tasks'])
                          if urlsplit(task).hostname == api_host), None)
        if (isinstance(first_api, int) and first_api > 0
                and first_api <= len(pages)
                and all(urlsplit(task).hostname == source_host
                        for task in plan['tasks'][:first_api])
                and all(urlsplit(task).hostname == api_host
                        for task in plan['tasks'][first_api:])):
            evidence = pages[first_api - 1]
            from roomquest.registered_html_scope import verified_api_host
            branded_scope = (isinstance(evidence, dict)
                             and verified_api_host(source['feed_url'],
                                                   evidence.get('body'),
                                                   plan['tasks'][first_api]) == api_host)
    if (state['started_at'] != plan['started_at']
            or not (allowed == [source_host] or branded_scope)
            or type(pages) is not list
            or len(pages) != plan['cursor']
            or checkpoint['cursor'] != plan['cursor']
            or checkpoint['manifest_count'] != len(plan['tasks'])
            or checkpoint['record_count'] != 0 or checkpoint['stage_cursor'] != 0
            or (checkpoint['phase'] == 'stage') != plan['terminal_verified']):
        raise ValueError('html_calendar_capture_invalid')
    previous = state.get('previous_rss', [])
    if not isinstance(previous, list) or len(previous) > 120:
        raise ValueError('html_calendar_capture_invalid')
    opening = plan['window_start']
    restored = event_rss_continuity.previous_items(source['feed_url'],
        [{'url': url, 'through': opening} for url in previous], date.fromisoformat(opening))
    if restored != previous:
        raise ValueError('html_calendar_capture_invalid')
    for page, receipt in zip(pages, plan['receipts']):
        if (event_rss_continuity.page_digest(page) != receipt['sha256']
                or page['url'] != receipt['url']):
            raise ValueError('html_calendar_capture_invalid')
    return state


def _active_rss_state(source, checkpoint, *, at):
    """Only transport evidence can cross a parser build; there are no saved rows."""
    url = source['feed_url']
    saved = codec.decode(source, checkpoint, at=at)
    original = saved.get('context') if isinstance(saved, dict) else None
    if not isinstance(original, str) or len(original) != 64 or any(
            char not in '0123456789abcdef' for char in original):
        raise ValueError('html_calendar_capture_invalid')
    # Recheck private source, age, adapter, host scope, ordered receipts,
    # page digests, cursor and phase under the stored build's context.
    state = _decode(source, checkpoint, original, at=at)
    plan = state['progress']
    pages = state['pages']
    if (not pages or pages[0]['url'] != url or plan['terminal_verified']
            or plan['allowed_hosts'] != [urlsplit(url).hostname]):
        raise ValueError('html_calendar_capture_context_changed')
    try:
        details = event_rss.manifest(url, pages[0]['body'])
        if details is not None:
            prior = event_rss_continuity.capture_items(
                source, state.get('previous_rss', []), date.fromisoformat(plan['window_start']))
            details += event_rss_continuity.supplementary(details, prior)
    except ValueError as exc:
        raise ValueError('html_calendar_capture_context_changed') from exc
    # RSS schedules the next detail only after the preceding response is
    # verified. Even the pending request must follow the original index.
    if (not details or len(details) < 2 or len(plan['tasks']) != len(pages) + 1
            or plan['tasks'] != [url, *details][:len(plan['tasks'])]):
        raise ValueError('html_calendar_capture_context_changed')
    return state


def collect_chunk(source, fetch, *, checkpoint=None, listing=None,
                  deadline_at=None, max_requests=MAX_REQUESTS, at=None,
                  replay_terminal_context=False):
    url = _source(source)
    if type(max_requests) is not int or not 1 <= max_requests <= MAX_REQUESTS:
        raise ValueError('html_calendar_capture_invalid')
    if listing is not None and checkpoint is not None:
        raise ValueError('html_calendar_capture_invalid')
    context = context_hash(source)
    active_rss_replay = False
    if checkpoint is not None:
        # BEGIN EVE159_PREDECESSOR_DECODE
        try:
            state = _decode(source, checkpoint, context, at=at)
        except ValueError as exc:
            if str(exc) != 'html_calendar_capture_context_changed':
                raise
            if (checkpoint.get('phase') == 'fetch'
                    and event_rss.RSS_PATH.search(urlsplit(url).path)):
                state = _active_rss_state(source, checkpoint, at=at)
                active_rss_replay = True
            elif (previous := _dispatch_predecessor_context(source)) is not None:
                state = _decode(source, checkpoint, previous, at=at)
            elif replay_terminal_context and checkpoint.get('phase') == 'stage':
                # The checkpoint is private, source-bound and CAS-protected.
                # Validate its complete stored context and receipts, then run
                # those exact bytes through the current parser. If traversal
                # has changed, the progress comparison below rejects replay
                # before a publisher request and the caller rotates capture.
                stored = codec.decode(source, checkpoint, at=at)
                stored_context = stored.get('context') if isinstance(stored, dict) else None
                if not isinstance(stored_context, str):
                    raise ValueError('html_calendar_capture_invalid')
                state = _decode(source, checkpoint, stored_context, at=at)
            else:
                raise
        # END EVE159_PREDECESSOR_DECODE
    else:
        start = codec.now(at).date()
        plan = progress.new(source['source_key'], url, 'html', [url],
                            allowed_hosts=[urlsplit(url).hostname],
                            start=start, end=start + timedelta(days=59), at=at)
        # Codec's record_count is deliberately zero. There is no second event
        # ledger here; ordinary incremental staging owns all normalized rows.
        state = {'started_at': plan['started_at'], 'events': [],
                 'context': context, 'progress': plan, 'pages': []}
    plan = state['progress']
    opening = date.fromisoformat(plan['window_start'])
    if not checkpoint or plan['terminal_verified']:
        prior = event_rss_continuity.claimed_items(source, opening)
        if not checkpoint and prior:
            state['previous_rss'] = prior
        required = event_rss_continuity.capture_items(source, prior, opening)
        if plan['terminal_verified'] and required:
            # A prior terminal capture cannot certify links it never fetched.
            live_index = event_rss.manifest(url, state['pages'][0]['body'])
            if live_index is None or set(event_rss_continuity.supplementary(live_index, required)) - set(plan['tasks']):
                raise ValueError('html_calendar_capture_context_changed')
    previous = event_rss_continuity.capture_items(source, state.get('previous_rss', []), opening)
    try:
        stream, request, rows = resume_capture(source, state['pages'], deadline_at=deadline_at,
                                              previous_rss=previous)
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        if active_rss_replay and str(exc) != 'collection_deadline':
            raise ValueError('html_calendar_capture_context_changed') from exc
        raise
    expected = progress.next_request(plan, at=at)
    if ((request is None) != progress.complete(plan, at=at)
            or (request is not None and request[0] != expected)):
        if active_rss_replay:
            raise ValueError('html_calendar_capture_context_changed')
        raise ValueError('html_calendar_capture_invalid')
    if active_rss_replay:
        # Current parser has replayed every stored page in order and selected
        # the same next URL. The next successful receipt saves the new context.
        state['context'] = context

    pages = state['pages']
    rss_capture = bool(pages and event_rss.manifest(url, pages[0]['body']) is not None)
    from roomquest.preview_worker import MissingPublisherPage
    requests = 0
    while request is not None and requests < max_requests:
        # A known RSS prefix from a previous claim is not new work. A failed
        # first detail on resume must reach the normal transport retry policy.
        can_yield = requests > 0 if rss_capture else bool(plan['cursor'])
        if deadline_at is not None and monotonic() >= deadline_at - 1:
            if can_yield:
                break
            raise ValueError('collection_deadline')
        target, accept = request
        try:
            if listing is not None:
                body, listing = listing, None
            else:
                body = fetch(target, accept)
        except ValueError as exc:
            reason = str(exc)
            if rss_capture or (target == url and event_rss.RSS_PATH.search(urlsplit(url).path)):
                event_rss.log_transport_error(target, 'index' if target == url else 'detail', exc)
            transient = reason in ('publisher_pacing_deferred', 'source_fetch_deadline',
                                   'publisher_rate_limited')
            if isinstance(exc, MissingPublisherPage) and target in previous and exc.url == target:
                # The stream separately requires this item to be absent from the
                # current index before it accepts an exact negative receipt.
                body = exc
            elif ((can_yield or _biblio_robots_snapshot(source) is not None) and transient) or (requests > 0 and reason == 'source_network_error'):
                # Save newly verified pages. A network error on the first
                # request of a claim must still consume a transport retry.
                break
            else:
                raise
        if not isinstance(body, (str, MissingPublisherPage)):
            raise ValueError('html_calendar_payload_invalid')
        if target == url:
            rss_capture = event_rss.manifest(url, body) is not None
        elif rss_capture and isinstance(body, str):
            # Replay the exact parser input. Omit repeated site navigation and
            # scripts from the bounded checkpoint before interpreting the detail.
            try:
                body = event_rss.compact_detail(target, body)
            except ValueError as exc:
                _detail_error(target, exc)
                raise
        # The ordinary traversal establishes the next exact request before
        # the receipt advances. A failed or truncated response is never saved.
        try:
            next_request = event_rss_continuity.advance(stream, body)
        except StopIteration as done:
            next_request, rows = None, done.value
        except ValueError as exc:
            if can_yield and str(exc) == 'collection_deadline':
                break
            raise
        # Wix repeats its full application shell on every CMS detail. Persist
        # the strict replay-equivalent typed collection evidence, not unrelated
        # JavaScript. This stays inside the same checkpoint and traversal.
        from roomquest.wix_custom_collection import compact_capture
        stored_page = {'url': target, 'body': compact_capture(body)} if isinstance(body, str) else {
            'url': target, 'body': '', 'http_status': body.status}
        if isinstance(body, str):
            from roomquest.bibliocommons import compact_capture as compact_bibliocommons
            stored_page['body'] = compact_bibliocommons(target, stored_page['body'])
            from roomquest.camino_eventbrite import compact_capture as compact_camino
            stored_page['body'] = compact_camino(source, target, stored_page['body'])
            if not rss_capture:
                from roomquest.registered_html_calendar import compact_structured_detail
                stored_page['body'] = compact_structured_detail(source, target, stored_page['body'])
        if (next_request is not None
                and urlsplit(next_request[0]).hostname not in plan['allowed_hosts']):
            from roomquest.registered_html_scope import verified_api_host
            api_host = verified_api_host(url, body, next_request[0])
            source_host = urlsplit(url).hostname
            if (plan['allowed_hosts'] != [source_host]
                    or urlsplit(target).hostname != source_host or not api_host):
                raise ValueError('html_calendar_capture_invalid')
            plan = progress.extend_verified_hosts(
                plan, [api_host], scope_verified=True, at=at)
        plan = progress.advance(plan, target, event_rss_continuity.page_digest(stored_page),
                                next_link=next_request[0] if next_request else None,
                                next_link_scope_verified=next_request is not None,
                                terminal=next_request is None, at=at)
        state['pages'].append(stored_page)
        state['progress'] = plan
        request = next_request
        requests += 1
    complete = progress.complete(plan, at=at)
    if not plan['cursor'] and _biblio_robots_snapshot(source) is None:
        raise ValueError('collection_deadline')
    if complete:
        if not isinstance(rows, list):
            raise ValueError('html_calendar_capture_invalid')
        for row in rows:
            validate_record(row, source)
    envelope = codec.encode(source, state, phase='stage' if complete else 'fetch',
                            cursor=plan['cursor'], count=len(plan['tasks']))
    return {'checkpoint': envelope, 'complete': complete,
            'events': rows if complete else None, 'requests': requests}


def read(source, category, ticket, rpc):
    args = {'p_category': category, 'p_ticket': ticket,
            'p_source_key': source['source_key']}
    saved = rpc('community_collector_read_fetch_checkpoint', args, timeout=6)
    if (not isinstance(saved, dict) or type(saved.get('revision')) is not int
            or saved['revision'] < 0 or 'checkpoint' not in saved
            or (saved['checkpoint'] is None) != (saved['revision'] == 0)
            or (saved['checkpoint'] is not None and not isinstance(saved['checkpoint'], dict))):
        raise ValueError('fetch_checkpoint_invalid_response')
    return saved


def collect_and_save(source, fetch, rpc, pacing, *, category, ticket,
                     deadline_at, listing=None, saved=None):
    if category not in ('registration', 'html') or not isinstance(ticket, str) or not ticket:
        raise ValueError('fetch_checkpoint_context_missing')
    if category == 'registration':
        source = {k: v for k, v in source.items() if k not in
                  ('event_rss_previous_items_v1', 'event_rss_previous_items_overflow_v1')}
    _source(source)
    saved = read(source, category, ticket, rpc) if saved is None else saved
    from roomquest.bibliocommons import supports_feed_url
    biblio = supports_feed_url(source.get('feed_url'))
    retained_snapshot = None
    if biblio and saved['checkpoint'] is not None:
        from roomquest import publisher_robots_checkpoint as robots
        from roomquest.preview_worker import _restore_checkpoint_robots
        checkpoint, snapshot = robots.detach(saved['checkpoint'])
        retained_snapshot = snapshot
        if snapshot is not None:
            _restore_checkpoint_robots(source, snapshot)
        saved = dict(saved, checkpoint=checkpoint)
    rotating = False
    try:
        chunk = collect_chunk(source, fetch, checkpoint=saved['checkpoint'],
                              listing=listing, deadline_at=deadline_at)
    except ValueError as exc:
        # A completed source capture is immutable evidence for its parser
        # context, not a permanent block on later parser releases. Start a
        # new source-bound capture only after an exact context mismatch. The
        # database CAS separately admits this terminal-to-fresh rollover and
        # the existing staged/public snapshot remains live until replacement
        # staging completes. Registration and partial captures never restart.
        prior = saved['checkpoint']
        if (category != 'html' or listing is not None
                or str(exc) != 'html_calendar_capture_context_changed'
                or not isinstance(prior, dict) or prior.get('phase') != 'stage'):
            raise
        try:
            chunk = collect_chunk(source, fetch, checkpoint=prior,
                                  deadline_at=deadline_at,
                                  replay_terminal_context=True)
        except (ValueError, KeyError, TypeError, OverflowError):
            chunk = collect_chunk(source, fetch, deadline_at=deadline_at)
            rotating = True
    if pacing['wait_unbounded']:
        raise ValueError('publisher_wait_requires_review')
    if biblio:
        from roomquest import publisher_robots_checkpoint as robots
        snapshot = _biblio_robots_snapshot(source)
        if (snapshot is None and retained_snapshot is not None and not rotating
                and chunk['complete'] and chunk['requests'] == 0
                and chunk['checkpoint'] == saved['checkpoint']):
            # Completed cached pages need no transport permission. Retain the
            # exact stored receipt as CAS evidence, including its original
            # expiry; it is never installed as usable network authorization.
            snapshot = retained_snapshot
        chunk['checkpoint'] = robots.attach(chunk['checkpoint'], snapshot)
    ack = rpc(('community_collector_rotate_fetch_checkpoint' if rotating
               else 'community_collector_write_fetch_checkpoint'), {
        'p_category': category, 'p_ticket': ticket,
        'p_source_key': source['source_key'],
        'p_expected_revision': saved['revision'],
        'p_checkpoint': chunk['checkpoint'], **pacing_rpc_fields(pacing)}, timeout=8)
    if (not isinstance(ack, dict) or ack.get('checkpoint_saved') is not True
            or type(ack.get('revision')) is not int
            or ack['revision'] != saved['revision'] + 1):
        raise ValueError('fetch_checkpoint_invalid_response')
    return chunk

