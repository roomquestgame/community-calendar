"""Budgeted, search-only discovery. Publisher content is never card evidence here.

The database reserves each request before network I/O and never refunds an
ambiguous attempt. No automatic retries, provider upgrades, or billing changes.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
from urllib.parse import urlsplit, urlunsplit

import requests
from roomquest import feedzilla_resources

TEMPLATE_VERSION = "evergreen-v1"
FAMILIES = ("playgrounds parks", "walking hiking trails", "dog parks",
            "nature centers", "museums")
BENCHMARK_LOCATIONS = ("Fairfax County, Virginia", "Arlington, Virginia",
                       "Chase City, Virginia", "South Hill, Virginia")


def canonical_url(value):
    if not isinstance(value, str) or len(value) > 2000:
        return None
    try:
        u = urlsplit(value)
        if (u.scheme != "https" or not u.hostname or u.username or u.password
                or u.port not in (None, 443) or any(c.isspace() for c in value)
                or any(c in value for c in "<>\\") or "%" in u.netloc):
            return None
        # DNS/public-address validation still occurs immediately before fetching.
        import ipaddress
        try:
            if not ipaddress.ip_address(u.hostname).is_global:
                return None
        except ValueError:
            if "." not in u.hostname or u.hostname.endswith((".local", ".localhost", ".internal")):
                return None
        return urlunsplit(("https", u.hostname.lower(), u.path or "/", u.query, ""))
    except ValueError:
        return None


def query_identity(location, family, cycle):
    if family not in FAMILIES or not isinstance(location, str) or not location.strip():
        raise ValueError("invalid_query")
    if not isinstance(cycle, str) or not cycle:
        raise ValueError("invalid_cycle")
    return sha256(json.dumps([TEMPLATE_VERSION, location.casefold().strip(), family, cycle],
                             separators=(",", ":")).encode()).hexdigest()


def benchmark_queries():
    return [{"location": place, "family": family, "query": f"{family} {place}",
             "identity": query_identity(place, family, "benchmark-v1")}
            for place in BENCHMARK_LOCATIONS for family in FAMILIES]


def free_allowance(usage, *, reviewed_benchmark=False, reviewed_until=None):
    """Compatibility name for Feedzilla's shared account-wide free allowance."""
    return feedzilla_resources.tavily_free_allowance(usage)


def account_fence_reason(usage):
    """Diagnostic codes only; never return provider content or account details."""
    a = usage.get('account') if isinstance(usage, dict) else None
    if not isinstance(a, dict):
        return 'account_schema_unknown'
    if str(a.get('current_plan', '')).strip().lower() not in {'free', 'researcher'}:
        return 'free_plan_unconfirmed'
    if any(type(a.get(k)) not in (int, float) or not math.isfinite(a[k]) or a[k] < 0
           for k in ('plan_usage', 'plan_limit', 'paygo_usage')):
        return 'account_limits_unconfirmed'
    if a.get('paygo_limit', 'missing') not in (0, None) or a['paygo_usage'] != 0:
        return 'zero_paid_overage_unconfirmed'
    if a['plan_limit'] > 1000:
        return 'free_plan_limit_unconfirmed'
    return 'free_allowance_exhausted'


def _request(key, endpoint, payload=None):
    # Fixed provider origin; redirects are prohibited, including for credentials.
    with requests.Session() as session:
        with session.request("POST" if payload is not None else "GET",
                             "https://api.tavily.com/" + endpoint,
                             headers={"Authorization": "Bearer " + key},
                             json=payload, timeout=(3, 40 if payload and payload.get("include_raw_content") else 12), stream=True,
                             allow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError("search_http_failure")
            raw = bytearray()
            for chunk in response.iter_content(16384):
                raw.extend(chunk)
                if len(raw) > 1_000_000:
                    raise ValueError("search_response_limit")
            return json.loads(raw)


def run_search(*, key, job, database, request=None, resource_database=None):
    """One request; reserve/reconcile are short durable database transactions.

    `job` must come from the durable planner, not a public request. The budget
    gateway also verifies its query identity and the account allowance receipt.
    """
    if not key:
        return {"status": "search_credentials_missing"}
    # The shared adapter owns production account reads. Keep the injected
    # transport for fixture tests behind that same durable preflight claim.
    usage_reader = (lambda: request(key, "usage")) if request is not None else None
    request = request or _request
    query = job.get("query")
    if not isinstance(query, str) or not 1 <= len(query) <= 400:
        return {"status": "invalid_query"}
    allowance = None
    reason = 'usage_request_failed'
    deferred = None
    try:
        snapshot = feedzilla_resources.tavily_snapshot(
            key, database=resource_database, read_usage=usage_reader)
        usage = snapshot.usage
        allowance = free_allowance(usage, reviewed_benchmark=job.get("planner") == "benchmark",
                                   reviewed_until=job.get("billing_review_until"))
        reason = account_fence_reason(usage)
        status = "free_only_verified" if allowance is not None and allowance >= 1 else "account_free_only_blocked"
    except feedzilla_resources.ResourceDeferred as exc:
        deferred = exc
        status = ("account_free_only_blocked" if exc.reason == "resource_account_unconfirmed"
                  else "account_allowance_unavailable")
        reason = exc.reason
    except Exception:
        status = "account_allowance_unavailable"
    # Only a non-secret outcome and bounded allowance enter operational receipts.
    try:
        database('record_search_preflight', {'status': status, 'free_allowance': allowance})
    except Exception:
        return {'status': 'preflight_receipt_unavailable'}
    if deferred and deferred.reason != "resource_account_unconfirmed":
        return {"status": "resource_deferred", "reason": deferred.reason}
    if status != 'free_only_verified':
        return {'status': status, 'reason': reason}
    try:
        shared = feedzilla_resources.search_reservation(
            key, "things_to_do", snapshot=snapshot, database=resource_database)
    except feedzilla_resources.ResourceDeferred as exc:
        return {"status": "resource_deferred", "reason": exc.reason}
    try:
        admission = database("reserve_search", {"query_id": job["id"],
                                                 "free_allowance": allowance})
    except Exception:
        shared.complete(0, outcome="failed", cost_source="not_sent")
        return {"status": "search_admission_unavailable"}
    if not isinstance(admission, dict) or admission.get("status") != "reserved":
        shared.complete(0, outcome="failed", cost_source="not_sent")
        return admission
    if not isinstance(admission.get("reservation_id"), str) or not isinstance(admission.get("lease_token"), str):
        shared.complete(0, outcome="failed", cost_source="not_sent")
        return {"status": "search_admission_unavailable"}
    receipt = {"reservation_id": admission["reservation_id"],
               "lease_token": admission["lease_token"], "outcome": "uncertain"}
    try:
        content_probe = admission.get("content_probe") is True
        response = request(key, "search", {
            "query": query, "topic": "general", "search_depth": "basic",
            "auto_parameters": False, "include_answer": False,
            "include_raw_content": content_probe, "max_results": 5 if content_probe else 10, "include_usage": True,
            "exclude_domains": admission.get("exclude_domains", []),
        })
        feedzilla_resources.finish_search(shared, response)
        usage = response.get("usage", {}).get("credits")
        if type(usage) not in (int, float) or not math.isfinite(usage) or usage < 0:
            raise ValueError("search_usage_missing")
        receipt.update(credits=usage, provider_request_id=response.get("request_id"))
        candidates, seen = [], set()
        results = response.get("results")
        if not isinstance(results, list) or len(results) > 10:
            raise ValueError("search_results_invalid")
        for rank, item in enumerate(results, 1):
            if not isinstance(item, dict):
                continue
            url = canonical_url(item.get("url"))
            if url is None or url in seen:
                continue
            seen.add(url)
            score = item.get("score")
            candidates.append({"url": url, "rank": rank,
                               "title": str(item.get("title", ""))[:300],
                               "score": score if type(score) in (int, float) and math.isfinite(score) else None})
        if content_probe:
            by_url = {canonical_url(i.get("url")): i for i in results if isinstance(i, dict)}
            for candidate in candidates[:5]:
                item = by_url[candidate["url"]]
                for field, limit in (("content", 1000), ("raw_content", 100_000 if admission.get("content_protocol") == 2 else 6000)):
                    value = item.get(field)
                    raw = value.encode("utf-8") if isinstance(value, str) else b""
                    candidate[field] = raw[:limit].decode("utf-8", errors="ignore")
                    candidate[field + "_bytes"] = len(raw)
                    candidate[field + "_truncated"] = len(raw) > limit
            candidates = candidates[:5]
        receipt.update(outcome="success", candidates=candidates)
    except Exception:
        # Request may have been charged. Keep its reservation, including if the
        # response was malformed; do not retry or print provider/error content.
        shared.complete()
    try:
        return database("finish_search", receipt)
    except Exception:
        return {"status": "search_reconciliation_unavailable"}
