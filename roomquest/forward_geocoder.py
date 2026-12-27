"""RoomQuest Forward Geocoder: one reserved request per unique physical address.

No Google fallback, provider batching, field appends, secret logging, or automatic
HTTP retries. Transient errors use the durable SQL queue's bounded retry/backoff.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import os
import re
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from roomquest.preview_worker import PreviewError, supabase_rpc

ENDPOINT = "https://api.geocod.io/v2/geocode"
RPC = "community_collector_geocoder"
TIMEOUT = 8
MAX_RESPONSE = 30_000
MAX_ERROR_RESPONSE = 4_096
DIAGNOSTIC_CAUSES = frozenset({
    "http_rejected", "empty_results", "invalid_results", "invalid_result",
    "result_mismatch", "invalid_json", "response_too_large", "transport_error",
    "redirect_refused", "unclassified",
})
DIAGNOSTIC_ERROR_CLASSES = frozenset({
    "unclassified", "missing_locality", "usage_limit", "key_permission", "uk_access_denied",
})
DIAGNOSTIC_FLAGS = frozenset({
    "results_array", "candidate_object", "components_object", "coordinates_valid",
    "score_valid", "accuracy_type_valid", "country_valid", "address_match",
    "town_match", "street_match", "postcode_match", "country_present",
    "town_present", "street_present", "postcode_present",
})
SUPPORTED_COUNTRIES = frozenset({"US", "GB"})
GB_POSTCODE = re.compile(r"(?:GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})")
GB_STREET_WORDS = {
    "street": "st", "road": "rd", "avenue": "ave", "lane": "ln",
    "drive": "dr", "close": "cl", "court": "ct", "place": "pl", "terrace": "ter",
}
WORDS = {
    "street": "st", "road": "rd", "avenue": "ave", "boulevard": "blvd",
    "drive": "dr", "lane": "ln", "court": "ct", "parkway": "pkwy",
    "place": "pl", "circle": "cir", "highway": "hwy", "terrace": "ter",
    "trail": "trl", "north": "n", "south": "s", "east": "e", "west": "w",
}


class GeocodeFailure(Exception):
    """Only fixed reason codes may leave the provider boundary."""

    def __init__(self, reason: str, *, diagnostic: dict | None = None):
        super().__init__(reason)
        self.diagnostic = sanitize_diagnostic(diagnostic)


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise GeocodeFailure("provider_error", diagnostic={"version": 1, "cause": "redirect_refused"})


def sanitize_diagnostic(value: dict | None) -> dict:
    """Allow only bounded enums/counts/booleans, including at the RPC boundary."""
    if (not isinstance(value, dict) or type(value.get("version")) is not int
            or value["version"] != 1 or not isinstance(value.get("cause"), str)
            or value["cause"] not in DIAGNOSTIC_CAUSES):
        return {}
    clean = {"version": 1, "cause": value["cause"]}
    for name, minimum, maximum in (("http_status", 100, 599), ("result_count", 0, 3)):
        if type(value.get(name)) is int and minimum <= value[name] <= maximum:
            clean[name] = value[name]
    error_class = value.get("error_class")
    if isinstance(error_class, str) and error_class in DIAGNOSTIC_ERROR_CLASSES:
        clean["error_class"] = error_class
    clean.update({name: value[name] for name in DIAGNOSTIC_FLAGS if type(value.get(name)) is bool})
    candidate = sanitize_us_candidate(value.get("candidate"))
    if value["cause"] == "result_mismatch" and candidate is not None:
        clean["candidate"] = candidate
    return clean


def sanitize_us_candidate(value: dict | None) -> dict | None:
    """Keep a rejected public-venue point for private review, never a raw response.

    This does not accept the point or alter geocoding. The database independently
    validates the shape and requires active approved staged-address demand before
    retaining it. Only bounded address components may accompany the point;
    arbitrary provider text and response fields are omitted.
    """
    if not isinstance(value, dict) or value.get("country_code") != "US":
        return None
    lat, lng, score = (value.get(name) for name in ("latitude", "longitude", "accuracy"))
    try:
        valid_numbers = all(type(number) in (int, float) and math.isfinite(number)
                            for number in (lat, lng, score))
    except (OverflowError, TypeError, ValueError):
        valid_numbers = False
    if (not valid_numbers or not -90 <= lat <= 90 or not -180 <= lng <= 180 or not 0 <= score <= 1
            or not isinstance(value.get("accuracy_type"), str)
            or value["accuracy_type"] not in ACCEPTED_ACCURACY_TYPES
            or not isinstance(value.get("state_code"), str)
            or re.fullmatch(r"[A-Z]{2}", value["state_code"]) is None):
        return None
    clean = {"latitude": lat, "longitude": lng, "accuracy": score,
            "accuracy_type": value["accuracy_type"], "country_code": "US",
            "state_code": value["state_code"]}
    components = value.get("address_components")
    if isinstance(components, dict):
        limits = {"number": 16, "predirectional": 16, "street": 96,
                  "suffix": 24, "postdirectional": 16, "city": 96,
                  "state_province": 2, "zip": 10, "postal_code": 10}
        bounded = {name: components[name] for name, limit in limits.items()
                   if isinstance(components.get(name), str)
                   and 1 <= len(components[name]) <= limit
                   and re.fullmatch(r"[ -~]+", components[name])}
        if bounded:
            clean["address_components"] = bounded
    return clean


def canonical(value: str) -> str:
    value = value.lower().replace(".", "")
    value = re.sub(r"\b(" + "|".join(WORDS) + r")\b",
                   lambda m: WORDS[m.group()], value)
    return ",".join(re.sub(r"\s+", " ", x.strip()) for x in value.split(","))


# When a street type is also a word in the street name, global suffix
# abbreviation loses evidence ("Court Street" becomes "ct st"). Compare the
# published name and terminal type separately from the durable address key.
US_STREET_TYPES = {word: abbreviation for word, abbreviation in WORDS.items()
                   if word not in {"north", "south", "east", "west"}}
US_STREET_TYPES.update({"plaza": "plz", "way": "way", "loop": "loop", "pike": "pike"})
US_TERMINAL_TYPES = {**{short: short for short in US_STREET_TYPES.values()}, **US_STREET_TYPES}
US_DIRECTIONS = {"north": "n", "south": "s", "east": "e", "west": "w"}


def spelled_street_identity(numbered_street: str) -> str | None:
    """Return a comparison key only when abbreviating a name word loses spelling."""
    text = numbered_street.lower().replace(".", "").strip()
    text = re.sub(r"\s+(?:ste|suite|unit|apt|apartment|#)\s+[a-z0-9-]+$", "", text)
    words = text.split()
    if len(words) < 3 or not re.fullmatch(r"[0-9]{1,6}(?:[a-z]|-[0-9a-z]+)?", words[0]):
        return None
    words = [US_DIRECTIONS.get(word, word) for word in words[1:]]
    after = [words.pop()] if words[-1] in {"n", "s", "e", "w", "ne", "nw", "se", "sw"} else []
    suffix = US_TERMINAL_TYPES.get(words.pop())
    if not suffix or not any(word in US_STREET_TYPES and US_STREET_TYPES[word] != word for word in words):
        return None
    return " ".join([*words, suffix, *after])


def normalize_gb_postcode(value: str) -> str:
    """Validate a full postcode's shape; never infer one from an outward code."""
    compact = re.sub(r"\s+", "", str(value or "")).upper()
    return compact[:-3] + " " + compact[-3:] if GB_POSTCODE.fullmatch(compact) else ""


def gb_address_part(value: str, *, street: bool = False) -> str:
    """Mirror the database's bounded reviewed GB street/town normalization."""
    value = str(value or "")
    if (len(value) > 180 or re.search(r"[\x00-\x1f\x7f,/<>]", value)
            or re.search(r"https?:|www\.", value, re.I)):
        return ""
    value = re.sub(r"\s+", " ", value).strip().lower()
    if len(value) < 2 or not re.search(r"[a-z]", value):
        return ""
    if street:
        value = value.replace(".", "")
        value = re.sub(r"\b(" + "|".join(GB_STREET_WORDS) + r")\b",
                       lambda match: GB_STREET_WORDS[match.group()], value)
    if (re.search(r"\b(online|virtual|zoom|unknown|tbd)\b", value)
            or re.search(r"\bp\.?o\.? box\b", value)):
        return ""
    return value


def result_address_parts(item: dict, country_code: str = "US") -> tuple[str, str, str, str]:
    """Return normalized street, city, state, and postal code separately."""
    c = item.get("address_components") or {}
    street = " ".join(str(c.get(k) or "") for k in
                      ("number", "predirectional", "street", "suffix", "postdirectional",
                       "unit_type", "unit_number"))
    city = str(c.get("city") or "")
    state = str(c.get("nation" if country_code == "GB" else "state_province") or "")
    postal = (normalize_gb_postcode(c.get("postal_code")) if country_code == "GB" else
              re.sub(r"[^0-9-]", "", str(c.get("zip") or c.get("postal_code") or "")))
    if country_code == "GB":
        return gb_address_part(street, street=True), gb_address_part(city), gb_address_part(state), postal
    return canonical(street), canonical(city), canonical(state), postal


def expected_address_parts(address: str, country_code: str = "US") -> tuple[str, str, str, str]:
    parts = [part.strip() for part in str(address or "").split(",")]
    if country_code == "GB":
        # Admin reviews an exact venue identity and supplies these three fields.
        # A free-form fourth field must not be silently dropped or become a state.
        return ((gb_address_part(parts[0], street=True), gb_address_part(parts[1]),
                 "", normalize_gb_postcode(parts[2])) if len(parts) == 3 and len(address) <= 400
                else ("", "", "", ""))
    street = canonical(parts[0] if parts else "")
    city = canonical(parts[1] if len(parts) > 1 else "")
    state_zip = parts[2] if len(parts) > 2 else ""
    state_match = re.match(r"\s*([A-Za-z]{2})(?:\s+(\d{5}(?:-\d{4})?))?\s*$", state_zip)
    state = canonical(state_match.group(1) if state_match else state_zip)
    postal = state_match.group(2) if state_match and state_match.group(2) else ""
    return street, city, state, postal


# Only a county/state centroid is too broad to represent a physical event.
# Geocodio's other documented tiers are its coordinates, not fabricated pins.
ACCEPTED_ACCURACY_TYPES = frozenset({
    "rooftop", "point", "range_interpolation", "nearest_rooftop_match",
    "intersection", "street_center", "place",
})


def _street_without_number_and_unit(value: str) -> str:
    """Compare the publisher and Geocodio street even when a suite is absent."""
    main = re.sub(r"^[0-9][a-z0-9-]*\s+", "", canonical(value))
    return re.sub(
        r"\s+(?:ste|suite|unit|apt|apartment|#)\s+[a-z0-9-]+$", "", main
    )


_STREET_NUMBER_NAMES = (
    ("one", "first"), ("two", "second"), ("three", "third"),
    ("four", "fourth"), ("five", "fifth"), ("six", "sixth"),
    ("seven", "seventh"), ("eight", "eighth"), ("nine", "ninth"),
    ("ten", "tenth"), ("eleven", "eleventh"), ("twelve", "twelfth"),
    ("thirteen", "thirteenth"), ("fourteen", "fourteenth"),
    ("fifteen", "fifteenth"), ("sixteen", "sixteenth"),
    ("seventeen", "seventeenth"), ("eighteen", "eighteenth"),
    ("nineteen", "nineteenth"), ("twenty", "twentieth"),
)
_ORDINAL_STREETS = {ordinal: i for i, (_, ordinal) in enumerate(_STREET_NUMBER_NAMES, 1)}
_NY_CARDINAL_STREETS = {cardinal: i for i, (cardinal, _) in enumerate(_STREET_NUMBER_NAMES, 1)}


def _numbered_street_key(core: str, *, allow_cardinals: bool) -> tuple[str, int, str, str] | None:
    """Keep directions and street type when comparing 'Second St' with '2nd St'.

    NY also uses bare cardinals such as '115 STREET' in its facility directory.
    """
    match = re.fullmatch(
        r"(?:(n|s|e|w) )?([1-9][0-9]{0,3}(?:st|nd|rd|th)?|[a-z]+) "
        r"(st|ave)(?: (n|s|e|w))?", core)
    if match is None:
        return None
    before, token, kind, after = match.groups()
    numeric = re.fullmatch(r"([1-9][0-9]{0,3})(st|nd|rd|th)?", token)
    if numeric:
        number = int(numeric.group(1))
        expected = ("th" if 10 < number % 100 < 14 else
                    {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th"))
        suffix = numeric.group(2)
        if suffix != expected and not (allow_cardinals and suffix is None):
            return None
    else:
        number = _ORDINAL_STREETS.get(token)
        if number is None and allow_cardinals:
            number = _NY_CARDINAL_STREETS.get(token)
        if number is None:
            return None
    return before or "", number, kind, after or ""


def _street_words_match(actual: str, expected: str, state: str) -> bool:
    if actual == expected:
        return True
    # Compare only the terminal Square/Sq type. Keep durable query keys and
    # street-name words untouched; the caller still checks house/city/state.
    square_type = r"\s+(?:square|sq)$"
    if (re.search(square_type, actual) and re.search(square_type, expected)
            and re.sub(square_type, " square", actual)
            == re.sub(square_type, " square", expected)):
        return True
    allow_cardinals = state == "ny"
    actual_key = _numbered_street_key(actual, allow_cardinals=allow_cardinals)
    return actual_key is not None and actual_key == _numbered_street_key(expected, allow_cardinals=allow_cardinals)


def _strict_us_street_spelling(actual: str, expected: str, state: str) -> bool:
    """Compare narrow, complete street spellings; not general fuzzy matching."""
    if not re.fullmatch(r"[a-z]{2}", state) or not actual or not expected:
        return False
    # A state route number must name the query's own state, never a US,
    # county, Interstate, directional, business or alternate route.
    state_route = rf"(?:{state}[- ]|{state} (?:rte|route) |state (?:rte|route) )([1-9][0-9]{{0,3}})"
    a, b = re.fullmatch(state_route, actual), re.fullmatch(state_route, expected)
    if a and b:
        return a.group(1) == b.group(1)
    # A single hyphen between exactly two alphabetic street-name words is
    # equivalent to a single space. No number, directional or type change.
    pattern = r"([a-z]{2,})[- ]([a-z]{2,}) (st|rd|ave|blvd|dr|ln|ct|way|pkwy|pl|cir|trl)"
    a, b = re.fullmatch(pattern, actual), re.fullmatch(pattern, expected)
    return bool(a and b and a.groups() == b.groups()
                and ("-" in actual) != ("-" in expected))


def _gb_address_matches(item: dict, address: str) -> bool:
    """Keep the reviewed street/town identity while retaining provider precision."""
    expected_street, expected_city, _, expected_postal = expected_address_parts(address, "GB")
    if not expected_street or not expected_city or not expected_postal:
        return False
    _, result_city, _, result_postal = result_address_parts(item, "GB")
    kind = item.get("accuracy_type")
    same_town = bool(result_city and result_city == expected_city)
    if kind in {"place", "intersection"}:
        return same_town
    if kind not in ACCEPTED_ACCURACY_TYPES:
        return False
    components = item.get("address_components") or {}
    provider_core = gb_address_part(" ".join(
        str(components.get(k) or "") for k in
        ("predirectional", "street", "suffix", "postdirectional")
    ).strip(), street=True)
    expected_core = re.sub(r"^[0-9][a-z0-9-]*\s+", "", expected_street)
    expected_core = re.sub(r"\s+(?:ste|suite|unit|apt|apartment|#)\s+[a-z0-9-]+$", "", expected_core)
    if not provider_core or provider_core != expected_core:
        return False
    # A full postcode can disambiguate a postal-town alias, never a different
    # street or venue. Street approximations can fall elsewhere on that street.
    if not same_town and result_postal != expected_postal:
        return False
    if kind in {"rooftop", "point"}:
        raw_postal = str(components.get("postal_code") or "").strip()
        if raw_postal and result_postal != expected_postal:
            return False
        number = re.match(r"^([0-9][a-z0-9-]*)\s+", expected_street)
        if number and str(components.get("number") or "").strip().lower() != number.group(1):
            return False
    return True


def address_matches(item: dict, address: str, country_code: str = "US") -> bool:
    """Trust provider-ranked coordinates while preventing wrong-state/area pins.

    An exact building and publisher ZIP may explain a postal-city alias. For approximate
    street matches, the city must agree, but house number/unit detail may be
    absent or interpolated. Geocodio's 'place' means an approximate city pin.
    """
    if country_code == "GB":
        return _gb_address_matches(item, address)
    if country_code != "US":
        return False
    result_street, result_city, result_state, result_postal = result_address_parts(item)
    expected_street, expected_city, expected_state, expected_postal = expected_address_parts(address)
    if not expected_street or not expected_city or not expected_state:
        return False
    if not result_state or result_state != expected_state:
        return False

    literal_street = spelled_street_identity(address.split(",", 1)[0])
    if literal_street:
        components = item.get("address_components") or {}
        provider_words = " ".join(str(components.get(field) or "") for field in
                                  ("predirectional", "street", "suffix", "postdirectional"))
        if spelled_street_identity("1 " + provider_words) != literal_street:
            return False
        if expected_postal and result_postal and expected_postal != result_postal[:len(expected_postal)]:
            return False
        if result_city != expected_city and not (
                expected_postal and result_postal.startswith(expected_postal)
                and item.get("accuracy_type") in {"rooftop", "point"}
                and str(components.get("number") or "").lower() == expected_street.split(" ", 1)[0]):
            return False

    # The submitter requires city evidence even for a literal street match.
    # A different postal city must satisfy the building-level checks below.
    if result_street == expected_street and result_city == expected_city:
        return not (expected_postal and result_postal and expected_postal != result_postal)

    kind = item.get("accuracy_type")
    if kind in {"place", "intersection"}:
        return bool(result_city and result_city == expected_city)
    if kind not in ACCEPTED_ACCURACY_TYPES:
        return False
    if not result_city:
        return False

    # Compare the physical building street fields, not a provider's optional
    # unit fragments. Geocodio sometimes returns a unit_type without a number
    # (or vice versa); neither changes which building was geocoded.
    components = item.get("address_components") or {}
    provider_core = canonical(" ".join(
        str(components.get(k) or "") for k in
        ("predirectional", "street", "suffix", "postdirectional")
    ).strip())
    expected_core = _street_without_number_and_unit(expected_street)
    if result_city != expected_city:
        # A rooftop in the publisher's ZIP can use a postal city label and
        # omit the suite. Require the complete physical building identity.
        raw_zip = str(components.get("zip") or "").strip() or str(components.get("postal_code") or "").strip()
        return bool(
            kind in {"rooftop", "point"}
            and expected_postal
            and re.fullmatch(r"[0-9]{5}(?:-[0-9]{4})?", raw_zip)
            and raw_zip[:5] == expected_postal[:5]
            and ("-" not in expected_postal or raw_zip == expected_postal)
            and provider_core
            and provider_core == expected_core
            and result_street.split(" ", 1)[0] == expected_street.split(" ", 1)[0]
        )
    if (provider_core != expected_core and expected_postal and result_postal
            and expected_postal != result_postal):
        # The new lexical equivalence must not discard a supplied ZIP conflict.
        return False
    require_house_number = (kind in {"rooftop", "point"}
                            or (expected_state != "ny" and provider_core != expected_core))
    # The narrow spelling exception requires exact building-grade, top
    # provider confidence and identical city/state. The ZIP conflict check
    # above still applies. Never relax an interpolated or approximate street.
    lexical_match = (
        kind in {"rooftop", "point"}
        and type(item.get("accuracy")) in (int, float)
        and item["accuracy"] == 1
        and re.fullmatch(r"[0-9][0-9a-z-]*", expected_street.split(" ", 1)[0])
        and result_street.split(" ", 1)[0] == expected_street.split(" ", 1)[0]
        and _strict_us_street_spelling(provider_core, expected_core, expected_state)
    )
    return bool(
        provider_core
        and (_street_words_match(provider_core, expected_core, expected_state) or lexical_match)
        and (not require_house_number
             or result_street.split(" ", 1)[0] == expected_street.split(" ", 1)[0])
    )


def coordinates(item: dict) -> tuple[float, float]:
    loc = item.get("location") or {}
    lat, lng = loc.get("lat"), loc.get("lng")
    if (type(lat) not in (int, float) or type(lng) not in (int, float)
            or not math.isfinite(lat) or not math.isfinite(lng)
            or not -90 <= lat <= 90 or not -180 <= lng <= 180):
        raise GeocodeFailure("invalid_response")
    return float(lat), float(lng)


def distance_m(a: dict, b: dict) -> float:
    lat1, lng1 = map(math.radians, coordinates(a))
    lat2, lng2 = map(math.radians, coordinates(b))
    h = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lng2-lng1)/2)**2
    return 12_742_000 * math.asin(min(1, math.sqrt(h)))


def country_matches(value: str, country_code: str) -> bool:
    return (value == "GB" if country_code == "GB" else
            value in ("US", "USA") if country_code == "US" else False)


def verify(payload: dict, address: str, country_code: str = "US") -> dict | None:
    """Accept Geocodio's ranked usable point, retaining its precision label.

    We no longer require 0.9+ rooftop/point accuracy or reject the top result
    because a second, lower-ranked candidate exists. Country/state and street
    or city evidence still stop obviously misplaced coordinates. Never treat
    county/state centroids as a local venue.
    """
    try:
        rows = payload.get("results")
        if not isinstance(rows, list) or not 1 <= len(rows) <= 2:
            return None
        first = rows[0]
        coordinates(first)
        score = float(first.get("accuracy"))
        if (not math.isfinite(score) or not 0 <= score <= 1
                or first.get("accuracy_type") not in ACCEPTED_ACCURACY_TYPES
                or not country_matches(first.get("address_components", {}).get("country"), country_code)
                or not address_matches(first, address, country_code)):
            return None

        # Geocodio orders these by confidence. Keep the first valid coordinate,
        # not a fabricated midpoint or a different, lower-ranked address.
        fields = {"address_components", "location", "accuracy", "accuracy_type",
                  "formatted_address", "source", "stable_address_key", "match_type"}
        return {"results": [{k: v for k, v in first.items() if k in fields}]}
    except (TypeError, ValueError, AttributeError, GeocodeFailure, OverflowError):
        return None


def reservation_matches(reservation: dict, address: str, country_code: str) -> bool:
    """GB needs an echoed, exact query/country binding; legacy US remains valid."""
    if (not isinstance(reservation, dict) or not isinstance(country_code, str)
            or country_code not in SUPPORTED_COUNTRIES):
        return False
    if country_code == "GB" or "country_code" in reservation or "query_text" in reservation:
        return (reservation.get("country_code") == country_code
                and reservation.get("query_text") == address)
    return True


def _result_diagnostic(payload: dict, address: str, country_code: str, http_status=None) -> dict:
    """Explain rejection with bounded private evidence; keep acceptance unchanged."""
    rows = payload.get("results") if isinstance(payload, dict) else None
    is_array = isinstance(rows, list)
    first = rows[0] if is_array and rows else None
    is_candidate = isinstance(first, dict)
    first = first if is_candidate else {}
    raw_components = first.get("address_components")
    components = raw_components if isinstance(raw_components, dict) else {}
    try:
        coordinates(first)
        coordinates_valid = True
    except (TypeError, ValueError, AttributeError, GeocodeFailure, OverflowError):
        coordinates_valid = False
    try:
        score = float(first.get("accuracy"))
        score_valid = math.isfinite(score) and 0 <= score <= 1
    except (TypeError, ValueError, OverflowError):
        score_valid = False
    try:
        address_match = address_matches(first, address, country_code)
    except (TypeError, ValueError, AttributeError, OverflowError):
        address_match = False
    _, town, _, postcode = result_address_parts({"address_components": components}, country_code)
    expected_street, expected_town, expected_state, expected_postcode = expected_address_parts(address, country_code)
    raw_street = " ".join(str(components.get(k) or "") for k in
                          ("predirectional", "street", "suffix", "postdirectional")).strip()
    if country_code == "GB":
        street = gb_address_part(raw_street, street=True)
        expected_core = re.sub(r"^[0-9][a-z0-9-]*\s+", "", expected_street)
        expected_core = re.sub(r"\s+(?:ste|suite|unit|apt|apartment|#)\s+[a-z0-9-]+$", "", expected_core)
    else:
        street, expected_core = canonical(raw_street), _street_without_number_and_unit(expected_street)

    def present(name):
        return isinstance(components.get(name), str) and bool(components[name].strip())

    if is_array and not rows:
        cause = "empty_results"
    elif not is_array or not 1 <= len(rows) <= 2 or not is_candidate:
        cause = "invalid_results"
    elif not coordinates_valid or not score_valid or not isinstance(raw_components, dict):
        cause = "invalid_result"
    else:
        cause = "result_mismatch"
    # Only the first provider-ranked US candidate is retained privately. No
    # fabricated midpoint or lower-ranked replacement. Components are bounded
    # exact provider strings, gated again by approved staged demand in the DB.
    candidate = None
    if (country_code == "US" and components.get("country") in ("US", "USA")
            and coordinates_valid and score_valid):
        latitude, longitude = coordinates(first)
        candidate = sanitize_us_candidate({
            "latitude": latitude, "longitude": longitude, "accuracy": score,
            "accuracy_type": first.get("accuracy_type"), "country_code": "US",
            "state_code": components.get("state_province"),
            "address_components": components,
        })
    return sanitize_diagnostic({
        "version": 1, "cause": cause, "http_status": http_status,
        "result_count": min(len(rows), 3) if is_array else 0,
        "results_array": is_array, "candidate_object": is_candidate,
        "components_object": isinstance(raw_components, dict),
        "coordinates_valid": coordinates_valid, "score_valid": score_valid,
        "accuracy_type_valid": (isinstance(first.get("accuracy_type"), str)
                                and first["accuracy_type"] in ACCEPTED_ACCURACY_TYPES),
        "country_valid": country_matches(components.get("country"), country_code),
        "address_match": address_match,
        "town_match": bool(town and expected_town and town == expected_town),
        "street_match": bool(street and expected_core and (
            _street_words_match(street, expected_core, expected_state) if country_code == "US"
            else street == expected_core)),
        "postcode_match": bool(postcode and expected_postcode and postcode == expected_postcode),
        "country_present": present("country"), "town_present": present("city"),
        "street_present": present("street"),
        "postcode_present": present("postal_code") or (country_code == "US" and present("zip")),
        "candidate": candidate,
    })


def _provider_error_class(message) -> str:
    """Classify only explicit documented error phrases; never infer a plan."""
    if not isinstance(message, str) or len(message) > 1_024:
        return "unclassified"
    message = re.sub(r"\s+", " ", message.strip()).casefold()
    if message.rstrip(".") == "could not geocode address, zip code or city/state are required":
        return "missing_locality"
    if message.startswith("you can't make this request as it is above your daily maximum."):
        return "usage_limit"
    if message.startswith("this api key does not have permission to access this feature."):
        return "key_permission"
    if re.match(r"^(?:your|this) account does not have access to (?:uk|united kingdom) data(?:[.! ]|$)", message):
        return "uk_access_denied"
    return "unclassified"


def _http_failure_diagnostic(error: HTTPError) -> dict:
    diagnostic = {"version": 1, "cause": "http_rejected", "http_status": error.code,
                  "error_class": "unclassified"}
    try:
        raw = error.read(MAX_ERROR_RESPONSE + 1)
        if len(raw) <= MAX_ERROR_RESPONSE:
            payload = json.loads(raw)
            if isinstance(payload, dict):
                diagnostic["error_class"] = _provider_error_class(payload.get("error"))
    except (AttributeError, OSError, TypeError, ValueError, UnicodeError):
        pass
    finally:
        try:
            error.close()
        except (AttributeError, OSError, ValueError):
            pass
    return sanitize_diagnostic(diagnostic)


def geocode(address: str, key: str, *, reservation: dict, country_code: str = "US",
            opener=None) -> dict | None:
    """A fresh SQL reservation is mandatory; never resend on a network failure."""
    try:
        valid = datetime.fromisoformat(str(reservation["valid_until"]).replace("Z", "+00:00"))
        if (not reservation_matches(reservation, address, country_code)
                or not reservation.get("allowed") or not reservation.get("request_id") or (
                valid - datetime.now(timezone.utc)).total_seconds() < TIMEOUT + 1):
            raise GeocodeFailure("invalid_reservation")
    except (KeyError, ValueError, TypeError):
        raise GeocodeFailure("invalid_reservation") from None
    if not key:
        raise GeocodeFailure("provider_auth")
    query = address
    if country_code == "GB":
        street, city, _, postal = expected_address_parts(address, country_code)
        if not street or not city or not postal:
            raise GeocodeFailure("invalid_request")
        parts = address.split(",")
        query = ",".join((parts[0].strip(), parts[1].strip(), postal))
    request = Request(ENDPOINT + "?" + urlencode({
        "q": query, "country": "GB" if country_code == "GB" else "USA", "limit": 2}),
                      headers={"Authorization": "Bearer " + key,
                               "User-Agent": "RoomQuest-Forward-Geocoder/1.0",
                               "Accept": "application/json"})
    http_status = None
    try:
        with (opener or build_opener(NoRedirects()).open)(request, timeout=TIMEOUT) as response:
            http_status = getattr(response, "status", None)
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise GeocodeFailure("invalid_response", diagnostic={
                    "version": 1, "cause": "response_too_large", "http_status": http_status})
            payload = json.loads(raw)
            match = verify(payload, address, country_code)
            if match is None:
                raise GeocodeFailure("ambiguous", diagnostic=_result_diagnostic(
                    payload, address, country_code, http_status))
            return match
    except HTTPError as exc:
        reason = ("rate_limited" if exc.code == 429 else
                  ("provider_country_access" if country_code == "GB" and exc.code == 403 else "provider_auth")
                  if exc.code in (401, 403) else
                  "ambiguous" if exc.code in (400, 422) else "provider_error")
        raise GeocodeFailure(reason, diagnostic=_http_failure_diagnostic(exc)) from None
    except (URLError, TimeoutError, OSError):
        raise GeocodeFailure("provider_error", diagnostic={"version": 1, "cause": "transport_error"}) from None
    except (ValueError, UnicodeError):
        raise GeocodeFailure("invalid_response", diagnostic={
            "version": 1, "cause": "invalid_json", "http_status": http_status}) from None


def rpc(action: str, payload: dict | None = None):
    try:
        if action == "claim":
            if (payload or {}).get("gb_provider") == "geoapify":
                result = supabase_rpc(RPC, {"p_action": "claim_v2", "p_payload": payload}, timeout=12)
            else:
                result = supabase_rpc("community_collector_geocoder_claim_v2",
                                      {"p_limit": (payload or {}).get("limit", 1)},
                                      timeout=12)
        else:
            result = supabase_rpc(RPC, {"p_action": action, "p_payload": payload or {}}, timeout=12)
        print("geocoder_rpc_ok", action)
        return result
    except Exception as exc:
        # Submit failures get one bounded diagnostic from run_batch, where the
        # already-returned match is available. Never print RPC exception text.
        if action != "submit":
            print("geocoder_rpc_failed", action, type(exc).__name__)
        raise


def _submit_failure_diagnostic(identity: dict, address: str, match: dict,
                               error: Exception) -> dict:
    """Report only fixed validation flags and well-formed queue identifiers."""
    if identity.get("provider") == "geoapify":
        from roomquest.geoapify_geocoder import result_diagnostic
        def safe_id(name, pattern):
            value = identity.get(name)
            return value if isinstance(value, str) and re.fullmatch(pattern, value) else None
        return {
            "event": "geocoder_submit_failed", "provider": "geoapify",
            "venue_key": safe_id("venue_key", r"[0-9a-f]{32}"),
            "request_id": safe_id("request_id", r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"),
            "error_type": next((kind.__name__ for kind in
                                (PreviewError, HTTPError, URLError, TimeoutError, ConnectionError)
                                if isinstance(error, kind)), "unknown"),
            "validation": {name: value for name, value in result_diagnostic(match, address).items()
                           if name not in {"version", "cause"}},
        }
    rows = match.get("results") if isinstance(match, dict) else None
    rows = rows if isinstance(rows, list) else []
    first = rows[0] if rows and isinstance(rows[0], dict) else {}
    components = first.get("address_components")
    components = components if isinstance(components, dict) else {}
    country_code = identity.get("country_code", "US")
    actual_street, actual_city, actual_state, actual_postal = result_address_parts(
        {"address_components": components}, country_code)
    expected_street, expected_city, expected_state, expected_postal = expected_address_parts(address, country_code)
    try:
        score = float(first.get("accuracy") or 0)
        score_valid = math.isfinite(score) and 0 <= score <= 1
    except (TypeError, ValueError, OverflowError):
        score_valid = False

    def identifier(name: str, pattern: str):
        value = identity.get(name)
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else None

    def empty_component(name: str) -> bool:
        value = components.get(name)
        return isinstance(value, str) and not value.strip()

    error_type = next((kind.__name__ for kind in
                       (PreviewError, HTTPError, URLError, TimeoutError, ConnectionError)
                       if isinstance(error, kind)), "unknown")
    return {
        "event": "geocoder_submit_failed",
        "venue_key": identifier("venue_key", r"[0-9a-f]{32}"),
        "request_id": identifier("request_id", r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"),
        "error_type": error_type,
        "result_count": min(len(rows), 3),
        "city_present": bool(actual_city),
        "city_exact_match": bool(actual_city and expected_city and actual_city == expected_city),
        "city_space_insensitive_match": bool(actual_city and expected_city and
                                             actual_city.replace(" ", "") == expected_city.replace(" ", "")),
        "street_match": bool(actual_street and expected_street and actual_street == expected_street),
        "state_match": bool(actual_state and expected_state and actual_state == expected_state),
        "postal_match": bool(actual_postal and expected_postal and actual_postal == expected_postal),
        "empty_predirectional_component": empty_component("predirectional"),
        "empty_postdirectional_component": empty_component("postdirectional"),
        "score_valid": score_valid,
        "accuracy_type_valid": first.get("accuracy_type") in ACCEPTED_ACCURACY_TYPES,
        "country_valid": country_matches(components.get("country"), country_code),
    }


def valid_claim(claim: dict) -> bool:
    """Only the explicit v2 contract can authorize this country's request."""
    if not isinstance(claim, dict):
        return False
    if not all(isinstance(claim.get(k), str) and claim[k].strip()
               for k in ("venue_key", "lease_id", "query_text", "country_code")):
        return False
    country_code = claim["country_code"]
    if country_code not in SUPPORTED_COUNTRIES:
        return False
    street, city, state, postal = expected_address_parts(claim["query_text"], country_code)
    if country_code == "GB":
        return bool(street and city and postal)
    # Do not reinterpret a postcode-bearing GB query as a legacy US address.
    return bool(street and city and re.fullmatch(r"[a-z]{2}", state))


def _record_failure(database, identity: dict, reason: str, diagnostic=None):
    clean = sanitize_diagnostic(diagnostic) or {"version": 1, "cause": "unclassified"}
    database("fail", {**identity, "reason": reason, "diagnostic": clean})

    def identifier(name, pattern):
        value = identity.get(name)
        return value if isinstance(value, str) and re.fullmatch(pattern, value) else None

    print(json.dumps({
        "event": "geocoder_provider_failed", "reason": reason,
        "diagnostic": {name: value for name, value in clean.items() if name != "candidate"},
        "venue_key": identifier("venue_key", r"[0-9a-f]{32}"),
        "request_id": identifier("request_id", r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"),
    }, sort_keys=True, separators=(",", ":")))


def run_batch(*, max_requests: int = 10, deadline_seconds: int = 45,
              database=None, provider=None, clock=None) -> dict:
    """Claim one at a time and leave 20 seconds for reserve/provider/result I/O."""
    database, clock = database or rpc, clock or monotonic
    stats = dict(attempted=0, resolved=0, ambiguous=0, errors=0,
                 events_updated=0, quota_exhausted=False, stop_reason="batch_complete")
    keys = {"geocodio": os.environ.get("GEOCODIO_API_KEY", ""),
            "geoapify": os.environ.get("GEOAPIFY_API_KEY", "")}
    if (os.environ.get("FORWARD_GEOCODER_ENABLED") != "true"
            or os.environ.get("VERCEL_ENV") != "production" or not any(keys.values())):
        return {**stats, "stop_reason": "disabled"}
    gb_provider = os.environ.get("GB_GEOCODER_PROVIDER", "geocodio")
    if gb_provider not in keys:
        return {**stats, "stop_reason": "invalid_provider_configuration"}
    deadline = clock() + min(45, max(1, deadline_seconds))
    for _ in range(min(10, max(1, max_requests))):
        if clock() + 20 > deadline:
            stats["stop_reason"] = "deadline"
            break
        claim_options = {"limit": 1}
        if gb_provider == "geoapify":
            claim_options["gb_provider"] = gb_provider
        claims = database("claim", claim_options) or []
        if not claims:
            stats["stop_reason"] = "queue_empty_or_paused"
            break
        claim = claims[0]
        if not valid_claim(claim):
            # No reservation or provider request; leave this malformed lease for
            # operational review rather than guessing a country or address.
            stats["errors"] += 1
            stats["stop_reason"] = "invalid_claim"
            break
        country_code = claim["country_code"]
        provider_name = gb_provider if country_code == "GB" else "geocodio"
        key = keys[provider_name]
        if not key:
            # No budget reservation or provider attempt when configuration is
            # incomplete. The ordinary lease expiry makes this claim eligible.
            stats["errors"] += 1
            stats["stop_reason"] = "provider_not_configured"
            break
        if provider_name == "geoapify":
            from roomquest.geoapify_geocoder import geocode as geoapify_geocode
            request_provider = provider or geoapify_geocode
        else:
            request_provider = provider or geocode
        identity = {k: claim[k] for k in ("venue_key", "lease_id", "country_code")}
        if country_code == "GB":
            identity["query_text"] = claim["query_text"]
        if provider_name == "geoapify":
            identity["provider"] = provider_name
        reserved = database("reserve", identity)
        if not reserved.get("allowed"):
            stats["quota_exhausted"] = reserved.get("reason") == "quota_exhausted"
            stats["stop_reason"] = reserved.get("reason", "paused")
            break
        if (not reservation_matches(reserved, claim["query_text"], country_code)
                or (provider_name == "geoapify" and reserved.get("provider") != provider_name)):
            stats["errors"] += 1
            stats["stop_reason"] = "invalid_reservation"
            break
        stats["attempted"] += 1
        identity["request_id"] = reserved["request_id"]
        try:
            match = request_provider(claim["query_text"], key, reservation=reserved,
                                     country_code=country_code)
        except GeocodeFailure as exc:
            reason = str(exc)
            if reason not in {"provider_error", "provider_auth", "provider_country_access", "rate_limited",
                              "invalid_response", "ambiguous"}:
                reason = "provider_error"
            _record_failure(database, identity, reason, exc.diagnostic)
            stats["ambiguous" if reason == "ambiguous" else "errors"] += 1
            if reason in {"provider_auth", "provider_country_access", "rate_limited"}:
                stats["stop_reason"] = reason
                break
            continue
        if match is None:
            _record_failure(database, identity, "ambiguous")
            stats["ambiguous"] += 1
        else:
            try:
                result = database("submit", {**identity, "response": match})
            except (PreviewError, URLError, TimeoutError, ConnectionError) as exc:
                # The database may have committed despite a transport failure.
                # Keep the lease/outcome and consumed reservation intact: never
                # replay submit, call fail, or repeat this provider request here.
                stats["errors"] += 1
                print(json.dumps(_submit_failure_diagnostic(
                    identity, claim["query_text"], match, exc), sort_keys=True,
                    separators=(",", ":")))
                continue
            if (provider_name == "geoapify"
                    and (not isinstance(result, dict) or result.get("resolved") is not True)):
                # The database independently validates the native payload. An
                # HTTP success alone cannot claim its coordinates were saved.
                # Do not replace its outcome with fail or repeat the request.
                stats["errors"] += 1
                stats["stop_reason"] = "submit_not_resolved"
                break
            stats["resolved"] += 1
            stats["events_updated"] += int(result.get("events_updated", 0))
    return stats
