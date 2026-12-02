# Normalized manifest context — December 2, 2026
Unrelated parser-package edits previously changed every non-enrolled source's snapshot context. Snapshot.plan then treated all normalized records as changed even when their event hashes matched. The collector still parses every complete current window before comparing the full normalized event hashes, so package bytes do not establish body equality.

This change separates the two proofs. Normalized manifests use a stable wire-contract marker plus the existing full source configuration hash; each current parsed event still has to match its own hash, membership and the server's independent staging/publication policy and row-version proofs. Source URL/configuration changes still invalidate. Existing enrolled-ICS semantic contexts are preserved. Every other old baseline safely takes a one-time full comparison/staging cycle to establish the new context.

Normalized ChamberMaster detail evidence can bypass parsing and therefore retains the conservative deployed parser fingerprint in its own detail-request context. Parser changes invalidate those detail validators without forcing unchanged fully parsed bodies to be restaged. The fingerprint is loaded lazily, avoiding a package-tree digest for ordinary manifest-only jobs. Raw cached ICS bytes are still fed through the current recurrence/moving-window parser; no raw-feed304 completion shortcut is added.

Eight focused no-network unittest cases pass against the actual module. They cover package-change reuse, changed/new facts, removals, source configuration changes, legacy-baseline rejection, enrolled-ICS context preservation, malformed/incomplete/duplicate/oversized/error rejection, and same-versus-changed-parser conditional-detail reuse. No remote CI/test workflow added or run.

The500-event cap remains enforced in the collector, completion RPC and venue-proof helper. The next repair requires a coordinated paged manifest/proof protocol; changing only MAX_EVENTS or splitting a complete feed into independent completions would lose completeness or membership proof. Checkpoint jobs remain excluded from this snapshot path.

Production deployment/readback pending. No full-chain latency or memory-stability improvement claimed from local tests.
