# BiblioCommons public publisher fixtures

Captured December 19, 2026 from the official Yuma County Library public pages:

- https://yumalibrary.bibliocommons.com/v2/events
- https://yumalibrary.bibliocommons.com/v2/events/6b049a5f6d7b4d002c685e27

The listing retains rendered event links, pagination controls and the matching
SSR identity and pagination fields. The detail retains the publisher's Event
JSON-LD, SSR identity, exact UTC schedule indexes and full branch address and
IANA timezone. Unrelated scripts, analytics configuration and page furniture
were removed. Synthetic changes in tests exercise conflicting evidence.

The actual listing reported 22 events across two pages. The actual detail's
December 28, 17:30–18:30 America/Phoenix schedule matched its UTC indexes,
December 29, 00:30–01:30Z. No inferred timezone or coordinates are added.

`full-listing.html.zlib.b64`, `full-page2.html.zlib.b64` and
`full-detail.html.zlib.b64` retain the complete public HTML responses (base64
of zlib-compressed UTF-8). These exercise actual checkpoint sizes and replay;
the second listing URL is the listing URL above with `?page=2`.
They are public publisher application configuration and test data only;
the test suite makes no network requests.
