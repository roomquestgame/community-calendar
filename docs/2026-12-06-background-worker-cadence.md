# EVE-214 background worker cadence — December 6

Ben authorized reducing recurring baseline calls before containing search-driven publication pressure. Change only the two existing Vercel cron schedules:
- /api/geocode: every5minutes at2,7,...57 →2,22,42minutes.
- /api/timezones: every5minutes →12,32,52minutes.

Together24→6scheduled HTTP invocations/hour (75%fewer). This is schedule arithmetic, not measured database-memory savings. Two queues now have up-to20min scheduled pickup latency; batch throughput can fall. Existing direct/operator and database ticket routes, authentication, leases, expiries, backoff, daily caps,45/55/60-second budgets, queue durability, proof/cancellation/rights/privacy/manifests and runtime source files remain unchanged. No event replay, forced wake, new source submission, batch increase or permanent pause.

The geocode pipeline always runs forward geocoding first, then optional photos and venue work when its existing deadline permits. Its phase depends on absolute minute modulo3. New geocode minutes2,22,42produce all three phases2,1,0each hour, preserving optional photo opportunities; a naive fixed cadence could otherwise lose a phase. Venue work remains eligible every invocation. A dedicated media worker continues its existing path; this change does not reduce its separate schedule. The timezone worker retains offline resolution and existing claim/finish/apply paths and cache behavior; new enrichment may wait for the next20min tick.

Validation: parse exact JSON; only crons differ; same two paths, three nonoverlapping invocations each per hour, maximum20min gaps, all geocode modulo3phases retained. Existing collector ignore logic treats vercel.json as a runtime input, while previews remain disabled. No new tests mirror the trivial configuration edit. Production deployment must be READY at the exact merged SHA and canonical alias; verify saved deployed cron configuration. No GitHub routine workflow is dispatched.

App counterpart:091031cadence deployed via protected47683959828/600versions; category publication lane091032deployed via protected47684545611(601versions requires readback). See EVE-214/EVE-205 and app journal for complete incident evidence and rollback. Collector rollback is a normal reviewed revert of only these two schedules followed by production deployment. Existing held collector756 and app2657/2661 remain untouched.

This release lowers scheduled polling/fanout opportunities. It does not prove an OOM cause or guarantee lower retained PostgreSQL pool memory. Provider host/cgroup exit evidence and sustained after-change metrics remain required. New finding from existing17:00:13PostgREST logs: pool maximum30connections; current observed9client backends are not all30, and sampled allocations are notRSS.
