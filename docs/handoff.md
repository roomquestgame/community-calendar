## December 20 — Resume registered source captures and preserve terminal handoff

Yuma registration 5784 completed at 02:37 UTC and transferred its terminal capture to source 8921. The source writer rejected replay because an expired optional robots receipt was dropped, violating the unchanged terminal-envelope CAS rule. Its original capture then expired. Subsequent accepted robots-only captures accumulated the unrelated publication watchdog’s 15-minute backoff, so their 300-second transport cache expired before the next calendar page.

Migration 20261220019000 treats accepted checkpoint writes as progress in the existing continuation watchdog, preserving request retry times, publisher waits, active leases, four-global worker cap and canonical eligibility. It adds at most one rounded minute to the existing job 80 before its next five-minute recovery tick, and restores baseline 1-59/5 when no eligible unexpired capture remains. No new job, queue, provider alarm, network dispatch or freshness mutation is introduced. The bounded one-time repair only shortens a stranded watchdog for existing valid captures. Supported cron.alter_job retains exact command/owner/database guards and hosted SELECT-only table permissions; pg_cron's API has no CAS for concurrent schedule-only operator edits, so that limitation remains.

Validation: 44 PGlite assertions cover accepted progress versus bookkeeping, source/request/lease/publisher gates, fixed expiry, job drift, rollback, hour boundaries and unchanged expired terminal evidence. Existing broad source eligibility and enqueue dependencies are isolated; real envelope validators and new scheduling/trigger bodies execute. Companion collector tests replay the 23-response fixture into 21 staged records without network after expired transport evidence; 27 tests plus 6 subtests pass. Protected deployment and live autonomous completion/count acceptance remain pending.


# December 19 — Combined Feedzilla adapter integration

Integrates shared-export PR794 at e931be47c4c7f1a5bc1c04d1f0061b242fd9dc92 with 22-area recovery PR795 at f7483211adb2a1f89ded9a9caac4996115b512a4. The generic Apptegy declared-timezone contract and shared ZIP-before-state address parser are the sole Grand Island implementations. Its separate exact-source closure filter runs after normal calendar validation; explicit UTC and DATE values are never assigned an inferred timezone. All CivicPlus, Morristown, Yavapai, Merced, Lima and reviewed branch repairs remain included.

Hammond uses the complete published street `314 East Thomas Street, Hammond, LA 70401`, supported by the library's [2026 program schedule](https://www.tangilibrary.com/portals/51/Images/Sliders/SRP2026/SRP2026-Sign-Up/2026-SRP-Special-Programs-Schedule.pdf). Original receipts and unresolved source holds remain intact.

Validation: 155 adapter checks and 166 existing collection/checkpoint/timezone/address/registration checks plus six subtests pass. Actual Grand Island full previews at the fixed December 19–February 17 window yield 77 identical rows before and after integration; changing only DTSTAMP also leaves every event and fingerprint input unchanged. The raw parsing comparison excludes exactly three timed closure notices; DATE-only notices remain held by normal policy. Offline counts are not public metro counts. Missing unchanged modules were restored only to complete the partial-checkout test environment.

Release remains held while Yuma5784 has an active paced capture. Parent coordinates one reviewed collector release, normal Feedzilla rechecks and subsequent collection/count/peak verification. No production deployment or public-count recovery is claimed by this integration.

# December 19 — Shared calendar exports (release held for active capture)

See [shared export journal](journal/2026-12-19-shared-calendar-exports.md): tenant-independent Apptegy discovery/declared clocks, CMS-independent embedded Google subscriptions, shared ZIP-before-state address normalization, LiveWhale calendar discovery with preserved exclusions, and selected CivicPlus subscription discovery plus complete HTML location evidence. 283 focused tests plus three subtests pass. App PR3037's database URL contracts are verified deployed (27 local PGlite cases). Production runtime rollout and original-registration rechecks 5796/5805/5808/5814/5839, plus5820 for CivicPlus, remain pending. Yuma5784 is progressing through paced checkpoints; do not merge/deploy runtime changes while that capture is active because the parser context will change.

# December 19 — Complete calendar recovery paths

PR791 is live, but normal retries exposed another Warren archive/UID blocker and a Yuma checkpoint-size failure. Warren now uses reviewed source-scoped UID+event-page identity and existing conservative archive pruning, with unchanged raw/recurrence/output bounds. Real registration and registered-source collection paths produce271 unique candidate rows,253 with exact publisher branch addresses; these are not published counts. Museum Sitefinity support adds two verified in-window candidates. BiblioCommons capture compaction preserves event evidence and adds count-only size diagnostics; the exact live revision-0 failure is not yet reproduced or proven fixed.

See [completion journal](journal/2026-12-19-calendar-source-completion.md) for production receipts, semantics, evidence and rollout limits. Parent coordinates one deployment before normal retries and count/peak checks, preserving Yuma's120-second publisher delay.

# December 19 — Native calendar recovery

Warren County Public Library's Sugar Calendar exposes its full subscription inside the publisher-rendered modal JSON. Discovery now reads that exact declared URL as data and sends it through ordinary registration. Its ICS failed strict UTF-8 decoding because RFC 5545 line folding split multibyte characters. The shared transport now unfolds complete UTF-8 calendar envelopes only after strict decoding fails, then strictly decodes again. Raw response bytes remain unchanged for receipts; malformed bytes, other formats and partial calendars still fail.

BiblioCommons' duplicated responsive pager now requires matching typed publisher inventory and visible next-page links. Detail clocks require exact same-event UTC indexes, branch timezone and full address before normal JSON-LD parsing. Existing robots/pacing/checkpoint rules remain intact; Yuma's 120-second crawl delay means a full capture can take roughly 48 minutes.

Validation: 47 focused discovery/decoding/BiblioCommons tests passed and modified Python files compiled. The live publisher feed contains 1,360 VEVENTs; repaired decoding yields 194 occurrences in the December 19–February 18 window before normal policy/location filtering. These are candidate occurrences, not published metro counts. Full transport/worker integration tests were not run in this partial checkout. No remote CI was dispatched. See [recovery journal](journal/2026-12-19-calendar-feed-recovery.md) for registration receipts, verified branch addresses, blockers and pending production checks.

# December 19 — Labeled ICS location details

The shared registered-ICS address parser now recovers one explicit complete US street from a standalone Location Details line when LOCATION is absent. Lake Havasu Trumba source 8899 has 154 staged rows with this evidence but no LOCATION. Preserve source facts, event identity, existing location fields, online/coordinate gates and geocoder validation; never infer a venue name or map point. Reject multiple fields, partial addresses, ambiguous slash suffixes and conflicting locality. No extra network requests.

Local validation: 22 new parser cases and 20 existing address cases passed; Python compile passed. All 154 actual staged records produce address `1770 N. McCulloch Blvd, Lake Havasu City, AZ 86403` and city `Lake Havasu City`; names and coordinates remain null. The partial checkout used a fail-fast preview transport stub (not committed) for the imported venue text helper; two existing worker integration cases were deselected. No remote CI dispatched. Root session coordinates deployment and post-deployment reprocessing; this checkpoint does not claim deployment or recovered public counts.

# Current EventQuest collector handoff

Collection-owned image candidate starts from collector762 /764d0cf. Ben approved extraction repairs and retirement of the separate image hunt, followed by venue work. Shared extraction from already-fetched responses; no extra image-only network pass. 78 focused tests pass including the existing29TEC continuation checks. Release collector first, verify canonical production alias, then app091044/60→64exact compatibility receipts through normal protected deployment. Preserve762, weekly clocks, full manifests, accepted images, rights, cancellations and held756. No publication replay or native Production release.

See [image journal](journal/2026-12-06-collection-owned-images.md). Production receipts will supersede this checkpoint.


Latest shared CivicPlus integration requires the publisher checked category and explicit subscription control, then follows only its matching actual same-host feed. The captured Lawton listing passes this stricter contract. Generic complete HTML location extraction runs before display truncation; exact reviewed Lawton/Lima cleanup remains to preserve event content and Lima Square addresses. Square/Sq provider comparison changes only terminal street-type equivalence, preserving durable address keys and all physical-address checks.

Final integration validation: the latest e931 shared-export changes plus Square/Sq pass 353 tests and six subtests. The 22 Square/private-diagnostic checks pass against real imports. Broader existing geocoder regression coverage passes 85 tests and 182 subtests; one unchanged cron assertion is stale (test expects every five minutes, checked-in vercel.json schedules minutes 2,22,42). No scheduling changes are included. Private diagnostics retain only bounded printable provider components for approved staged-address demand, with the database independently validating retention; acceptance and runtime log contents are unchanged.

Final single-run validation: 428 passed, 188 subtests passed, one pre-existing stale cron assertion failed, in 30.06 seconds. The unchanged remote test expects `2-59/5 * * * *`; unchanged remote vercel.json uses `2,22,42 * * * *`. This same failure was reproduced separately with those unmodified files. No unrelated schedule change is included. Exact command is recorded locally in integration-test-command.txt; this count includes each selected test once, including private diagnostics.
