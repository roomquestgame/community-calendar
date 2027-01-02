## 2026-11-16 — EVE-66 two-request Tavily content probe

Ben approved two Basic searches with include_raw_content enabled. Reuse durable reserve/reconcile accounting, fixed billing-review expiry, no retries or paid overage. Only two immutable content-probe-v1 jobs are admitted; other search jobs wait for review. Collector prioritizes these two jobs, requests five results, and stores bounded UTF-8 page content/snippets with original byte counts and truncation flags in private discovery-origin metadata. Search results remain unvalidated leads, not activity facts or public cards. Existing publisher scope, canary cutoff and counters remain unchanged. Restores token-validated gateway execute grants for the existing publishable-key facade after the pending dispatch wrapper.

45 focused Python tests and integrated isolated PostgreSQL dispatch/probe fixture passed, including two-request stop, duplicate reservation denial, immutable evidence replay, caller-role facade access and no publication. Production run/results pending; deploy collector first, then current-main Database deploy for both pending migrations. No GUI/native changes.

## 2026-11-16 — Event-driven queue delivery

Approved EVE-66 update: POST accepts only a database-issued, single-use dispatch ticket validated by the existing authenticated RPC. No arbitrary URL, source or client work request. Queue admission immediately invokes the bounded page worker; completion releases the dispatch ticket and wakes eligible work. Existing GET cron is recovery. Backend migration20261116110024 removes global pacing but retains per-publisher holds, health checks, leases, quotas and the original canary cutoff. Deploy this collector before the backend migration.32 focused coordinator/worker tests passed. Live trigger verification pending.

# Limited autonomous Things to Do pilot

Ben approved starting on a limited basis on November 15, 2026. This is the first
existing-source experiment for evergreen activities. General internet discovery
across metros and other towns remains disabled: this collector does not have a
deployed general web-search API integration.

## Scope and automatic operation

The existing Vercel collector has an authenticated GET endpoint at
`/api/things-to-do-pilot`. Vercel Cron invokes it every five minutes. It uses the
existing `CRON_SECRET`, Supabase publishable key and scoped collector token; no
service-role key or new paid API is added. Preview/local environments cannot
start real work. There is no URL, source, limit or budget in HTTP input.

The companion RoomQuestGame migration owns a finite, private inventory:

| Limit | Pilot value |
| --- | --- |
| Sources | Potomac Overlook, Upton Hill, Meadowlark Botanical Gardens |
| Lifetime | 72 hours from database activation |
| Global concurrency | One page job |
| Page attempts | 24 per UTC day; 60 over the pilot lifetime |
| Discovered pages | 40 total, restricted to those parks' activity paths |
| Staged activities | 100 total |
| Per page | At most 40 candidate records and 40 discovered links |
| Runtime | 45-second worker deadline inside the 60-second function |
| Lease | Two minutes, with stale-worker fencing |
| Refresh | Successful pages become eligible again after 21 days |
| Failure | Bounded retries; access/structure errors held for review |

The scheduler can run without an app visitor or this chat. The database rejects
new admissions after the lifetime/budget limit; the endpoint subsequently returns
a cheap expired/budget status. The cron definition itself remains configured
until this experiment is reviewed or superseded.

Ben set the evergreen recheck interval to **21 days** on November 15. A successful
page is scheduled from its last successful verification; a later existing wait
is preserved. Rescheduling does not change activity facts or observation dates.
New pages and failed-page retries keep their existing admission/retry rules.
The 72-hour trial still ends on November 18, before the first 21-day refresh is
due. The existing staged activities remain stored after collection stops.

The database checks current query/connection pressure, active event collectors,
provider work and eligible publication requests. It pauses on load or unavailable
telemetry and observes a cooldown before another admission. This is a small,
conservative admission guard, not measurement of Vercel CPU idle capacity or a
guarantee that other application work cannot begin after admission. A slow
database claim also prevents the Python worker from starting a publisher fetch.

## Collection and data quality

The worker reuses the collector's DNS, HTTPS, body-size, robots and publisher
pacing controls. The pilot disables page redirects so one admitted page cannot
expand into several document requests or a different park. A robots policy
request may also be needed. Holds and Retry-After/crawl-delay evidence survive
worker completion. No images, maps or booking pages are downloaded.

Activities need only a recognizable title, usable location and supporting
source URL. A known park plus city/state is enough for this pilot. Description,
photo URL, source categories, hours text, price text and booking link are optional.
Unknown values remain unknown; the crawler does not infer free admission, ages,
exact coordinates, current opening status, or dated event occurrences.

Drupal node identity is retained as `novaparks:node:N`. Different activities
sharing a listing page keep their distinct `#node-N` fragments. A record also
retains the page from which its facts were extracted. Listing and detail visits
upsert the same activity. Later sparse pages must not erase optional facts or
replace richer detail information with a listing teaser.

Only the activity article is parsed. Sitewide alerts, menus and booking promos
do not become activity facts. Donations are excluded; seasonal activities,
bookable experiences and records with sparse optional details remain candidates.
Unexpected markup is an explicit failure, not successful empty coverage.

## Reviewed category-intake evidence repair

The November 15 shared-category intake found three evidence gaps in the existing
32-record pilot. Detail extraction now retains the activity's bounded main and
additional narrative. For Field Trips, it also reads the explicitly named
**PROGRAM OFFERINGS** section in the single-column copy component. Booking,
fees, forms, separate grant sections and sitewide promotions remain excluded.
The Korean Bell Garden description therefore includes its garden and cultural
features instead of ending after the opening rental paragraph.

One exact parent-page job is additionally supported:
`https://www.novaparks.com/parks/meadowlark-botanical-gardens`. It reads only the
named **Visitor Center** accordion and supplies a description for the existing
`novaparks:node:293` identity. It discovers no links and does not create other
park activities. The companion database migration separately restricts this
job to a description-only enrichment with parent-section provenance; it keeps
the existing title, source URL, location and other optional facts.

Deploy this collector before the companion migration makes the two reviewed
detail pages and the one parent page due. The normal five-minute worker handles
those jobs under the same global lease, pressure checks, robots/DNS/redirect
guards, host pacing, budgets and fixed pilot cutoff. Every successfully fetched
page is parsed before completion even when its HTML hash is unchanged, allowing
an extraction fix to reach storage. Routine successful-page refresh remains
21 days. No general web discovery or manual worker invocation is introduced.

The focused parser/worker suite passes 49 checks, including both heading forms,
exact parent scope, unchanged-HTML reparsing, discarded administration and
retained sparse records. Replays of three inspected rendered DOM captures
support the reviewed descriptions; they do not prove live HTTP extraction.
The companion backend journal
`docs/journal/2026-11-15-shared-activity-category-intake.md` records the actual
deployment, scheduled run receipts and stored category verification separately.

## Review and release boundary

Outputs are private candidate records and run receipts in
`rq_curator_private.things_to_do_pilot_*`. There is no public-card publication,
event insertion, search change, saved-item change, itinerary change or mobile
release. Ben explicitly kept this workstream focused on crawling, storage and
refresh; he will start a separate chat for display mock-ups and integration.
This experiment measures initial extraction, detail enrichment and autonomous
operation. Its configured 21-day routine recheck lies beyond the finite trial.

The token-checked `community_collector_things_to_do` RPC supports `claim`,
`finish` and read-only `status`. Public database roles cannot read the private
tables. Status reports attempts, counts, expiry, the 21-day refresh interval,
health and run outcomes. It does not expose the collector token or a worker
lease token.

## Validation evidence

The initial saved-page replay produced **32 candidates**: 13 Potomac Overlook,
7 Upton Hill and 12 Meadowlark, with 17 scoped detail links. Field Trips survives
without a description, and distinct hiking/tree-hike fragments are preserved.
These are offline extraction results, not a claim of live staged records.

Focused Python checks cover required/optional fields, shared-page identities,
markup changes, source-local hours/fees, limited link discovery, robots/access
outcomes, deadlines, slow/unavailable admission, scheduler authentication,
redirect limits and authoritative completion outcomes. The companion backend
adds native PostgreSQL checks for leases, budgets, deduplication, enrichment,
pressure pauses and private permissions. Routine GitHub CI is not enabled.

The local shared-transport canary was stopped by this environment's DNS
validation (`dns_unavailable`) before a publisher HTTP request. That guard was
preserved. Production fetching and autonomous scheduling require observed
deployed run receipts; source HTML was separately available for parser research.

Production state and exact release evidence belong in the companion
RoomQuestGame journal `docs/journal/2026-11-15-things-to-do-pilot.md` and its
release receipt. Consult those dated receipts for the observed production
inventory and scheduler results.

The current refresh decision and its release evidence are tracked in
`docs/journal/2026-11-15-things-to-do-refresh-21-days.md` in RoomQuestGame.

## 2026-11-22 evergreen-v2 compatibility and robots diagnostics

Owner-approved (Ben): the database adds an `evergreen-v2` autonomous policy
beside the finished `evergreen-v1` canary. The worker treats both policy
versions as autonomous (`AUTONOMOUS_POLICIES`); any other value is refused
before a fetch. This collector change must be deployed before the database
migration activates v2.

A robots denial keeps the shared `robots_denied` code and fail-closed outcome.
It now carries a bounded diagnostic, `robots_detail`: `access_http_401`,
`access_http_403` (the robots.txt request itself was refused) or
`path_disallowed` (a rule disallows the path). Only those values reach the run
receipt. One exact robots redirect is reviewed:
`https://www.southhillva.org/robots.txt` → `https://www.southhillva.gov/robots.txt`
(301 GET; both hosts are in the reviewed inventory; the destination currently
returns 404, meaning no rules). Every other robots redirect stays blocked.

## 2026-11-29 reviewed Fairfax County parks reader

Owner-approved (Ben): `roomquest/things_to_do_fairfax.py` reads Fairfax County
Park Authority facility pages for the general (`web:`) parser. It applies only to
`https://www.fairfaxcounty.gov/parks/` URLs whose verified scope is
`Fairfax County, VA`; every other source keeps the generic rules.

- Identity: the single page hero `<h1>` (live HTML) or the first `#` heading
  (retained Tavily markdown). Department pages (`page-node-type-page`) and the
  `Park Authority` hero never produce a record.
- Location: only the facility's own Location block (`article.location`, or the
  retained `### [<Name> Location](/parks/...-location)` section), whose name
  must equal the facility or the park that contains it. The page-wide contact
  card and headquarters address are never used.
- Checks: `VA` or `Virginia`, a reviewed Fairfax County postal locality
  (Springfield, Annandale, McLean, Fairfax Station and others) and a Northern
  Virginia ZIP. The publisher address is the location claim; the target
  locality is only a check.
- Links: only the page's content column; Location nodes, assets, dated event
  pages and rules/hours/contact pages are skipped. The database still validates
  each link against the source scope and caps a seed page at 8 detail pages.
- Retained content: the worker now passes the claim scope to
  `extract_retained`. The reviewed reader runs first and the generic retained
  rules remain the fallback.

Observed 2026-11-29 on the live layout: Hidden Pond Nature Center (8511 Greeley
Blvd., Springfield, VA 22152), Hidden Oaks Nature Center (retained) and
Clemyjontri Park (McLean) each yield one record; the visitor-center sub-pages
and the `/parks/dogs` department page yield none. City of Fairfax pages
(`www.fairfaxva.gov`) are not covered: that host refuses robots.txt with HTTP
403, so its three leads end `robots_denied` / `access_http_403`.

## evergreen-v3: many activities per site, daily robots cache (2026-11-30)

Owner-approved batch, including the 300-refund ceiling and the wait-until-UTC-midnight rule.
The database side is RoomQuestGame migration `20261207079990_things_to_do_evergreen_v3.sql`.
It creates `evergreen-v3` **disabled**; activation is a separate owner decision.

- **Directory reader** (`roomquest/things_to_do_directory.py`). It runs only when the reviewed
  single-facility readers (Fairfax, JSON-LD, HTML detail fallback) produce nothing, and only inside
  the source's reviewed URL scope. Navigation, headers, footers, breadcrumbs and asides are removed
  first.
  - **Cards:** 3 or more structurally identical siblings, most of them naming an activity (title or
    the link's last path segment). A card with its own complete local address becomes a record. A
    card that links to its own in-scope page shares that page's identity
    (`sha256(detail URL)`), so the later detail capture updates the same activity instead of
    duplicating it. Card links are queued as detail pages.
  - **Sections and accordion panels** (`h2`/`h3`, `<details>`, `aria-controls` panels, common
    accordion classes): a page is split only when **two or more** blocks each carry their own
    address. One addressed section belongs to the page's own facility.
    - Identity: `sha256(page URL + "\n" + #anchor or normalised title)`.
    - Panels whose content is loaded only by JavaScript are reported as
      `accordion_content_not_in_html`.
  - **Pagination:** `rel=next`, "Next" and numbered `?page=N` or `/page/N` links on the same
    directory, at most 5. They are sent as `discovered_index_urls` and the database queues them as
    `page_role='index'` (5 per source).
  - **Locality:** the publisher address must pass the verified scope check (same city/state, or the
    Fairfax County postal list for the Fairfax reader). The address is the location claim; the
    target locality is only a check. Dated cards and sections are events and are skipped.
  - **Unchanged identities:** existing single-facility identities are untouched. A replay of the
    saved Hidden Pond and Clemyjontri pages gives the same `external_id`s.
- **Daily robots cache.** The shared transport reports an ordinary robots response (200 with
  parsed rules, or 404/410) to the evergreen admission context only. Denials (401/403),
  unavailable responses and HTML/JSON shells are never recorded.
  - The worker returns the recorded policy as `robots_snapshot`. The database keeps it 24 hours per
    host, but only when that job reserved the robots request.
  - Later claims for the host carry it, and `seed_activity_robots` installs it, so no robots request
    is made. Rules are still evaluated per path, and a stored disallow still denies.
- **Unchanged content.** Claims carry `previous_content_hash`. Identical content finishes
  `success` without reparsing.
- **Pause refunds** are database-side. A paused finish with no page request recorded for the job
  costs no attempt. If the auxiliary limit caused it, the next claim waits until 00:00 UTC, and the
  300th refund disables the window (`pause_ceiling`).

## Adding a new area: reuse the general readers (2026-12-25)

New metro windows (Florida v9, Michigan v10, Birmingham v11) reuse the same
building blocks. Add a new area by configuration first and write code only for
a page structure no reader handles yet:

1. **Locality profile.** Add an entry to `things_to_do_localities.PROFILES`
   (state, USPS town names, ZIP regex) and set the source's `locality_key`.
   Every reader checks addresses with `localities.address_ok`, so county-wide
   or metro-wide sources need no reader changes.
2. **General readers.** `GENERAL_TEMPLATES` detect page *structure*, not
   hosts, and run for every `parser = 'general'` source in this order:
   Broward park locations (host-specific), Sitefinity facility directory,
   Next.js accordion directory, map-marker directory (WordPress ACF map
   markers, with the place's coordinates as evidence), Palm Beach SharePoint, JSON-LD place, hCard
   address, HTML detail, directory, name/town list, CivicPlus subpages, and
   the AI fallback last. Save a copy of a candidate page and run
   `read_page`/`discover_links` with the area's profile before seeding it.
3. **Next.js server payloads.** A reader for a `self.__next_f.push` page uses
   `_next_payload()` to decode it, `_next_texts()` to collect long text
   chunks, and `_next_ref()` to resolve a `"$<id>"` field. Never store a raw
   `$<id>` string as a description.
4. **Query-string listings.** A listing paginated as `?page=N` (also `pg`,
   `paged`) stays inside its prefix with no extra prefixes; the database's
   `things_to_do_pilot_url` accepts the same pages. Seed every page you want
   as an extra page when the listing shows only a few places per page.
5. **Large pages.** A page may save at most `MAX_PAGE_RECORDS` activities;
   the worker sends them in `FINISH_BATCH`-sized `stage` calls before
   `finish`, so readers never need their own batching.
6. **Government buildings.** `NONRECREATION` is applied to every reader's
   records and to discovered links; extend that pattern, not one reader.
7. **New reader.** Only when none of the above reads a page: detect by
   structure, require exactly one local address per record, add it to
   `GENERAL_TEMPLATES` (and `STRUCTURAL` if it emits listing-level records),
   and add a fixture test.

### Window length (2026-12-26)

* Evergreen windows opened from v14 on last **4 hours**: the window migration
  sets `ends_at = activated_at + interval '4 hours'`, records
  `'window_hours', 4` in `activation_receipt`, and its verify block checks
  `ends_at = activated_at + interval '4 hours'`.
* Why: v11 to v13 finished crawling in 1 h 35 m to 2 h 24 m, and the longest
  recent run (v9) took 3 h 34 m. Six hours mostly sat idle.
* A window that still has work at its end leaves the remaining pages for the
  next window; ask the owner before extending one.

### "Reservation" as a place name (2026-12-29)

* Blue Mountain Reservation gave no record although its page has a full address: the title had no
  place word. `directory.RESERVATION_PLACE` adds "... Reservation" to the shared place words
  (`directory.HINT`, and through it every reader's activity check; also the AI fallback's list).
  It matches only a proper name (capitalised words, then singular "Reservation", case-sensitive);
  bookings such as "Shelter Reservations", "Make a Reservation", "Online Reservation" or
  "Reservation Request Form" never count. Versions `evergreen-v24` and `evergreen-v25` added.

### Changes from the four-metro re-runs (2026-12-30)

Owner request: implement the changes from the re-run summary, for every future run.

* **Park-directory pages default to outdoors.** In the category trigger, a record whose source URL
  is a park-directory page (`/parks/<name>/`, `/parks-and-trails/<name>/`, `/find-a-park/<name>`, …)
  and has no outdoor, sport or play category gets `outdoors` first; other specific labels stay and
  the provisional `hang_out` goes. Method `park_directory`. Metro Parks names such as "Highbanks"
  and "Blendon Woods" have no place word.
* **Short headings name places in labelled-address sections.** `LabelledAddressSections` takes the
  nearest heading of at most 80 characters that is not a sentence (`directory.NOISY_TITLE`), looking
  back up to four headings, so a paragraph heading (Gastonia) is never a record's name.
* **iCal/API discovery counted per run.** `rq_curator_private.things_to_do_feed_discoveries` is keyed
  by run (`policy_version`), metro, kind and hash, so a re-run reports its own count; distinct
  sources per metro across runs is still `count(distinct url_hash)`.

### Five reusable changes from the four-metro reviews (2026-12-30)

Owner request: make the suggested changes from the Atlanta, Phoenix, Charlotte and Columbus
reviews, reusable in every future metro run. None is tied to one site.

1. **Town from the record's own address.** For `web:` sources the database sets a record's
   `city` from its normalised address ("…, Grove City, OH 43123", state must match the source's
   state) with provenance `address`, instead of the source's town. Falls back to the source's
   town when the address has none. `rq_curator_private.ttd_address_town()`.
2. **Place words and park categories.** Named sports complexes ("Softball/Soccer/Sports/Athletic
   … Complex") are place words in the shared hints; a bare "complex" is not. In the category
   trigger, a title ending in Park, Parkland, Preserve, Reservation, Sanctuary, Nature Area,
   Greenway or Arboretum (optionally "… at/on/of/in …") defaults to `outdoors`
   (`gardens_nature` added for preserves, sanctuaries, arboretums and nature areas) unless an
   outdoor, sport or play category was already chosen. Method `park_title`.
3. **Two page layouts.**
   * `LabelledAddressSections` (`labelled_address_sections`): one page listing two or more places,
     each a heading then "Physical Address:" / "Address:" / "Location:" and the street and town
     lines (Gastonia City Parks). Works without `<main>`. "Mailing Address" is never used.
   * `PlaceMapLink` now handles parks with several entrances: a map link may begin with a name
     line; with two to five distinct local addresses it takes the one named like the page or
     "Main entrance", else the first in page order (Metro Parks "Highbanks"). Listing headings
     ("Find a Park", "Parks & Trails") and pages with more than five map links are left to the
     directory readers. A heading without a place word is accepted on a park-directory URL
     (`/parks/<name>/`, `/parks-and-trails/<name>/`, `/find-a-park/<name>`). The shared address
     pattern also accepts "Town OH  43035" (no comma before a two-letter state).
4. **APIs counted per service.** `discover_feeds()` hashes an API by its service: a WordPress
   site's core REST API once (`/wp-json/`, covering per-page `wp/v2/pages/<id>` and oEmbed links),
   each plugin namespace once (`/wp-json/tribe/events/v1/`), ArcGIS per Feature/Map service,
   Socrata per dataset, CKAN per site and `/api/` per version root.
5. **Same-site redirects.** The worker still never follows a redirect. When a page redirects within
   the same organisation's site (same host apart from `www.`, or the same name under another
   common top-level domain such as cobbcounty.org → cobbcounty.gov; HTTPS, no port or
   credentials), it reports `redirected_to`. The database admits that address as a new page, read
   later with robots.txt and pacing like any other; a moved seed becomes the seed and the address
   joins the source's scope. `rq_curator_private.ttd_same_site()` mirrors the worker's rule.

Versions `evergreen-v31` to `evergreen-v34` added.

### Atlanta, Phoenix, Charlotte, Columbus; map-link addresses; iCal/API discovery counts (2026-12-29)

* Owner request: successive runs for the Atlanta, Phoenix, Charlotte and Columbus (OH) metros.
  New reviewed profiles `atlanta-metro-ga`, `phoenix-metro-az`, `charlotte-metro-nc` and
  `columbus-metro-oh`. The City of Atlanta, Tempe and Mecklenburg County park sites refuse the
  collector (403 / challenge page); they are not seeded.
* `PlaceMapLink` (`place_map_link`), a reusable reader: a place's own page whose full address is
  the text of a map link (Google/Apple/Bing Maps, ArcGIS, OpenStreetMap), as on Columbus
  Recreation and Parks, Cobb County and Scottsdale park pages. The `h1` names the place and the
  map links in the main content must hold exactly one distinct full local address; a listing with
  many map links is left to the directory readers. It may read pages without `<main>` (it anchors
  on its own structure).
* iCal/API discovery (owner request: count only, no further processing). On each page the
  collector notes links to iCal feeds (`.ics`, `webcal:`, `?ical=1`, `iCalendar.aspx`, `text/calendar`)
  and APIs (WordPress REST, ArcGIS REST, Socrata, CKAN, OpenAPI, JSON/GeoJSON, `/api/`, Trumba,
  Tockify). `things_to_do_feeds.discover_feeds()` sends only a SHA-256 of each normalised address
  (`discovered_feeds`, at most 20 per kind). The database keeps distinct hashes per metro area in
  `rq_curator_private.things_to_do_feed_discoveries`; nothing is fetched, queued or stored as a URL.
* Versions `evergreen-v27` to `evergreen-v30` added.

### Bracketed route numbers in a street (2026-12-29)

* Kitchawan Preserve gave no record: its line "712 Kitchawan Rd. (Route 134), Ossining, NY 10562"
  has the road's route number in brackets between the street and the town. Owner request: a
  reusable pattern for every metro area. `things_to_do_records.ROUTE_ALIAS` and
  `drop_route_alias()` remove a bracketed route number ("(Route 134)", "(Rte. 9A)", "(NY-22)",
  "(US Route 1)", "(State Route 17 North)", "(CR 11)", "(U.S. 9W)") before an address is matched.
  Other brackets ("(rear entrance)", "(Exit 5)", phone numbers) are left alone.
* Applied where addresses are read, so every reader gets it: `directory.address()` (place address
  block, address sentence, directory cards), address-table cells, name/town lists, hCard streets,
  the single-facility content reader and the AI fallback's street check. Version `evergreen-v26`
  added.

### One house-number rule; two pages per wake (2026-12-29)

* Owner request: one reusable house-number pattern for every reader and check.
  `things_to_do_records.HOUSE_NUMBER` accepts plain digits (`1479`), a Queens-style hyphenated
  number or a range (`4-44 47th Road`, `95-111 Clarendon Street`) and a capital letter written onto
  the number (`1A Croton Point Avenue`, `19P Jette Court`). Ordinals (`2nd Avenue`), routes
  (`Route 117`) and phone numbers are not house numbers. It is used by the shared address pattern
  (`directory.ADDRESS`), the record street check (`records.STREET`), the hCard, address-sentence,
  address-table and street-start readers, and the AI fallback's address check. A new reader must
  build its street match from `HOUSE_NUMBER`, not its own digits.
* Owner request: up to **2 pages per worker wake** (`things_to_do_coordinator.PAGES_PER_WAKE`). The
  second page is read only after the first finished, never at the same time, and only if the wake
  is under 30 seconds old. Every claim still passes the database rules: the 2-minute per-host gap,
  run limits and health pauses. With one host the gap usually leaves one page per wake; with two or
  more hosts the run roughly doubles its pace.

### New York metro and the address block (2026-12-28)

* Reader `PlaceAddressBlock` (`place_address_block`): a place's own page whose `h1` names it and
  whose body holds exactly one full local address, either in an address block (`<address>` or a
  class naming an address, such as NY State Parks' `c-address`, read line by line so a `<br>`
  separates street and town) or on a labelled line ("Directions: ...", "Address: ...", as on
  Westchester County Parks). Header, footer and navigation are removed first. Addresses without a
  house number ("Route 117") or with a lettered one ("1A") give nothing under the shared address rule.
* Profile `nyc-metro-ny`: the five boroughs (Queens by USPS neighborhood names), Westchester County
  and the Long Island towns with state parks; ZIPs 100xx-108xx and 110xx-119xx. Run `evergreen-v22`.
* Seeds: NY State Parks filtered to the New York City and Long Island regions (each seed URL is also
  a prefix so its query string stays in scope; park pages sit under `/visit/state-parks/`), and
  Westchester County Parks' parks list.
* Not seeded: NYC Parks (nycgovparks.org park pages answer 403), Yonkers and Newark (403), Nassau
  County (no answer), Hudson County Parks (park pages give no address), Jersey City (PDF list only).

### Run until done (2026-12-28)

* Owner request: a metro run ends when its work is done, not at a clock time, and never lasts
  more than **4 hours**. One metro at a time, as before: a new run opens only after the last ends.
* The run's `activation_receipt` carries `'run_mode','until_done'` and `'idle_close_minutes',10`;
  `ends_at = activated_at + 4 hours` stays the hard cap.
* Cron job `roomquest-activity-run-done` (`4-59/5 * * * *`, two minutes after the worker wake)
  calls `rq_curator_private.things_to_do_close_idle_run()`. A run is busy while any of its pages is
  leased or is ready and due before `ends_at`, or a pilot lease is live. The first idle check
  records `idle_since`; after 10 idle minutes the function sets `ends_at = now()` and records
  `closed_when_done`. Any busy check clears `idle_since`. A page waiting on a retry counts as busy.
* All other limits are unchanged and still count per run: 200 new activities, 40 new pages, 150
  records per page, 100 primary attempts, health pauses, robots and redirect rules.
* Runs opened without `run_mode` keep their fixed end (one-off short windows, earlier windows).

### Wake County, NC and Omaha, NE (2026-12-26)

* Profiles `wake-county-nc` and `omaha-metro-ne` (Douglas and Sarpy counties).
  Both reuse existing readers: Wake County's park cards are read by the
  directory reader as complete listing records, CivicPlus `/Facilities`
  detail pages by the HTML detail reader, and pages with the address only in
  prose by the AI fallback.
* Probing from the database (`pg_net`) is not a test of the collector:
  CivicPlus and other IIS hosts answer every `pg_net` request with
  `400 Invalid Header`, including hosts the collector reads (Sterling
  Heights). Treat that 400 as unknown and let the window's own fetch decide.
  A 403, a robots rule naming the collector, or a refused fetch stays a no.

### Address table (2026-12-28)

* Reader `AddressTable` (`address_table`): a city's own table of places with a name column
  ("Park Name") and a street-address column ("Address"), optionally a facilities column, as on
  Boston's "Playgrounds and Parks" page. Rows give no town, so it runs only when the source has a
  reviewed locality profile and the source's own city is on it; the town is that city and the state
  the profile's. A cell that is not exactly one street, a name that is not an activity, or a page
  with fewer than three such rows gives nothing. A cell with two house numbers ("420 West Street 260 West
  Street") names two places and is skipped. Geocoding checks every address before publishing.
* Profile `boston-metro-ma` (Boston and its USPS neighborhood names plus nearby cities; ZIPs 021xx,
  024xx), window `evergreen-v20`. Not seeded: Newton, mass.gov (DCR), Lynn and Medford park pages
  (403); Lexington's Facilities directory is mostly schools and library rooms.
* Records per page raised from 60 to 150 (owner request 2026-12-28) so Boston's table fits; the database
  allows 10 stage batches of 15 before the finish. The new-activities-per-window cap was raised from 140 to 200 the same day.
* Boston's `/parks-and-playgrounds` redirects to
  `/departments/parks-and-recreation/playgrounds-and-parks-boston`; the collector does not follow
  redirects, so the seed is the destination URL.

### Lincoln, NE (2026-12-28)

* Profile `lincoln-ne`: Lancaster County (Lincoln 685xx and the county's towns), window `evergreen-v19`.
* Seed: City of Lincoln Parks A to Z (OpenCities). The database probe gets the IIS "400 Invalid Header"
  answer, which is not a block. Lower Platte South NRD answers with a Cloudflare challenge (403) and is not seeded.

### Address in a sentence (2026-12-28)

* Reader `PlaceAddressSentence` (`place_address_sentence`), for any place page
  that names its street in a sentence, such as "Nestled in the heart of
  Kempsville at 5709 Providence Road, Woodstock Park is ..." or "a 97-acre park
  located at 1398 General Booth Boulevard".
* The sentence has no town or ZIP, so it is never enough alone. The record
  needs exactly one full local address on the same page (a Google, Apple or
  Bing maps link, a "Directions to ..." link title, or an `<address>`), and its
  street number and first street word must match the sentence. The page `h1` is
  the place name; the sentence and the full address are both kept as evidence
  (`publisher_address_sentence`).
* Vue/Alpine pages put their hero inside `<template>` slots, which BeautifulSoup
  leaves out of `get_text()`; the reader drops the slot tags before parsing.
* First seen on Virginia Beach Parks & Recreation. Template-level activity words
  now include "natural area".
* A re-run of pages already fetched must clear their `content_hash`, or the
  worker skips them as unchanged.

### Hampton Roads, VA (2026-12-27)

* Profile `hampton-roads-va` (Virginia Beach, Norfolk, Chesapeake, Portsmouth,
  Suffolk, Newport News, Hampton, Poquoson). `evergreen-v17`, a 4-hour window.
  Hampton refuses the collector (403) and is not seeded. No new reader.

### Richmond, VA (2026-12-27)

* Profile `richmond-metro-va`: City of Richmond and Henrico, Chesterfield and
  Hanover counties. `evergreen-v16`, a 4-hour window. No new reader.

### Page budget (2026-12-26)

* Pages a window migration seeds are inserted with `seeded=true` and do not
  count against the window's 40 new-page cap; the cap limits only pages the
  crawler discovers itself. Seed every directory page of a large listing.
* A directory card that already gives a place's own page and a street address
  is a complete activity: its own page is not queued (`covered_links`), so
  detail pages are fetched only for places a listing does not finish.

## Short local addresses and heading addresses (2026-12-30)

Owner request: process Las Vegas, Grand Rapids, Louisville and Orlando/Tampa in
sequence. New locality profiles: `las-vegas-metro-nv`, `grand-rapids-metro-mi`,
`louisville-metro-ky`, `orlando-tampa-fl`. Henderson, North Las Vegas, Kent
County Parks, Louisville Metro Parks (louisvilleky.gov) and Kentwood refused the
collector (403, challenge page or bad request); they are not read.

Two reusable changes:

* **Short local addresses** (`directory.short_address`). When a page has no full
  address and the source has a reviewed profile, three shorter shapes are read:
  "street, Town, State" with no ZIP (town on the profile list, profile state;
  a trailing "United States of America" is allowed), "street, Town ZIP" with no
  state (listed town, profile ZIP) and "street, ZIP" (the profile's `zip_towns`
  must name the single USPS town for that ZIP range, e.g. 891xx → Las Vegas).
  Exactly one distinct short address must be present; a full address always wins.
* **Heading address** (`heading_address`, structural). A place's `h1` with
  exactly one address element (`<address>` or an address class) within three
  levels of it, so pages without `<main>` (City of Las Vegas) can be read.

**Child-page listings without `<main>`** (`directory.child_links`). A listing
page with no `<main>`/`<article>` and no structural reader is no longer dropped
as unusable when it links to three or more of its own child pages (one more
path segment under its own path, same host, outside header/footer/navigation).
Those links are followed; the page itself yields no records. Both this and
`heading_address` keep `<form>` elements, since ASP.NET/DNN sites (City of Las
Vegas) wrap the whole page in one form.

**Address heading sections** (`address_heading_section`, structural). A place's
`h1` plus exactly one section labelled "Address", "Location" or "Park Address":
an `h2`-`h4` heading followed by the address (Ottawa County Parks, Divi pages
without `<main>`), or a `<dt>` label with the address in its `<dd>` (Olmsted Parks
Conservancy, whose `h1` sits in a hero `<header>`). Child-page links skip
`feed`, `rss` and `page` paths. "All-American Park" is no longer taken for a
listing title: "All"/"Our" start a listing only with a listing noun.

## Page cap 80 and faster pace (2026-12-31)

Owner request: raise the page cap to 80 and read several pages per wake.

* The collector follows up to 80 links from one page (was 40); the database
  window caps (new pages, links per page, pages per wake check) are 80, and a
  source may have 15 index pages (was 5).
* Pace: the wake job runs every minute (was every 5 minutes) and the same host
  is held for 60 seconds after each request (was 2 minutes). One request at a
  time is unchanged, so a host sees at most about one page a minute, roughly
  4-5 pages per 5 minutes instead of one.
* OpenCities list views (City of Orlando) page with `?dlv_<list>=(pageindex=N)`;
  those links are now index pages.

## Four-metro batch 2 (2026-12-31)

Owner request: Minneapolis-St. Paul, Kansas City, Nashville and Austin.
KC Parks (kcparks.org) refuses the collector, so Kansas City reads Johnson
County Park & Recreation (KS). Nashville's park pages give no park address, so
Cincinnati (Great Parks of Hamilton County, seeded park pages) replaces it.
New profiles: `twin-cities-mn`, `kansas-city-metro-ks`, `cincinnati-metro-oh`,
`austin-metro-tx`.

* Links per page: a page reports up to 150 links; the window still admits at
  most 80 new pages, and links already known do not count, so unread pages are
  no longer crowded out (Las Vegas re-read).
* Address tables: the header may be any of the first five rows (Austin opens
  each letter group with a letter row and repeats "Park Name | Address"), and a
  cell holding a full local address is used as is, with its own town.

## Record continuation for long one-page directories (2026-12-31)

Owner request (Austin review): read past the 150-records-per-page limit.

A reader may now find up to `READ_LIMIT` (3,000) records on one page. Each
claim still saves `MAX_PAGE_RECORDS` (150) of them, in page order, then reports
`next_record_offset`. The database keeps that offset on the page
(`things_to_do_pilot_pages.record_offset`), queues the page again at once and
skips its unchanged-content shortcut while an offset is set, so the next claim
saves the next slice. The last slice reports no offset and the page goes back
to its normal refresh. Every reader inherits this: it applies to any long table,
card list or directory, not to one site. The window's own caps (new activities,
attempts) still bound a run; a page left mid-way continues in the next window.

## Batch 3 readers and profiles (2027-01-01)

Owner request: process the next four metros (Portland OR, Albuquerque NM,
Seattle WA, San Antonio TX). New locality profiles: `portland-metro-or`,
`seattle-metro-wa`, `albuquerque-metro-nm`, `san-antonio-metro-tx`; policy
versions up to `evergreen-v54`. Reader changes, none tied to one site:

* Document base: a same-host `<base href>` is honoured before any reader or
  link finder runs, so relative links resolve as in a browser (Seattle's
  `<base href="/">` had produced `/parks/parks/parks/...`). A base on another
  host is ignored.
* Hero title headers: the heading-address reader keeps a `<header>` that holds
  the page's `h1` and no navigation, and also reads an address strip that is
  the hero block's next sibling (Seattle's `locationDetail` section).
* Address tables: a row may name its place in a row header (`<th scope="row">`),
  and quadrant streets without a suffix ("9709 Layton NE") count as one street
  (Albuquerque's park address table).
