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
    # Reviewed by Ben 2026-12-14 (EVE-219). USPS place names and ZIPs used for
    # addresses inside Loudoun County. Chantilly and Dulles are excluded: both
    # names also cover Fairfax County addresses.
    "loudoun-county-va": {
        "state": "VA",
        "towns": frozenset(name.casefold() for name in (
            "Aldie", "Arcola", "Ashburn", "Bluemont", "Brambleton", "Broadlands",
            "Hamilton", "Hillsboro", "Lansdowne", "Leesburg",
            "Lincoln", "Lovettsville", "Lucketts", "Middleburg", "Paeonian Springs",
            "Philomont", "Potomac Falls", "Purcellville", "Round Hill", "South Riding",
            "Sterling", "Stone Ridge", "Waterford")),
        "zip": re.compile(r"^(?:2010[1-5]|2011[78]|20129|2013[1245]|2014[12789]|20152|2015[89]"
                          r"|20160|2016[4-7]|2017[5-8]|20180|20189|20197)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-23 (owner request: Palm Beach, Broward and Miami-Dade, FL).
    # USPS place names used for street addresses inside each county. The ZIP
    # ranges overlap at the county line (Deerfield Beach is 33441/33442), so
    # the town list is the deciding check.
    "palm-beach-county-fl": {
        "state": "FL",
        "towns": frozenset(name.casefold() for name in (
            "Atlantis", "Belle Glade", "Boca Raton", "Boynton Beach", "Briny Breezes",
            "Canal Point", "Cloud Lake", "Delray Beach", "Glen Ridge", "Golf", "Greenacres",
            "Gulf Stream", "Haverhill", "Highland Beach", "Hypoluxo", "Juno Beach", "Jupiter",
            "Jupiter Inlet Colony", "Lake Clarke Shores", "Lake Harbor", "Lake Park",
            "Lake Worth", "Lake Worth Beach", "Lantana", "Loxahatchee", "Loxahatchee Groves",
            "Manalapan", "Mangonia Park", "North Palm Beach", "Ocean Ridge", "Pahokee",
            "Palm Beach", "Palm Beach Gardens", "Palm Beach Shores", "Palm Springs",
            "Riviera Beach", "Royal Palm Beach", "South Bay", "South Palm Beach", "Tequesta",
            "Wellington", "West Palm Beach", "Westlake")),
        "zip": re.compile(r"^334\d{2}(?:-\d{4})?$"),
    },
    "broward-county-fl": {
        "state": "FL",
        "towns": frozenset(name.casefold() for name in (
            "Coconut Creek", "Cooper City", "Coral Springs", "Dania", "Dania Beach", "Davie",
            "Deerfield Beach", "Fort Lauderdale", "Ft. Lauderdale", "Hallandale",
            "Hallandale Beach", "Hillsboro Beach", "Hollywood", "Lauderdale By The Sea",
            "Lauderdale-By-The-Sea", "Lauderdale Lakes", "Lauderhill", "Lazy Lake",
            "Lighthouse Point", "Margate", "Miramar", "North Lauderdale", "Oakland Park",
            "Parkland", "Pembroke Park", "Pembroke Pines", "Plantation", "Pompano Beach",
            "Sea Ranch Lakes", "Southwest Ranches", "Sunrise", "Tamarac", "West Park",
            "Weston", "Wilton Manors")),
        "zip": re.compile(r"^(?:330(?:0[49]|19|2[0-9]|6[0-9]|7[0-7])|333\d{2}|3344[12])(?:-\d{4})?$"),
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
