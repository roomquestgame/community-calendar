"""Shared free-allowance admission for Feedzilla's external resources.

The provider account supplies current usage; the database serializes each
resource and reserves capacity before a request. Task permits, publisher
permissions, and per-request bounds remain the caller's responsibility.
No search, model inference, billing change, or retry occurs in a preflight.
"""
from __future__ import annotations

from datetime import datetime, timezone
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
import math
import re
from time import monotonic
from uuid import UUID, uuid4

import requests

TAVILY_MONTHLY_CREDITS = 1000
GATEWAY_MONTHLY_USD = Decimal("5")
REASONS = frozenset({"resource_busy", "resource_exhausted",
                     "resource_unavailable", "resource_account_unconfirmed"})
READ_ENDPOINTS = {"https://api.tavily.com/usage": "tavily_usage",
                  "https://ai-gateway.vercel.sh/v1/credits": "gateway_credits",
                  "https://ai-gateway.vercel.sh/v1/models": "gateway_catalog"}
DIAGNOSTIC_STAGES = frozenset({*READ_ENDPOINTS.values(), "gateway_generation",
                             "tavily_preflight", "tavily_observe", "tavily_reserve",
                             "gateway_reserve", "resource_complete", "unknown"})
DIAGNOSTIC_CODES = frozenset({"http_error", "timeout", "network_error", "invalid_json",
    "invalid_schema", "response_bound", "deadline", "unsupported_endpoint", "rpc_error",
    "rpc_invalid_receipt", "pricing_unavailable", "balance_unavailable", *REASONS})


def _diagnostic(stage, code, status=0):
    # Fixed enums and an HTTP status only: never include URLs, credentials,
    # request/permit IDs, provider bodies, prompts, or exception strings.
    print("feedzilla_resource_diagnostic", json.dumps({
        "stage": stage if stage in DIAGNOSTIC_STAGES else "unknown",
        "code": code if code in DIAGNOSTIC_CODES else "invalid_schema",
        "http_status": status if type(status) is int and 100 <= status <= 599 else 0,
    }, sort_keys=True, separators=(",", ":")))


class ResourceDeferred(Exception):
    """Retryable resource pressure, distinct from invalid venue evidence."""
    def __init__(self, reason="resource_unavailable"):
        self.reason = reason if reason in REASONS else "resource_unavailable"
        super().__init__(self.reason)


class TavilyUsageRateLimited(ResourceDeferred):
    def __init__(self, retry_after_seconds):
        self.retry_after_seconds = retry_after_seconds
        super().__init__()


def _retry_after_seconds(value, *, now=None):
    """Honor delay-seconds or HTTP dates; absent/invalid uses the 10-minute window."""
    if isinstance(value, str) and len(value) <= 128:
        value = value.strip()
        if re.fullmatch(r"[0-9]{1,10}", value):
            delay = int(value)
            if delay <= 2147483647:
                return delay
        else:
            try:
                at = parsedate_to_datetime(value)
                if at.tzinfo is not None:
                    delay = math.ceil((at - (now or datetime.now(timezone.utc))).total_seconds())
                    if 0 <= delay <= 2147483647:
                        return delay
            except (ValueError, TypeError, OverflowError):
                pass
    return 600


def _tavily_key_fingerprint(api_key):
    if not isinstance(api_key, str) or not api_key or len(api_key) > 4096:
        raise ResourceDeferred("resource_account_unconfirmed")
    # API keys have high entropy. Store only a domain-separated one-way digest;
    # never log the key or digest. A rotated/different key needs its own proof.
    return sha256(("feedzilla-tavily-usage-v1\0" + api_key).encode()).hexdigest()


@dataclass(frozen=True)
class TavilySnapshot:
    key_fingerprint: str
    usage: dict
    observation: dict


def _decimal(value):
    if isinstance(value, bool) or not isinstance(value, (str, int, float, Decimal)):
        raise ValueError("invalid_resource_amount")
    try:
        result = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid_resource_amount") from exc
    if not result.is_finite() or result < 0:
        raise ValueError("invalid_resource_amount")
    return result


def _number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def tavily_free_allowance(usage, **_legacy_review):
    """Account-wide free credits, including use outside this collector.

    A null PAYG limit does not claim that billing is disabled. It is accepted
    only on a known free plan with no PAYG usage because every caller also
    requires a shared reservation below both the free remainder and 1000.
    """
    account = usage.get("account") if isinstance(usage, dict) else None
    if not isinstance(account, dict) or str(account.get("current_plan", "")).strip().lower() not in {"free", "researcher"}:
        return None
    if any(not _number(account.get(k)) for k in ("plan_usage", "plan_limit", "paygo_usage")):
        return None
    paygo = account.get("paygo_limit", "missing")
    if ((paygo is not None and (not _number(paygo) or paygo != 0))
            or account["paygo_usage"] != 0
            or not 0 < account["plan_limit"] <= TAVILY_MONTHLY_CREDITS):
        return None
    return max(0, int(account["plan_limit"] - account["plan_usage"]))


def tavily_observation(usage):
    if tavily_free_allowance(usage) is None:
        _diagnostic("tavily_usage", "resource_account_unconfirmed")
        raise ResourceDeferred("resource_account_unconfirmed")
    account = usage["account"]
    return {"observed_used": account["plan_usage"],
            "observed_limit": account["plan_limit"], **_observed_now()}


def gateway_observation(credits):
    try:
        balance = _decimal(credits["balance"])
        _decimal(credits["total_used"])
    except (ValueError, TypeError, KeyError):
        _diagnostic("gateway_credits", "invalid_schema")
        raise ResourceDeferred("resource_account_unconfirmed") from None
    # /credits is a balance, not a calendar-month spend report. The shared
    # monthly ledger and the team's $5 Gateway budget apply independently.
    used = max(Decimal(0), GATEWAY_MONTHLY_USD - balance)
    return {"observed_used": float(used), "observed_limit": float(GATEWAY_MONTHLY_USD),
            **_observed_now()}


def _observed_now():
    now = datetime.now(timezone.utc)
    return {"observed_at": now.isoformat(), "observed_period": now.strftime("%Y-%m")}


def resource_database(action, payload):
    from roomquest.preview_worker import supabase_rpc
    return supabase_rpc("community_collector_resources",
                        {"p_action": action, "p_payload": payload}, timeout=3)


def _preflight_database(database, action, payload):
    try:
        receipt = database(action, payload)
    except Exception:
        _diagnostic(action, "rpc_error")
        raise ResourceDeferred() from None
    if not isinstance(receipt, dict):
        _diagnostic(action, "rpc_invalid_receipt")
        raise ResourceDeferred()
    return receipt


def _snapshot_from_receipt(receipt, fingerprint):
    try:
        usage, observation = receipt["usage"], receipt["observation"]
        if receipt["key_fingerprint"] != fingerprint or tavily_free_allowance(usage) is None:
            raise ValueError("unconfirmed_snapshot")
        at = datetime.fromisoformat(observation["observed_at"].replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        if (at.tzinfo is None or not -5 <= (now - at).total_seconds() < 60
                or observation["observed_period"] != now.strftime("%Y-%m")
                or at.astimezone(timezone.utc).strftime("%Y-%m") != observation["observed_period"]
                or not _number(observation["observed_used"])
                or not _number(observation["observed_limit"])
                or observation["observed_used"] != usage["account"]["plan_usage"]
                or observation["observed_limit"] != usage["account"]["plan_limit"]):
            raise ValueError("stale_snapshot")
    except (ValueError, TypeError, KeyError, AttributeError):
        _diagnostic("tavily_preflight", "invalid_schema")
        raise ResourceDeferred() from None
    return TavilySnapshot(fingerprint, usage, dict(observation))


def tavily_snapshot(api_key, *, database=None, deadline_at=None, clock=monotonic,
                    read_usage=None):
    """Share one recent account read; refresh leases/cooldowns span all workers.

    A cache hit keeps the provider observation's original timestamp. A caller
    with a different credential never inherits its free-plan confirmation.
    The provider's 10-reads/10-minutes limit is distinct from search credits.
    """
    database = database or resource_database
    fingerprint = _tavily_key_fingerprint(api_key)
    receipt = _preflight_database(database, "tavily_preflight", {"key_fingerprint": fingerprint})
    if receipt.get("status") == "cached":
        return _snapshot_from_receipt(receipt, fingerprint)
    if receipt.get("status") == "deferred":
        reason = receipt.get("reason")
        _diagnostic("tavily_preflight", reason)
        raise ResourceDeferred(reason)
    try:
        if receipt.get("status") != "refresh":
            raise ValueError("missing_refresh_lease")
        refresh_id = str(UUID(receipt["refresh_id"]))
    except (ValueError, TypeError, KeyError):
        _diagnostic("tavily_preflight", "rpc_invalid_receipt")
        raise ResourceDeferred() from None
    identity = {"key_fingerprint": fingerprint, "refresh_id": refresh_id}
    try:
        usage = (read_usage() if read_usage is not None else
                 read_json("https://api.tavily.com/usage", api_key=api_key,
                           deadline_at=deadline_at, clock=clock))
        observation = tavily_observation(usage)
    except Exception as exc:
        payload = {**identity, "outcome": "unavailable"}
        if isinstance(exc, TavilyUsageRateLimited):
            payload.update(outcome="rate_limited", retry_after_seconds=exc.retry_after_seconds)
        elif isinstance(exc, ResourceDeferred) and exc.reason == "resource_account_unconfirmed":
            payload["outcome"] = "account_unconfirmed"
        # If this receipt fails, the lease and next-read time still prevent
        # immediate repetition. No fallback GET or search is authorized.
        _preflight_database(database, "tavily_observe", payload)
        if isinstance(exc, ResourceDeferred):
            raise
        raise ResourceDeferred() from None
    account = {k: usage["account"][k] for k in (
        "current_plan", "plan_usage", "plan_limit", "paygo_usage", "paygo_limit")}
    account["current_plan"] = str(account["current_plan"]).strip().lower()
    result = _preflight_database(database, "tavily_observe", {
        **identity, "outcome": "observed", "account": account,
        "observed_at": observation["observed_at"]})
    if result.get("recorded") is not True or result.get("status") != "cached":
        _diagnostic("tavily_observe", "rpc_invalid_receipt")
        raise ResourceDeferred()
    return _snapshot_from_receipt(result, fingerprint)


def read_json(url, *, api_key="", deadline_at=None, max_body=65536, clock=monotonic):
    """Read only fixed provider endpoints, with no redirects or response logs."""
    generation = bool(re.fullmatch(r"https://ai-gateway\.vercel\.sh/v1/generation\?id=gen_[A-Za-z0-9_-]{1,100}", url))
    stage = "gateway_generation" if generation else READ_ENDPOINTS.get(url, "unknown")
    if url not in READ_ENDPOINTS and not generation:
        _diagnostic(stage, "unsupported_endpoint")
        raise ResourceDeferred()
    if deadline_at is not None and clock() + 1 >= deadline_at:
        _diagnostic(stage, "deadline")
        raise ResourceDeferred()
    timeout = 3 if deadline_at is None else min(3, max(.1, deadline_at - clock()))
    try:
        with requests.get(url, headers={"Authorization": "Bearer " + api_key} if api_key else {},
                          timeout=timeout, allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                _diagnostic(stage, "http_error", response.status_code)
                if stage == "tavily_usage" and response.status_code == 429:
                    headers = getattr(response, "headers", {})
                    raise TavilyUsageRateLimited(_retry_after_seconds(headers.get("Retry-After")))
                raise ResourceDeferred()
            raw = bytearray()
            for chunk in response.iter_content(16384):
                raw.extend(chunk)
                if len(raw) > max_body:
                    _diagnostic(stage, "response_bound")
                    raise ResourceDeferred()
                if deadline_at is not None and clock() >= deadline_at:
                    _diagnostic(stage, "deadline")
                    raise ResourceDeferred()
        result = json.loads(raw)
        if not isinstance(result, dict):
            _diagnostic(stage, "invalid_schema")
            raise ResourceDeferred()
        return result
    except requests.Timeout:
        _diagnostic(stage, "timeout")
        raise ResourceDeferred() from None
    except requests.RequestException:
        _diagnostic(stage, "network_error")
        raise ResourceDeferred() from None
    except ValueError:
        _diagnostic(stage, "invalid_json")
        raise ResourceDeferred() from None
    except TypeError:
        _diagnostic(stage, "invalid_schema")
        raise ResourceDeferred() from None


class Reservation:
    def __init__(self, reservation_id, amount, database):
        self.id, self.amount, self.database = reservation_id, amount, database
        self.settled = False

    def complete(self, actual_amount=None, *, outcome="unknown", provider_request_id=None,
                 cost_source="upper_bound"):
        if self.settled:
            return
        payload = {"reservation_id": self.id,
                   "actual_amount": None if actual_amount is None else float(_decimal(actual_amount)),
                   "outcome": outcome, "cost_source": cost_source}
        if isinstance(provider_request_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", provider_request_id):
            payload["provider_request_id"] = provider_request_id
        try:
            receipt = self.database("complete", payload)
            self.settled = isinstance(receipt, dict) and receipt.get("recorded") is True
            if not self.settled:
                _diagnostic("resource_complete", "rpc_invalid_receipt")
        except Exception:
            # A failed receipt leaves the durable reservation in place. The
            # next admission cannot reuse this capacity or retry the request.
            _diagnostic("resource_complete", "rpc_error")


def reserve(resource, capability, operation, amount, observation, *, database=None):
    database = database or resource_database
    stage = {"tavily": "tavily_reserve", "ai_gateway": "gateway_reserve"}.get(resource, "unknown")
    try:
        amount = _decimal(amount)
        if amount <= 0:
            raise ValueError("invalid_resource_amount")
        receipt = database("reserve", {"resource": resource, "capability": capability,
            "operation": operation, "request_key": str(uuid4()), "amount": float(amount),
            **observation})
    except Exception:
        _diagnostic(stage, "rpc_error")
        raise ResourceDeferred() from None
    if not isinstance(receipt, dict) or receipt.get("reserved") is not True:
        reason = receipt.get("reason") if isinstance(receipt, dict) else None
        if reason in {"busy", "resource_busy"}:
            _diagnostic(stage, "resource_busy")
            raise ResourceDeferred("resource_busy")
        if reason in {"budget_exhausted", "exhausted", "resource_exhausted", "insufficient_allowance"}:
            _diagnostic(stage, "resource_exhausted")
            raise ResourceDeferred("resource_exhausted")
        _diagnostic(stage, "resource_unavailable")
        raise ResourceDeferred()
    try:
        reservation_id = str(UUID(receipt["reservation_id"]))
    except (ValueError, TypeError, KeyError):
        _diagnostic(stage, "rpc_invalid_receipt")
        raise ResourceDeferred() from None
    return Reservation(reservation_id, amount, database)


def search_reservation(api_key, capability, *, snapshot=None, database=None,
                       deadline_at=None, clock=monotonic):
    if snapshot is None:
        snapshot = tavily_snapshot(api_key, database=database,
                                   deadline_at=deadline_at, clock=clock)
    if not isinstance(snapshot, TavilySnapshot):
        raise ResourceDeferred()
    # Revalidate immediately before reserve; callers cannot roll a cached
    # timestamp forward by re-wrapping the account usage object.
    checked = _snapshot_from_receipt({"key_fingerprint": snapshot.key_fingerprint,
        "usage": snapshot.usage, "observation": snapshot.observation}, _tavily_key_fingerprint(api_key))
    observation = checked.observation
    if observation["observed_limit"] - observation["observed_used"] < 1:
        raise ResourceDeferred("resource_exhausted")
    return reserve("tavily", capability, "search_basic", 1, observation, database=database)


def search_usage(response):
    try:
        value = response["usage"]["credits"]
        return _decimal(value) if _number(value) else None
    except (TypeError, KeyError):
        return None


def finish_search(reservation, response):
    amount = search_usage(response)
    reservation.complete(amount, outcome="completed" if amount is not None else "unknown",
                         provider_request_id=response.get("request_id") if isinstance(response, dict) else None,
                         cost_source="provider" if amount is not None else "upper_bound")


def _model_pricing(catalog, model):
    try:
        rows = [r for r in catalog["data"] if isinstance(r, dict) and r.get("id") == model]
        if len(rows) != 1 or not isinstance(rows[0].get("pricing"), dict):
            raise ValueError("unknown_model_pricing")
        pricing = rows[0]["pricing"]
        _decimal(pricing["input"])
        _decimal(pricing["output"])
        return pricing
    except (ValueError, TypeError, KeyError):
        _diagnostic("gateway_catalog", "pricing_unavailable")
        raise ResourceDeferred() from None


def _maximum_rate(pricing, prefix):
    rates = []
    def visit(value):
        if not isinstance(value, dict):
            return
        for key, item in value.items():
            if key == prefix or (prefix == "input" and key in {"input_cache_read", "input_cache_write"}):
                rates.append(_decimal(item))
            elif key == prefix + "_tiers" or (prefix == "input" and key in {"input_cache_read_tiers", "input_cache_write_tiers"}):
                if not isinstance(item, list):
                    raise ValueError("unknown_model_pricing")
                rates.extend(_decimal(tier["cost"]) for tier in item)
            elif isinstance(item, dict):
                visit(item)
    visit(pricing)
    if not rates:
        raise ValueError("unknown_model_pricing")
    return max(rates)


def model_reservation(api_key, model, capability, *, max_input_tokens, max_output_tokens,
                      database=None, deadline_at=None, clock=monotonic):
    # The entire bounded text request fits inside max_input_tokens UTF-8 bytes;
    # reserve one token per byte, without estimating words/tokens or prices.
    try:
        catalog = read_json("https://ai-gateway.vercel.sh/v1/models", deadline_at=deadline_at,
                            max_body=4 * 1024 * 1024, clock=clock)
        pricing = _model_pricing(catalog, model)
        amount = (_maximum_rate(pricing, "input") * max_input_tokens
                  + _maximum_rate(pricing, "output") * max_output_tokens)
    except (ValueError, TypeError, KeyError):
        _diagnostic("gateway_catalog", "pricing_unavailable")
        raise ResourceDeferred() from None
    credits = read_json("https://ai-gateway.vercel.sh/v1/credits", api_key=api_key,
                        deadline_at=deadline_at, clock=clock)
    observation = gateway_observation(credits)
    if _decimal(credits["balance"]) < amount:
        # Free-credit replenishment may not coincide with UTC month start.
        # Only the shared monthly ledger can defer until the next month.
        _diagnostic("gateway_credits", "balance_unavailable")
        raise ResourceDeferred("resource_unavailable")
    reservation = reserve("ai_gateway", capability, "model", amount, observation, database=database)
    return reservation, pricing


def _default_rate(pricing, key, context_tokens):
    rate = _decimal(pricing[key])
    tiers = pricing.get(key + "_tiers", [])
    if not isinstance(tiers, list):
        raise ValueError("unknown_model_pricing")
    for tier in tiers:
        if (_decimal(tier["min"]) <= context_tokens
                and ("max" not in tier or context_tokens < _decimal(tier["max"]))):
            rate = _decimal(tier["cost"])
    return rate


def model_usage_cost(response, pricing):
    """Fallback estimate from actual token usage and current default rates.

    Callers send text only, disabled thinking, no tools, cache controls, region,
    service tier, reporting tags, or provider overrides. Missing usage is never
    interpreted as zero. The provider balance also reconciles account spend.
    """
    try:
        usage = response["usage"]
        fields = {k: usage[k] if k in ("input_tokens", "output_tokens") else usage.get(k, 0)
                  for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
        if any(type(n) is not int or n < 0 for n in fields.values()):
            return None
        context = sum(fields[k] for k in fields if k != "output_tokens")
        if context == 0 and fields["output_tokens"] == 0:
            return None
        cost = (_default_rate(pricing, "input", context) * fields["input_tokens"]
                + _default_rate(pricing, "output", context) * fields["output_tokens"])
        for count, rate in (("cache_read_input_tokens", "input_cache_read"),
                            ("cache_creation_input_tokens", "input_cache_write")):
            if fields[count]:
                cost += _default_rate(pricing, rate, context) * fields[count]
        return cost
    except (ValueError, TypeError, KeyError):
        return None


def finish_model(reservation, response, pricing, *, api_key, model,
                 deadline_at=None, clock=monotonic):
    generation_id = response.get("id") if isinstance(response, dict) else None
    amount, source = None, "upper_bound"
    # Generation lookup is read-only and separate from paid Custom Reporting.
    # It can lag ingestion: one bounded lookup, then the token/cost receipt.
    if (isinstance(generation_id, str) and re.fullmatch(r"gen_[A-Za-z0-9_-]{1,100}", generation_id)
            and (deadline_at is None or clock() + 2 < deadline_at)):
        try:
            generation = read_json("https://ai-gateway.vercel.sh/v1/generation?id=" + generation_id,
                                   api_key=api_key, deadline_at=deadline_at, clock=clock)["data"]
            if (isinstance(generation, dict) and generation.get("id") == generation_id
                    and generation.get("model") == model and generation.get("is_byok") is False):
                amount = _decimal(generation["total_cost"])
                source = "provider"
        except (ResourceDeferred, ValueError, TypeError, KeyError):
            pass
    if amount is None:
        amount = model_usage_cost(response, pricing)
        if amount is not None:
            source = "catalog"
    reservation.complete(amount, outcome="completed" if amount is not None else "unknown",
                         provider_request_id=generation_id, cost_source=source)
