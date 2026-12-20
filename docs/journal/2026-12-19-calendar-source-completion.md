# December 19, 2026 — Calendar source completion

## Production checkpoint before this change

PR791 merged as 35183fdd497b8eb9ae9d323e7daf0c5aaf399848. Parent verified production deployment dpl_3B5au2Gp1kDp3JwQMUoZNBGGgEsL READY and its canonical alias. Normal registration advanced Warren 5783 from `invalid_source_encoding` to `no_extractable_events`; Yuma 5784 advanced from pagination rejection to `national_feed_checkpoint_size_limit`, revision 0. These were additional blockers, not successful collection receipts.

Parent observed published source receipts: TXKToday 8906 3/6; San Angelo 8907 8/8; Las Cruces 8908 7/7; Twin Falls 8909 10/10. Address waits were zero and last-success timestamps unchanged after repeat search. Metro count receipts were Texarkana 3, Las Cruces 7, Twin Falls 10; San Angelo stored count/peak 8/8, with browser refresh still pending at this checkpoint.

## Warren: complete production pipeline, not a standalone expansion

The decoded snapshot has 1,360 VEVENTs and 257 recurrence masters. The production adapter correctly rejected its 50-rule bound. A direct recurrence-expansion count of 194 in the earlier journal was incomplete: Sugar Calendar copies a UID when an editor copies an event to a different public page. Distinct active Kirby and Smiths Grove storytimes shared a UID and DTSTAMP, causing the generic expander to collapse them. Event URLs alone are not unique either because different sessions may share a page.

For the exact reviewed Warren URL, matching registered source key and Sugar Calendar PRODID, identity is consistently the pair of original UID and explicit same-origin event URL. The original UID remains in metadata. This does not choose a latest title, drop an older revision, or separate exceptions from their exact series. A missing or changed exception page holds the feed rather than guessing its parent. Higher-SEQUENCE same-pair revisions and moved exceptions retain the existing recurrence semantics.

Only after complete raw component validation does the existing conservative archive proof remove provably ended groups. Raw 5,000-component, 50-active-rule, 1,000-normalizer-component and 500-result limits remain unchanged. Parent queried production and found no existing source whose feed URL contains `/events/ics/`; activation is nevertheless limited to Warren for this release.

The actual snapshot now passes decoder, normal `register()` classification/probe and registered `preview_source()` collection. Only HTTP/RPC boundaries were mocked for these offline checks; no parser stubs. Both parser and collector emit 271 distinct rows/IDs. These are candidates, not published counts. Exact seven branch mappings from https://warrenpl.org/locations/ supply 253 complete addresses: 222 Bowling Green and 31 Smiths Grove. Eighteen rows remain unresolved. Coordinates remain null for ordinary geocoding. Existing complete/conflicting addresses, real GEO and unknown locations are preserved.

## Yuma: bounded checkpoint compaction and diagnosis

BiblioCommons helper work by the bibliocommons_adapter child removes only repeated SSR localization dictionaries and templates from capture replay. All event, branch, pager and application identity fields and all HTML outside that script remain. Provenance attributes retain original decoded-body digest/length; raw transport receipts are unchanged. No size limit, request count, robots pacing or checkpoint cursor rule changes.

Full actual publisher fixtures run through real `collect_chunk`, first checkpoint and second-page resume, and real detail parsing. Raw and compact detail output match. The observed first listing was about 672 KB; its existing raw compressed envelope already fit. Compaction lowers the representative replay to about 379 KB and envelope to about 60 KB. Therefore the live revision-0 size failure is **not yet reproduced or proven fixed**. Count-only diagnostics now identify source, phase, cursor, page count and expanded/envelope bytes at the unchanged size guards. After deploy, retry normally and inspect the real boundary; do not keep resetting a failing job.

Yuma publisher crawl-delay remains 120 seconds. A complete 24-request capture can take roughly 48 minutes. One coordinated deployment precedes retry so another deployment does not invalidate that in-progress capture.

## Victoria: reviewed museum calendar

The ical_location child added bounded Sitefinity listing/detail parsing for Museum of the Coastal Bend at https://www.museumofthecoastalbend.org/visit-mcb/events and its bare-host equivalent. Existing registration/collection dispatch now recognizes these exact pages. Publisher clock, event identity and exact street evidence must corroborate; coordinates are not inferred. Live HTML yields two in-window events in three requests, at 2200 E Red River Street, Victoria, TX 77901. Missing end time stays unknown.

## Eagle Pass: exact reviewed official manifest

The eagle_pass_calendar child added the exact Camino Real mental-health-first-aid listing and 40 publisher-reviewed Eventbrite IDs. A detail must match its official manifest date/city, exact Eventbrite ID, reviewed organizer and complete Texas address. Six in-window occurrences are present: three Eagle Pass and three Lytle. Eventbrite transport remains robots-aware and bounded under the existing durable HTML checkpoint; native evidence accepts only this exact source/ID contract. There is no general third-party-host permission or Eventbrite organizer crawl.

This requires the matching app/database native-evidence exception before retrying candidate 5793. Parent verified app PR3028 merged as d7a54541eaf2a3578f666fb398522d1b7380c820 and protected database deployment50553749465 succeeded, with migration20261219232332 and both function bodies matching the committed SQL. Collector deployment alone does not authorize a successful publication receipt. Future unreviewed IDs hold rather than expanding the contract automatically.

## Verification and remaining work

### Capitol canonical street correction (follow-up, not deployed)

Production source8914 collected270 events after PR792 deployed as ec08b818. Twenty Capitol occurrences initially held on a legitimate street mismatch: the Warren directory and ICS label say `416 East Main Street`, but the venue's own official https://capitolbg.org/rentals/ publishes `416 E Main Ave., Bowling Green, KY 42101`. The directory explicitly links to that venue website. Prefer this more specific primary venue address for the exact already-reviewed Capitol input; do not make Street and Avenue globally interchangeable.

The persistent mapping now emits `416 East Main Avenue, Bowling Green, KY 42101` from that exact source/label. Root independently verified the venue page and queued the existing source-scoped address lookup with this evidence. No point override, coordinate inference or matching relaxation. This follow-up must not deploy while Yuma's current capture is active, because deployment changes its capture context.

Final production receipt: awaiting parent verification of normal geocoding, publication and count/peak results. The persistent mapping's deployment receipt is also pending.

### Warren explicit cancellation prefixes (same pending follow-up)

The live Bowling Green search exposed three explicitly cancelled records (source8914 staging1138409,1138410,1138412). The retained publisher ICS confirms `CANCELLED:`/`CANCELED:` titles can still carry `STATUS:CONFIRMED`. For the already-reviewed exact Warren feed and Sugar PRODID only, a whole-title cancellation prefix now becomes standard ICS `STATUS:CANCELLED` before ordinary recurrence normalization. Both spellings and recurring/standalone records are covered. Incidental mentions, questions, cancellation-policy text and other publishers are unchanged; no broad keyword filter is added.

Parent handles immediate exact staged exclusions and normal publication withdrawal. Persistent cancellation deployment and final production receipts remain pending, together with the Capitol address correction, until Yuma's active capture finishes.

Follow-up validation: all38 Warren archive/address/cancellation tests pass. With the same retained real publisher snapshot and normal production parser, the rule changes270 candidates to267, removing exactly the two explicitly cancelled self-defense occurrences and one Power Flow Yoga occurrence. Retained occurrence IDs remain stable. This offline comparison is not a publication receipt.

111 focused tests passed, covering actual registration and collection entrypoints, archived copied UIDs, stable repeated snapshot identity, revised masters, detached exceptions, bounds, exact branch addresses, museum fixtures, Eagle manifest/native evidence and full BiblioCommons capture/resume. No remote CI dispatched. Existing Spektrix tests were run with their December5 fixture clock: six passed and two failed identically on isolated current-main35183fd and this branch (existing missing venue-city and error-code expectation). Ordinary current-date execution also encounters expired fixtures. These unrelated failures were not modified. Broader partial-checkout tests also encountered missing unrelated worker dependencies; do not claim a clean full suite.

Parent owns coordinated deployment, eligible normal retries, completed source receipts, location/policy holds, promotion and metro count/peak reruns. Neither native registration nor local candidate totals constitute published-event recovery.

## Latest live verification — recovery still in progress

Parent verified the following metro count/peak pairs and confirmed repeat searches did not change the corresponding fresh source's last-success timestamp. Times below are UTC on December19,2026.

| Metro | Count | Peak | Source | Last successful collection, unchanged after repeat search |
|---|---:|---:|---:|---|
| Texarkana | 3 | 3 | 8906 | 22:56:05.465582Z |
| Las Cruces | 7 | 7 | 8908 | 23:00:26.726863Z |
| San Angelo | 8 | 8 | 8907 | 23:00:21.653004Z |
| Twin Falls | 10 | 10 | 8909 | 23:09:10.714937Z |
| Eagle Pass | 3 | 3 | 8915 | 23:38:39.834292Z |

Bowling Green reached a live count/peak251, but subsequent publication replay exposed a footer/replay defect that hid236 rows. Parent and the eagle_pass_calendar child are repairing the app/database behavior; recovery and explicit-cancellation withdrawal must complete before reporting the final count. The expected corrected target is248, not yet a verified receipt here.

Victoria's apparent `worker_timeout` was traced to the database's reviewed-listing allowlist rejecting the two exact museum URLs after the collector verified them. The ical_location child is preparing the narrow app/database allowlist repair; no museum-parser change is needed for that failure.

Update: Museum app PR3031 merged9594555093e2a6e1add657f40fc9df149089dbe2, and protected database run50556264721 succeeded. Source8917 then collected two events at23:55:52.620168Z. Browser and stored count/peak reached2/2 at23:56:24.891969Z. However, publication replay subsequently hid both unchanged events (row xmin7422250; bulk_same_observation_reused2 and publicwrites0). Victoria is not yet complete: the generalized replay repair must restore both events and pass an unchanged replay check before final verification.

Yuma's later attempt5 produced a terminal checkpoint envelope954,785 bytes, exceeding the unchanged850,000-byte limit after two successful continuation revisions. This now provides a concrete full-capture size failure beyond the earlier unreproduced revision0 result. The bibliocommons_adapter child owns the bounded replay repair and whole22-detail/two-listing-page validation. Coordinate that fix in PR793 with the Warren cancellation/address changes, then deploy once; do not independently change collector context mid-capture.

Final receipt pending: Bowling Green replay/cancellation recovery, Victoria completed registration/collection/publication, Yuma completed capture/publication, PR793 deployment, and all three final metro count/peak plus repeat-freshness checks.

## PR793 integrated Yuma repair validation

The full BiblioCommons capture now retains the complete selected event, search, location, application and publisher identity objects plus the exact rendered HTML and JSON-LD; unrelated account/catalog interface state is omitted. Original decoded-body SHA-256 and byte count remain recorded separately. The representative 23-response complete capture produces 21 synthetic occurrences with identical terminal replay, a 724,225-byte envelope and 4,208,961 expanded bytes. Both existing size limits remain unchanged.

BiblioCommons registration now enters the durable HTML path immediately. A transport-owned, authenticated robots receipt can carry a cursor-zero pause across cold workers, retaining the original crawl-delay deadline. The actual publisher transport test verifies robots at second 0, no HTTP at second 60, first listing at second 120, page 2 at second 240, and policy expiry at second 361 followed by a fresh robots request and the next permitted calendar time at second 481. Expired, forged and foreign-source receipts are rejected; unavailable robots responses cannot become these receipts. A separate shared pacing fix preserves a robots user-agent group across blank lines. Existing Eagle cross-host scope checks and Camino capture compaction remain in the integrated checkpoint path.

Integrated validation: 121 focused tests passed across Warren, Museum, BiblioCommons, cold continuation, pacing and Eagle. Existing robots policy/checkpoint suites produced 128 passes and one test blocked by missing unrelated partial-checkout adapter dependencies. The robots cache suite produced 50 passes and 11 failures; the identical 11 assertions fail on the unchanged prior-main comparison because those old tests expect unavailable robots to raise, whereas the existing worker intentionally provides a temporary process-local fallback. This PR does not change that policy. No full-suite clean result is claimed.

Deployment and production receipts remain pending. The cursor-zero robots checkpoint database contract must be reviewed and deployed before retrying Yuma. Bowling Green and Victoria also await the separate app/database publication replay repair and final counts/peaks. Final source freshness checks must follow those operations.

## Publication replay recovery receipt

App PR3032 deployed through protected database run 50557300314. Parent verified Bowling Green after the full replay: 248 visible events, zero cancelled events visible and zero pending publication rows. Victoria has two visible events and zero pending rows; its browser search also shows two. Bowling Green's search cache still shows 251 and remains under investigation, so its final current-count/cache verification is pending; the historical peak of 251 is retained. Parent independently ran 89 targeted BiblioCommons, cold-continuation, pacing and Warren tests successfully. Collector PR793 and the Yuma database continuation contract are not yet deployed in this receipt.
