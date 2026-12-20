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

