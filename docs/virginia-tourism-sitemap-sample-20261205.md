# Virginia Tourism sitemap coverage sample

On December 5, 2026, the public [Virginia Tourism sitemap](https://www.virginia.org/sitemap.xml) contained 924 distinct event IDs. All 30 RSS item IDs from Feedzilla registration 4925 / source 8672 appeared in it. We sampled 40 of the remaining 894 IDs. The [40-row manifest](evidence/virginia-tourism-sitemap-sample-20261205.csv) records dates, city, publisher ID, organizer evidence, duplicate decisions and public matches.

| Result | Listings |
| --- | ---: |
| Distinct candidate with no matching public EventQuest listing found | 23 |
| Another sampled ID for the same program | 2 |
| Confirmed existing public EventQuest listing | 2 |
| Outside the 60-day window | 11 |
| Date unresolved | 2 |
| Total | 40 |

For 19 of the 23 candidates, an organizer, venue or its own ticket page confirmed an in-window date or recurrence. Four rely on destination or local tourism calendar evidence: Backporch Vineyard live music (25801), Rails & Sails (37827), Columbia Pike Farmers Market (10738) and Part Time at Nooner’s (43146). The Portsmouth Restaurant Week organizer ends the citywide event on January 30, while Virginia Tourism includes January 31. Three Notch’d and Virginia Tourism list different start times for Wednesday trivia. The manifest counts the program once when the sources agree on an in-window date. It does not establish individual occurrence times, venue approval or publication eligibility. [Restaurant Week program](https://www.dineinportsmouth.com/) · [Three Notch’d Richmond](https://threenotchdbrewing.com/events/richmond/)

## Reproduce the selection

1. Parse terminal decimal IDs from sitemap paths matching `/event/[^/]+/[0-9]+/`. Deduplicate by numeric identifier. SHA-256 of the retrieved XML bytes: `006e57d7278b1096652653bfa67f60715be1f9c0cb2e14e8dfad209cca23d376`.
2. Parse the terminal IDs from the RSS channel's 30 item links and subtract those IDs. The RSS source is the publisher index saved in the Feedzilla capture begun December 4 at 9:32 p.m. EST (December 5 at 02:32 UTC). A direct December 5 audit request to the RSS endpoint returned HTTP 403. SHA-256 of the captured RSS text encoded as UTF-8: `0ffc3c3a4fabf073e686ae8357ff8cbba18f41b2d807d2b785c33a836508619a`.
3. Sort the remaining IDs by ascending SHA-256 digest of `EventQuest-Virginia-2026-12-05:<decimal-id>` encoded as UTF-8. Take the first 40 without replacement. Keep every sampled row, including unavailable detail pages.
4. Use the half-open Virginia local-time window `[2026-12-05 00:00, 2027-02-03 00:00)`. A listing counts as in-window if a published date or recurring schedule yields one or more dates in the window. The CSV's example date is one occurrence, not the complete schedule. Blank dates indicate insufficient detail or an annual rule outside the window; Main Street Moments specifies the fourth Saturday in July. Both unresolved pages had possible matches elsewhere, but none had sufficient evidence to tie the date to the sampled ID. Compare dates with the linked venue or organizer when available. The Virginia Tourism event text may be accessible on its AMP detail page even when the canonical page displays a shell.
5. Search external and native public EventQuest records by publisher URL, distinctive title terms/aliases and relevant venue names. Scope the search to the Virginia region and adjoining areas, the same local dates, visible scheduled external events that had not expired, and visible scheduled/live native public events. Verify date, locality and program identity. Fairfax’s Festival of Lights and Carols (43227) and Portsmouth’s Olde Towne Holiday Music Festival (4178) matched existing public pages. Each page returned HTTP 200 and displayed the corresponding title and local start. A different Colin Mochrie performance in Baltimore on January 28 is unrelated to the Charlottesville show on January 29. [Fairfax public event](https://eventquest.ai/e/8bcb9981-0042-4288-a157-5165abf854ea) · [Portsmouth public event](https://eventquest.ai/e/07b00091-4092-4848-9072-d054ffd8b012)
6. Deduplicate within the sample using venue, local date/time and event identity. Floyd Country Store Sunday Music Jams (3117, 39979) share the same address, Sunday times and program. Brian/Bryan Baxter at Briedé (37919, 42119) share a performer, street address and December 19 performance time despite a spelling difference.

The 23 candidates quantify the sampled programs only. Equivalent events with unrelated names or alternate venues can escape the public-record comparison. Duplicate IDs may also occur outside the sample. Time, physical location, rights and collection completeness remain part of each source’s normal publication review. The original sample review did not activate a sitemap import or source registration.

## Bounded pilot review

The follow-up reviewed all 19 programs whose initial sample had organizer or venue evidence. For each, the [pilot manifest](evidence/virginia-tourism-pilot-20261205.json) records the publisher ID, original sample rank, venue and visitor address, evidence URLs, explicit local dates and times, and any related Virginia Tourism IDs. The review covers December 5, 2026 through February 2, 2027 in Virginia. The four candidates with destination-calendar evidence alone stayed outside this pilot.

| Disposition | Programs | Local starts | How they are counted |
| --- | ---: | ---: | --- |
| Selected for Virginia Tourism source 8672 | 16 | 51 | Individual dates or bounded repeats from organizer schedules |
| Selected for a separate regional iCalendar feed | 1 | 1 | The Virginia Tourism parade detail now advertises its 2027 edition |
| Already public in the Virginia Tourism RSS | 1 | 2 | Both Champagne Saturday visits retain their existing records |
| Held for a participating venue and serving time | 1 | 0 | Portsmouth Restaurant Week confirmed its January 22–30 promotion |
| **Total reviewed** | **19** | **54** | **52 projected new starts across two sources plus 2 existing starts** |

The two overnight events each have a single December 31 start. The Middleburg family dance ends at midnight on January 1. The Richmond Gatsby Gala ends at 2 a.m. that morning. The manifest stores the next-day end explicitly for both. [Family dance](https://www.salamanderresort.com/activities/event-calendar/new-years-eve-family-dance-party) · [Gatsby gala](https://www.eventbrite.com/e/new-years-eve-gatsby-gala-richmond-harrys-at-hofheimer-tickets-2005398542023)

The farm’s ticket page lists eleven in-window evening sessions, including December 21–23. The farm designates 34355 Snickersville Turnpike as its visitor address. Three Notch’d schedules Richmond trivia at 6 p.m. JW Marriott Reston Station schedules tea from 2–4 p.m. on Saturdays beginning December 12. [Farm tickets](https://greatcountryfarms.ticketspice.com/great-country-christmas) · [Farm directions](https://greatcountryfarms.com/contact/) · [Richmond trivia](https://threenotchdbrewing.com/events/richmond/) · [Reston tea](https://event.marriott.com/wasrj-jw-marriott-reston-station/events/reston/afternoon-tea-13494644)

Three additional detail IDs describe one or more visits in the review. IDs 39979 and 3117 cover the same Floyd Sunday jams. IDs 42119 and 37919 describe the same December 19 Baxter show. ID 42094 covers the December 5 Champagne Saturday visit already carried under 30524. For Hardware Hills, the sitemap also contains 38259. Its overlap with the confirmed December 10 event under 40073 remains unverified. The manifest identifies different dates, venues or seatings for similarly named listings. [Floyd alternate](https://www.virginia.org/event/sunday-music-jams-at-the-floyd-country-store/39979/amp/) · [Baxter alternate](https://www.virginia.org/event/brian-baxter-at-bried%c3%a9-family-vineyard-dec-19th/42119/amp/) · [Champagne alternate](https://www.virginia.org/event/champagne-saturday-class-at-bried%c3%a9-family-vineyards-december/42094/amp/)

The Smithfield organizer places the 2026 parade on December 12, 10:30 a.m.–noon, along Main, Mason and Grace Streets. Its map gives 319 Main Street as a viewing reference. The live Virginia Tourism detail now gives December 11, 2027. MyActiveChild Hampton Roads links directly to the organizer and supplies a single-event iCalendar feed for the 2026 parade. Its one event gives 10:30 a.m.–noon Eastern and a location within one metre of the organizer’s map point. [Smithfield organizer](https://www.genuinesmithfieldva.com/events/christmas-parade/) · [2026 iCalendar feed](https://hamptonroads.myactivechild.com/event/smithfield-annual-christmas-parade-smithfield/?ical=1) · [Virginia Tourism detail](https://www.virginia.org/event/downtown-smithfield-christmas-parade/432/)

### Production verification

The figures above are projections as of the source review. The manifest’s `publication_receipt` is reserved for the completed collection and publication results, including exact source/run identifiers, published and held counts, and verified public examples.
