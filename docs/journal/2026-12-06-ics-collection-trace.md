# ICS collection latency and resolved-wait renewal diagnosis

Ben approved tracing Cleveland Heights source7363's 32.672-second collection and the eighteen equal publisher hashes, then fixing demonstrated waste.

## Observed production trace

Vercel request `6n4c6-1796602505349-f16628398309`, deployment `dpl_5KaSUT4Ld8WeQHj3tAShAVGjwR2B`:

| UTC, December7 | Evidence |
| --- | --- |
| 00:15:05.515191 | Source collection start |
| 00:15:16.387 | ICS parsed; withheld all-day diagnostics emitted |
| 00:15:16.660 | Optional CivicPlus detail-cache read |
| 00:15:36.578 | Optional detail traversal stops with publisher_pacing_deferred |
| 00:15:36.604 | Detail-cache save |
| 00:15:38.187025 | Complete collection recorded, 35 members |
| 00:15:38.586419–42.592196 | Four publication transactions, 4.006 seconds total |

The first roughly10.9seconds contains primary transport/robots/pacing/parsing and is not retrospectively separable. Roughly20seconds followed in optional detail work under the publisher's10second crawl delay. No assertion that parsing or SQL took32.7seconds, or that precise historical sleep durations were logged.

## Collector change

Best-effort CivicPlus detail enrichment receives a shared four-second deadline, capped by the caller's existing deadline. Existing pacing rejects waits that cannot fit; it is never shortened or bypassed. Cached occurrence-matched descriptions and robots permission checks remain. The eight audited `PACED_DETAIL_SOURCES`, whose narratives require complete detail capture, retain their existing pacing/retry and error behavior. Primary feed rows, publication eligibility and location holds remain authoritative; optional enrichment can yield with primary copy only. A cache operation retains its existing1.5second timeout, so the four-second detail deadline is not a hard entire-function wall limit including cache save.

Count/timing-only records separate primary fetch from parse, CivicPlus detail time, and worker phases/RPC operations before finish. No feed bodies, event text, tickets or credentials are logged. No scheduler, worker count, publication concurrency or freshness change. The candidate starts from currentmain `d9a287fba371ce526ecace69bc2d11030ceee5f2`, retaining image retirement and registered TEC15second reads.

## Renewal diagnosis

Eighteen equal publisher hashes split into eight members without a public copy and ten with public IDs. The first two ordinary pages recorded ten published outcomes, ten skips and zero full-write attempts; those ten published outcomes were existing-event freshness work. Equality against the operational applied hash is distinct from a current successful-publication proof. Old successful receipts were overwritten by normal processing; their exact original rejection reasons cannot be reconstructed from the retained state.

A concrete remaining blocker was reproduced independently: five equal/public events had requeued address waits at00:36 for the same00:15snapshot. Their resolution key matched the staged address, was resolved sinceNovember29, and had exactly the public coordinates. All current content/version/venue evidence matched. Production read-only extraction of the entire bulk CTE admitted15of20public members; the sealed contiguous-prefix rule correctly limited it to5. A narrow candidate admits all20, including all ten equal/public events, while retaining every other proof and prefix rule. The matching SQL candidate is tracked in application migration046; no claim that this proves all ten original rejections had this cause.

## Validation and release

The deterministic fixture runs actual CivicPlus enrichment and actual publisher pacing: the former deadline permits two10second waits; the new optional deadline permits neither, retains all35input records and leaves host pacing intact. It also covers cached text, mandatory calendars, shorter caller deadlines, short successful detail reads, phase accumulation and logger failures. Existing publisher-description/network-diagnostic/detail-pacing tests are run against current related dependencies. Actual installed performance after release requires ordinary due collection; this source remains fresh for seven days and is not forcibly recollected.

Application proof validation uses the actual full bulk CTE and whole guarded migration with typed policy and geometry stubs; read-only production CTE comparison validates real PostGIS points. No database state is persisted by the diagnostic rollback call.
