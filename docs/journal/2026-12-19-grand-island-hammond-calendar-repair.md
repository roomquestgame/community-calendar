# Grand Island and Hammond calendar normalization

Prepared December 19, 2026 ET. Not yet deployed; root coordinates one collector release and Feedzilla retries.

Grand Island receipt 5796's actual published Thrillshare library subscription contains 224 finite VEVENTs. The source is not empty: its only declared clock is an America/Chicago VTIMEZONE, while event dates are floating and X-WR-TIMEZONE is absent. The previous shared parser correctly withheld these unresolved times. A reviewed exact endpoint/source-key/PRODID/single-zone contract now supplies that publisher clock to the existing DST-safe normalizer. Different calendars, changed zones, recurrence, DST gaps/folds and unresolved dates remain held. Explicit UTC/TZID and DATE values retain their meaning. Exact Library Closed: notices are excluded instead of becoming activities.

The publisher's LOCATION puts postal code before state. Exact source-bound completion normalizes the supplied library street to 1124 W 2nd St., Grand Island, NE 68801, retaining event ID and location label and leaving coordinates to the geocoder. Official evidence: https://www.grand-island.com/o/gipl/page/hours-and-contact-info .

Hammond source 8739's Tangipahoa subscription has named rooms but no street addresses. Reviewed exact room labels map to each of six actual branches from https://www.tangilibrary.com/Contact-Your-Branch . No headquarters default or coordinate is assigned. Unknown, online, absent and contradictory labels (including Ponchatoula room / Amite branch) retain holds. Existing supplied address/point/city is never overwritten.

Validation: 68 focused pytest cases passed across new Thrillshare/Tangipahoa tests and existing declared-timezone and registered-iCal-address tests. Actual full Grand Island capture replay: registration probe succeeds; 78 future event candidates, 78 street addresses, 78 stable IDs, zero closure notices. Replacing DTSTAMP alone produces identical normalized rows. An edited title changes content while preserving ID. These prove collector compatibility with existing bulk freshness matching; they do not claim a production renewal count or publication.

Publisher capture used the current robots-aware shared transport in a restricted, nonpersistent one-vCPU Vercel sandbox. The sandbox was stopped after 134 seconds. No production source, freshness or event rows were manually inserted, reset or updated. Root must recheck original Feedzilla receipt, allow geocoding/publication, and verify live metro counts/peaks and bulk freshness receipts after deployment.
