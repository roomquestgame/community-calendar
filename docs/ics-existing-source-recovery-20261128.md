# Existing ICS source recovery — November 28, 2026

## State and owner scope

Ben authorized starting recovery of previously blocked calendars through the existing Admin workflow. This collector correction and the prepared cohort are **not deployed or executed yet**. No publisher request, source retry, registration, activation or queue mutation was performed during this preparation.

The current source snapshot at **18:02:54.875305 UTC** contains **164** municipal ICS sources with `robots_denied` in the preview or intake reason. The exact deployed collector at `14fa9c596` accepts **147** of their enrolled URLs with its existing public-subscription recognizer. The remaining **17** are LibraryMarket-style routes that the recognizer does not admit; this change does not broaden that URL grammar.

## Collector correction

The existing subscription transport was selected only for source keys shaped like `municipal_<24 hex>`. Recognized Mapsee and other historical source keys therefore retained the older route. A local helper inside the ICS branch now applies the same guarded transport to the **exact enrolled feed URL** requested as `text/calendar`, after existing source/catalog identity checks. Dedicated ICS adapters share that helper. Detail requests, other URLs and HTML/API discovery retain their existing behavior.

The helper preserves explicit allowed-host bounds, DNS validation, robots-resource access failures and pacing, actual publisher 401/403 responses, deadlines, payload validation and redirect rules. It does not change quotas or event publication controls. Finite-calendar capacity remains separately gated by the direct registered-source identity and exact integer version proof. Historical sources retain their existing limits.

## Prepared cohort

The [sanitized manifest](ics-existing-source-recovery-20261128.json) records all 147 recognized original IDs, URL fingerprints, proposed canaries, the 17 concrete exclusions and remaining batches. It omits full feed URLs and account identifiers. Google `/public/` calendar paths can contain email-like identifiers; those identifiers do not prove that a calendar is private.

The first proposed batch covers five hosts and feed forms:

| Original source | Publisher | Form |
| --- | --- | --- |
| 2229 | 801 Labs / calendar.google.com | Public Google calendar |
| 3884 | Senior Citizens Center / amld.org | `.ics` file |
| 2279 | Amador Vintners / amadorwine.com | `?ical=1` export |
| 2426 | City of Bothell / bothellwa.gov | CivicPlus calendar export |
| 5311 | Elizabeth River Trail / tockify.com | Explicit ICS feed API |

All five were registry-enabled, recorded permitted rights, and paused/disabled/deactivated with robots-only current/latest errors at the snapshot. Source 5311 has a matching disabled registration 1082; recovery must keep the original source rather than register another one. These are proposed IDs, not a replacement for the live Admin predicate, current-state check and row lock.

Actual note review keeps the duplicate-calendar holds on 5353/5354, prior publisher HTTP 403 review cases 79/80, conflicting latest parser/network errors and disabled registry controls separate from automatic robots holds. The initial manifest contains 126 proposed sources before checking reviewed geocoder holds, worker leases and concurrent state through the recovery API. The first batch has five sources across different hosts. Subsequent reviewed batches remain bounded by the Admin action’s 50-source limit and the existing worker/provider pacing controls. Canary outcomes must be observed before proceeding.

## Local evidence

The new historical and named-adapter regressions failed in **three intended cases before the fix**; **two boundary cases passed**. After the correction:

```sh
python -m pytest -q --tb=short tests/test_calendar_subscription.py tests/test_calendar_subscription_finite.py
```

Result: **129 passed in 17.24 seconds**. `git diff --check` also passed. Tests use synthetic publisher responses and mocked DNS/HTTP; they do not contact publishers. Coverage includes Mapsee identity matching, historical source routing, named-adapter exact URL and content-type boundaries, private/non-subscription rejection, real publisher access-denial handling and the unchanged 500-event limit without registered-source capacity proof. No routine CI was invoked.

Deployment and actual recovery receipts must be added after the approved release and Admin actions. The current local evidence does not establish that any of the proposed publishers will return a usable current calendar.
