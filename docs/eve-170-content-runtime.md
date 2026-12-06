# EVE-170 immutable publisher semantics

This release carries original ICS all-day/date-end semantics, original series UID and recurrence anchor, and original publisher coordinates through the existing leased incremental staging protocol. It computes no canonical digest: PostgreSQL `event_content_v1` remains the sole authority.

Enrolled standard ICS profiles use the reviewed `ical-publisher-facts-1` normalization release value. Unrelated Python changes cannot invalidate their parser context. Increment that value only for an actual normalization-contract change; semantic processor versions are separate from source-content equality. Non-enrolled adapters retain the existing conservative context.

The standalone expanded UID format is unchanged for compatibility. Original recurrence evidence survives its transformation; cross-date moves still take ordinary backend identity/withdrawal reconciliation. Existing unsupported all-day publication remains unchanged. Operator-facing preview samples and legacy staging do not receive the new protocol-only metadata.

Release after protected backend migration `20261207062000`, which attaches immutable canonical inputs and distinguishes successful publication receipts from diagnostic `processed` markers. Backend activation is limited to the existing eligible +25 canary. This collector release does not enroll sources, queue collections or authorize +100/+500 expansion.

Focused result: 162 selected tests passed, with two pre-existing failures reproduced on unchanged main (old parser fixture parent-directory creation and stale 2k description cap). Five new tests cover moved recurrence anchors, nonmutating serialization, all-day exclusive dates/unknown end, immutable publisher coordinates and code-independent enrolled parser context. Actual authenticated canary baseline/repeat remains a separate production acceptance step.


## December 6 weekly architecture companion

The shared fallback publisher envelope now preserves explicit publisher costs, registration, audience, attendance, organizer/performer facts and complete all-day dates when supplied. It whitelists original facts instead of serializing provider configuration or processing metadata. Non-finite/malformed numeric fees are omitted safely; specialized envelopes and stable publisher IDs remain unchanged. Unsupported writers still use their existing backend staging projection; no new unknown protocol fields or source enrollment/backfill is introduced.

Release alongside EventQuest PR2672 / migration091034. PostgreSQL event_content_v1 remains the unchanged sole canonical hash; transport/parser/publication receipts remain separate. Local focused publisher-envelope and conditional-iCal tests:43 passed. App real-PG checks validate the companion envelope against the canonical projection. No nationwide automation restart or forced collection. This companion does not change collectors' cadence or HTTP policy.
