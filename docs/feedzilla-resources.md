# Feedzilla shared external resource allowances

Owner decision, November 28, 2026: use the included **1,000 Tavily credits per
month** and **$5 of Vercel AI Gateway credits**, shared across capabilities.
Parser-specific daily quotas do not define these allowances. Supabase stores
the admission policy and receipts; the external providers meter the actual
credits. No paid plan, credit purchase, auto top-up, extra worker, or new cron
is part of this change.

## Active consumers

| Capability | External operation | Credential and endpoint | Shared resource |
| --- | --- | --- | --- |
| Venue street-address research | At most one basic search for approved official hosts | Explicit `VENUE_RESEARCH_TAVILY_API_KEY`, or explicitly enabled reuse of `TAVILY_API_KEY`; `api.tavily.com/search` | Tavily account credits |
| Venue street-address research | Evidence-bound address extraction after usable official passages exist | Request-scoped Vercel OIDC; `ai-gateway.vercel.sh/v1/messages` | AI Gateway team dollars |
| Rover calendar discovery | Choose an existing publisher-link ID after a verified clean miss | Request-scoped Vercel OIDC; the same Gateway Messages endpoint | The same AI Gateway team dollars |
| Evergreen Things To Do discovery | Basic search under its existing planner/task admission | `TAVILY_API_KEY`; the same Tavily search endpoint | The same Tavily account credits |

Rover does not use Tavily. Normal NYC API collection, feed parsing,
fingerprinting, freshness updates, deterministic venue reuse, and independent
official-page fetching do not themselves make these search/model requests.
There are no active automatic Tavily extract, map, crawl, or research API calls
in these paths. Search raw-content retention for an explicitly admitted
evergreen probe is still a basic Search API call.

The legacy direct Anthropic transport and manual/upstream classification
scripts use separate provider credentials. They do not draw from Vercel's $5
Gateway credits. This release keeps that explicit compatibility path unchanged
and configures production venue research through Gateway.

## Admission and accounting

`roomquest/feedzilla_resources.py` is the common adapter. The authenticated
`community_collector_resources` RPC is backed by the private policy, monthly
floor, and reservation tables in the app repository's additive migration
`20261207078900_feedzilla_shared_monthly_resources.sql`.

Before every Tavily search, read account-wide `GET /usage`, without a project
filter. Require a known Free/Researcher plan, finite usage and plan limit no
greater than 1,000, and zero recorded PAYG usage. A numeric positive PAYG limit
or unknown account schema fails closed. A null PAYG limit does not establish
that billing is disabled; it is accepted only with the known free account and
the shared reservation below both its free remainder and 1,000. The former
950-credit buffer and temporary screenshot waiver are not canonical budgets.

Both search callers explicitly request `search_depth: basic`,
`auto_parameters: false`, and `include_usage: true`. Basic search reserves one
credit and settles the response's actual `usage.credits`. Advanced search,
answer generation, automatic search-depth selection, or other paid operations
are not silently substituted.

Before every Gateway model request, read the current public model catalog and
the team's authenticated `GET /v1/credits` balance using the same request OIDC.
The up-front reservation uses live catalog rates, including the greatest
published tier/regional rates, the bounded 16-KiB complete Messages request,
and the task's output cap. The full text request is bounded before reservation;
the conservative input allowance is one token per byte. There are no hardcoded
model prices. Address extraction permits the explicitly configured
`google/gemini-2.5-flash-lite` as well as the existing Anthropic Gateway model
family; Rover still requires its exact separately configured approved Gemini
model. No credential or model fallback is implicit.

After model I/O, account for usage before parsing the text as evidence. A
single bounded, read-only generation lookup uses provider-reported cost when
available. Generation ingestion can lag; otherwise actual input/output/cache
token counts and current default catalog rates produce a receipt marked
`cost_source: catalog`. These text-only calls request no tools, region, service
tier, cache breakpoints, reporting tags, or reasoning. Unknown/malformed usage
retains the full conservative reservation. The generation lookup is distinct
from the paid Custom Reporting API; this integration never calls `/v1/report`.

The database serializes one in-flight request per resource. This is a
concurrency guard, not a per-feature or daily quota. At admission it merges the
fresh provider usage into a monotonic monthly spending floor, checks the
remaining allowance, and records the reservation atomically. Completed
receipts add their actual or conservative cost once. A request that fails
before sending settles at zero with `cost_source: not_sent`. A timeout or
unknown send outcome is never assumed free and is not automatically retried.
Unsettled reservations expire after two minutes and retain their upper bound.
Missing completion receipts leave that durable protection in place.

Ledger and Vercel budget periods are UTC calendar months. Tavily's free
credits reset at the start of the month. Gateway's free-credit replenishment
can follow a different account cycle, so the provider's actual current
balance is checked independently. Provider-balance-only insufficiency is a
retryable availability hold; exhaustion of the shared monthly ledger waits
for its next month. Team and project Gateway budgets are both $5, and those
provider budgets stack rather than granting separate $5 pools.

Provider snapshots include usage by other applications and keys on the same
account. All automatic collector callers above share the same ledger. An
unrelated external application can still race a snapshot unless it uses this
same admission path, and provider reporting can lag. The provider free-only
account settings, no top-up, current balance check, and shared conservative
reservations remain necessary. This module never changes billing settings.

## Task permissions and evidence remain separate

A resource reservation does not authorize a task. Address research still
requires the active venue lease and server-issued exact venue/host scope.
Rover still requires its exact current-ticket pilot permit, spends it once,
and independently fetches/validates the selected publisher link. The evergreen
planner keeps its own enabled window, eligibility, health, backpressure,
publisher limits, and task receipt. Its common resource reservation occurs
before its legacy task reservation; task refusal returns the unspent shared
capacity immediately. No expired pilot is activated by this change.

Resource pressure requeues an admitted venue through `research_retry` with
the same permit, rather than recording ambiguous venue evidence. Rover keeps
its existing retry outcome and immutable pilot permit; it does not gain a
second canary permit from a shared-budget rejection.

Venue research can use a second already-approved search lead when the first
is definitively absent (404/410) or unreadable/oversized. Robots denials,
401/403, 429, pacing, deadlines, network failures, and server errors stop the
attempt through the existing worker path. PDF links are skipped by this HTML
evidence extractor; PDF paragraph/table scope is not fabricated. A remaining
lead must still independently supply matching venue and address evidence.

## Verification and rollout

The focused collector tests use real edited functions with mocked provider
responses and database admissions. They cover account-wide usage, the last
free credit, blocked preflights, concurrency/budget rejection before POST,
zero cost before send, uncertain receipts, charging invalid model responses,
live-catalog cost bounds, shared Rover usage, task-scope isolation, resource
requeueing, and approved-lead failure handling. No live Tavily search or model
inference was made for these tests. The backend's independent SQL harness
checks atomic reservation, month-period validation, idempotency, and unknown expiry.

Deploy the additive resource RPC before this collector. Retire the old daily
and 950-credit gates and activate the exact venue model only after the
canonical collector deployment is READY. The code and mocked tests alone do
not demonstrate that NYC held occurrences have resolved; record actual
address, coordinate, and held-occurrence results after the authorized recovery
run. Deterministic evidence reuse should run before search/model fallback.

## Provider references

- [Tavily account and key usage endpoint](https://docs.tavily.com/documentation/api-reference/endpoint/usage)
- [Tavily API credit pricing](https://docs.tavily.com/documentation/api-credits)
- [Tavily monthly reset](https://help.tavily.com/articles/3116968635-when-do-my-monthly-api-credits-reset)
- [Vercel AI Gateway pricing](https://vercel.com/docs/ai-gateway/pricing)
- [Vercel Gateway credit and generation APIs](https://vercel.com/docs/ai-gateway/observability-and-spend/usage)
- [Vercel Gateway REST response fields](https://vercel.com/docs/ai-gateway/sdks-and-apis/rest-api)
- [Vercel Gateway budget scope and resets](https://vercel.com/docs/ai-gateway/observability-and-spend/budgets)
