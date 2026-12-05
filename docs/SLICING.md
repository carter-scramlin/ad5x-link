# Real planar slicing (Pancake 0.5.8)

## Verified outcome and limits

A real native-engine slice completed through **the AD5X Link project upload, snapshot, create-slice, poll, artifact, preview and metadata HTTP routes**. No simulated G-code was used in this acceptance run. The test uploaded a closed 5 × 5 × 2 mm binary STL and downloaded the new job's G-code. No printer endpoint, `/send`, setting write, profile overwrite, existing job deletion or physical action was called.

This is **engine feasibility, not AD5X print qualification**. Every response/artifact remains `physical_printer_eligible=false`. A printer called “Flashforge AD5X” exists in the engine library, but its provenance against the owner's proven desktop/ZMod profiles is unavailable. Its resolved configuration includes manual swapping and AD5M-derived defaults. Do not treat that label or native engine qualification as evidence of safe AD5X start code, IFS mapping, purging or printing.

The public slice path intentionally accepts **STL only**. Existing project/sliced 3MF upload storage remains supported by the original project library, but slicing a project 3MF is rejected with `project_slicing_not_qualified` until plate selection, foreign settings and per-object/material preservation are qualified. This adapter does not claim those features, proven-profile installation, full toolpath rendering or full product completion.

### Latest real API acceptance evidence

- Local slice: `09a71e6db8084ccd9732813cdf1fdb08`
- Remote engine job: `eb20c8e8448ed03cf5df880dce82ae5f`, read back as `done`, progress 100.
- Artifact: `runtime/slice-evidence/09a71e6db8084ccd9732813cdf1fdb08/result.gcode`
- Artifact SHA-256: `ab0761b95feffe11a3b9bd4279d050de281ff647037eb64bc67e6b38efeddc99`
- Artifact size: 54,742 bytes.
- Original SHA-256: `b38eba606bf8d77d4f946180b05b37700de22f40d3253122b29d852139a167cc`
- Exact snapshot SHA-256: `fd818dbe28059077d4af1174bfcce0eb24db3d1126e71e04d1b41c49b13ec3d7`
- Machine: `profile:31d14ea2-85df-4c36-8e6d-e42005464a43`
- Process: `profile:starter-everyday`
- Filament: `profile:668a71cd-8d2c-461f-9c72-2c39c4600f16`
- Engine slot: `slot:c5688b78-8c63-4c4b-9b3a-d9cc43e453da` (NOT a physical IFS mapping).
- Library nozzle: 0.4 mm; requested layer height: 0.2 mm. This records the **engine profile**, not a newly measured hardware nozzle.
- Engine record `inputs.mode=off`, request `force_planar=true`.
- Preview: 259 linear extrusion segments; includes three custom-start purge segments at Z=0.25 in addition to the model's ten 0.2–2.0 mm layers. Layer values are observed extrusion heights, not a promise of model-only layer count.

The directory also contains `snapshot.json`, `engine-job.json`, `worker.log`, `preview.json`, `state.json`, `api-state.json`, and `real-api-summary.json`. Runtime evidence is local/ignored by Git, not a release-bundled approved print file. The earlier direct-worker smoke is `9b5eadaca714418cb25343770b822cd6` / engine job `5c6b8e9309a36105ff76ce342a8a1897`; its initial preview exposed a leading-decimal parser bug, now regression-tested and fixed. Use the latest API evidence above.

## Parent application integration (not automatically installed)

Only worker adapter, this router, slicing tests and this document are owned by this change. Wire it in `create_app` **after `install_projects`** and before any conflicting unsupported route:

```python
from services.api.slicing import install_slicing
slicing = install_slicing(app, app.state.store, app.state.authorize)
app.add_event_handler('shutdown', slicing.close)
```

If the app uses an explicit FastAPI lifespan, call `slicing.close()` in that lifespan's shutdown instead of registering an event handler. Shutdown sets active cancellation events and waits for bounded worker termination.

**Remove** the existing unsupported registration for `POST /api/v1/projects/{project_id}/slices`; duplicate routes are order-dependent. Do not remove the separate printer/job stubs merely to enable slicing. This module does not change print transaction routes, models or capabilities. Keep printer upload/control disabled and never infer physical eligibility from `completed`.

Configuration (server controlled; never supplied by an API client):

```text
AD5X_PANCAKE_URL=http://your-private-pinned-engine:6868
AD5X_PANCAKE_TOKEN=<optional server-side mutation bearer>
AD5X_SLICE_TIMEOUT=120
```

With no URL installed routes return `503 slicing_not_configured`. Do not set slicing capability true just because the router is installed: check configured worker identity/reachability and report failures. The observed existing engine address from Hermes is `http://cartercloud-pancakeslicer_server_1:6868`; it is **not** promised reachable from Arcane's separate Docker network. Prefer a new isolated engine sidecar in deployment. Do not expose this engine API or remove Umbrel authentication to make it reachable.

`install_slicing(...)` returns the manager and sets `app.state.slicing`. For parent job integration: `get(slice_id)` returns status and artifact/profile hashes; `file(slice_id, 'result.gcode')` requires completed state and verifies artifact SHA-256; `snapshot(snapshot_id)` verifies the snapshot hash. **These do not authorize printer upload/start.** Physical eligibility is always false. Parent owns SQLite job transactions/migrations; this module does not change their schema. Slice/snapshot history is persisted under the store directory. An interrupted worker is reported `interrupted`, never automatically re-executed or printed.

## Authenticated API contract

All routes call the existing `authorize` function. Reads require `projects:read`; creates/imports/cancel require `projects:write`. Existing local-admin credentials work through that function. Clients cannot select engine URLs, raw engine operations, executable paths, arbitrary setting overrides or printer transports.

1. `GET /api/v1/slicing/profiles`: engine identity plus current library document, no writes.
2. `POST /api/v1/slicing/snapshots`: `{ "selection": { "printer": "profile:...", "print": "profile:...", "filaments": ["profile:..."], "slots": ["slot:..."], "layerHeight": 0.2 }, "nozzle": 0.4 }`. Captures exact resolved machine/process/each filament export and exact library response. Returns snapshot `id` (SHA-256), unverified status, physical eligibility false.
3. `GET /api/v1/slicing/snapshots/{id}`: versioned portable snapshot, containing exact export bytes as base64 plus individual SHA-256 hashes and full engine identity.
4. `POST /api/v1/slicing/snapshots/import`: same document. Validates schema, byte hashes, scripts, model/nozzle, live engine/library and resolved exports; imports locally only. Same bytes produce the same ID. No engine profile is created/updated. Stale/different snapshots fail rather than silently rebase.
5. Existing `POST /api/v1/projects` saves immutable original input.
6. `POST /api/v1/projects/{id}/slices`: `{ "snapshot_id": "<64 lowercase hex>" }`; returns 202 and a new slice ID. One active API slice, with a separate cross-process worker file lock. Already-sliced input is rejected; project 3MF is explicitly unqualified.
7. `GET /api/v1/slices/{id}`: `slicing`, `completed`, `failed`, `cancelled`, `timed_out`, or `interrupted`; engine progress/stage when present, otherwise null. No invented progress.
8. `POST /api/v1/slices/{id}/cancel`: 202 with `cancel_requested`. This is **slice cancellation only**, not printer cancellation. Final state/readback determines completion.
9. `GET /api/v1/slices/{id}/artifact`: G-code attachment, hash checked; header `X-Physical-Printer-Eligible: false`.
10. `GET /api/v1/slices/{id}/preview`: bounded actual G0/G1 positive-extrusion segments, XYZ, tool and observed Z heights, estimates parsed from comments. Handles absolute/relative coordinates/extrusion, G92 resets and Orca `.123` numbers. Caps at 50,000 segments and marks truncation. G2/G3 are reported as unsupported motion rather than invented linear geometry. Custom start/end extrusion is not filtered out. Not a safety analyzer or complete G-code interpreter.
11. `GET /api/v1/slices/{id}/metadata`: engine's actual result record (estimates, submission identities, inputs, statistics etc.), not fabricated totals.

## Per-job strength and support settings

`GET /api/v1/slicing/settings` (authenticated `projects:read`) returns:

```json
{
  "available": true,
  "fields": ["infill_percent", "wall_loops", "supports"],
  "defaults": {"supports": "profile"},
  "contract": {
    "channel": "library.project.process",
    "infill_percent": {"min": 0, "max": 100, "key": "sparse_infill_density", "unit": "%"},
    "wall_loops": {"min": 1, "max": 12, "type": "integer", "key": "wall_loops"},
    "supports": {"values": ["profile", "off", "on"], "key": "enable_support"}
  },
  "physical_printer_eligible": false
}
```

Availability is restricted to the reachable, identity-pinned source/artifact contract inspected below. No configured worker returns `{ "available": false, "fields": [], "reason": "slicing_not_configured" }`; unavailable/unpinned identity returns the same with reason `slicing_engine_unavailable_or_unpinned`. This is a contract capability, not confirmation that every selected profile/model combination can slice. A snapshot also checks the selected profile's actual resolver result and export; ignored or non-project overrides fail `422 settings_override_unavailable` rather than silently slicing defaults.

`POST /api/v1/slicing/snapshots` now additionally accepts:

```json
{
  "selection": {"printer": "profile:...", "print": "profile:...", "filaments": ["profile:..."], "slots": ["slot:..."], "layerHeight": 0.2},
  "nozzle": 0.4,
  "settings": {"infill_percent": 37, "wall_loops": 4, "supports": "on"}
}
```

All settings are optional. Omitted settings (or null) preserve the original snapshot bytes/schema and submission path. An empty object is valid. Omitted individual fields inherit their selected process/printer values; `supports=profile` deliberately creates **no** support override, `off` sends `enable_support="0"`, and `on` sends `"1"`. Infill is a finite JSON number in 0..100, walls a JSON integer in 1..12; booleans, numeric strings, fractional walls, unknown keys, scripts, raw `project` and arbitrary overrides are rejected. Infill is serialized to an Orca percent string and walls to an integer string. `on` enables the selected profile's automatic support behavior; it does not force supports where the engine finds no overhangs, select a support style, paint supports, or guarantee a printable model. Defaults for infill/walls are profile-dependent, not invented global constants.

The original five-key `selection` stays strict and unchanged. Internally the app generates only `selection + {project:{process:<whitelisted overrides>}}` for the supported upstream resolver/export and multipart `library` channel. Source contracts: `server/resolve/job.go` (`Request.Project.Process`, applied with `project` provenance after printer print overrides), `server/resolve/answer.go` (`values`/`layers`), `server/http.go` (library resolver → `EngineValues()` → job overrides), and `server/profile_integrity.go` (captured submission library and overrides). No `PUT /api/library`, profile writes, printer writes, upload-to-printer or print-start routes are involved.

Settings snapshots retain the exact requested `settings`, the effective process export bytes, `effective_settings={overrides:<exact Orca strings>,sources:<key to "project">}`, and `effective_settings_sha256` over canonical effective settings. Snapshot identity covers all of these plus the unchanged engine/library/profile provenance. Capture checks matching resolved values, project source layers and exported values. Validation re-resolves before submission and after completion; settings/provenance/hash tampering and drift fail. Completion requires captured submission `library.project.process` equality, matching unique engine override pairs, and matching resulting G-code config comments for every explicit override. Missing/conflicting G-code values fail `artifact_settings_mismatch` before an artifact is published. Unset/inherited keys remain protected by the existing full profile/library snapshot checks.

### Real setting-change evidence

Sanitized, checked-in evidence: [`evidence/slicing-settings.json`](evidence/slicing-settings.json). Actual native engine slices of the same closed 5 × 5 × 2 mm STL produced default G-code config **15% / 2 walls / support off**, then **37% / 4 walls / support on**. Both engine submissions, resolved process exports and downloaded G-code were checked; artifact hashes differ. The exact library SHA-256 before and after remained `386f007139ecec04a6f3508247e50407b9df63c8b9d54ae983e44689824ffe6d`. Full local, ignored evidence lives in `runtime/settings-evidence/<slice-id>/`. The sanitized file contains only hashes, run identifiers, byte counts and the three relevant config values, not credentials or full shared profiles.

Reproduce only software slicing:

```sh
AD5X_TEST_PANCAKE_URL=http://cartercloud-pancakeslicer_server_1:6868 \
AD5X_TEST_SETTINGS_EVIDENCE_DIR="$PWD/runtime/settings-evidence" \
AD5X_TEST_SETTINGS_SUMMARY="$PWD/docs/evidence/slicing-settings.json" \
.venv/bin/python -m pytest tests/slicing/test_real_slice.py::test_real_per_job_settings_preserve_library_and_change_gcode -q -s
```

The tiny cube verifies effective support configuration, **not** generated support geometry or physical printing. The capability remains software-only and every artifact remains physically ineligible.

## Source pin and actual upstream profile contracts

Inspected checkout at `6b565e20d5d3edd76d657907d56d4903fb0d9c0f` (`v0.5.8`). Source GET/read inspection preceded all job creation. Live `/api/about` independently matched that revision.

- Image from infrastructure discovery: `ghcr.io/zimengxiong/pancakeslicer:0.5.8@sha256:921e695bfe97bb680fa188c43d6271d30ec5ef4f46fcbcff8c97c46f51918e11`.
- Binary SHA-256: `f65f4cc0971700fc3505f5f8474ab220794fff8361246d9ab30dbdf9d00125de`.
- Resources SHA-256: `091d881003be2ac3cc2e61b59b33f0023d7de0a714ce528d76d8e17afe2f9b06`.
- Reported engine source: `c705e8304592c902205c13e4e28c9d7af974d365` (engine identity, NOT a verified public Git checkout).

Source: [server/library_io.go](https://github.com/ZimengXiong/PancakeSlicer/blob/6b565e20d5d3edd76d657907d56d4903fb0d9c0f/server/library_io.go), [server/library.go](https://github.com/ZimengXiong/PancakeSlicer/blob/6b565e20d5d3edd76d657907d56d4903fb0d9c0f/server/library.go), [server/http.go](https://github.com/ZimengXiong/PancakeSlicer/blob/6b565e20d5d3edd76d657907d56d4903fb0d9c0f/server/http.go), [server/profile_integrity.go](https://github.com/ZimengXiong/PancakeSlicer/blob/6b565e20d5d3edd76d657907d56d4903fb0d9c0f/server/profile_integrity.go).

- `GET /api/library` returns `{document, notices, problems}`. Document schema observed 14, revision 10. Preserve original bytes in snapshots.
- **Resolved export**: `POST /api/library/export` JSON `{kind:"current", selection:<resolver request>, type:"machine"|"process"|"filament", slot:0}`. This POST computes an export and does not persist library changes. Native Orca JSON bytes, including custom G-code, are retained exactly.
- Other source-supported exports include `preset` with one `targets` entry, `printer_bundle` with one library printer ID, and filament/process archives. They are not proxied by this adapter.
- **Upstream import planning**: `POST /api/library/import` multipart repeated `file` fields accepts Orca JSON, ZIP/preset bundles and project 3MF, and returns planned `rows`, decoded `projects`, `revision`. It is not the persistence step. `POST /api/library/import/resolve` JSON import-record array resolves references/conflicts without storing them.
- **Upstream persistence**: `PUT /api/library` takes `{operationId, expectedRevision, document}` with the entire merged document, matching current revision and epoch. Wrong revision gives `revision_conflict`, reused operation with different content `operation_conflict`. Successful writes can reconcile existing connections. **Do not use this against the existing shared engine in this milestone.** The adapter never calls it. Installing proven desktop profiles needs a new isolated library or separately authorized reviewed merge; snapshot-import here does not pretend to perform that installation.
- Slice upload: `PUT /api/blobs/{sha256}`; submit `POST /api/jobs` multipart `library` and JSON `files:[{name,sha256}]`, `force_planar=1`, `output=gcode`, unique output name and idempotency key. Poll by job ID and download via the constructed `/api/jobs/{id}/download` path. No redirect or server-returned download URL is followed.

## Integrity, resource bounds and recovery

- Reject non-AD5X machine exports and nozzle mismatches. Requested nozzle must match the engine profile; this does not independently discover the physical printer's nozzle.
- Preserve exact profile export bytes, library bytes, engine identity, selection, original hash, final artifact hash, and engine's **actual captured submission** including effective presets/settings. Re-export before execution and after completion; drift rejects the result. Validate captured submission selection, engine binary/resources/source identity, machine/nozzle, `force_planar` and actual `inputs.mode=off`.
- The shared upstream API has no atomic “slice this expected library revision” parameter. Pre/post checks plus the engine's captured submission retain provenance and detect observed changes; they cannot establish desktop-profile provenance or rule out an adversarial change-and-revert race. This is another reason physical eligibility remains false. Do not claim immutable shared-library execution isolation.
- Host post-processing scripts are rejected; embedded printer G-code remains inert data and is preserved, not executed locally. No shell/executable command is accepted. Native slicing runs in the existing engine container, not the API process.
- Model limit 32 MiB, artifact limit 64 MiB, JSON/export response limit 2 MiB each, local snapshot import limit 12 MiB, each unpacked snapshot member 2 MiB. Worker logs are bounded at 64 KiB; preview at 50,000 segments. Memory/storage reflect these explicit bounds, not a claim of a configured container memory limit.
- Engine wait timeout defaults to 120 seconds (configurable up to 3,600). Requests have 10-second inactivity timeout and checked 10-second streaming wall budget (a blocked read may add another inactivity interval). Snapshot/pre/post checks and cancellation confirmation are additional bounded requests; the wait timeout is not a whole-HTTP-request stopwatch.
- Cancellation sends only `POST /api/jobs/{owned_id}/cancel` and checks terminal state. If cancellation cannot be confirmed, `.remote-active.json` prevents another local slice until the known remote job is observed terminal. Restart does not replay any submission.
- Before submission a persistent pending marker is written. If POST response is lost, `slice_submission_unknown` blocks later work instead of creating duplicate slices. Operator must inspect the engine's job list/logs using the stored idempotency key and remove the marker only after proving no owned slice remains active. No automated replay, blanket cancel or deletion of existing jobs.
- One active slice is enforced per API manager and shared worker root, not globally against unrelated users of the existing engine. Deployment should give this app its own engine with max concurrency 1 and memory limits; do not change the existing engine's configuration.

## Tests / reproducing without physical actuation

Normal tests (mock HTTP engine is explicitly test-only):

```sh
.venv/bin/python -m pytest tests/slicing -q
```

Opt-in actual API/engine acceptance (creates a new isolated software job/blob; never sends):

```sh
AD5X_TEST_PANCAKE_URL=http://cartercloud-pancakeslicer_server_1:6868 \
AD5X_TEST_EVIDENCE_DIR="$PWD/runtime/slice-evidence" \
.venv/bin/python -m pytest tests/slicing/test_real_slice.py -q -s
```

Direct worker-only smoke is also available as `python -m services.worker.pancake_smoke --url <private-engine> --output <owned-directory>`. It requires one existing explicit AD5X library profile and uses its documented slot/process IDs; it does not install guessed generic profiles. Both smoke paths retain physical eligibility false.

The acceptance test above actually passed against the running native engine. Unit/API coverage includes hash corruption, engine/profile drift, foreign model/nozzle rejection, forbidden scripts, explicit 3MF rejection, one-worker locking, response bounds, cancellation, timeouts, ambiguous submission blocking, authenticated routes and exact original-to-artifact flow. Full-repository test results may include unrelated in-progress parent/subagent changes; see the completion report for the observed run rather than assuming this slice proves the complete product.
