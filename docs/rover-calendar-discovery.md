# Rover calendar discovery — EVE-185

## November 29 event-search collection recovery

The saved Harris Center lead exposed a shared HTML gap after Rover correctly
selected `/events`: root-level event links and a publisher-declared Show All
append response were not recognized as a complete collection. The new shared
event-search contract verifies the form, continuation script, exact inventory,
detail identities and visible/structured performance clocks. It retains normal
native content, local-clock fingerprints and address resolution. A hosted
calendar statement, agreeing named venue/address and detail backlink are all
required before using a venue default; explicit conflicting location evidence
remains held. Cancelled/postponed performances and proven season bundles are
excluded. The publisher's explicit empty-result state supports later refreshes.

The original homepage registration hands the evidenced calendar to its normal
child receipt. Only that child's complete durable capture may verify a source;
neither the homepage nor a partial capture approves or publishes anything.
Existing synchronous request limits, URL/robots checks, pacing and admission
controls remain in force.

On November 29, all 57 advertised detail pages were captured with the listing
and its one continuation (59 responses). Independent replay through the real
checkpoint codec completed in eight slices (seven of eight requests, then
three), returning 48 individual occurrences from 24 detail pages within the
existing collection window. All five aggregate/season pages were excluded.
The checkpoint envelope was 207,326 bytes and the captured HTML totaled
1,795,857 bytes, preserving exact decoded response bytes and line endings.
The first seven slices returned no events; terminal replay
made no requests and reproduced the complete records. Reduced synthetic
fixtures, not publisher page copies, are committed. All 47 new tests and 203
existing HTML/checkpoint compatibility tests passed across targeted runs.

This is parser and checkpoint evidence, not a production ingestion receipt.
Production acceptance must recheck original registration 831, follow its child
to the actual source, and count staged and attributed public events separately.
The original FindLocal/Rover expiry and spent model permit are not reset, and
no additional model request is needed for this deterministic repair.

## November 28 shared resource accounting

Rover now uses the same **$5 monthly AI Gateway team allowance** as venue
street-address research. The common
[Feedzilla resource adapter](feedzilla-resources.md) checks the current team
credit balance, reserves bounded model cost before inference, and records
usage even when the response is invalid. This is one shared allowance, not
an extra $5 for each parser. Rover still makes no Tavily calls; the separate
1,000-credit Tavily account allowance is shared by venue search and evergreen
discovery. Supabase owns admission/receipts; Vercel and Tavily meter credits.

Resource admission is additional to the exact current-ticket Rover pilot
permit. Existing pilot membership, expiry, one immutable permit per lead,
128-token response bound, independent link validation, and publisher-denial
handling remain. A resource rejection is retryable but never reissues a spent
canary permit. No paid top-up, new schedule, or wider pilot enrollment occurs.

The shared-resource, venue, Rover, provider-diagnostic, and search test group
passed with mocked provider calls and scoped database fixtures. No live
credits were spent on these tests; NYC recovery and Rover pilot acceptance
must be reported from their separate live receipts. The sections below are
historical rollout records and retain the budget/configuration values that
were observed at those times.

November 28: database migration 20261207078100 deployed and read back; private pilot table empty with RLS and no client read access. This collector release is disabled until the exact pilot is armed and ROVER_CALENDAR_ENABLED is true, with existing explicitly configured Vercel gateway model and request OIDC. No address-research permits are reused. Each paid call requires a newly spent exact current-ticket Rover permit and a freshly verified deterministic clean miss. Same-host publisher links, selector scope, one-off export rejection, normal robots-aware probe and existing independent Feedzilla receipt path remain. This is the FindLocal pilot path only; cross-host Spektrix recovery is not enabled.

The isolated no-network routing and mocked model contract harness ran 38 checks, zero failed. It uses exact checked-out Rover, locator, worker and shared model request code; classifier, HTTP, RPC, and pacing were fixture substitutes. Existing three calendar-scope regression cases passed in the isolated harness; no full dependency-integrated pytest suite or real model call has been run. Shared venue-address model retains default address prompt/512-token cap; Rover uses 128-token cap and explicit candidate prompt. No new cron or worker slots.

Release disabled first; verify canonical collector alias, then activate only three current clean-miss FindLocal leads via reviewed protected migration and explicit collector configuration. Verify actual model reservation, registration receipt, complete collection and publication separately. Keep EVE-185 open; see app docs/journal/2026-11-28-rover-calendar-admission.md and Linear for latest state.

## November 28 runtime repair before pilot activation

An environment-only redeployment of the original reviewed collector was skipped by `scripts/vercel-ignore.mjs` because the source inputs were unchanged. The existing production `RQ_VERCEL_FORCE_BUILD` option completed one rebuild (`dpl_G8GqtU1RCQKtaWK8hLmH8o4v3zna`, canonical alias verified); the project flag was restored to `0`. `ROVER_CALENDAR_ENABLED=true` remains scoped to the exact private pilot gate. The pilot ledger was still empty, with no paid requests.

Review then reproduced three runtime defects before arming the pilot: the exact admission RPC was absent from the collector allowlist; selected dated listings at unconventional paths lost their linked-page context; and definitive 404/410 responses from optional calendar probes were treated as transport failures. The repair adds the exact RPC, carries explicit linked-page provenance into the existing dated-collection validator, and distinguishes absent optional endpoints from denial/transient errors. Generic homepages, single-event pages, selector scope, multiple-calendar ambiguity, publisher denials and failed homepage checks retain their guards. Ordinary locator callers keep their current base-page behavior.

Validation: 3/3 real RPC-function tests with fixture environment/HTTP passed after reproducing the original failure. A further 14/14 focused locator/worker/selected-page tests passed with the real registered HTML parser and URL/scope helpers; generic HTML classification and unrelated provider setup were substituted. Original source reproduced the targeted failures. Python compilation passed. This is focused function/parser verification, not a full dependency-integrated collector suite and not a real model/registration/publication result. No routine GitHub CI was started.

The backend pilot migration also needs the reviewed unspent-transient-retry eligibility correction before activation. A spent permit is never reset, retries retain their existing limits and delays, and the three original lead expirations remain unchanged. EVE-185 stays open until live acceptance is recorded.

## November 28 live pilot and Gateway diagnostics

The protected backend migration `20261207078300_rover_three_findlocal_canaries` ([RoomQuestGame #2298](https://github.com/roomquestgame/RoomQuestGame/pull/2298)) applied at 12:47:54 UTC. The live claim/admission hashes matched the reviewed definitions. Exactly three original FindLocal leads were enrolled; original expirations, normal retry delays and one immutable permit per lead remain. The collector runtime repair [#659](https://github.com/roomquestgame/community-calendar/pull/659), `c6208f571c98634573b7881dc25822990c080e84`, deployed READY as `dpl_F3iG11bdvAGmWLCf9tfjrmCWmiP6` and served the ordinary cron attempts.

At 12:51:19 UTC, The Barn in Sanford and Addition Financial Arena were both `retry / rover_model_unavailable`, attempt 2. Their permits were consumed at 12:48:15.761650 and 12:51:11.915903 UTC respectively. Theater West End was `review / redirect_host_not_approved`, attempt 2, with its permit unspent. All three had no submitted feed URL, receipt, source, staged event or attributed public event. Discovery and registration schedulers continued succeeding.

Vercel usage at 12:52:18 UTC recorded exactly two project requests since 12:47 UTC, both HTTP 403, with zero input/output tokens and $0 cost. The existing $1 monthly project budget was active and unused, and the team routing-rule list was empty. No earlier project requests appeared in the queried November 27 00:00–November 28 12:47 UTC window. These facts do not distinguish customer verification, free-tier model eligibility or team model/provider restrictions; [Vercel's FAQ](https://vercel.com/docs/ai-gateway/faq) documents multiple 403 causes. The exact response was discarded by the old transport, and detailed dashboard access currently requires browser sign-in. No new model request was made solely for diagnosis.

The transport now preserves only an integer HTTP status and a fixed allowlisted error code in a `ProviderError`. It remains a `ValueError` with the original `provider_unavailable` message, preserving shared address failure handling. Error envelopes are read within the smaller of 4 KiB and the existing response cap, and checks stop parsing after the deadline. Rover logs only those safe fields; provider messages, URLs, prompts, tokens and arbitrary exception text are discarded. Existing socket timeouts remain per-read, not a new hard total wall-clock guarantee. Successful response parsing, address prompt/512-token default, Rover 128-token cap, one-call admission and retry outcomes are unchanged.

10 focused diagnostic tests passed and all changed Python files compiled. The tests use the exact edited definitions and mocked transport; the committed tests cover safe error fields, unsupported/malformed envelopes, byte/deadline guards, successful-response bounds, address defaults, one model invocation and no free-form error logging. This is not a full dependency-integrated runtime or a recovered live Gateway error.

The pilot is deployed but unaccepted. Spent permits stay spent, cross-host access remains held, and no feed/publication state has been forced. Read the current [Feedzilla master plan](https://linear.app/eventquest/document/feedzilla-master-plan-for-automated-new-source-ingestion-0d1850dcd634) for acceptance status and the deployed pilot diagram.
