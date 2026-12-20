# Feedzilla recovery for 22 low-count areas

## Scope and production baseline

Continue the 22-area audit through normal signed-in Feedzilla intake, coverage edits, reviewed rechecks, collection, geocoding and publication. A registration receipt or offline candidate count is not a public-event receipt. Existing access restrictions and exact venue requirements remain in force.

At the start of this continuation, normal 25-mile discovery returned events for 16 of 22 areas. Grand Island, Hammond, Lawton, Morristown, Prescott and Yuma returned zero. Historical peaks of one in five of those areas were retained correctly after their events ended. Yuma's historical peak was zero.

## Collector repairs prepared

- Grand Island library's exact Thrillshare feed declares one America/Chicago VTIMEZONE but omits property-level TZID and X-WR-TIMEZONE. Scoped normalization retains the existing timezone validation. Actual preview replay yields 78 stable event IDs with usable addresses; timed closure notices are excluded.
- Tangipahoa Parish Library has 111 freshly collected candidates. Exact reviewed room labels map to six official branch addresses. Contradictory or unknown branch labels remain held; no headquarters coordinates are substituted.
- CivicPlus category discovery follows only the publisher's explicitly linked same-host subscription index and matching category feed. Lawton candidate 5820 retains its lineage. Exact Lawton LOCATION flyer markup is stripped before truncation; seven actual records retain their separate library/off-site addresses.
- Yavapai Arts uses the listing's linked JavaScript and public native API, verifies the event-modal link contract, and combines its UTC date container with explicit Arizona wall clocks. The December 19 sixty-day fixture yields five Prescott events and one Clarkdale event. Untimed exhibitions and a conflicting Wayne Newton start time remain excluded.
- Morristown tourism's active imGoing widget takes precedence over its empty legacy WordPress subscription. The exact first-party widget route authorizes only its published provider API endpoint. Actual capture yields 34 upcoming occurrences (25 Morristown, five Greeneville, four White Pine), with explicit UTC occurrence times, stable native parent/occurrence IDs, complete streets and publisher points. The original homepage registration 5832 and failed subscription child 5852 remain intact; the actual calendar `/events/` has no prior registration and will be submitted through Feedzilla after release with lineage notes.
- Lima's advertised Main Calendar uses the same bounded reviewed HTML-location normalization as Lawton. Its seven records retain stable IDs; five published streets become usable and two unresolved venues stay held. No council-category duplicate is added.
- Exact source/venue mappings complete Merced Theatre, Italo Lodge and TRAHC ArtSpace street addresses from official venue evidence. Existing complete/conflicting addresses and coordinates are preserved. Merced's publisher content envelope is unchanged; live database validators accept all three enriched records with unchanged IDs and original fingerprint inputs.

177 focused combined tests passed, including actual Merced and Morristown checkpoint and registration integration. Another 51 existing BiblioCommons capture/robots-continuation/pacing checks passed after integration. Completed checkpoint replay performs no network access, and unchanged snapshots preserve fingerprints. Broader partial-checkout suites have missing unrelated fixtures and pre-existing failures; no clean full-suite result is claimed.

## Feedzilla actions and freshness verification

Signed-in Feedzilla queued the overdue Hammond source 8739; collection completed with 111 candidates at 2026-12-20T00:33:44Z. Its missing Hammond demand mapping was saved using the existing metro reference. Merced source 8916 and Whitman source 8918 also received missing city coverage through the UI. These mappings affect demand routing only; event locations remain separately verified.

Official Lima Main Calendar was submitted through Feedzilla as registration 5856:
https://limaohio.gov/common/modules/iCalendar/iCalendar.aspx?catID=14&feed=calendar
The overlapping council category 32 was not submitted.

The separately advertised Johnny Appleseed Metropolitan Park District feed was submitted as registration 5857 at `https://jampd.com/events/?ical=1`. It contains two dated park activities; any incomplete location remains held for ordinary verification.

All 22 canonical metro searches were rerun. Alexandria reached a visible count/peak of 12; Walla Walla reached 51; Panama City advanced from seven to thirteen as publication continued. Bowling Green's current 248 correctly retains historical peak 251. These are intermediate receipts, not final completion of all 22 areas.

All nine source IDs 8910–8918 retained identical last-success and preview timestamps across the repeat searches. Sampled publication steps used bulk same-observation reuse with zero physical freshness rewrites because those observations were already fresh. Reuse-operation totals may include replayed batches and must not be reported as unique renewed events.

## Registration scheduling

App PR3034 deployed through protected run50559977189. It admits due valid capture continuations to the existing spare-capacity exception without changing concurrency, locks, publisher waits or freshness.

PR3035's initial scheduler follow-up failed atomically because hosted postgres cannot directly row-lock cron.job. No migration or partial helpers applied. PR3036 corrected the unapplied migration to use the supported cron API, without broader grants; protected run50561198482 succeeded. Fifty-three assertions reproduce the restricted grants, and live function bodies/security metadata match tested SQL. The existing registration job rearms for active captures and restores baseline recovery cadence when idle. The extension API lacks schedule compare-and-swap; concurrent schedule-only operator edits are not claimed fully protected.

Yuma's active capture must finish before the collector release changes its parser context. Autonomous continuation and completed publication remain acceptance work; no manual timestamp/capture reset is authorized by this journal.

At 00:53Z the existing scheduler autonomously renewed Yuma's expired robots receipt, then advanced its page cursor from two to three at the next scheduled wake. Brief competing intake work drained normally; no stuck lease reset or concurrency increase was needed. The capture began 00:14:25Z and expires 04:14:25Z.

Two additional existing Admin recovery gaps are being repaired in the app repository: legitimate query-bearing leaf registration URLs were excluded from adapter rechecks; US staged venues lacked the existing GB reviewed-address path. Neither repair should bypass a fresh source's collection gate. Address reviews should reuse current staged observations and the normal geocoder/publication path.

## Pending acceptance

Consolidated collector release, original-receipt rechecks, completed collection/publication, exact venue holds, final 22-area current counts/peaks, repeat-search freshness checks, and final bulk-renewal accounting are still pending.

## Shared-export integration

Integrates shared-export PR794 at e931be47c4c7f1a5bc1c04d1f0061b242fd9dc92 with 22-area recovery PR795 at f7483211adb2a1f89ded9a9caac4996115b512a4. The generic Apptegy declared-timezone contract and shared ZIP-before-state address parser are the sole Grand Island implementations. Its separate exact-source closure filter runs after normal calendar validation; explicit UTC and DATE values are never assigned an inferred timezone. All CivicPlus, Morristown, Yavapai, Merced, Lima and reviewed branch repairs remain included.

Hammond uses the complete published street `314 East Thomas Street, Hammond, LA 70401`, supported by the library's [2026 program schedule](https://www.tangilibrary.com/portals/51/Images/Sliders/SRP2026/SRP2026-Sign-Up/2026-SRP-Special-Programs-Schedule.pdf). Original receipts and unresolved source holds remain intact.

Validation: 155 adapter checks and 166 existing collection/checkpoint/timezone/address/registration checks plus six subtests pass. Actual Grand Island full previews at the fixed December 19–February 17 window yield 77 identical rows before and after integration; changing only DTSTAMP also leaves every event and fingerprint input unchanged. The raw parsing comparison excludes exactly three timed closure notices; DATE-only notices remain held by normal policy. Offline counts are not public metro counts. Missing unchanged modules were restored only to complete the partial-checkout test environment.

Release remains held while Yuma5784 has an active paced capture. Parent coordinates one reviewed collector release, normal Feedzilla rechecks and subsequent collection/count/peak verification. No production deployment or public-count recovery is claimed by this integration.


Latest shared CivicPlus integration requires the publisher checked category and explicit subscription control, then follows only its matching actual same-host feed. The captured Lawton listing passes this stricter contract. Generic complete HTML location extraction runs before display truncation; exact reviewed Lawton/Lima cleanup remains to preserve event content and Lima Square addresses. Square/Sq provider comparison changes only terminal street-type equivalence, preserving durable address keys and all physical-address checks.

Final integration validation: the latest e931 shared-export changes plus Square/Sq pass 353 tests and six subtests. The 22 Square/private-diagnostic checks pass against real imports. Broader existing geocoder regression coverage passes 85 tests and 182 subtests; one unchanged cron assertion is stale (test expects every five minutes, checked-in vercel.json schedules minutes 2,22,42). No scheduling changes are included. Private diagnostics retain only bounded printable provider components for approved staged-address demand, with the database independently validating retention; acceptance and runtime log contents are unchanged.

Final single-run validation: 428 passed, 188 subtests passed, one pre-existing stale cron assertion failed, in 30.06 seconds. The unchanged remote test expects `2-59/5 * * * *`; unchanged remote vercel.json uses `2,22,42 * * * *`. This same failure was reproduced separately with those unmodified files. No unrelated schedule change is included. Exact command is recorded locally in integration-test-command.txt; this count includes each selected test once, including private diagnostics.
