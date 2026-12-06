"""Collector-level canonical event facts for shared publication fingerprints.

This is deliberately source-agnostic.  Publisher/source labels and collection
metadata never enter the envelope, so only fields belonging to the event can
change its fingerprint.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation


_JSON_ADAPTERS = frozenset((
    "wordpress", "jsonld", "squarespace", "spektrix", "localist",
    "tickera", "event_discovery", "chambermate",
))


def captures_original_event_content(source: dict) -> bool:
    """Match the shared database staging writers that retain this envelope."""
    kind = source.get("kind")
    adapter = source.get("platform_adapter")
    return (
        (kind == "html" and adapter == "html")
        or (kind == "json" and adapter in _JSON_ADAPTERS)
        or (kind == "rss" and adapter == "wordpress")
        or (kind == "xml" and adapter == "growthzone"
            and source.get("catalog_origin") == "feed_registration")
    )


def _schedule(value):
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw.removesuffix("Z") + ("+00:00" if raw.endswith("Z") else ""))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return "local", parsed.replace(microsecond=0).isoformat(timespec="seconds")
    return "utc", parsed.astimezone(timezone.utc).isoformat(timespec="microseconds").replace(
        "+00:00", "Z")


def _text(value):
    return value if isinstance(value, str) and value.strip() else None


def _categories(value):
    if not isinstance(value, (list, tuple, set)):
        return []
    return sorted({item.strip() for item in value if isinstance(item, str) and item.strip()})


def original_event_content(row: dict, source: dict):
    """Return a v1 envelope from parsed publisher facts, or None if unsafe."""
    event_id = _text(row.get("id"))
    title = _text(row.get("title"))
    start = _schedule(row.get("starts_at"))
    end = _schedule(row.get("ends_at"))
    all_day = row.get("is_all_day") is True
    if event_id is None or title is None or (start is None and not all_day):
        return None
    if not all_day and end is not None and end[0] != start[0]:
        return None
    all_day_dates = {}
    if all_day:
        try:
            day_start = date.fromisoformat(row.get("all_day_start_date", ""))
            day_end = date.fromisoformat(row.get("all_day_end_date_exclusive", ""))
        except (TypeError, ValueError):
            return None
        if day_end <= day_start:
            return None
        all_day_dates = {"all_day_start_date": day_start.isoformat(),
                         "all_day_end_date_exclusive": day_end.isoformat()}
    facts = {
        "title": title,
        "description": _text(row.get("description")),
        "is_all_day": all_day,
        "publisher_status": _text(row.get("publisher_status")) or "scheduled",
        "event_url": _text(row.get("event_url")),
        "venue_name": _text(row.get("venue_name")),
        "venue_address": _text(row.get("venue_address")),
        "source_timezone": _text(row.get("timezone")) or _text(source.get("timezone")),
        "publisher_categories": _categories(row.get("publisher_categories")),
        "source_image_url": _text(row.get("image_url")),
    }
    if all_day:
        facts.update(all_day_dates)
    else:
        facts[f"starts_at_{start[0]}"] = start[1]
        facts[f"ends_at_{start[0]}"] = end[1] if end is not None else None
    # These are explicit publisher observations retained by the shared parsers.
    # Never serialize the whole row, source configuration or processing receipt.
    details = row.get("publisher_details")
    details = details if isinstance(details, dict) else {}
    for key, alias in (
        ("cost_text", "cost"), ("registration_text", "registration"),
        ("meeting_location", "meeting_location"),
        ("publisher_event_type", "publisher_event_type"),
        ("attendance_mode", "attendance_mode"),
        ("venue_city", "venue_city"), ("venue_region", "venue_region"),
        ("venue_country", "venue_country"), ("venue_postal_code", "venue_postal_code"),
        ("provider_venue_id", "provider_venue_id"),
    ):
        value = _text(details.get(key)) or _text(details.get(alias))
        if value is not None:
            facts[key] = value
    for key in ("standard_fee", "extra_fee"):
        value = details.get(key)
        if type(value) in (int, float, str):
            try:
                if Decimal(str(value)).is_finite():
                    facts[key] = value
            except InvalidOperation:
                pass
    for key in ("is_free", "registration_required", "children_welcome"):
        if type(details.get(key)) is bool:
            facts[key] = details[key]
    for key in ("audience", "registration_urls"):
        value = details.get(key)
        if isinstance(value, str):
            value = [value]
        if isinstance(value, (list, tuple, set)):
            facts[key] = _categories(value)
    if isinstance(details.get("registration_options"), list):
        allowed = {"name", "label", "url", "price", "amount", "currency",
                   "required", "availability", "description"}
        facts["registration_options"] = [
            {key: value for key, value in option.items() if key in allowed}
            for option in details["registration_options"] if isinstance(option, dict)
        ]
    # Organizer and performer facts have their own bounded publisher envelope;
    # provider labels, source identity and enrichment flags stay outside it.
    people = {}
    for key in ("organizer_name", "organizer_url", "performer_names"):
        value = details.get(key)
        if isinstance(value, str) and value.strip():
            people[key] = value
        elif key == "performer_names" and isinstance(value, (list, tuple, set)):
            people[key] = _categories(value)
    if people:
        facts["publisher_details"] = people
    return {"version": 1, "event_id": event_id, "facts": facts}


def attach_original_event_content(rows: list[dict], source: dict) -> None:
    """Attach missing envelopes once at the shared collector boundary."""
    if not captures_original_event_content(source):
        return
    for row in rows:
        if "collector_event_content_v1" in row:
            continue
        envelope = original_event_content(row, source)
        if envelope is not None:
            row["collector_event_content_v1"] = envelope

