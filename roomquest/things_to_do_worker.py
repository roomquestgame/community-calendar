"""One bounded, privately staged evergreen page per autonomous pilot tick.

The database owns the inventory, lease, admission checks and spending limits.
This module never writes events, publishes cards, or accepts a URL from HTTP.
"""
from __future__ import annotations

import base64
import binascii
from hashlib import sha256
import os
import re
from time import monotonic
from uuid import UUID
from urllib.parse import urljoin, urlsplit
from contextlib import nullcontext

from roomquest.collector_errors import failure_details, safe_error_code
from roomquest.preview_worker import PreviewError, fetch_publisher, seed_activity_robots, supabase_rpc
from roomquest.publisher_pacing import capture_publisher_pacing
from roomquest.activity_request_admission import admitted_requests
from roomquest.things_to_do_records import FINISH_BATCH, MAX_PAGE_RECORDS, READ_LIMIT

RPC = "community_collector_things_to_do"
PARKS = frozenset({
    "potomac-overlook-regional-park", "upton-hill-regional-park",
    "meadowlark-botanical-gardens",
})
HOST = "www.novaparks.com"
PARENT_EVIDENCE_PARK = "meadowlark-botanical-gardens"
PARENT_EVIDENCE_URL = "https://" + HOST + "/parks/" + PARENT_EVIDENCE_PARK
MAX_RECORDS = 150  # discovered links per page; at most 80 new pages are admitted per window; activities use MAX_PAGE_RECORDS
# Database-owned autonomous policies. evergreen-v1 is the finished canary;
# evergreen-v2 is the owner-approved successor (2026-11-22); evergreen-v3 adds
# directory extraction, the daily robots cache and pause refunds (2026-11-30);
# evergreen-v4 is the EVE-219 template-reader window (owner-approved 2026-12-14);
# evergreen-v5 reruns that window after v4 stalled with no wake (2026-12-17);
# evergreen-v6 adds the evidence-checked AI fallback and venue fields (2026-12-20);
# evergreen-v7 reruns it with the content-root fix and the 100-request cap (2026-12-21);
# evergreen-v8 reruns it after the lease-first wake fix (2026-12-22);
# evergreen-v9 adds the South Florida county readers (2026-12-23);
# evergreen-v10 adds the Oakland and Macomb County, MI readers (2026-12-23);
# evergreen-v11 adds the Birmingham, AL metro readers (2026-12-25);
# evergreen-v12 adds the Montgomery and Prince George's County, MD readers (2026-12-25);
# evergreen-v13 adds Anne Arundel and Baltimore County, MD and query-string listing pages (2026-12-26);
# evergreen-v14 adds Wake County, NC and evergreen-v15 the Omaha, NE metro (2026-12-26, 4-hour windows);
# evergreen-v16 adds the Richmond, VA metro and evergreen-v17 Hampton Roads, VA (2026-12-27);
# evergreen-v18 re-runs Virginia Beach with the address-sentence reader (2026-12-28);
# evergreen-v19 adds Lincoln, NE and evergreen-v20 the Boston metro (2026-12-28);
# evergreen-v21 is a one-hour Boston re-read, evergreen-v22 the next metro run.
AUTONOMOUS_POLICIES = frozenset({'evergreen-v1', 'evergreen-v2', 'evergreen-v3', 'evergreen-v4',
                                 'evergreen-v5', 'evergreen-v6', 'evergreen-v7',
                                 'evergreen-v8', 'evergreen-v9', 'evergreen-v10', 'evergreen-v11', 'evergreen-v12', 'evergreen-v13', 'evergreen-v14', 'evergreen-v15', 'evergreen-v16', 'evergreen-v17', 'evergreen-v18', 'evergreen-v19', 'evergreen-v20', 'evergreen-v21', 'evergreen-v22', 'evergreen-v23', 'evergreen-v24', 'evergreen-v25', 'evergreen-v26', 'evergreen-v27', 'evergreen-v28', 'evergreen-v29', 'evergreen-v30', 'evergreen-v31', 'evergreen-v32', 'evergreen-v33', 'evergreen-v34', 'evergreen-v35', 'evergreen-v36', 'evergreen-v37', 'evergreen-v38', 'evergreen-v39', 'evergreen-v40', 'evergreen-v41', 'evergreen-v42', 'evergreen-v43', 'evergreen-v44', 'evergreen-v45', 'evergreen-v46', 'evergreen-v47', 'evergreen-v48', 'evergreen-v49', 'evergreen-v50', 'evergreen-v51', 'evergreen-v52', 'evergreen-v53', 'evergreen-v54'})
MAX_INDEX_URLS = 5
ROBOTS_DETAILS = frozenset({'access_http_401', 'access_http_403', 'path_disallowed'})
MAX_CLAIM_SECONDS = 1.5
IDLE_STATUSES = frozenset({
    "busy", "cooldown", "paused_load", "paused_telemetry", "publisher_hold",
    "budget_exhausted", "expired", "disabled", "idle",
})


def _rpc(action, payload):
    return supabase_rpc(RPC, {"p_action": action, "p_payload": payload}, timeout=4)


def _valid_claim(claim):
    if not isinstance(claim, dict) or claim.get("status") != "claimed":
        return False
    try:
        UUID(claim["job_id"])
        UUID(claim["lease_token"])
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    if claim.get('policy_version') in AUTONOMOUS_POLICIES:
        scope = claim.get('scope')
        if not isinstance(scope, dict) or scope.get('source_key') != claim.get('source_key'):
            return False
        if scope.get('parser') == 'general':
            from roomquest.things_to_do_extract import in_scope
            return (bool(re.fullmatch(r'web:[a-f0-9]{64}', claim.get('source_key', '')))
                    and all(isinstance(scope.get(k), str) and scope[k].strip() for k in ('city', 'state'))
                    and in_scope(claim.get('page_url', ''), scope))
        if scope.get('parser') != 'nova':
            return False
    key = claim.get("source_key")
    if key not in PARKS:
        return False
    url = claim.get("page_url")
    if not isinstance(url, str) or not (
            re.fullmatch(r"https://www\.novaparks\.com/parks/" + re.escape(key)
                         + r"/things-to-do(?:/[a-z0-9-]+)?", url)
            or key == PARENT_EVIDENCE_PARK and url == PARENT_EVIDENCE_URL):
        return False
    context = claim.get("park_context")
    return (isinstance(context, dict) and context.get("park_slug") == key
            and all(isinstance(context.get(k), str) and context[k].strip()
                    for k in ("park_name", "city", "state", "location_text",
                              "location_source_url")))


def _fetch(url, *, deadline_at):
    # Redirects are disabled for this tiny pilot. A new target is a separately
    # admitted page; it cannot expand one budgeted page into several requests.
    return fetch_publisher(url, "text/html", respect_robots=True,
                           allowed_hosts=(HOST,), deadline_at=deadline_at,
                           follow_redirects=False)


def _robots_from_claim(claim):
    """Seed this invocation with the database's <24h robots policy for the host."""
    snapshot = claim.get('robots_snapshot')
    if not isinstance(snapshot, dict):
        return False
    status, body = snapshot.get('response_status'), snapshot.get('body_b64')
    if type(status) is not int or not isinstance(body, str) or len(body) > 180_000:
        return False
    try:
        raw = base64.b64decode(body, validate=True)
    except (binascii.Error, ValueError):
        return False
    return seed_activity_robots(urlsplit(claim['page_url']).hostname, status, raw)


def _robots_payload(admission):
    """A robots policy this invocation fetched under an admitted request."""
    seen = admission.get('robots') if isinstance(admission, dict) else None
    if not seen:
        return None
    return {'response_status': seen['status'],
            'body_b64': base64.b64encode(seen['raw']).decode('ascii')}


# Same organisation's site (owner request 2026-12-30): the same host apart from
# "www.", or the same name under another common top-level domain
# (www.cobbcounty.org -> www.cobbcounty.gov). Always HTTPS, no credentials or port.
SAME_SITE_TLDS = frozenset(("gov", "org", "com", "net", "us", "edu", "info"))


def same_site(source, target):
    try:
        a, b = urlsplit(source), urlsplit(target)
    except ValueError:
        return False
    if (b.scheme != "https" or not b.hostname or b.username or b.password or b.port not in (None, 443)
            or a.scheme not in ("http", "https") or not a.hostname):
        return False
    strip = lambda host: host.lower().removeprefix("www.")
    ha, hb = strip(a.hostname), strip(b.hostname)
    if ha == hb:
        return True
    la, lb = ha.split("."), hb.split(".")
    return (len(la) == len(lb) >= 2 and la[:-1] == lb[:-1]
            and la[-1] in SAME_SITE_TLDS and lb[-1] in SAME_SITE_TLDS)


def _finish(database, claim, outcome, *, pacing=None, activities=None, links=None,
            content_hash=None, error_code=None, robots_detail=None, index_links=None,
            robots_snapshot=None, feeds=None, redirect_to=None, next_record_offset=None):
    pacing = pacing or {}
    payload = {
        "job_id": claim["job_id"], "lease_token": claim["lease_token"],
        "status": outcome, "content_hash": content_hash,
        "activities": activities or [], "discovered_urls": links or [],
        "error_code": error_code,
        "publisher_crawl_delay_seconds": pacing.get("crawl_delay_seconds", 0),
        "publisher_retry_after_seconds": pacing.get("retry_after_seconds", 0),
        "publisher_wait_unbounded": pacing.get("wait_unbounded", False),
    }
    if index_links:
        payload["discovered_index_urls"] = index_links[:MAX_INDEX_URLS]
    if robots_snapshot:
        payload["robots_snapshot"] = robots_snapshot
    if feeds and any(feeds.get(k) for k in ("ical", "api")):
        # Discovery count only (owner request 2026-12-29): hashes of the iCal
        # and API sources the page links to. Never fetched or processed.
        payload["discovered_feeds"] = {k: list(feeds.get(k) or [])[:20] for k in ("ical", "api")}
    if (error_code == "redirect_blocked" and isinstance(redirect_to, str)
            and same_site(claim.get("page_url", ""), redirect_to)):
        # The page moved within the same organisation's site. Report where; the
        # database admits that URL as a new page (robots and pacing apply to it
        # like any other read) and, for a seed, adds it to the source's scope.
        payload["redirected_to"] = urljoin(claim["page_url"], redirect_to).split("#", 1)[0]
    if (outcome == "success" and type(next_record_offset) is int
            and 0 < next_record_offset <= READ_LIMIT and next_record_offset % MAX_PAGE_RECORDS == 0):
        # Record continuation: the page has more records from this offset on.
        payload["next_record_offset"] = next_record_offset
    if error_code == "robots_denied" and robots_detail in ROBOTS_DETAILS:
        # Diagnostic only: distinguishes a robots.txt access denial from a
        # disallow rule. The shared error code and fail-closed outcome stay.
        payload["robots_detail"] = robots_detail
    # A large page is saved in FINISH_BATCH-sized "stage" calls under this
    # lease, then the last batch goes with "finish" (links, hash, pacing). Each
    # call stays well inside the database's per-call time limit. A failed stage
    # leaves the run to expire; the page is retried later and re-saving an
    # already staged activity is an idempotent "unchanged" update.
    activities = payload["activities"]
    staged = {}
    if outcome == "success" and len(activities) > FINISH_BATCH:
        batches = [activities[i:i + FINISH_BATCH] for i in range(0, len(activities), FINISH_BATCH)]
        for batch in batches[:-1]:
            try:
                result = database("stage", {"job_id": claim["job_id"], "lease_token": claim["lease_token"],
                                            "status": "success", "content_hash": content_hash,
                                            "activities": batch, "discovered_urls": []})
            except Exception:
                return {"status": "finish_unavailable", "job_id": claim["job_id"]}
            if not isinstance(result, dict) or result.get("status") != "staged":
                if isinstance(result, dict) and result.get("status") == "lease_expired":
                    return {"status": "lease_expired", "job_id": claim["job_id"]}
                return {"status": "finish_unavailable", "job_id": claim["job_id"]}
            for key in ("accepted", "inserted", "updated", "unchanged", "skipped"):
                if type(result.get(key)) is int and 0 <= result[key] <= FINISH_BATCH:
                    staged[key] = staged.get(key, 0) + result[key]
        payload["activities"] = batches[-1]
    try:
        result = database("finish", payload)
    except Exception:
        # The durable lease expires; a later scheduled tick may retry the page.
        # Never refetch or retry writes inside this invocation.
        return {"status": "finish_unavailable", "job_id": claim["job_id"]}
    if isinstance(result, dict) and result.get("status") == "lease_expired":
        return {"status": "lease_expired", "job_id": claim["job_id"]}
    if (not isinstance(result, dict) or result.get("status") != "finished"
            or result.get("outcome") not in {"success", "retry", "held", "paused", "lease_expired"}):
        return {"status": "finish_unavailable", "job_id": claim["job_id"]}
    response = {"status": "finished", "outcome": result["outcome"],
                "job_id": claim["job_id"]}
    for key in ("accepted", "inserted", "updated", "unchanged", "skipped", "enqueued"):
        value = result.get(key)
        if type(value) is int and 0 <= value <= MAX_RECORDS:
            response[key] = value + staged.get(key, 0)
    if staged:
        response["staged_batches"] = len(batches) - 1
    if error_code and result["outcome"] == outcome:
        response["error_code"] = error_code
    return response


def _ai_fallback(raw, claim, context, complete):
    """Verified AI candidates for a page the templates could not read; [] on any failure."""
    from roomquest import things_to_do_ai as ai
    from roomquest.things_to_do_extract import in_scope
    try:
        records = ai.extract(raw, claim['page_url'], context, in_scope, complete=complete)
        status = 'records' if records else 'none'
    except Exception:
        # Budget deferrals, provider errors and invalid responses all mean "no
        # AI reading": the page keeps its conventional outcome. No body is logged.
        records, status = [], 'unavailable'
    print('activity_ai_fallback=' + status, flush=True)
    return records


def run_batch(*, database=None, fetch=None, parse=None, discover=None, clock=None, request_database=None,
              oidc_token=None, ai_complete=None):
    """Claim/fetch/finish once. Injected dependencies support offline checks."""
    if database is None and os.environ.get("VERCEL_ENV") != "production":
        return {"status": "disabled_environment"}
    database = database or _rpc
    supplied_fetch = fetch
    fetch = fetch or _fetch
    clock = clock or monotonic
    started = clock()
    deadline = started + 45
    try:
        claim = database("claim", {})
    except Exception:
        return {"status": "paused_telemetry"}
    elapsed = clock() - started
    if isinstance(claim, dict) and claim.get("status") in IDLE_STATUSES:
        return {"status": claim["status"]}
    if not _valid_claim(claim):
        # A malformed admission is not permission to fetch. Its lease, if any,
        # is recovered server-side; never echo the response or its token.
        return {"status": "invalid_claim"}
    if elapsed > MAX_CLAIM_SECONDS:
        return _finish(database, claim, "paused", error_code="slow_database_admission")

    autonomous = claim.get('policy_version') in AUTONOMOUS_POLICIES
    context = claim['park_context']
    index = None
    general = autonomous and claim['scope']['parser'] == 'general'
    # AI is a fallback for general pages in an AI-enabled window only.
    from roomquest.things_to_do_ai import AI_POLICIES, gateway_completion
    token = oidc_token if oidc_token is not None else os.environ.get('VERCEL_OIDC_TOKEN', '')
    if general and claim.get('policy_version') in AI_POLICIES and ai_complete is None and token:
        ai_complete = gateway_completion(token.strip(), deadline)
    ai_ready = general and claim.get('policy_version') in AI_POLICIES and ai_complete is not None
    if autonomous and claim['scope']['parser'] == 'general':
        from roomquest.things_to_do_extract import parse_page, discover_links, index_links
        parse = parse or parse_page
        discover = discover or discover_links
        index = index_links
        _robots_from_claim(claim)
        context = dict(claim['scope'])
        # Record continuation: the slice of a long page this claim saves.
        offset = claim.get('record_offset')
        context['record_offset'] = offset if type(offset) is int and 0 <= offset <= READ_LIMIT else 0
        if supplied_fetch is None:
            def fetch(url, *, deadline_at):
                return fetch_publisher(url, 'text/html', respect_robots=True,
                                       allowed_hosts=(urlsplit(claim['page_url']).hostname,),
                                       follow_redirects=False, deadline_at=deadline_at)
    # Read retained content only through a live, fenced page lease. The database
    # binds the URL; HTTP callers cannot supply text or select another source.
    if autonomous and claim['scope']['parser'] == 'general' and supplied_fetch is None:
        try:
            payload = {'job_id': claim['job_id'], 'lease_token': claim['lease_token']}
            retained = (request_database('retained_content', payload) if request_database else
                        supabase_rpc('community_collector_activity_discovery',
                                     {'p_action': 'retained_content', 'p_payload': payload}, timeout=4))
        except Exception:
            return _finish(database, claim, 'paused', error_code='retained_content_unavailable')
        if retained.get('status') == 'ready':
            from roomquest.things_to_do_content import extract_retained
            from roomquest.things_to_do_records import annotate, dedupe
            metadata = retained['metadata']
            activities = dedupe(annotate(extract_retained(metadata, claim['page_url'], claim['source_key'],
                                                          context=claim['scope'])))
            if clock() >= deadline:
                return _finish(database, claim, 'paused', error_code='collection_deadline')
            return _finish(database, claim, 'success' if activities else 'held',
                           activities=activities, links=[],
                           content_hash=sha256(metadata['raw_content'].encode('utf-8')).hexdigest(),
                           error_code=None if activities else 'retained_content_insufficient')
        if retained.get('status') != 'missing':
            return _finish(database, claim, 'paused', error_code='retained_content_not_admitted')
    def reserve(kind, url):
        payload = {'job_id': claim['job_id'], 'lease_token': claim['lease_token'],
                   'kind': kind, 'url': url}
        if request_database is not None:
            return request_database('reserve_publisher', payload)
        return supabase_rpc('community_collector_activity_discovery',
                            {'p_action': 'reserve_publisher', 'p_payload': payload}, timeout=4)

    if parse is None or discover is None:
        from roomquest.things_to_do_nova import parse_page, discover_links
        parse = parse or parse_page
        discover = discover or discover_links
    with capture_publisher_pacing() as pacing, (admitted_requests(reserve) if autonomous else nullcontext()) as admission:
        pages = []
        feeds = None
        try:
            raw = fetch(claim["page_url"], deadline_at=deadline)
            if not isinstance(raw, str) or not raw or len(raw.encode("utf-8")) > 3_000_000:
                raise PreviewError("invalid_things_to_do_page")
            digest = sha256(raw.encode("utf-8")).hexdigest()
            if general:
                from roomquest.things_to_do_feeds import discover_feeds
                try:
                    feeds = discover_feeds(raw, claim["page_url"])
                except Exception:
                    feeds = None
            if autonomous and claim.get('previous_content_hash') == digest:
                # Same publisher content as the last successful capture: its
                # activities and links are already staged. Nothing to reparse.
                return _finish(database, claim, "success", pacing=pacing, content_hash=digest,
                               robots_snapshot=_robots_payload(admission), feeds=feeds)
            try:
                activities = parse(raw, claim["page_url"], context)
                links = discover(raw, claim["page_url"], context)
                pages = index(raw, claim["page_url"], context) if index else []
            except ValueError as exc:
                if not (ai_ready and str(exc) == 'unusable_activity_page'):
                    raise
                activities, links, pages = [], [], []
            if general and isinstance(activities, list) and all(isinstance(x, dict) for x in activities):
                from roomquest.things_to_do_records import annotate, covered_links, dedupe
                activities = dedupe(annotate(activities))
                if isinstance(links, list) and all(isinstance(x, str) for x in links):
                    links = covered_links(links, activities)
            if ai_ready and not activities and not links and not pages:
                activities = _ai_fallback(raw, claim, context, ai_complete)
            if autonomous and not activities and not links and not pages:
                raise PreviewError('unusable_activity_page')
            if (not isinstance(activities, list) or len(activities) > MAX_PAGE_RECORDS
                    or any(not isinstance(x, dict) for x in activities)
                    or not isinstance(links, list) or len(links) > MAX_RECORDS
                    or any(not isinstance(x, str) for x in links)):
                raise PreviewError("things_to_do_page_limit")
            if clock() >= deadline:
                raise PreviewError("collection_deadline")
            if pacing["wait_unbounded"]:
                raise PreviewError("publisher_wait_requires_review")
        except (PreviewError, ValueError) as exc:
            code = safe_error_code(exc)
            details = failure_details(code, expected_source_error=True, phase="collection")
            outcome = "retry" if details["error_kind"] == "transient" else "held"
            if code == 'activity_request_not_admitted':
                outcome = 'paused'
            if details["error_kind"] == "pacing":
                outcome = "paused"
            return _finish(database, claim, outcome, pacing=pacing, error_code=code,
                           robots_detail=getattr(exc, 'robots_detail', None),
                           robots_snapshot=_robots_payload(admission), feeds=feeds,
                           redirect_to=getattr(exc, 'redirect_to', None))
        except Exception:
            return _finish(database, claim, "held", pacing=pacing,
                           error_code="things_to_do_parser_unexpected",
                           robots_snapshot=_robots_payload(admission), feeds=feeds)
        next_offset = context.pop('_next_record_offset', None) if isinstance(context, dict) else None
        return _finish(database, claim, "success", pacing=pacing,
                       activities=activities, links=links, index_links=pages,
                       content_hash=digest, robots_snapshot=_robots_payload(admission), feeds=feeds,
                       next_record_offset=next_offset)
