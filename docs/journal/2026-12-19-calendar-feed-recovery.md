# December 19, 2026 — Calendar feed recovery

## Implemented and locally checked

Sugar Calendar discovery reads the publisher's marked subscription-modal JSON without executing JavaScript. One same-origin, unfiltered HTTPS full subscription becomes a normal candidate; no permission, robots or native feed validation is bypassed.

Warren registration 5783 failed `invalid_source_encoding`. Its complete ICS has UTF-8 codepoints folded between octets. RFC 5545 section 3.1 requires unfolding before decoding in this case. The shared transport retries strict UTF-8 only after removing RFC content-line folds from a complete calendar envelope. Other invalid encodings still fail; original bytes remain the receipt input. The optional conditional ICS cache retains its conservative refusal to cache this raw non-decodable representation.

47 focused tests passed across Sugar Calendar discovery, UTF-8 decoding and BiblioCommons evidence; modified Python files compiled. Actual Warren feed: 1,360 VEVENTs and 194 occurrences in December 19, 2026–February 18, 2027 before policy/location filtering. This is not a published-events receipt. No routine remote CI was dispatched. Full transport/worker integration tests were not run in this partial checkout.

BiblioCommons repair (implemented and tested by the bibliocommons_adapter child) recognizes duplicate mobile/desktop pager controls only when publisher-rendered typed state corroborates the complete bounded inventory and exact visible next-page link. It corroborates a detail's naive JSON-LD clock against that same event's UTC indexes, branch IANA zone and complete address. It adds no network capability, timezone guesses or location guesses. Existing HTML worker robots, pacing and checkpoint rules remain responsible for collection.

The captured Yuma listing has 22 events over two pages. The captured detail's December 28 17:30–18:30 America/Phoenix clock exactly matches December 29 00:30–01:30Z. Fixture README records public URLs and removed unrelated page furniture. Robots crawl-delay is 120 seconds, so a full 24-request normal capture can take roughly 48 minutes; do not mistake that pacing for a stalled job.

## Verified publisher routes and blockers

- Warren: https://warrenpl.org/library-events/ explicitly declares https://warrenpl.org/events/ics/; native registration 5783 awaits deployed decoder and ordinary retry.
- TXKToday 5765: stale capture context correctly rejected an old continuation. A normal retry registered source 8906; no invalidation bypass was needed.
- Arizona Western 5758: a fresh capture now reports `html_calendar_event_jsonld_missing`. Keep held pending supported publisher evidence.
- WKU 5780: month navigation and date-only/partial venue microdata cannot establish bounded complete typed event facts. Keep held rather than relaxing shared pagination or location gates.
- Magic Valley Arts Council: publisher advertises https://magicvalleyartscouncil.org/wp-json/tribe/events/v1/events. Verified ordinary public response has events and native pagination. Candidate 5788; use event-specific venues because the publisher covers a region.
- San Angelo PAC: publisher JavaScript explicitly uses https://tickets.sanangelopac.org/sanangelopac/ and its public v3 API. Candidate 5789 registered source 8907 through existing Spektrix support. Root reported 8 collected events; downstream routing/geocoding and public counts still require checks.

## Warren branch evidence

Primary https://warrenpl.org/locations/ was read December 19, 2026. Exact source street values can be matched to these published branches, never to a generic metro venue.

| ICS street | Publisher branch | Complete address |
|---|---|---|
| 1225 State Street | Lisa Rice Library | 1225 State Street, Bowling Green, KY 42101 |
| 175 Iron Skillet Court | Bob Kirby Branch | 175 Iron Skillet Court, Bowling Green, KY 42104 |
| 9222 Nashville Road | Buchanon Park Branch | 9222 Nashville Road, Bowling Green, KY 42101 |
| 115 Second Street | Smiths Grove Branch | 115 Second Street, Smiths Grove, KY 42171 |
| 1005 Boatlanding Rd | HOTEL INC Satellite | 1005 Boatlanding Rd, Bowling Green, KY 42101 |
| 416 East Main Street | The Capitol | 416 East Main Street, Bowling Green, KY 42101 |
| 636 Center St. | SOKY Center | 636 Center Street, Bowling Green, KY 42101 |

## Production verification pending

Parent coordinates combined collector deployment, exact eligible registration retries, completed source collection, venue/policy holds, promotion, metro search reruns and count/peak checks. Do not infer recovery from source registration or local parser results. Preserve ambiguous and insufficient-location holds. This checkpoint does not claim a deployed collector or recovered public count.
