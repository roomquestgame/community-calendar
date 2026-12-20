# Shared Feedzilla calendar export repairs

Ben requested adapter-level repairs that apply to all qualifying feeds, rather than publisher-specific exceptions.

## Changes and scope

- Recognize the public Apptegy/Thrillshare `generate_ical` operation for every numeric organization ID. Preserve explicit filter/section parameters. Reject unknown, private, duplicate and malformed parameters.
- For that evidenced exporter only, use its single declared IANA VTIMEZONE for finite floating event times. Require the canonical source identity and `icalendar-ruby` producer. Conflicting, absent or ambiguous clocks remain held. Explicit timestamps, date-only events and floating recurrence behavior remain unchanged.
- Discover public Google Calendar subscriptions from actual calendar iframes across CMS families. Reuse existing identity validation, endpoint probing, selector and ambiguity checks. Script text, foreign hosts and single-event iframes do not qualify.
- Normalize explicit US street addresses ending in `City ZIP State` through the shared iCalendar address parser. Existing street/locality, online-location and conflict checks remain required; no coordinates are inferred.

## Validation

240 focused tests passed, with three additional subtests, across shared exports, declared time zones, calendar subscriptions, registered iCalendar addresses, location details, linked Google calendars and feed registration. No remote CI was dispatched.

Tests exercise multiple organization IDs and time zones, CMS-independent iframe discovery, real registration classification/probing and the normal preview worker. They cover summer/winter offsets, malformed and conflicting evidence, repeated collection identity and preserved subscription selectors.

Retained publisher evidence from the approved intake:

- Grand Island city calendar: https://www.grand-island.com/events; published export organization 25136. Real preview produces 11 occurrences with complete addresses.
- Grand Island public library: published export organization 25933. Real preview produces 81 occurrences with complete addresses.
- SOKY Marketplace: https://sokybg.org/ advertises a Google Calendar iframe; classification now discovers its exact public subscription.

The 11/81 totals are local parsing results, not published-event counts. Repeated preview produces identical records. All-day entries and downstream event-quality/location checks remain in effect. No freshness interval or unchanged-event bulk-refresh behavior is altered.

## Release coordination and pending receipts

Base: collector main 12601ff5581eec3ea43861b22b6bd6aa740643d7 (PR793). At 2026-12-20 00:46 UTC, Yuma registration 5784 retained an active revision-6 HTML capture and `html_calendar_capture_continue`. Changing collector context would invalidate this capture. Hold production deployment until that collection finishes or reaches a terminal state; do not reset its checkpoint or bypass publisher pacing.

After deployment, use Feedzilla's existing-registration recheck flow for 5796 (library export), 5805 (SOKY wrapper), and 5808 (city wrapper). Verify original registration receipts, child subscriptions, normal collection/publication and unchanged repeat freshness before claiming live recovery. Review other matching registrations for the same shared fixes. Do not retry robots/403 holds.

Remaining unsupported Wix, WordPress, Webflow, Blackbaud and other calendars require further evidence and shared adapter work. These repairs do not imply that every calendar on those platforms is supported.

## Follow-up: LiveWhale and database contract

The shared LiveWhale bootstrap adapter reads the publisher's actual calendar configuration as JSON data, requires matching host/request plus calendar markup, and preserves declared category/group/tag exclusions in the documented public iCalendar operation. Unknown filter keys, query/hash filters, duplicate bootstraps and malformed operations remain held. It uses the existing ICS probe, worker, timestamps, source facts and publication checks.

Official provider contract: https://support.livewhale.com/calendar-onboarding/widgets-and-api/. Retained actual HTML from https://calendar.southeastern.edu/ and https://www.angelo.edu/events/calendar/ supplies the configured exclusions. Robots-permitted public exports were fetched and their exact filtered forms both returned HTTP200. Filtered Southeastern contains323 VEVENTs and yields57 in-window occurrences; Angelo contains485 VEVENTs and yields178 occurrences,106 with publisher coordinates. Both repeat identically. These remain parser results, not publication receipts; Southeastern's location facts still need normal resolution.

The database's separate subscription predicate also required both provider URL contracts. App PR3037 (merge eea57b09750c0b7898ccb75c6b41c4d9c03543cb) adds migration20261220005820, with27 PGlite URL cases plus repeated-patch refusal passing. Verify protected deployment before rechecking. No source rows, permissions, capture contexts or freshness clocks are changed by that migration.

Collector validation now includes261 focused tests plus three subtests. Add original registrations5814 and5839 to the post-release recheck batch. Yuma is progressing through normal paced continuations; retain the runtime release hold until its capture completes.

## Follow-up: selected CivicPlus categories and HTML locations

Lawton registration5820 has seven actual upcoming library events. Its filtered calendar links to a separate subscription directory. The shared discovery adapter now requires one exact CID, a matching checked category input, and the publisher's real iCalendar navigation link. It fetches that directory through normal robots/pacing and selects only the same-host explicit catID subscription matching the original category. Extra date/search selectors, mismatched categories, unknown operations and cross-host links stay held. A discovered child receipt must still validate the full subscription before source creation.

CivicPlus LOCATION fields can include a long image element before the full postal suffix. The shared ICS path now extracts a complete explicit street/city/state/ZIP before the display limit, only for the CivicPlus feed route. Image attributes provide no address facts and are not fetched. Unknown HTML, online labels, missing postal evidence and multiple addresses stay unresolved. Other ICS sources retain their existing parsing behavior.

The actual Lawton category25 export returned HTTP200 after its ten-second crawl delay. Normal preview returns seven stable occurrences with seven full addresses: six at110 SW4th Street and one at2301 NW Cache Rd, Lawton OK. No coordinates are inferred. These are parsing receipts, not published counts. Add original5820 to the reviewed post-release recheck batch.

Validation:283 focused tests plus three subtests passed, including ordinary registration dispatch, access denial retention, multiple municipalities, category preservation, source scoping, and ambiguous address rejection. Database PR3037 is verified deployed (run50562449101; migration20261220005820). At8:37PM ET, Yuma remains in fetch phase, revision23/cursor12; collector deployment remains held.
