# Feedzilla shared calendar recovery — 2026-12-22

Reviewed current production hold receipts and publisher-written detail evidence.
Two shared changes, no schema, cron, source cadence, request limit, robots,
approval, or promotion-policy changes.

- Registration 6150 (Weld Like A Girl, Yuma) failed the existing 850 KB
  compressed checkpoint limit. An Events Manager detail response measured
  187,354 characters; the preserved structured replay measured 6,832, with
  the full ordinary normalized record (including native evidence) and contact
  links equal. The existing fetch checkpoint now stores compact structured
  detail receipts only when the same strict parser, complete address, explicit
  event URL/offset and contact set agree. Listing bytes remain untouched.
- Registration 6147 (Pondaseta, Amarillo) uses the established venue-card
  template, with an explicit optional year and a footer heading naming the
  taproom rather than the city. The shared reader matches the exact venue
  heading and split street/locality address, corroborates the date, and
  uses verified civil-time jurisdictions (Amarillo/Canyon, TX: America/Chicago).
  Unknown jurisdictions and inconsistent dates still fail closed. No network
  geocoding or publisher-specific override. Existing VA format retained.
  Actual detail examples: 27 December 2026 11:00–14:00 local, Canyon,
  and 11 January 2027 19:00–21:00 local, Amarillo.
  Geographic references: https://www.timeanddate.com/time/zone/usa/amarillo
  and https://time.is/Canyon.

Six regression tests (including parameterized cases) added: exact compaction,
multi-claim replay with the existing checkpoint cap and unique fetches, no
other-provider compaction, correct local clock and footer address, wrong
year/day and unknown jurisdiction rejected. Targeted nine-file suite: 379
passed, 14 failed, 6 subtests passed. The same suite on untouched production
base f08a33b: 373 passed, the identical 14 failures, 6 subtests passed.
The failures involve historical fixture dates, older registration mocks and
an occurrence venue RPC mock; not changed by this patch.

Do not broadly retry held or disabled sources. Recheck these two exact
registrations through existing Admin only after production deployment, and
verify actual collectible stage and publication. Anchor-only event collections
need separate source-bound event URL contract evaluation (not a classifier-only
exception). No publisher access-denial bypasses or relaxed completeness rules.
