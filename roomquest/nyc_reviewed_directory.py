"""Exact NYC venue identities reviewed in the existing 2026-11-14 source mapping.

Only non-approximate numbered addresses are included. Each expected FacDB row
was fetched again on 2026-11-28; runtime must re-fetch the same UID and match all
seven fields before submitting through the normal venue/address/geocoder path.
This is an identity alias list, never an offline address fallback. Keep the
private SQL nyc_reviewed_directory_record manifest identical to these entries.

Review: docs/evidence/new-york-outdoors-final-venue-review-2026-11-14.json
"""
from __future__ import annotations


ALIASES = [
  {
    "venue_name": "Bartow Community Center - Room 31",
    "raw_address": "Bartow Community Center - Room 31",
    "borough": "Bx",
    "directory_record": {
      "uid": "b0ba53267fbb3db24317709e8da3d3f9",
      "facname": "CO-OP CITY NORC PROGRAM",
      "addressnum": "2049",
      "streetname": "BARTOW AVENUE",
      "boro": "BRONX",
      "city": "BRONX",
      "zipcode": "10475"
    }
  },
  {
    "venue_name": "BPL- Macon Library",
    "raw_address": "BPL- Macon Library",
    "borough": "Bk",
    "directory_record": {
      "uid": "f69667f4f7ce1078500258bbc8df6ba3",
      "facname": "BROOKLYN PUBLIC LIBRARY MACON",
      "addressnum": "361",
      "streetname": "LEWIS AVENUE",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11233"
    }
  },
  {
    "venue_name": "BronxWorks - Betances Community Center",
    "raw_address": "BronxWorks - Betances Community Center",
    "borough": "Bx",
    "directory_record": {
      "uid": "6cfa951052cf9c1c09dcf33ffbee4942",
      "facname": "BRONXWORKS",
      "addressnum": "547",
      "streetname": "EAST 146 STREET",
      "boro": "BRONX",
      "city": "BRONX",
      "zipcode": "10455"
    }
  },
  {
    "venue_name": "Brooklyn Public Library - Bay Ridge",
    "raw_address": "Brooklyn Public Library - Bay Ridge",
    "borough": "Bk",
    "directory_record": {
      "uid": "9485dd7e8834f69f332f73a580ee7aae",
      "facname": "BROOKLYN PUBLIC LIBRARY-BAY RIDGE",
      "addressnum": "7223",
      "streetname": "RIDGE BOULEVARD",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11209"
    }
  },
  {
    "venue_name": "Brooklyn Public Library - Park Slope",
    "raw_address": "Brooklyn Public Library - Park Slope",
    "borough": "Bk",
    "directory_record": {
      "uid": "64a4d7a6a341b1e5c406013a37d82bb5",
      "facname": "PARK SLOPE LIBRARY",
      "addressnum": "431",
      "streetname": "6 AVENUE",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11215"
    }
  },
  {
    "venue_name": "Brooklyn Public Library- Gerritsen Beach",
    "raw_address": "Brooklyn Public Library- Gerritsen Beach",
    "borough": "Bk",
    "directory_record": {
      "uid": "a1dcb669020b66e36c8fb3fad14fd958",
      "facname": "GERRITSEN BEACH LIBRARY",
      "addressnum": "2808",
      "streetname": "GERRITSEN AVENUE",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11229"
    }
  },
  {
    "venue_name": "Brownsville Neighborhood Health Action Center",
    "raw_address": "Brownsville Neighborhood Health Action Center",
    "borough": "Bk",
    "directory_record": {
      "uid": "5af1dea46a3d5dd997e48f2b71682784",
      "facname": "BROWNSVILLE CHILD HEALTH CLINIC",
      "addressnum": "259",
      "streetname": "BRISTOL STREET",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11212"
    }
  },
  {
    "venue_name": "New York Public Library - Morningside Heights Branch",
    "raw_address": "New York Public Library - Morningside Heights Branch",
    "borough": "Mn",
    "directory_record": {
      "uid": "4dff6715bba742f6d2cd9780c8c8df6a",
      "facname": "MORNINGSIDE HEIGHTS LIBRARY",
      "addressnum": "2900",
      "streetname": "BROADWAY",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10025"
    }
  },
  {
    "venue_name": "NYC Department of Health and Mental Hygiene- Bedford-Stuyvesant Center",
    "raw_address": "NYC Department of Health and Mental Hygiene- Bedford-Stuyvesant Center",
    "borough": "Bk",
    "directory_record": {
      "uid": "6d2c2f576a88165301c2580ca03d54d3",
      "facname": "BEDFORD HEALTH CLINIC",
      "addressnum": "485",
      "streetname": "THROOP AVENUE",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11221"
    }
  },
  {
    "venue_name": "NYC Department of Health and Mental Hygiene- East Harlem Neighborhood Health Action Center",
    "raw_address": "NYC Department of Health and Mental Hygiene- East Harlem Neighborhood Health Action Center",
    "borough": "Mn",
    "directory_record": {
      "uid": "2939320fd411c2ebd517cb1dc9b01b9f",
      "facname": "FAST BREAK 115",
      "addressnum": "158",
      "streetname": "EAST 115 STREET",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10029"
    }
  },
  {
    "venue_name": "NYPL - Eastchester Library",
    "raw_address": "NYPL - Eastchester Library",
    "borough": "Bx",
    "directory_record": {
      "uid": "11227fa7d859b1c64029c0a3c92b4911",
      "facname": "EASTCHESTER LIBRARY",
      "addressnum": "1385",
      "streetname": "EAST GUN HILL ROAD",
      "boro": "BRONX",
      "city": "BRONX",
      "zipcode": "10469"
    }
  },
  {
    "venue_name": "NYPL - George Bruce",
    "raw_address": "NYPL - George Bruce",
    "borough": "Mn",
    "directory_record": {
      "uid": "1e61ab24f52d4baa3dbda1d3e19426a2",
      "facname": "GEORGE BRUCE LIBRARY",
      "addressnum": "518",
      "streetname": "WEST 125 STREET",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10027"
    }
  },
  {
    "venue_name": "NYPL - Tompkins Square Library",
    "raw_address": "NYPL - Tompkins Square Library",
    "borough": "Mn",
    "directory_record": {
      "uid": "043a663af03b0d70d0a3f7831ef1aefd",
      "facname": "TOMPKINS SQUARE LIBRARY",
      "addressnum": "331",
      "streetname": "EAST 10 STREET",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10009"
    }
  },
  {
    "venue_name": "NYPL- Bloomingdale Library",
    "raw_address": "NYPL- Bloomingdale Library",
    "borough": "Mn",
    "directory_record": {
      "uid": "7f852afc1b23b84ef4dcc56926d4a762",
      "facname": "BLOOMINGDALE LIBRARY",
      "addressnum": "150",
      "streetname": "WEST 100 STREET",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10025"
    }
  },
  {
    "venue_name": "P.S. 361 Beacon - Woodside on the Move",
    "raw_address": "P.S. 361 Beacon - Woodside on the Move",
    "borough": "Qn",
    "directory_record": {
      "uid": "6c82af8fdb0decd86515324f1dc15048",
      "facname": "THE WOODSIDE COMMUNITY SCHOOL (30Q361)",
      "addressnum": "39-07",
      "streetname": "57 STREET",
      "boro": "QUEENS",
      "city": "WOODSIDE",
      "zipcode": "11377"
    }
  },
  {
    "venue_name": "P.S.\\/I.S. 109",
    "raw_address": "P.S.\\/I.S. 109",
    "borough": "Bk",
    "directory_record": {
      "uid": "0b068acad7b7e9cf2a75b947e014952d",
      "facname": "P.S. 109",
      "addressnum": "1001",
      "streetname": "EAST 45 STREET",
      "boro": "BROOKLYN",
      "city": "BROOKLYN",
      "zipcode": "11203"
    }
  },
  {
    "venue_name": "Queens Community House Beacon @ PS 149",
    "raw_address": "Queens Community House Beacon @ PS 149",
    "borough": "Qn",
    "directory_record": {
      "uid": "272b2b8ce2ce45ab84f61d116cf00713",
      "facname": "P.S. 149 CHRISTA MCAULIFFE",
      "addressnum": "93-11",
      "streetname": "34 AVENUE",
      "boro": "QUEENS",
      "city": "JACKSON HEIGHTS",
      "zipcode": "11372"
    }
  },
  {
    "venue_name": "Queens Public Library - Bayside",
    "raw_address": "Queens Public Library - Bayside",
    "borough": "Qn",
    "directory_record": {
      "uid": "fe8fd0de3909a50bc2219d1213e45f55",
      "facname": "QUEENS LIBRARY-BAYSIDE",
      "addressnum": "214-20",
      "streetname": "NORTHERN BOULEVARD",
      "boro": "QUEENS",
      "city": "BAYSIDE",
      "zipcode": "11361"
    }
  },
  {
    "venue_name": "Queens Public Library - Broadway",
    "raw_address": "Queens Public Library - Broadway",
    "borough": "Qn",
    "directory_record": {
      "uid": "f346d2b98f088a894fa66b9939de51fc",
      "facname": "QUEENS LIBRARY-BROADWAY",
      "addressnum": "40-20",
      "streetname": "BROADWAY",
      "boro": "QUEENS",
      "city": "ASTORIA",
      "zipcode": "11103"
    }
  },
  {
    "venue_name": "Queens Public Library - Corona",
    "raw_address": "Queens Public Library - Corona",
    "borough": "Qn",
    "directory_record": {
      "uid": "d20ee61dba66bf9f2e5fc31742d5ca6b",
      "facname": "QUEENS LIBRARY-CORONA",
      "addressnum": "38-23",
      "streetname": "104 STREET",
      "boro": "QUEENS",
      "city": "CORONA",
      "zipcode": "11368"
    }
  },
  {
    "venue_name": "Queens Public Library - East Elmhurst",
    "raw_address": "Queens Public Library - East Elmhurst",
    "borough": "Qn",
    "directory_record": {
      "uid": "d6becdf6486bae3e3a7a100e0738abde",
      "facname": "QUEENS LIBRARY-EAST ELMHURST",
      "addressnum": "95-06",
      "streetname": "ASTORIA BOULEVARD",
      "boro": "QUEENS",
      "city": "EAST ELMHURST",
      "zipcode": "11369"
    }
  },
  {
    "venue_name": "Queens Public Library - Seaside",
    "raw_address": "Queens Public Library - Seaside",
    "borough": "Qn",
    "directory_record": {
      "uid": "ca74c83dd4ff4853d231eed5d192712f",
      "facname": "QUEENS LIBRARY SEASIDE",
      "addressnum": "116-15",
      "streetname": "ROCKAWAY BEACH BOULEVARD",
      "boro": "QUEENS",
      "city": "FAR ROCKAWAY",
      "zipcode": "11694"
    }
  },
  {
    "venue_name": "Queens Public Library - Sunnyside",
    "raw_address": "Queens Public Library - Sunnyside",
    "borough": "Qn",
    "directory_record": {
      "uid": "8a7d5687764f418b90f573efbb95bf5f",
      "facname": "QUEENS LIBRARY-SUNNYSIDE",
      "addressnum": "43-06",
      "streetname": "GREENPOINT AVENUE",
      "boro": "QUEENS",
      "city": "SUNNYSIDE",
      "zipcode": "11104"
    }
  },
  {
    "venue_name": "Ryan Health- Chelsea Clinton Community Health Center",
    "raw_address": "Ryan Health- Chelsea Clinton Community Health Center",
    "borough": "Mn",
    "directory_record": {
      "uid": "230bfe29faad604e1c757825a439e0b0",
      "facname": "RYAN/CHELSEA-CLINTON COMMUNITY HEALTH CENTER",
      "addressnum": "645",
      "streetname": "TENTH AVENUE",
      "boro": "MANHATTAN",
      "city": "NEW YORK",
      "zipcode": "10036"
    }
  },
  {
    "venue_name": "Sonia Sotomayor Community Center",
    "raw_address": "Sonia Sotomayor Community Center",
    "borough": "Bx",
    "directory_record": {
      "uid": "246fed96cb971161ba70d04bfeabe72a",
      "facname": "SOTOMAYOR COMMUNITY CENTER",
      "addressnum": "1000",
      "streetname": "ROSEDALE AVENUE",
      "boro": "BRONX",
      "city": "BRONX",
      "zipcode": "10472"
    }
  }
]


def record_for(name, raw_address, borough):
    """Return a copy only for the exact reviewed provider identity."""
    if not all(isinstance(value, str) for value in (name, raw_address, borough)):
        return None
    for item in ALIASES:
        if (item["venue_name"], item["raw_address"], item["borough"]) == (name, raw_address, borough):
            return dict(item["directory_record"])
    return None

