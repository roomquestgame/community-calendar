"""Shared free-allowance admission for Feedzilla's external resources.

The provider account supplies current usage; the database serializes each
resource and reserves capacity before a request. Task permits, publisher
permissions, and per-request bounds remain the caller's responsibility.
No search, model inference, billing change, or retry occurs in a preflight.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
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


class ResourceDeferred(Exception):
    """Retryable resource pressure, distinct from invalid venue evidence."""
    def __init__(self, reason="resource_unavailable"):
        self.reason = reason if reason in REASONS else "resource_unavailable"
        super().__init__(self.reason)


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
        raise ResourceDeferred("resource_account_unconfirmed")
    account = usage["account"]
    return {"observed_used": account["plan_usage"],
            "observed_limit": account["plan_limit"], **_observed_now()}


def gateway_observation(credits):
    try:
        balance = _decimal(credits["balance"])
        _decimal(credits["total_used"])
    except (ValueError, TypeError, KeyError):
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


def read_json(url, *, api_key="", deadline_at=None, max_body=65536, clock=monotonic):
    """Read only fixed provider endpoints, with no redirects or response logs."""
    if not (url in ("https://api.tavily.com/usage", "https://ai-gateway.vercel.sh/v1/credits",
                    "https://ai-gateway.vercel.sh/v1/models")
            or re.fullmatch(r"https://ai-gateway\.vercel\.sh/v1/generation\?id=gen_[A-Za-z0-9_-]{1,100}", url)):
        raise ResourceDeferred()
    if deadline_at is not None and clock() + 1 >= deadline_at:
        raise ResourceDeferred()
    timeout = 3 if deadline_at is None else min(3, max(.1, deadline_at - clock()))
    try:
        with requests.get(url, headers={"Authorization": "Bearer " + api_key} if api_key else {},
                          timeout=timeout, allow_redirects=False, stream=True) as response:
            if response.status_code != 200:
                raise ResourceDeferred()
            raw = bytearray()
            for chunk in response.iter_content(16384):
                raw.extend(chunk)
                if len(raw) > max_body or (deadline_at is not None and clock() >= deadline_at):
                    raise ResourceDeferred()
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ResourceDeferred()
        return result
    except (ValueError, TypeError, requests.RequestException):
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
        except Exception:
            # A failed receipt leaves the durable reservation in place. The
            # next admission cannot reuse this capacity or retry the request.
            pass


def reserve(resource, capability, operation, amount, observation, *, database=None):
    database = database or resource_database
    try:
        amount = _decimal(amount)
        if amount <= 0:
            raise ValueError("invalid_resource_amount")
        receipt = database("reserve", {"resource": resource, "capability": capability,
            "operation": operation, "request_key": str(uuid4()), "amount": float(amount),
            **observation})
    except Exception:
        raise ResourceDeferred() from None
    if not isinstance(receipt, dict) or receipt.get("reserved") is not True:
        reason = receipt.get("reason") if isinstance(receipt, dict) else None
        if reason in {"busy", "resource_busy"}:
            raise ResourceDeferred("resource_busy")
        if reason in {"budget_exhausted", "exhausted", "resource_exhausted", "insufficient_allowance"}:
            raise ResourceDeferred("resource_exhausted")
        raise ResourceDeferred()
    try:
        reservation_id = str(UUID(receipt["reservation_id"]))
    except (ValueError, TypeError, KeyError):
        raise ResourceDeferred() from None
    return Reservation(reservation_id, amount, database)


def search_reservation(api_key, capability, *, usage=None, database=None,
                       deadline_at=None, clock=monotonic):
    if usage is None:
        usage = read_json("https://api.tavily.com/usage", api_key=api_key,
                          deadline_at=deadline_at, clock=clock)
    observation = tavily_observation(usage)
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
        raise ResourceDeferred() from None
    credits = read_json("https://ai-gateway.vercel.sh/v1/credits", api_key=api_key,
                        deadline_at=deadline_at, clock=clock)
    observation = gateway_observation(credits)
    if _decimal(credits["balance"]) < amount:
        # Free-credit replenishment may not coincide with UTC month start.
        # Only the shared monthly ledger can defer until the next month.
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
