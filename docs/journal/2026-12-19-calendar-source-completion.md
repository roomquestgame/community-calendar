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
