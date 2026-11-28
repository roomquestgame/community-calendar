# Published calendar subscriptions

**November 28, 2026 — scoped implementation and finite-parser local verification complete; coordinated release and live canary acceptance pending.**

Owner authority and acceptance tracking remain in [EVE-6](https://linear.app/eventquest/issue/EVE-6/event-ingestion-architecture-feedzilla-collectors-efficiency-and) and the existing [Feedzilla Master Plan](https://linear.app/eventquest/document/feedzilla-master-plan-for-automated-new-source-ingestion-0d1850dcd634). EVE-159 supplies the prior intake/repair record; EVE-156 supplies downstream venue-resolution rules. This document does not authorize a new source batch or report a successful production registration.

## Policy and transport boundary

Ben authorized a distinction between deliberately published calendar subscriptions and HTML crawling. Absence of an affirmative permission statement must not automatically prohibit subscription registration. Record the publisher, exact subscription endpoint and observed evidence; preserve actual applicable restrictions and keep narrative/image reuse rights separate from feed eligibility.

`roomquest/calendar_subscription.py` defines a closed feed-download operation. A recognized URL is only a candidate: a user type hint, arbitrary API route or HTML response grants no subscription capability. The operation requires HTTPS, an allowed subscription shape, `text/calendar`, the exact same-host allowlist, and one complete VCALENDAR 2.0 body. Invitation/reply/cancellation methods, multiple calendars and malformed bodies are rejected.

Supported shapes include `.ics`, an exact single `ical=1` export, public `ical_subscribe.php` and `iCalendar.aspx?feed=calendar` operations, the recognized `/events/ical`, `/calendar/ical`, `/events/ical-feed` paths and `/api/feeds/ics/<calendar>` endpoints. Reject private/authentication paths, credentials, literal IP hosts, secret/signed query parameters, fragments and recognized single-event exports. Redirects must remain a recognized subscription on the same host with the **same query selector multiset**; never discover or substitute another feed automatically.

The ordinary crawler retains its robots path enforcement. Explicit subscription downloads read robots for pacing without treating crawler path exclusions as an automatic feed-subscription prohibition. Both paths retain real HTTP 401/403 failures, rate limits/Retry-After, publisher pacing, DNS/SSRF checks, guarded redirects, request deadlines, strict decoding and the ordinary bounded download size. No user-agent switch, HTML fallback or cross-host crawl is introduced. Cached calendar bodies must pass the same subscription-body validation.

## Parser and receipt contracts

The policy receipt is `published_ical_subscription_v1`. A successful normal registration records that exact reason. The coordinated backend contract admits the larger finite-source capacity only for a canonical source with a matching registered receipt, exact endpoint/source key and expected ICS types; unrelated and unproven sources retain their limits.

The parser's separate internal opt-in is **exact integer** `calendar_subscription_version: 1`, together with a strong subscription URL and the exact `municipal_` hash produced by `registration_formats.source_key(url)`. Registration probing supplies this only through the explicit subscription path. Recurring collection receives it from the trusted collector claim; a URL shape or client-supplied boolean alone does not expand parser capacity.

All raw components are validated before any normalization. The existing **5,000 raw-VEVENT ceiling** stays in force. Eligible finite feeds have no RRULE, RDATE, EXDATE, EXRULE or RECURRENCE-ID on any VEVENT, including historical/cancelled components. They normalize every component in batches of at most **1,000**, preserving calendar headers, VTIMEZONE definitions, order, publisher facts and identities. VTIMEZONE rules describe clocks and do not expand events. Output is bounded by the existing 5,000 raw-component ceiling; no date-based pruning or silent truncation is used.

Recurrence-bearing and non-opted-in feeds retain their existing **1,000 raw-component / 500 output** guards and recurrence validation. Date-only events do not acquire invented times; missing locations/coordinates remain on their existing paths. Above the unchanged 500-event incremental-manifest limit, the existing worker uses full staging in **20-record / 150,000-byte batches**. A failed batch records failure, not a complete partial snapshot. No queue, worker, cron, staging batch increase or new checkpoint is added.

## AllCalendars canary baseline

Use original registration **1821**, exact URL `https://allcalendars.nyc/api/calendar.ics`, and canonical key `municipal_9a8ff22c07fe12ff15520cb3`. Its pre-release state is **disabled / robots_denied**, attempt 1, with no source. Preserve the original receipt and audit history.

The captured body was HTTP 200, `text/calendar; charset=utf-8`, **1,181,771 bytes**, SHA-256 `4e131aa3642d8099024c20236f9706b7da8f2ed4c4bbf71d9aa76adada035548`. Robots also returned HTTP 200 with the configured RoomQuest collector User-Agent. Initial collector source was `63de46bc31200913162d196983f6b97fc22bbfa7`.

The capture contains **2,000 distinct UIDs**, 1,333 aware timed VEVENTs and 667 DATE-only VEVENTs; no recurrence fields or component errors were observed. The original parser rejected its raw size; the old first-1,000 normalizer alone returned only two eligible rows at the first anchor.

| Replay anchor (UTC) | Eligible unique timed rows | Ongoing | Full-staging batches |
| --- | ---: | ---: | ---: |
| 2026-11-28 16:57:23 | 580 | 56 | 29 |
| 2026-11-28 17:05:21 | 553 | 77 | 28 |

These are offline replays of the captured body under the unchanged rolling window. Counts change with time; 580 is not a permanent acceptance expectation. No supplied GEO was observed; the later replay has two blank locations. The timed starts cover November 27–29, not proof of a complete 60-day publisher inventory. None of these observations establishes live registration, staging, verified coordinates, public events or normal refresh.

A separate attempt using the new guarded transport in this scratch runtime at **17:08:47 UTC** stopped at `validate_public_dns` with `dns_unavailable`, before any feed GET or database write. The guard was retained. Earlier HTTP/captured-body evidence does not establish a successful live run of the new transport; production canary verification is still required.

## Verification and release runbook

The coordinated focused collector run passed **325 tests in 16.55 seconds** after trusted-claim alignment and resource-base integration. The 27 finite-subscription cases below are included in that total, not additional tests.

`tests/test_calendar_subscription_finite.py`: **27/27 passed**. Before the parser change, its initial 25-case set had eight failures and 17 passes. Cases include the event after position 1,000, 501 eligible outputs, the 5,000/5,001 raw boundary, invalid late components, recurrence/contract negatives and timezone preservation. Actual worker tests with mocked HTTP/RPC prove all 580 synthetic records stage in 29 unchanged batches and batch-two failure cannot record success. These are local fixture results, not production database tests.

Relevant existing ICS/timezone/Mecklenburg/civic/source-facts suites had **107 passes and two failures**. Both failures were reproduced against the original adapter at `63de46bc31200913162d196983f6b97fc22bbfa7`: the old `image_url: None` parity expectation and obsolete Mecklenburg 2,000-character description expectation. Neither unrelated test was edited. No routine CI was invoked.

1. Release the reviewed collector through its normal workflow and verify exact source, READY deployment and canonical alias. Release the coordinated backend via protected current-main migration history/dry-run/deploy/readback. Preserve concurrent 78900/79000 resource work and Rover.
2. Once both sides are verified, open authenticated Admin **Data Operations → Sources & Coverage → Feedzilla Intake** at `https://eventquest.ai/admin/data?workspace=sources`. Search `1821`, choose **New feed intake**, and confirm the server reports `can_recheck: true`. Enter deployed-fix evidence (12–1,000 characters), then use the individual **Recheck #1821** action. It calls the normal `community_feed_registration_recheck` RPC with `p_candidate_id: 1821`, the exact original `p_feed_url`, and `p_note`. Preserve identity, eligibility, idle/lease checks and audit; do not insert a replacement source or directly reset rows. If eligibility is false, diagnose the deployed contract instead of overriding the receipt. Live pre-deploy Admin inspection confirmed the original disabled/robots-denied receipt with no collection evidence; a leading `#` did not match, so use the numeric ID alone.
3. Separately verify the registration reason/source link, full capture, staged and held counts, stable identities, venue/geocoder outcomes, public attribution and normal refresh. A registered source alone is not publication acceptance.
4. Only then review an explicit bounded cohort of older ICS receipts. The audit inventory was **103 strong ICS candidates: 90 registered, 10 disabled, three empty-feed retries**. The ten disabled rows remain held for individual evidence review; none is assumed recoverable. No mass unblock or change to unrelated registered feeds.
