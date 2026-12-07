# Collection-owned event images — EVE-214

Ben approved fixing image extraction in the original collection pass, testing and production deployment, retirement of the separate background image hunt, then venue work. Source-supplied event images remain; genuinely missing images use existing Vercel fallback assignments. A later ordinary source collection can supply a new image. No per-event image-only page/image requests are added to collection.

## Extraction and source facts

Existing native-image retention already covers explicit ICS IMAGE/X-IMAGE/X-WP-IMAGES-URL/URI ATTACH, WordPress featured images, Localist photo_url and JSON-LD image objects/references. New counterexample tests reproduce lazy/responsive HTML images missing from the already-fetched event description, plus embedded binary being interpreted as a relative image URL. Shared bounded HTML extraction now handles data-src/data-lazy-src/srcset/picture evidence in native event descriptions. Explicit image fields take precedence. Ambiguous pictures, tiny declared dimensions, private/data URLs and script/sidebar material stay absent. No page-wide CSS/OG search, additional publisher fetch or invented image is introduced.

ICS excludes BINARY/BASE64 attachments rather than manufacturing URLs. Source normalization is ical-publisher-facts-3, so an old parser baseline cannot conceal newly extracted facts when the next legitimate weekly collection occurs. The canonical database event_content_v1 algorithm is unchanged. No source clock, manifest, event identity, cancellation, rights or freshness deadline is reset.

Read-only retained pending examples had no staged candidate or original source_image_url; this does not prove every queued item was an extraction defect. Some are already-ended events. Parser counterexamples are synthetic regression fixtures, not a claimed live publisher comparison or forced fresh feed pull.

## Retirement and release sequence

api/media-demand returns410 without importing a worker, claiming work or making a publisher request. The geocoder photo phase is retired without a capability RPC or fallback to the older photo batch. Geocoder and venue stages retain their existing budgets/behavior. Dormant extraction/verification helpers remain for historical tests and compatibility; no live HTTP or geocoder entry point launches the hunt.

Deploy this collector change first, preserving collector762/registered TEC continuation. Then app migration091044 turns off both background media modes and replaces dispatcher/source-enqueue paths with no-op compatibility shells. Direct request retains its existing owned-image revocation prefix before returning without enqueue. Accepted images, private ownership evidence, pending rows and Vercel fallback pins are retained; no mass purge. Existing capture/revocation/retention functions remain. Late old HTTP deliveries receive410; old database tickets cannot continue once modes are disabled.

## Verification

78 focused Python tests pass: 34 existing native-format/recurrence/absence/semantics checks, 15 extraction/retirement tests, and 29 current TEC checkpoint/transport regressions. The image cases forbid DNS/HTTP calls. The retired endpoint and geocoder tests prove no worker/capability fallback, while ordinary geocoding and venue work still run. These are local fixtures, not production scheduler/memory measurements. Backend real-PG migration tests and protected readback have their own receipt.

Production deployment and backend retirement/readback are pending at this candidate checkpoint. No memory saving or restart cause is claimed. Held collector756 and app2657/2661 remain held. Venue work follows image release, coordinated through EVE-182/EVE-212.
