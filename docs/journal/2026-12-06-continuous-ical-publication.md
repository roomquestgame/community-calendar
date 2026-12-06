# EVE-211 — continuous iCal publication within one worker turn

Ben approved this change after the natural Ithaca canary. Source3860 collected18events (14existing publisher fingerprints requiring rule revalidation,4new). Collection took4.607s; its two publication transactions took1.948679s and2.324983s. A356.988s scheduler gap separated the pages. Total search-to-completion was575.315s. These are whole-calendar/page measurements, not per-event timings. The same search also proved six fresh feeds were not recollected, including four aged96–168h.

## Behavior

The previous collector allowed at most one extra publication RPC, only on a publication-only claim. A successful collection therefore stopped after its first10-event page even when the invocation had ample time remaining.

ICS claims now continue sequential publication RPCs after successful complete collection or a publication-only claim. Every RPC retains its own database transaction, capacity check, page limit and the same fenced ticket/source lease. This can finish a small calendar as10+8 in one worker invocation without recollection, increased concurrency or one large SQL transaction.

The loop stops at completion, busy/idle, invalid/no progress, an explicit SQL soft yield, a changed observation snapshot, insufficient remaining invocation budget or10publication calls. The10-call fair-turn bound prevents one unusually cheap large calendar from monopolizing the worker. A next call requires12seconds for its existing timeout plus5seconds for finish and3seconds of response margin inside the60-second invocation budget. The old two-second wall-clock eligibility limit is no longer necessary for progressing ICS pages; SQL soft yields and the full invocation budget remain authoritative.

Ordinary pages require positive integer seen count and strictly advancing integer cursors; subsequent ordinary cursor starts must equal the previous committed cursor. Fully renewed pages prove progress through positive renewal counts. Upfront renewal pages prove progress through positive checked counts, including rejected proofs that advanced the separate durable renewal cursor. Every case is bounded and lease-fenced by the unchanged SQL gateway. A changed or completed calendar is never collected again in this loop.

The final publication result governs finish. In particular, a later busy/idle is no longer hidden by a successful first page; any RPC exception preserves finish-once and the existing recovery path. The response retains first `publication`, last `publication_continuation`, and adds `publication_page_count` when more than one ICS page ran. Other categories retain their existing one-extra-page behavior and handoff handling.

Weekly source freshness, complete snapshot/cancellation rules, fingerprints, bulk eligibility, selective writers, row bounds, SQL capacity locks and collector schedules are unchanged. This release needs no database migration or history repair. Existing saved work remains resumable whenever the worker yields.

## Validation

252 focused tests pass on Python3.12:

```sh
python3 -m pytest -q tests/test_category_worker.py tests/test_category_entrypoint.py tests/test_category_network_diagnostics.py tests/test_ical_publication_drain.py --tb=short
```

The36new cases execute the actual committed helper and worker control flow with typed RPC/clock/provider boundaries, independently of optional provider imports. They cover18events/10+8 after collection or publication-only claim, five successive pages,10-call fairness, full deadline reserves, repeated cursor, snapshot replacement, malformed/no-progress/yield receipts, bulk/upfront phases, failure at any page, later busy/idle, no refetch, final finish and finish-once. Existing worker, API authorization, handoff and redaction tests also pass with real available modules. The central-dispatch fixture now stubs all11current handler imports so its routing assertion does not load unrelated handler SDKs. No dependency file changed. One installed pytest plugin emits an existing deprecation warning.

The first sparse local run lacked provider modules; those import/setup failures were resolved before the252-test pass. An earlier focused AST adapter ran76existing selected control-flow cases plus36new; this is superseded by the252-test result above. No provider-network or production timing improvement is claimed from mocks.

## Release

Base collector main:0bd5d0eba448cd0fe32e9af664280ec161b14c85. Release through the existing Git-connected collector project with `[collector-build]` in the merge message, preserving manual-only remote test policy and all held releases. Verify the exact merged SHA is READY and serves the canonical collector alias. At this source checkpoint, deployment and a post-release organic calendar observation are pending. Do not force an already fresh feed to manufacture a canary or promise removal of contention/initial queue delays.
