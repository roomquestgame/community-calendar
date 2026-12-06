# Fast iCal publication continuation — December 6, 2026

Publication-only iCal claims now use the same fast advancing-page eligibility
as HTML, JSON-LD, WordPress and RSS. An existing page that finishes within two
seconds, reports an advancing numeric cursor, positive visited count, more
work, and no soft time yield can reuse its live claim for one additional RPC.
This includes narrow freshness, partially bulk-renewed and all-skipped pages.

The existing fully bulk-renewed iCal route remains eligible on its previous
terms. Every invocation still makes at most two publication calls, keeps each
page in a separate database transaction, uses the same ticket and timeout, and
reserves the existing invocation/finish budget. Collection does not repeat and
the database retains lease fencing, publication capacity, page bounds, source
and event eligibility, publisher pacing and freshness decisions.

The runtime diff is one category-list entry in `roomquest/category_worker.py`.
The source baseline is `af4fc8b7499a5ba22e6dc6491e4202cdf9af1691`.

Local verification: 217 tests passed on Python 3.12 with the real collector and
scraper modules available:

```sh
python3 -m pytest tests/test_category_worker.py tests/test_category_entrypoint.py tests/test_category_network_diagnostics.py -q --tb=short
```

The tests cover ordinary/partial-bulk/all-skipped iCal advancement, the exact
two-second boundary, malformed/no-progress/yielded/slow/completed receipts,
remaining finish budget, identical same-ticket arguments, no third page,
failure recovery, entrypoint authorization and diagnostic redaction. The
existing artificial monotonic-call-count test now uses its shared fake clock
so it checks elapsed time rather than the number of clock reads.

An initial sparse-checkout run omitted `scrapers/` and therefore had import
failures; rerunning with the real package dependencies resolved them. No
application dependency file changed. The final diff passes `git diff --check`.

Release through the existing Git-connected Vercel project
`roomquest-community-collector`, team `room-quest-game`, after the parent
coordinates backend readiness. A main merge with `[collector-build]` in the
merge message explicitly selects the approved production build; previews and
routine remote test workflows stay off. Verify the exact merged SHA reaches
READY with its production alias. This journal records implementation and local
mocked verification, not a production deployment or measured wall-time gain.
