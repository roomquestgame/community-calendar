"""Reviewed locality profiles for Things To Do templates (EVE-219).

A profile is keyed by the source scope's ``locality_key`` and lists the USPS
place names (and ZIP codes) used for street addresses inside that county.
Templates use it only as a *check* on an address the publisher printed; the
target locality never becomes a location claim by itself.

Templates that read an address without a ZIP (plain "street, Town" lists) are
allowed only when a profile exists for the source, so the town list is the
whole check. Sources without a profile keep the previous behaviour: the
scope's own city/state plus a ZIP.
"""
import re

PROFILES = {
    # Reviewed 2026-11-29 for the Fairfax County Park Authority reader.
    "fairfax-county-va": {
        "state": "VA",
        "towns": frozenset(name.casefold() for name in (
            "Alexandria", "Annandale", "Burke", "Centreville", "Chantilly", "Clifton",
            "Dunn Loring", "Fairfax", "Fairfax Station", "Falls Church", "Fort Belvoir",
            "Great Falls", "Herndon", "Lorton", "McLean", "Merrifield", "Mount Vernon",
            "Oakton", "Reston", "Springfield", "Vienna")),
        "zip": re.compile(r"^(?:201|220|221|223)\d{2}(?:-\d{4})?$"),
    },
    # Prepared 2026-12-13 for the EVE-219 Loudoun test (needs owner review
    # before Loudoun becomes a production source). USPS place names and ZIPs
    # used for addresses inside Loudoun County.
    "loudoun-county-va": {
        "state": "VA",
        "towns": frozenset(name.casefold() for name in (
            "Aldie", "Arcola", "Ashburn", "Bluemont", "Brambleton", "Broadlands",
            "Chantilly", "Dulles", "Hamilton", "Hillsboro", "Lansdowne", "Leesburg",
            "Lincoln", "Lovettsville", "Lucketts", "Middleburg", "Paeonian Springs",
            "Philomont", "Potomac Falls", "Purcellville", "Round Hill", "South Riding",
            "Sterling", "Stone Ridge", "Waterford")),
        "zip": re.compile(r"^(?:2010[1-5]|2011[78]|20129|2013[1245]|2014[12789]|20152|2015[89]"
                          r"|20160|2016[4-7]|2017[5-8]|20180|20189|20197)(?:-\d{4})?$"),
    },
}


def profile(context):
    return PROFILES.get(str(context.get("locality_key", "")).strip().casefold())


def town_ok(context, town, state=None):
    """True when ``town`` is on the source's reviewed list (no ZIP needed)."""
    found = profile(context)
    if not found:
        return False
    if state is not None and state != found["state"]:
        return False
    return town.strip().casefold() in found["towns"]


def address_ok(city, state, postal, context):
    """Full-address check: reviewed profile when present, else the scope's city."""
    found = profile(context)
    if found:
        return (state == found["state"] and city.casefold() in found["towns"]
                and bool(found["zip"].match(postal or "")))
    want_state = str(context.get("state", "")).strip().upper()
    want_city = str(context.get("city", "")).strip().casefold()
    extra = {str(x).casefold() for x in context.get("postal_localities", []) if isinstance(x, str)}
    return bool(want_state and state == want_state and postal
                and (city.casefold() == want_city or city.casefold() in extra))
