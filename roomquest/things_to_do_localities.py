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
    # Reviewed 2026-12-26 (owner request: Baltimore and Anne Arundel counties, MD,
    # from the EVE-74 coverage-gap list). USPS place names for street addresses.
    "anne-arundel-county-md": {
        "state": "MD",
        "towns": frozenset(name.casefold() for name in (
            "Annapolis", "Annapolis Junction", "Arnold", "Brooklyn Park", "Churchton",
            "Crofton", "Crownsville", "Curtis Bay", "Davidsonville", "Deale", "Edgewater",
            "Ferndale", "Fort Meade", "Galesville", "Gambrills", "Glen Burnie", "Hanover",
            "Harmans", "Harwood", "Jessup", "Laurel", "Linthicum", "Linthicum Heights", "Lothian",
            "Mayo", "Millersville", "Odenton", "Pasadena", "Piney Orchard", "Riva", "Riviera Beach",
            "Severn", "Severna Park", "Shady Side", "Tracys Landing", "West River")),
        "zip": re.compile(r"^(?:20(?:701|724|733|751|755|758|76[45]|776|778|779)|21(?:0(?:3[25-7]|5[46]|6[0-2]|76|77|90)|1(?:0[68]|1[34]|2[2-3]|4[0-6])|2(?:25|26|40)|40[1-5]|409))(?:-\d{4})?$"),
    },
    "baltimore-county-md": {
        "state": "MD",
        "towns": frozenset(name.casefold() for name in (
            "Arbutus", "Baldwin", "Boring", "Butler", "Catonsville", "Cockeysville", "Dundalk",
            "Edgemere", "Essex", "Fork", "Germantown", "Glen Arm", "Glyndon", "Gwynn Oak",
            "Halethorpe", "Hereford", "Hunt Valley", "Kingsville", "Lansdowne", "Lutherville",
            "Lutherville Timonium", "Middle River", "Monkton", "Nottingham", "Oella", "Owings Mills",
            "Parkton", "Parkville", "Perry Hall", "Phoenix", "Pikesville", "Randallstown",
            "Reisterstown", "Rosedale", "Sparks", "Sparrows Point", "Stevenson", "Timonium",
            "Towson", "Upperco", "White Marsh", "Windsor Mill", "Woodlawn")),
        "zip": re.compile(r"^21(?:0(?:2[0-37-9]|3[0-1]|5[0-3]|5[57]|7[1]|8[2]|8[47]|9[2-3])|1(?:1[17]|2[0-1]|3[0-6]|5[0-6]|6[1-3])|2(?:0[4-9]|1[2-9]|2[0-2]|2[7-9]|3[4-7]|4[4]|8[2-6]))(?:-\d{4})?$"),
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
    # Reviewed 2026-12-27 (owner request: Hampton Roads, VA, next on the EVE-74
    # Tier 1 list). USPS place names for street addresses in the seven Hampton
    # Roads cities and Poquoson; their ZIPs are 233xx-237xx.
    # Reviewed 2026-12-28 (owner request: next metro on the EVE-74 Tier 1
    # list, Lincoln, NE). USPS place names in Lancaster County; Lincoln ZIPs are
    # 685xx, the county's towns use the 683xx/684xx codes listed here.
    "lincoln-ne": {
        "state": "NE",
        "towns": frozenset(name.casefold() for name in (
            "Lincoln", "Bennet", "Davey", "Denton", "Firth", "Hallam", "Hickman", "Malcolm",
            "Martell", "Panama", "Raymond", "Roca", "Sprague", "Walton", "Waverly")),
        "zip": re.compile(r"^68(?:5\d\d|3(?:17|36|39|58|68|72)|4(?:02|04|19|28|30|38|61|62))(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-28 (owner request: Boston metro). USPS place names for
    # the City of Boston (its neighborhoods are USPS names too) and the inner
    # cities and towns whose park pages the collector may read. ZIPs 021xx and
    # 024xx (Lynn's 019xx are left out).
    "boston-metro-ma": {
        "state": "MA",
        "towns": frozenset(name.casefold() for name in (
            "Boston", "Allston", "Brighton", "Charlestown", "Dorchester", "East Boston", "Hyde Park",
            "Jamaica Plain", "Mattapan", "Roslindale", "Roxbury", "South Boston", "West Roxbury",
            "Arlington", "Belmont", "Brookline", "Cambridge", "Chelsea", "Everett", "Lexington",
            "Malden", "Medford", "Milton", "Newton", "Quincy", "Revere", "Somerville", "Waltham",
            "Watertown")),
        "zip": re.compile(r"^02(?:1\d\d|4[0-7]\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-28 (owner request: New York metro). USPS place names for
    # the five boroughs (Queens addresses use neighborhood names), Westchester
    # County, and the Long Island towns that hold state parks. New York State
    # ZIPs 100xx-108xx (NYC and Westchester) and 110xx-119xx (Queens and Long Island).
    "nyc-metro-ny": {
        "state": "NY",
        "towns": frozenset(name.casefold() for name in (
            # New York City
            "New York", "Brooklyn", "Bronx", "Staten Island", "Astoria", "Arverne", "Bayside",
            "Bellerose", "Breezy Point", "Cambria Heights", "College Point", "Corona", "Douglaston",
            "East Elmhurst", "Elmhurst", "Far Rockaway", "Floral Park", "Flushing", "Forest Hills",
            "Fresh Meadows", "Glen Oaks", "Hollis", "Howard Beach", "Jackson Heights", "Jamaica",
            "Kew Gardens", "Little Neck", "Long Island City", "Maspeth", "Middle Village",
            "Oakland Gardens", "Ozone Park", "Queens Village", "Rego Park", "Richmond Hill",
            "Ridgewood", "Rockaway Park", "Rosedale", "Saint Albans", "South Ozone Park",
            "South Richmond Hill", "Springfield Gardens", "Sunnyside", "Whitestone", "Woodhaven",
            "Woodside",
            # Westchester County
            "Ardsley", "Armonk", "Bedford", "Briarcliff Manor", "Bronxville", "Chappaqua",
            "Cortlandt Manor", "Croton-on-Hudson", "Cross River", "Dobbs Ferry", "Eastchester",
            "Elmsford", "Goldens Bridge", "Harrison", "Hartsdale", "Hastings-on-Hudson", "Hawthorne",
            "Irvington", "Katonah", "Larchmont", "Mamaroneck", "Mohegan Lake", "Mount Kisco",
            "Mount Pleasant", "Mount Vernon", "New Rochelle", "North Salem", "North White Plains", "Ossining", "Peekskill", "Pelham",
            "Pleasantville", "Port Chester", "Pound Ridge", "Purchase", "Rye", "Scarsdale",
            "Shrub Oak", "Sleepy Hollow", "Somers", "South Salem", "Tarrytown", "Thornwood",
            "Tuckahoe", "Valhalla", "White Plains", "Yonkers", "Yorktown Heights",
            # Long Island towns with state parks
            "Babylon", "Bay Shore", "Brentwood", "Centerport", "Cold Spring Harbor", "East Hampton",
            "East Islip", "Farmingdale", "Great River", "Huntington", "Islip", "Kings Park",
            "Lindenhurst", "Lloyd Harbor", "Massapequa", "Mastic", "Mastic Beach", "Montauk",
            "North Babylon", "Northport", "Oakdale", "Orient", "Oyster Bay", "Ridge", "Riverhead",
            "Shirley", "Smithtown", "Southampton", "Valley Stream", "Wading River", "Wantagh",
            "West Hempstead", "West Islip")),
        "zip": re.compile(r"^1(?:0[0-8]\d\d|1[0-9]\d\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-29 (owner request: successive runs for Atlanta, Phoenix,
    # Charlotte and Columbus OH). The City of Atlanta and Tempe sites refuse the
    # collector (403); these profiles cover the county and city park systems it
    # may read. USPS place names; ZIP ranges are the metro's own prefixes.
    # Atlanta metro: Cobb County and its cities, plus Atlanta itself.
    "atlanta-metro-ga": {
        "state": "GA",
        "towns": frozenset(name.casefold() for name in (
            "Atlanta", "Acworth", "Austell", "Kennesaw", "Mableton", "Marietta", "Powder Springs",
            "Smyrna", "Vinings", "Lithia Springs", "Sandy Springs", "Roswell", "Alpharetta",
            "Decatur", "Tucker", "Stone Mountain", "Lawrenceville", "Duluth", "Norcross",
            "Snellville", "Lilburn", "Buford", "Suwanee", "Dacula")),
        "zip": re.compile(r"^30(?:0\d\d|1[0-8]\d|3[0-4]\d)(?:-\d{4})?$"),
    },
    # Phoenix metro: the Valley cities whose park pages the collector reads.
    "phoenix-metro-az": {
        "state": "AZ",
        "towns": frozenset(name.casefold() for name in (
            "Phoenix", "Scottsdale", "Mesa", "Tempe", "Chandler", "Gilbert", "Glendale", "Peoria",
            "Paradise Valley", "Fountain Hills", "Cave Creek", "Carefree", "Surprise", "Goodyear",
            "Avondale", "Queen Creek", "Apache Junction")),
        "zip": re.compile(r"^85(?:[0-3]\d\d)(?:-\d{4})?$"),
    },
    # Charlotte metro: Mecklenburg (its park site refuses the collector),
    # Gaston and Cabarrus counties.
    "charlotte-metro-nc": {
        "state": "NC",
        "towns": frozenset(name.casefold() for name in (
            "Charlotte", "Cornelius", "Davidson", "Huntersville", "Matthews", "Mint Hill",
            "Pineville", "Gastonia", "Belmont", "Mount Holly", "Cramerton", "Dallas", "Stanley",
            "Bessemer City", "Lowell", "McAdenville", "Cherryville", "Concord", "Kannapolis",
            "Harrisburg", "Midland", "Mount Pleasant", "Mt. Pleasant")),
        "zip": re.compile(r"^28(?:0[0-9]\d|1[0-2]\d|2[0-8]\d)(?:-\d{4})?$"),
    },
    # Columbus, OH metro: Franklin County and the Metro Parks counties.
    "columbus-metro-oh": {
        "state": "OH",
        "towns": frozenset(name.casefold() for name in (
            "Columbus", "Bexley", "Canal Winchester", "Dublin", "Gahanna", "Galloway", "Grandview Heights",
            "Grove City", "Groveport", "Hilliard", "Lewis Center", "Lockbourne", "New Albany",
            "Orient", "Pickerington", "Plain City", "Powell", "Reynoldsburg", "Upper Arlington",
            "Westerville", "Whitehall", "Worthington", "Ashville", "Galena", "Sunbury", "Blacklick")),
        "zip": re.compile(r"^43(?:0\d\d|1\d\d|2[0-3]\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-30 (owner request: Las Vegas, Grand Rapids, Louisville
    # and Orlando/Tampa in sequence). Henderson, North Las Vegas, Kent County,
    # Louisville Metro Parks and Hillsborough County refuse the collector (403 or
    # a challenge page); these profiles cover the park sites it may read.
    # Las Vegas metro: Clark County. Every 891xx ZIP is the USPS town
    # "Las Vegas", so a street-and-ZIP address there names its town.
    "las-vegas-metro-nv": {
        "state": "NV",
        "towns": frozenset(name.casefold() for name in (
            "Las Vegas", "North Las Vegas", "Henderson", "Boulder City", "Blue Diamond",
            "Indian Springs", "Laughlin", "Logandale", "Overton", "Moapa", "Mesquite",
            "Searchlight", "Sandy Valley", "Mount Charleston", "Bunkerville", "Goodsprings")),
        "zip": re.compile(r"^89(?:0[0-4]\d|1[0-9]\d)(?:-\d{4})?$"),
        "zip_towns": ((re.compile(r"^891\d\d$"), "Las Vegas"),),
    },
    # Grand Rapids metro: Kent and Ottawa counties (494xx-495xx, Kent's 493xx).
    "grand-rapids-metro-mi": {
        "state": "MI",
        "towns": frozenset(name.casefold() for name in (
            "Grand Rapids", "Wyoming", "Kentwood", "Walker", "Grandville", "East Grand Rapids",
            "Rockford", "Cedar Springs", "Lowell", "Ada", "Byron Center", "Caledonia",
            "Comstock Park", "Sparta", "Kent City", "Alto", "Belmont", "Grand Haven", "Holland",
            "Zeeland", "Hudsonville", "Jenison", "Allendale", "Coopersville", "Spring Lake",
            "West Olive", "Marne", "Nunica", "Conklin", "Ferrysburg", "Rockford")),
        "zip": re.compile(r"^49(?:3[0-4]\d|4[0-6]\d|5\d\d)(?:-\d{4})?$"),
    },
    # Louisville metro: Jefferson County and Oldham County.
    "louisville-metro-ky": {
        "state": "KY",
        "towns": frozenset(name.casefold() for name in (
            "Louisville", "Jeffersontown", "St. Matthews", "Saint Matthews", "Shively",
            "Prospect", "Fern Creek", "Fairdale", "Okolona", "Middletown", "Anchorage",
            "Lyndon", "Pewee Valley", "Crestwood", "La Grange", "Goshen", "Buckner")),
        "zip": re.compile(r"^40(?:0[1-7]\d|2[0-9]\d)(?:-\d{4})?$"),
    },
    # Orlando/Tampa: Orange, Hillsborough and Pinellas counties.
    "orlando-tampa-fl": {
        "state": "FL",
        "towns": frozenset(name.casefold() for name in (
            "Orlando", "Winter Park", "Apopka", "Ocoee", "Winter Garden", "Windermere",
            "Maitland", "Gotha", "Oakland", "Zellwood", "Tampa", "Brandon", "Riverview",
            "Plant City", "Temple Terrace", "Lutz", "Valrico", "Seffner", "Ruskin",
            "Apollo Beach", "Clearwater", "Clearwater Beach", "St. Petersburg", "Saint Petersburg",
            "Largo", "Pinellas Park", "Dunedin", "Tarpon Springs", "Palm Harbor",
            "Safety Harbor", "Seminole", "Oldsmar", "Tierra Verde", "Gulfport",
            "Treasure Island", "Madeira Beach", "St. Pete Beach", "Indian Rocks Beach",
            "Belleair", "Belleair Bluffs", "Kenneth City", "South Pasadena", "Crystal Beach",
            "Ozona", "Indian Shores", "Redington Shores", "Lealman")),
        "zip": re.compile(r"^(?:32[78]\d\d|33[5-7]\d\d|346\d\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-31 (owner request: the next four metros). KC Parks
    # (kcparks.org) refuses the collector; Nashville's park pages give no park
    # address, so Cincinnati replaces it.
    # Minneapolis-St. Paul: Hennepin, Ramsey and the Three Rivers suburbs.
    "twin-cities-mn": {
        "state": "MN",
        "towns": frozenset(name.casefold() for name in (
            "Minneapolis", "St. Paul", "Saint Paul", "Bloomington", "Brooklyn Park", "Plymouth",
            "Maple Grove", "Eden Prairie", "Minnetonka", "Edina", "Richfield", "St. Louis Park",
            "Golden Valley", "Robbinsdale", "Brooklyn Center", "Crystal", "New Hope", "Champlin",
            "Dayton", "Rogers", "Maple Plain", "Medina", "Wayzata", "Minnetrista", "Mound",
            "Orono", "Excelsior", "Shorewood", "Chanhassen", "Chaska", "Victoria", "Carver",
            "Savage", "Prior Lake", "Shakopee", "Burnsville", "Eagan", "Apple Valley",
            "Lakeville", "Inver Grove Heights", "West St. Paul", "South St. Paul", "Mendota Heights",
            "Roseville", "Maplewood", "Shoreview", "Arden Hills", "New Brighton", "White Bear Lake",
            "Vadnais Heights", "Little Canada", "North St. Paul", "Falcon Heights", "Lauderdale",
            "Fridley", "Columbia Heights", "Coon Rapids", "Blaine", "Anoka", "Ramsey", "Andover",
            "Corcoran", "Greenfield", "Independence", "Hopkins", "Long Lake", "Loretto",
            "Hanover", "Elk River", "Woodbury", "Cottage Grove", "Stillwater", "Hastings")),
        "zip": re.compile(r"^55(?:0[0-9]\d|1\d\d|3[0-9]\d|4\d\d)(?:-\d{4})?$"),
    },
    # Kansas City metro, Kansas side: Johnson County (660xx-662xx).
    "kansas-city-metro-ks": {
        "state": "KS",
        "towns": frozenset(name.casefold() for name in (
            "Overland Park", "Olathe", "Shawnee", "Lenexa", "Leawood", "Prairie Village",
            "Merriam", "Mission", "Roeland Park", "Fairway", "Mission Hills", "Westwood",
            "Gardner", "Spring Hill", "De Soto", "Edgerton", "Lake Quivira", "Stilwell",
            "Kansas City", "Bonner Springs", "Edwardsville")),
        "zip": re.compile(r"^66(?:0[0-9]\d|1\d\d|2[0-2]\d)(?:-\d{4})?$"),
    },
    # Cincinnati metro: Hamilton County, OH (450xx-452xx).
    "cincinnati-metro-oh": {
        "state": "OH",
        "towns": frozenset(name.casefold() for name in (
            "Cincinnati", "Sharonville", "Harrison", "Cleves", "North Bend", "Blue Ash",
            "Montgomery", "Springdale", "Forest Park", "Mount Healthy", "Norwood", "Reading",
            "Loveland", "Madeira", "Indian Hill", "Cheviot", "Wyoming", "Glendale",
            "Evendale", "Milford", "Terrace Park", "Newtown", "Addyston", "Elmwood Place",
            "St. Bernard", "Deer Park", "Silverton", "Fairfax", "Mariemont", "Amberley",
            "Colerain Township", "Green Township", "Anderson Township", "Miami Township")),
        "zip": re.compile(r"^45(?:0[0-9]\d|1\d\d|2[0-4]\d)(?:-\d{4})?$"),
    },
    # Austin metro: Travis County (786xx-787xx).
    "austin-metro-tx": {
        "state": "TX",
        "towns": frozenset(name.casefold() for name in (
            "Austin", "Pflugerville", "Round Rock", "Cedar Park", "Leander", "Lakeway",
            "Bee Cave", "West Lake Hills", "Rollingwood", "Manor", "Del Valle", "Sunset Valley",
            "Lago Vista", "Jonestown", "Manchaca", "Buda", "Kyle", "Dripping Springs", "Spicewood")),
        "zip": re.compile(r"^78(?:6\d\d|7\d\d)(?:-\d{4})?$"),
    },
    # Reviewed 2027-01-01 (owner request: the next four metros, batch 3).
    # Portland metro: Multnomah, Washington and Clackamas counties (970xx-972xx).
    "portland-metro-or": {
        "state": "OR",
        "towns": frozenset(name.casefold() for name in (
            "Portland", "Gresham", "Troutdale", "Fairview", "Wood Village", "Maywood Park",
            "Beaverton", "Hillsboro", "Tigard", "Tualatin", "Lake Oswego", "Milwaukie",
            "West Linn", "Oregon City", "Happy Valley", "Clackamas", "Sherwood", "Forest Grove",
            "Cornelius", "Wilsonville", "Gladstone", "Boring", "Corbett", "Damascus")),
        "zip": re.compile(r"^97(?:0[0-9]\d|1\d\d|2[0-2]\d)(?:-\d{4})?$"),
    },
    # Seattle metro: King County (980xx-981xx).
    "seattle-metro-wa": {
        "state": "WA",
        "towns": frozenset(name.casefold() for name in (
            "Seattle", "Bellevue", "Kent", "Renton", "Federal Way", "Kirkland", "Redmond",
            "Auburn", "Shoreline", "Burien", "Sammamish", "Issaquah", "Bothell", "SeaTac",
            "Tukwila", "Des Moines", "Lake Forest Park", "Mercer Island", "Kenmore",
            "Woodinville", "Newcastle", "Normandy Park", "Maple Valley", "Covington",
            "Snoqualmie", "North Bend", "Vashon", "Enumclaw", "Duvall", "Carnation")),
        "zip": re.compile(r"^98[01]\d\d(?:-\d{4})?$"),
    },
    # Albuquerque metro: Bernalillo and Sandoval towns next to the city (870xx-871xx).
    # The city's park table gives quadrant streets ("9709 Layton NE") with no town.
    "albuquerque-metro-nm": {
        "state": "NM",
        "towns": frozenset(name.casefold() for name in (
            "Albuquerque", "Rio Rancho", "Corrales", "Los Ranchos de Albuquerque", "Tijeras",
            "Bosque Farms", "Los Lunas", "Placitas", "Bernalillo", "Cedar Crest", "Sandia Park")),
        "zip": re.compile(r"^87(?:0[0-6]\d|1[0-9]\d)(?:-\d{4})?$"),
    },
    # San Antonio metro: Bexar County (782xx) and its suburban ZIPs.
    "san-antonio-metro-tx": {
        "state": "TX",
        "towns": frozenset(name.casefold() for name in (
            "San Antonio", "Alamo Heights", "Converse", "Helotes", "Kirby", "Leon Valley",
            "Live Oak", "Universal City", "Schertz", "Selma", "Windcrest", "Terrell Hills",
            "Olmos Park", "Castle Hills", "Shavano Park", "Balcones Heights", "China Grove",
            "Saint Hedwig", "St. Hedwig", "Von Ormy", "Elmendorf", "Somerset", "Hill Country Village",
            "Hollywood Park", "Fair Oaks Ranch", "Cibolo", "Boerne")),
        "zip": re.compile(r"^(?:782\d\d|7800[56]|78015|78023|78069|78073|78101|78108|78109|78112"
                          r"|78148|78150|78152|78154)(?:-\d{4})?$"),
    },
    "hampton-roads-va": {
        "state": "VA",
        "towns": frozenset(name.casefold() for name in (
            "Chesapeake", "Hampton", "Newport News", "Norfolk", "Poquoson", "Portsmouth",
            "Suffolk", "Virginia Beach")),
        "zip": re.compile(r"^23(?:32[0-8]|43[2-9]|4[56]\d|5\d\d|6\d\d|70\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-27 (owner request: the Richmond, VA metro, next on the
    # EVE-74 Tier 1 list). USPS place names for street addresses in the City of
    # Richmond and Henrico, Chesterfield and Hanover counties. Petersburg and
    # Colonial Heights are left out: they are separate cities.
    "richmond-metro-va": {
        "state": "VA",
        "towns": frozenset(name.casefold() for name in (
            "Ashland", "Beaverdam", "Chester", "Chesterfield", "Doswell", "Glen Allen",
            "Hanover", "Henrico", "Highland Springs", "Mechanicsville", "Midlothian",
            "Montpelier", "Moseley", "North Chesterfield", "Richmond", "Rockville",
            "Sandston", "South Chesterfield")),
        "zip": re.compile(r"^2(?:30(?:05|15|47|59|60|69|75)|31(?:1[1-6]|20|46|50|92)|32\d\d|38(?:03|3[1-8]))(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-26 (owner request: next Tier 1 metros from the EVE-74
    # gap list, Raleigh/Wake). USPS place names for street addresses inside
    # Wake County. Durham, Clayton, Angier, Creedmoor and Youngsville are left
    # out: those names mostly cover addresses in neighbouring counties.
    "wake-county-nc": {
        "state": "NC",
        "towns": frozenset(name.casefold() for name in (
            "Apex", "Cary", "Fuquay Varina", "Fuquay-Varina", "Garner", "Holly Springs",
            "Knightdale", "Morrisville", "New Hill", "Raleigh", "Rolesville", "Wake Forest",
            "Wendell", "Willow Spring", "Zebulon")),
        "zip": re.compile(r"^27(?:50[23]|51[1-9]|52[369]|539|540|545|560|562|571|587|59[127]|6\d\d)(?:-\d{4})?$"),
    },
    # Reviewed 2026-12-26 (owner request: the Omaha metro, Nebraska side).
    # USPS place names for street addresses in Douglas and Sarpy counties;
    # their ZIPs are 680xx-681xx.
    "omaha-metro-ne": {
        "state": "NE",
        "towns": frozenset(name.casefold() for name in (
            "Bellevue", "Bennington", "Boys Town", "Elkhorn", "Gretna", "La Vista",
            "Offutt AFB", "Omaha", "Papillion", "Ralston", "Springfield", "Valley",
            "Waterloo")),
        "zip": re.compile(r"^68(?:0(?:0[57]|1[0-8]|2[268]|46|5[49]|6[49])|1\d\d)(?:-\d{4})?$"),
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


def zip_town(context, postal):
    """The one USPS town the profile names for ``postal`` (``zip_towns``), else None."""
    found = profile(context)
    if not found or not found["zip"].match(postal or ""):
        return None
    for pattern, town in found.get("zip_towns", ()):
        if pattern.match(postal):
            return town
    return None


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
