# Implementation status — initial working checkpoint

**Product incomplete. M0 is implemented; M1 is partial. M2–M5 remain incomplete.** This document distinguishes actual read-only hardware access from simulation and process tests.

## What works

- Runnable React/TypeScript UI and FastAPI on the same origin, mock or live mode visibly distinguished.
- Real GET-only monitoring of the configured AD5X: status, temperatures, progress fields and four explicitly mapped IFS slots. Unknown active state remains unknown.
- All monitoring requires bearer auth. Public health endpoints are sanitized. Scoped, hashed, revocable client tokens and short-lived approval-based pairing API; complete pairing UI pending.
- Immutable original-file application library with SQLite migration v1 and safe content classification for STL/G-code/project3MF/sliced3MF; bounded archive checks and metadata preservation by retaining original bytes. This is not semantic 3MF editing or slicing.
- Explicit-export companion uploads to the application library only; a real HTTP round trip and readback succeeded.
- Restricted fixed-command worker component with timeout/cancel, bounded logs, shared lock, profile snapshots/hash and host-script rejection. Real slicer integration is not implemented and physical eligibility is always false.
- Same-origin shell and library survived an API process restart using the same database. This is **not** a container/host reboot or migration rollback test.

## Checks independently run by parent

| Check | Observed outcome |
|---|---|
| `.venv/bin/python -m pytest tests/api -q` | 49 passed at latest parent run, including monitoring authorization and structural XML/decompression/streaming regressions |
| `python -W error -m unittest discover -s tests/worker -v` | 14 passed; independent review approved after timeout regression fix |
| `python -m unittest discover -s tests/companion -v` | 4 passed, including redirect refusal/no print calls |
| `.venv/bin/python -m unittest discover -s tests/deploy -v` | 1 passed |
| `npm test` in apps/web | 13 passed, including stalled fetch deadlines, serialized polling, stale telemetry and session isolation |
| `npm run build` in apps/web | TypeScript/Vite production build succeeded |
| Running HTTP app smoke | Real live status/four slots/auth401/companion library upload/project readback passed |
| API process restart + persistence smoke | Stored project readback passed |
| Browser harness real-API widths 360/390/430/1280 | All four had no horizontal overflow and live banner; actual screenshots saved |
| Browser Library + theme interaction | Stored test upload rendered; light theme screenshot saved |
| Compose official JSON schema | Passed |
| Docker image build | Failed: daemon socket unavailable; image not built |
| Docker Compose CLI | Plugin absent; schema check used instead |
| Web Playwright suite | Not executed successfully: bundled Chromium installation timed out; separate browser harness checks above succeeded |
| GitHub CI / registry publication / PR | Not run; write authentication unavailable |

## Runtime / source / rollback

Source `/opt/data/profiles/ada/projects/ad5x-link`, development branch `feat/ad5x-link-development`. Current local runtime is `http://127.0.0.1:18393/` **inside the Murmur container only**; not a phone-accessible Umbrel URL. Private bootstrap environment lives in ignored `runtime/dev.env`, mode0600. Never publish it. The local server is not supervised through app updates/reboots.

Stop only this development Uvicorn process to roll back the running checkpoint. Persistent app state is `runtime/data`; keep it unless deletion is explicitly requested. Restore the entire DB/object directory together if changing schema. No printer/slicer config was changed, so no printer rollback is needed. Existing Trident/Pancake/OctoApp/OctoEverywhere were preserved.

Store checkout `/opt/data/profiles/ada/projects/umbrel-cloud-store`, same development branch, local commit `6c89d6b`: documentation-only proposed release gates. No root app registration, image digest, store update, push or draft PR was fabricated.

## Milestone acceptance

- M0: discovery, verbatim spec, development branch, deterministic mock, runnable UI/API complete.
- M1: live status and four-slot UI implemented; pairing API implemented. Camera, isolated Umbrel container deployment, complete phone pairing and handset/remote tests remain pending.
- M2: safe app-library imports exist. Proven profile import/semantic preservation, real slicing, preview, transforms/plate editing, history, printer upload-only and mapping/preflight remain pending.
- M3: physical controls/start state machine/idempotency and all supervised hardware tests pending. Disabled routes return explicit unsupported errors; no pretend success.
- M4: companion library uploader works. Installed-release Orca plugin, export hooks and shared confirmation remain pending.
- M5: Dockerfile, Compose and checks workflow authored, not container-exercised/published. Secure remote PWA, Android APK/share/push and full release/update/rollback validation pending.

## Concrete next steps and blockers

1. Obtain valid main-Umbrel Arcane login or a scoped Docker build/deploy route; GitHub write access for an application repository/registry and eventual draft store PR. Do not broaden credential scope unnecessarily.
2. Build/run the development image; verify a free host port and application authentication outside the Umbrel proxy. Use new owned volumes; never replace working slicers. Before exposing even authenticated uploads to multiple clients, add bounded upload admission: classification itself is serialized/bounded, but waiting large upload buffers can still accumulate memory.
3. Import the user's proven AD5X printer/filament/process profiles and establish actual nozzle/version data read-only. Run a real flat-layer engine slice with exact profile snapshots; inspect preview and compare desktop settings. Do not send a physical print.
4. Add persistent job/preflight/mapping transactions with stale revisions, per-printer locking, confirmation and START_UNKNOWN reconciliation tests before implementing printer mutation transport.
5. Schedule supervised upload-only/physical test categories with explicit user authorization; only then test real mapping, printing and controls. No unattended prints.
6. Verify a specific Orca release before packaging a genuine plugin. Test private HTTPS phone access and PWA install before any Android wrapper claims.
