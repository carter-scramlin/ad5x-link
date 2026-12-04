# Persisted job intent, preflight, and simulated start

## Integration (parent-owned application)

```python
from services.api.jobs import install_jobs
jobs = install_jobs(
    app, app.state.store, app.state.authorize,
    status_for,               # synchronous status_for(printer_id) -> status dict
    app.state.slicing,
    adapter_factory=None,     # optional server-owned mock factory(printer_id)
)
```

Call once after slicing installation. Returns `Jobs`, sets `app.state.jobs`; no background worker or shutdown hook. **Remove conflicting old `/api/v1/jobs` stubs** before installation. This module does not edit app/auth/Store, change existing migrations, or change SQLite `user_version`. It creates `print_jobs`, `print_operations`, and `print_reservations` with idempotent CREATE statements inside `BEGIN IMMEDIATE` on the existing store. Unix advisory lock files live in `<store.directory>/print-locks/` (hashed printer identity); keep all API workers on the same local persistent store/filesystem.

Actual checkout discovered at `/opt/data/profiles/ada/projects/ad5x-link`; the delegated path with suffix `94353f8` did not exist.

## HTTP contract

All responses are JSON. Every route authorizes using the existing bearer callback. Reads use `projects:read`; writes use `projects:write`. These scopes authorize local intent and **mock-only** simulation, not real printer actuation. Any future real adapter must add separately reviewed printer-write authorization; do not enable physical writes under these existing scopes.

| Method / path | Body / result |
|---|---|
| POST `/api/v1/jobs` | `{ "slice_id": "<completed immutable slice>", "printer_id": "ad5x", "requested_tools": [2,7] }`; 201 persisted DRAFT. `printer_id` defaults to ad5x; requested_tools optional when server finds tool commands. |
| GET `/api/v1/jobs` | `{ "jobs": [...] }`, persisted local intents, **not an executing queue**. |
| GET `/api/v1/jobs/capabilities` | Honest mock/real capability matrix below. Registered before dynamic ID route. |
| GET `/api/v1/jobs/{id}` | Exact persisted job document. |
| PUT `/api/v1/jobs/{id}/mapping` | `{ "expected_revision": 0, "mapping": [{"tool":2,"slot":4},{"tool":7,"slot":1}] }`; returns MAPPED with revision incremented. |
| POST `/api/v1/jobs/{id}/preflight` | `{ "expected_revision": 1 }`; re-reads readiness, slots, artifact and profile snapshot; returns PREFLIGHTED with next revision. |
| POST `/api/v1/jobs/{id}/confirm` | `{ "expected_revision": 2, "acknowledged": true }`; rechecks preflight, returns CONFIRMED with expiry. Does not advance binding revision. |
| POST `/api/v1/jobs/{id}/start` | `{ "expected_revision": 2 }`, required `Idempotency-Key` header (1–128 ASCII alphanumeric / `_ . : -`). Returns terminal transaction document, including INTERRUPTED/START_UNKNOWN on ambiguous simulated transport failure. **Inspect state, not just HTTP 200.** |
| POST `/api/v1/jobs/{id}/{action}` | Other actions, including pause/resume/cancel: authenticated 501 `job_control_unsupported`. No commands executed. |

Write bodies forbid extra fields, notably client `physical_printer_eligible`, engine URL, transport, profile, or artifact overrides. Revision/tool/slot fields use strict integers (no booleans or numeric strings). API creation restricts the printer ID to ad5x. Errors use `{"detail":{"code":"..."}}`; validation errors retain FastAPI's standard 422 detail array.

Python service methods are `create(slice_id, printer_id='ad5x', requested_tools=None)`, `get(id)`, `map(id, mapping, expected_revision)`, `preflight(id, expected_revision)`, `confirm(id, expected_revision, acknowledged)`, and `start(id, expected_revision, idempotency_key)`.

## Immutable provenance and tool namespaces

Creation requires completed slice state plus `slicing.file(slice_id, 'result.gcode')` and `slicing.snapshot(snapshot_id)`. It retains `slice_id`, `project_id` (original project SHA-256), `snapshot_id` (exact profile snapshot SHA-256), `artifact_sha256`, and server-derived `physical_printer_eligible`. Actual artifact bytes are independently hashed at creation and again during preflight, confirmation, preparation, and immediately before explicit start. The exact checked byte buffer is passed to upload; no check/use file reread gap.

Tool IDs are extracted conservatively from complete standalone `T<number>` commands, ignoring comment-only lines; this is **not a full G-code interpreter**. Sparse/reordered IDs remain identities: tool 7 can map to physical slot 1, tool 2 to physical slot 4. Never enumerate tools into physical slots. Mappings require every requested tool exactly once and prohibit slot sharing. Physical slot namespace is 1–4; verified status lane identity must be `lane1` through `lane4`, corresponding to the slot ID, not array position. Unknown lane identity or unknown/false filament presence fails closed. Slots can arrive in arbitrary order.

When no tool commands are exposed, a nonempty explicit unique list of strict IDs 0–255 (max 32) is required. It is stored as `tools_source=explicit_unverified`; mapping can be saved but preflight is **blocked** with `tool_metadata_unverified`. Client lists cannot override differing parser-derived tools. This is deliberate gating, not a claim to infer implicit T0, macros, slicer color metadata, or dynamically selected tools.

## Transaction and safety model

State progression: DRAFT → MAPPED → PREFLIGHTED → CONFIRMED → PREPARING → STARTING → STARTED (simulated only). Mapping/preflight use expected revision. Mapping clears prior preflight and confirmation. Readiness requires connected true and state standby/complete/ready; printing, paused, error, unknown, and offline are not ready. A failed refresh of existing preflight invalidates its confirmation. Confirmation/start re-read actual provider state, not client-provided revisions. Slot changes even without a status revision change invalidate the binding.

The SHA-256 confirmation binding includes job artifact, original project, exact profile snapshot, canonical mapping, revision, printer identity, mock/live mode, complete slot state, and provider revision. Preflight lasts 120 seconds; explicit confirmation lasts at most 60 seconds and never past preflight. Confirm and start require fresh hashes and readiness. Clock is server wall time; clients cannot choose TTLs. This is not a thermal, material compatibility, nozzle, purge, collision, or start/end-script safety analyzer.

Start holds a cross-process per-printer `flock`. In a SQLite immediate transaction it validates idempotency, state, confirmation, and readiness and atomically reserves the printer plus persists the operation before any transport work. Same-key duplicate desktop/phone calls replay the stored result; changed job/revision under the same key gives `idempotency_conflict`; different keys cannot start a locked job. A persistent printer reservation prevents another job from starting, including after restart. Upload is called with **`manual_start=False`** as the explicit non-autostart argument in this mock contract; then mapping is checked; readiness is read again; STARTING is committed **before** the sole explicit start call.

The mock `manual_start=False` parameter means the upload path does not initiate printing. It is a test contract, **not a vetted Moonraker/ZMod request parameter**, and must not be copied into an unqualified real transport.

Preparation/upload/mapping-check failures → INTERRUPTED. Lost or unconfirmed start reply → START_UNKNOWN; never retry start automatically. On manager startup, abandoned PREPARING becomes INTERRUPTED and abandoned STARTING becomes START_UNKNOWN, under the same nonblocking printer lock. A still-active worker is not falsely recovered. Persisted idempotency keys survive process restart. No automatic spool, reservation expiry, completion inference, unsafe reset endpoint, or queued-job autostart exists.

**Reservations intentionally remain held after STARTED/INTERRUPTED/START_UNKNOWN.** There is no reconciler or safe operator-release workflow yet. A second simulated job on the same persistent store will report `printer_reserved`. Do not delete a real reservation on a timer or assume standby proves a lost start never happened. Future release requires a supervised reconciliation design and hardware acceptance.

## Honest capability matrix and release blockers

| Capability | Available |
|---|---|
| Persist local jobs/provenance/mappings | yes |
| Revision-aware preflight + expiring explicit confirmation | yes, with limits above |
| Mock upload/check/explicit-start transaction | yes, returns `simulated: true` |
| Real upload/start | **no** |
| Pause/resume/cancel/heating/loading/macros | **no**, typed unsupported |
| Automatic queue start | **no** |
| Reconciliation / completed job lifecycle / reservation release | **no** |

Only the built-in in-memory `MockAdapter` (or server-injected subclass for tests) is accepted in mock mode. It opens no network connection. In any non-mock mode a server-unqualified slice fails with 403 `profile_not_physical_eligible`, regardless of client claims or injected mock factory. Even server eligibility true still fails 501 `real_adapter_disabled` **before factory invocation**. The current slicing subsystem reports false for every physical profile. No HTTP printer POST, macro, heat, load, upload, or print was performed.

Unblocking physical use requires proven desktop/ZMod profile provenance, material/nozzle/script/mapping policy, a qualified real transport with explicit upload-without-start semantics and observed mapping readback, printer-write authorization, supervised physical acceptance, and reconciliation of uncertain outcomes. This service is tested local transaction infrastructure, not a full physical-product release.

## Tests and actual verification

```sh
.venv/bin/python -m pytest tests/jobs -q
.venv/bin/python -m pytest tests -q
```

Tests use real SQLite files and threaded callers, with in-memory mock transport only. Coverage includes persisted reopen/user_version preservation, sparse/reordered tool/slot mappings, optimistic revisions, stale slots, readiness, confirmation expiry, API auth/body rejection, no client eligibility override, per-printer reservation, concurrent desktop/phone duplicate start, idempotency conflicts, upload/mapping failures, post-upload busy state, lost start reply, abandoned-state recovery, no recovery of active lock owner, disabled real adapter, and artifact check/use race.
