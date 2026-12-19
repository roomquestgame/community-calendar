# December 19 — Labeled ICS location details

The shared registered-ICS address parser now recovers one explicit complete US street from a standalone Location Details line when LOCATION is absent. Lake Havasu Trumba source 8899 has 154 staged rows with this evidence but no LOCATION. Preserve source facts, event identity, existing location fields, online/coordinate gates and geocoder validation; never infer a venue name or map point. Reject multiple fields, partial addresses, ambiguous slash suffixes and conflicting locality. No extra network requests.

Local validation: 22 new parser cases and 20 existing address cases passed; Python compile passed. All 154 actual staged records produce address `1770 N. McCulloch Blvd, Lake Havasu City, AZ 86403` and city `Lake Havasu City`; names and coordinates remain null. The partial checkout used a fail-fast preview transport stub (not committed) for the imported venue text helper; two existing worker integration cases were deselected. No remote CI dispatched. Root session coordinates deployment and post-deployment reprocessing; this checkpoint does not claim deployment or recovered public counts.

# Current EventQuest collector handoff

Collection-owned image candidate starts from collector762 /764d0cf. Ben approved extraction repairs and retirement of the separate image hunt, followed by venue work. Shared extraction from already-fetched responses; no extra image-only network pass. 78 focused tests pass including the existing29TEC continuation checks. Release collector first, verify canonical production alias, then app091044/60→64exact compatibility receipts through normal protected deployment. Preserve762, weekly clocks, full manifests, accepted images, rights, cancellations and held756. No publication replay or native Production release.

See [image journal](journal/2026-12-06-collection-owned-images.md). Production receipts will supersede this checkpoint.
