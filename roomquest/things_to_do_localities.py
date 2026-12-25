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
    # Reviewed 2026-12-25 (owner request: Montgomery and Prince George's counties,
    # MD, chosen from the EVE-74 coverage-gap list). USPS place names for street
    # addresses. Takoma Park (20912) spans both counties.
    "montgomery-county-md": {
        "state": "MD",
        "towns": frozenset(name.casefold() for name in (
            "Ashton", "Aspen Hill", "Barnesville", "Beallsville", "Bethesda", "Boyds",
            "Brinklow", "Brookeville", "Burtonsville", "Cabin John", "Chevy Chase",
            "Clarksburg", "Cloverly", "Colesville", "Comus", "Damascus", "Darnestown",
            "Derwood", "Dickerson", "Gaithersburg", "Garrett Park", "Germantown",
            "Glen Echo", "Glenmont", "Highland", "Hyattstown", "Kensington", "Laytonsville",
            "Montgomery Village", "North Bethesda", "North Potomac", "Olney", "Poolesville",
            "Potomac", "Rockville", "Sandy Spring", "Silver Spring", "Spencerville",
            "Takoma Park", "Travilah", "Washington Grove", "Wheaton")),
        "zip": re.compile(r"^20(?:8(?:1[2-8]|3[2-9]|4[0-2]|5[0-5]|6[0168]|7[0-9]|8[0-9]|9[0-9])|9(?:0[1-6]|1[0-6]))(?:-\d{4})?$"),
    },
    "prince-georges-county-md": {
        "state": "MD",
        "towns": frozenset(name.casefold() for name in (
            "Accokeek", "Adelphi", "Aquasco", "Baden", "Beltsville", "Berwyn Heights",
            "Bladensburg", "Bowie", "Brandywine", "Brentwood", "Calverton", "Camp Springs",
            "Capitol Heights", "Cheltenham", "Cheverly", "Chillum", "Clinton", "College Park",
            "Colmar Manor", "Cottage City", "Croom", "District Heights", "Edmonston",
            "Fairmount Heights", "Forest Heights", "Forestville", "Fort Washington",
            "Glenarden", "Glenn Dale", "Greenbelt", "Hillcrest Heights", "Hyattsville",
            "Kettering", "Landover", "Landover Hills", "Langley Park", "Lanham", "Largo",
            "Laurel", "Marlow Heights", "Mitchellville", "Morningside", "Mount Rainier",
            "National Harbor", "New Carrollton", "North Brentwood", "Oxon Hill", "Riverdale",
            "Riverdale Park", "Seabrook", "Seat Pleasant", "Springdale", "Suitland",
            "Takoma Park", "Temple Hills", "University Park", "Upper Marlboro")),
        "zip": re.compile(r"^20(?:60[78]|613|623|7\d\d|90[34]|912)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-25 (owner request: the Birmingham, AL metro area).
    # USPS place names in the metro's core counties, Jefferson, Shelby and
    # St. Clair, for street addresses; their ZIPs are 350xx-352xx.
    "birmingham-metro-al": {
        "state": "AL",
        "towns": frozenset(name.casefold() for name in (
            "Adamsville", "Alabaster", "Argo", "Ashville", "Bessemer", "Birmingham", "Brighton",
            "Brookside", "Calera", "Center Point", "Chelsea", "Clay", "Columbiana", "Concord",
            "Fairfield", "Forestdale", "Fultondale", "Gardendale", "Graysville", "Harpersville",
            "Helena", "Homewood", "Hoover", "Hueytown", "Indian Springs Village", "Irondale",
            "Kimberly", "Leeds", "Lipscomb", "Margaret", "Maylene", "McCalla", "Midfield",
            "Montevallo", "Moody", "Morris", "Mount Olive", "Mountain Brook", "Odenville",
            "Pelham", "Pell City", "Pinson", "Pleasant Grove", "Shelby", "Springville",
            "Sterrett", "Tarrant", "Trafford", "Trussville", "Vestavia Hills", "Vincent",
            "Warrior", "Westover", "Wilsonville", "Wilton")),
        "zip": re.compile(r"^35[0-2]\d{2}(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-23 (owner request: Oakland and Macomb counties, MI).
    # USPS place names used for street addresses inside each county, with the
    # township forms the parks publish ("Shelby Township", "Clinton Twp").
    # 4831x ZIPs are Macomb (Sterling Heights, Utica, Shelby); other 483xx are
    # Oakland. Northville and Grosse Pointe span other counties and are left out.
    "oakland-county-mi": {
        "state": "MI",
        "towns": frozenset(name.casefold() for name in (
            "Auburn Hills", "Berkley", "Beverly Hills", "Bingham Farms", "Birmingham",
            "Bloomfield", "Bloomfield Hills", "Bloomfield Township", "Clarkston", "Clawson",
            "Commerce", "Commerce Township", "Davisburg", "Drayton Plains", "Farmington",
            "Farmington Hills", "Ferndale", "Franklin", "Hazel Park", "Highland",
            "Highland Township", "Holly", "Huntington Woods", "Independence Township",
            "Keego Harbor", "Lake Orion", "Lathrup Village", "Leonard", "Madison Heights",
            "Milford", "New Hudson", "Novi", "Oak Park", "Oakland", "Oakland Township",
            "Orchard Lake", "Orion Township", "Ortonville", "Oxford", "Pleasant Ridge",
            "Pontiac", "Rochester", "Rochester Hills", "Royal Oak", "South Lyon",
            "Southfield", "Springfield Township", "Sylvan Lake", "Troy", "Union Lake",
            "Walled Lake", "Waterford", "Waterford Township", "West Bloomfield",
            "West Bloomfield Township", "White Lake", "White Lake Township", "Wixom",
            "Wolverine Lake")),
        "zip": re.compile(r"^(?:48009|4801[57]|48025|4803[034]|48037|4806[789]|4807[0-6]|4808[3-6]"
                          r"|4809[89]|4816[57]|4817[78]|4830\d|483[2-9]\d|48428|48430|48438|48442"
                          r"|48462)(?:-\d{4})?$"),
    },
    "macomb-county-mi": {
        "state": "MI",
        "towns": frozenset(name.casefold() for name in (
            "Armada", "Bruce Township", "Center Line", "Chesterfield", "Chesterfield Township",
            "Clinton Township", "Clinton Twp", "Eastpointe", "Fraser", "Harrison Township",
            "Lenox", "Macomb", "Macomb Township", "Mount Clemens", "New Baltimore", "New Haven",
            "Ray", "Ray Township", "Richmond", "Romeo", "Roseville", "Saint Clair Shores",
            "St. Clair Shores", "Shelby Township", "Shelby Twp", "Sterling Heights", "Utica",
            "Warren", "Washington", "Washington Township")),
        "zip": re.compile(r"^(?:48005|48015|48021|48026|4803[5-9]|4804[0-8]|4805[01]|4806[256]"
                          r"|4808[0-2]|4808[89]|4809[0-6]|4831[0-8])(?:-\d{4})?$"),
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
