# EVE-159 — Generic HTML calendar coverage: What's On, explicit details, larger archives

November 23, 2026 · reviewed feature batch. This stage extends the existing
fully bounded HTML collector; it **does not** claim all pagination is solved,
nor that ten London sources have registered or published.

The current collector is unchanged in its event rights, source scope,
publisher robots/DNS/pacing checks, 35-second registration deadline and
all-or-nothing snapshot policy.

Changes:
- Accept **up to 8 explicitly linked, scope-preserving listing pages** (was
  3), while preserving the original **40-detail** cap. A ninth page, an
  ambiguous AJAX pager, a duplicate inventory or an unknown source scope
  still blocks registration and collection. This helps 4-page WordPress
  archives but is *not* multi-run pagination or a license to truncate.
- Recognize actual event detail URLs under `/whats-on/<slug>`,
  `/whatson/<slug>`, and `/live-events/<slug>` as well as the existing
  `/event/<slug>`; exclude nested category indexes and past navigation.
- When an individual detail has neither matching JSON-LD nor Event
  microdata, accept exactly **one** title/date/time/where set from publisher
  HTML labels with a verifiable physical London venue and strict
  `Europe/London` date/time/DST validation. No year assumptions, recurrence
  invention, dynamic API guessing or footer-only location substitutions.
  Other detail pages keep their existing technical hold.

Focused test fixtures:
- Explicit four-page `rel=next` and `rel=prev` archive, all pages visited
  before any detail fetch, retaining all four stable event identities.
- Wix/WordPress What's On detail pages with labeled dates, clock and London
  venue; older WordPress H2 heading matched to exact OG title with
  publisher-stamped footer address.
- Negative cases: multi-date range, variable time, private/virtual item,
  unlocated event, reversed end time, canonical conflicts, pagination beyond
  the cap, and source-scope conflicts.

**Follow-up capability:** Genuine generic **multi-run**, lease-fenced HTML
pagination (including JavaScript/AJAX widgets), larger detail inventories,
and page-specific publisher APIs are still needed for Horniman, Albany,
Omnibus, large Poplar pages, and future larger sources. Extend the existing
private fetch-checkpoint pathway for this source family rather than raising
unbounded request budgets. Wait to recheck original London registrations until
the specific relevant collector update is deployed; use Admin Feedzilla Intake
`#1217-1226`, never duplicate source registrations.

Official publisher references inspected:
- https://poplarunion.com/events/
- https://museumofthehome.org.uk/whats-on/victorian-britain-at-christmas/
- https://www.oxfordhouse.org.uk/event/friday-jazz-november-2/
- https://www.omnibus-clapham.org/whatson/julius-caesar-remixed

## December 4 · Virginia Tourism RSS

Feedzilla receipt 4925 exposed a URL classification bug. The publisher's
`/event/rss/` response contained 30 distinct event links, but the registration
worker interpreted `rss` as an event slug. The collection reader now verifies
RSS item links before it classifies an individual event URL. Linked detail
pages supply dates, times and venues through the existing resumable collector.
The RSS publication timestamp is unsuitable for expiring listings. Every item
in the December 4 sample had the same timestamp, including exhibitions
continuing into January.

Recheck the original receipt after deployment. Compare source preview,
staging and publication counts separately. The publisher sitemap listed 924
event IDs when the RSS sample was taken, so a complete RSS pull establishes
coverage of that feed's own items.

The original Virginia receipt carried a Simpleview hint. It needs the same
checkpoint capability as an automatically detected RSS calendar so the worker
can resume across claims. After a transient detail fetch error the worker saves
newly verified pages and resumes at the failed link. If that link fails again
before another page is verified, the registration records the transport error
and follows its normal backoff. The runtime log identifies the feed or event
path that failed.

The live Virginia recheck verified the RSS index and seven linked detail pages
before a concurrent collector release changed its parser fingerprint. An RSS
registration can resume across releases when the stored source, feed, page
hashes and current traversal reproduce the exact captured sequence. Replay
recalculates the schedules from the saved publisher evidence. For example,
Reservoir Distillery's event page lists Tuesdays as closed and gives Sundays
shorter hours, and the John F. Sauers exhibition lists weekday hours. Keep
the publisher's explicit schedule when expanding a recurring event.

The Fairfax Holiday Market's dated hours use a single trailing meridiem,
including a Friday 5–8 p.m. and Sunday noon–5 p.m. The Campbell Archaeology
Center's April ribbon cutting carries a daily CMS flag but no end date or
published repeating schedule. It contributes no December occurrences.

Receipt 4925 registered the original RSS URL as approved source 8672 after
31 responses (the index and all 30 linked event pages). Replaying those
publisher responses yielded 308 dated occurrences across 16 listings in
the registration window. Explicit weekday series remain eligible. One
single-date concert supplied contradictory ending information, so only its
published start was retained. Staging and publication counts come from the
current source snapshot and its verified venue decisions.

In that snapshot, the Art Works page supplied a named, linked venue with its
own street, city, ZIP and map point but omitted the state. Its 20 occurrences
can retain that publisher point. The Lewis Ginter Botanical Garden page
repeated the exact same numbered street line twice. Its 31 occurrences now
send the single street line through the normal address verifier.
