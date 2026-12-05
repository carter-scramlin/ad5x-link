# Implementation status — Discover / Prepare redesign

**Product incomplete; isolated Umbrel preview deployed.** Real discovery, software slicing and browser preview work on the installed development preview. This is not a hardware-qualified printing product. `PRODUCT_SPEC.md` remains the acceptance contract.

## Installed Umbrel preview

- `cartercloud-ad5x-link-preview` version `0.1.0-dev.3` is ready at `http://10.0.0.19:8394` / `http://umbrel.local:8394`, with its own icon, port and persistent data. Original beta, existing Pancake and printer configuration are preserved.
- Deployed runtime source `40c5a9afdd36b63c99bf416feda754f9d4a5a595` passed Checks and actual container build/auth/storage/restart/recreation gates before publication. Public digest and installed image readback match. See `UMBREL_PREVIEW.md` for exact provenance and run links.
- Pinned Pancake 0.5.8 remains supported; independently verified 0.5.11 adds its exact complete identity and typed JSON contract. Parent actual-engine integration: **2 passed**; full Python: **530 passed, 2 skipped, 36 subtests**. Latest web checkpoint: **160 passed**, build and four responsive widths passed.
- Actual installed browser workflow completed real Printables search/import, profiles/settings, software slicing, real toolpath preview and artifact download. Selected 37% infill, four walls and supports off matched the generated footer. Downloaded artifact: **3,581,639 bytes**. Authentication, model provenance and completed artifact/hash survived a preview-only restart. See `evidence/native-umbrel-workflow.json`.
- Browser automation used the installed private-network server. Public Umbrel login redirects were separately verified; no proxy authentication was disabled and no credentials are published.
- Physical-printer eligibility remains false; zero physical printer mutations. Remote handset access, native Android/Orca qualification and supervised hardware acceptance remain separate gates.

## Discover / Prepare redesign checkpoint

- New light-first, responsive Discover → Prepare → Library → Printer workspace, with dark mode and phone bottom navigation. No fabricated catalog, telemetry or toolpaths.
- Real anonymous Printables and MakerWorld model search with source, author, license and original thumbnails. Printables file selection/import is integrated. MakerWorld search works, but downloads require its own browser/login workflow; no vendor credentials are collected.
- Provider original bytes go through the bounded immutable library writer and classifier. Source provenance is stored separately and survives application recreation. Fixed destination allowlists, pinned public DNS addresses, no redirects/bearer forwarding, streaming deadlines/limits and concurrency/rate admission are tested. See `MODEL_SOURCES.md`.
- Prepare retains in-app printer/process/filament selection, nozzle and layer height. Infill percentage, wall loops and supports are now actual per-job Pancake overrides, not cosmetic controls or global library mutations. Slice model captures an immutable settings snapshot automatically; changes invalidate the snapshot.
- Parent-run real browser workflow imported Printables model 3161 / file 49068 (`3dbenchy.stl`), sliced on the existing Umbrel Pancake service with 37% infill, 4 walls and supports off, displayed actual extrusion paths and verified the downloaded G-code hash and settings footer. Evidence and actual screenshots: `docs/evidence/redesign-live-workflow.json`, `redesign-discover-*.png`, `redesign-preview-*.png`.
- Parent-run checks: **302 Python tests passed, 2 opt-in skipped, 29 subtests passed; 159 web tests passed; TypeScript/Vite build passed; 4 Playwright responsive tests passed** at 360/390/430/1440px. Playwright layout tests use explicitly marked fixtures; the opt-in real workflow uses actual public providers and actual Umbrel slicing.
- Review regression fixes: changing settings or refreshing profiles clears prior results/downloads; immediate failed/cancelled submissions recover the workspace; malformed project/readback records fail with recoverable errors; oversized provider IDs are rejected and file IDs deduplicated.
- A concurrent Python/browser verification run hit the pre-existing worker test's child-start timing assertion (descendant did not start before the short timeout). Serial reruns passed all 14 worker tests and the full 302-test Python suite; no worker implementation/test changes were made. Browser tooling also emitted Node's `module.register()` deprecation warning.
- The newly redesigned web assets have **not** been rebundled into the previous Android APK. Older downloadable APK/source bundles are the previous checkpoint, not this redesign.
- No physical printer upload/start/control. The isolated development preview is now published and installed; this does not promote the original beta or qualify physical printing. The historical local test server remains container-only; use the installed Umbrel URL above.

The sections below preserve the previous client's verification history and remaining acceptance boundaries; older hashes/counts describe that earlier checkpoint.

## Implemented and exercised

- Same-origin React/TypeScript and FastAPI, with deterministic mock and real GET-only printer monitoring kept visibly distinct.
- Authenticated four-slot status with explicit physical-ID/lane conversion and unknown active-slot handling; hashed/revocable scoped tokens and approval-based pairing API.
- Immutable original-file library with bounded content inspection, structural XML budgets, archive defenses, stable hashes and SQLite persistence. Large uploads require authorization before acquiring admission/reading bodies; admission, idle timeout and overall deadline are bounded.
- Actual pinned Pancake 0.5.8 planar STL slicing: original upload → exact engine/library/profile snapshot → slice submission/poll/cancel → artifact/hash/metadata/preview. Engine submissions are not automatically retried after an ambiguous result. Snapshots install atomically without replacing an identity; corrupt existing identities fail closed.
- Real browser UI profile selection/snapshot/slice/preview flow against that engine. The toolpath view uses observed extrusion planes, tool colors and the selected plane's geometry, with explicit truncation/qualification warnings. All physical starts remain disabled.
- Persisted job intent/mapping/preflight/confirmation/idempotency plus mock-only start transactions. Cross-process printer locking/reservations and interrupted/START_UNKNOWN recovery are tested. The service is now installed in the main app; no real transport exists. Reservation reconciliation/release and a complete physical lifecycle are still missing.
- Development-signed Android APK with bundled shared UI, private-origin transport, native pairing/Keystore implementation and picker/share code. Actual build/signature checks succeed; on-device acceptance has not succeeded.
- Experimental Orca Python Script bundle with scoped pairing, status and explicit project/exported-artifact upload. Its transport and simulated-host contract tests pass; actual host loading/export has not passed.

## Historical pre-redesign evidence

| Check | Observed result |
|---|---|
| `.venv/bin/python -m pytest -q` | **227 passed, 1 opt-in skipped, 29 subtests passed** |
| `npm test` in apps/web | **97 passed**, including 67 direct malformed-input/boundary cases |
| `npm run build` in apps/web | TypeScript/Vite production build succeeded |
| `node --test tests/android/bridge.test.mjs` | **6 passed** |
| Opt-in actual engine test | **1 passed**; real G-code 54,742 bytes, 259 extrusion segments, physical eligibility false |
| Real engine artifact SHA-256 | `ab0761b95feffe11a3b9bd4279d050de281ff647037eb64bc67e6b38efeddc99` |
| Running main-app HTTP slice smoke | Previously passed against the real engine, with original/snapshot/artifact hash verification |
| Real browser software-slice workflow | Previously completed; actual evidence under `docs/evidence/` |
| API process restart/library persistence | Previously passed; not a container/host reboot or rollback test |
| Android app + instrumentation build | Succeeded; v2/v3 APK signatures verified with the same development certificate |
| Current APK SHA-256 | `58fac3f8bf03adb1b396efbb0df10a929414a674f21bf8aa11adcbe4713cd7e9` |
| Android package / SDK declaration | `link.ad5x.android`, launcher `link.ad5x.MainActivity`, min 26 / target 35; not a tested minimum handset version |
| Orca bundle build | Succeeded; `ad5x-link-orca-0.1.0.dev0.zip` |
| Orca bundle SHA-256 | `d2680b6d40263ded1baa2f39475f48eb37cbb251552eec2a8601eff7b3f4db2d` |
| Compose official schema / isolation assertions | Passed; no published engine port, internal engine-only network, one engine job |
| Application container build/run | Blocked: no Docker daemon socket; image not built here |
| GitHub CI / release / registry / store PR | Not run or published: authorization incomplete; device codes expired |

Independent backend and client re-reviews approved the recovered fixes within this development scope. Reviewers reran the targeted backend, Android/plugin, bridge and web suites. These approvals do not qualify deployment, Android-device/Orca-host behavior, immutable effective-profile execution or physical printing; all real slice eligibility remains false.

## Hardware, Android and Orca acceptance boundaries

- No printer POST, macro, heat, motion, filament load/unload, upload or print start was performed. Existing slicers and OctoApp/OctoEverywhere configurations were not modified.
- Every actual slice remains `physical_printer_eligible: false`. AD5X-named engine profiles are not proven desktop/ZMod profiles; actual nozzle and compatible start/end/purge/material behavior are unqualified.
- STL is the verified slicing input. Project 3MF is preserved, but server slicing rejects it rather than silently losing settings/object assignments. Plate editing, transforms, multicolor project qualification and full print history remain incomplete.
- Mock starts are explicitly simulated. Current job preflight is not a nozzle/material/temperature/collision/start-code safety analyzer. Physical control scopes, real mapping/upload contracts and supervised hardware tests are prerequisites, not optional release polish.
- Software Android emulator booted but package service became unstable; APK install failed before launch. Existing Umbrel Android VM was also tried, but no successful APK install/launch/pair/import evidence was obtained. Keystore, picker/share and notifications must not be represented as handset-tested. See `ANDROID.md`.
- Official Orca 2.5.3 CLI was identified. Its isolated GUI failed at a missing hard-coded WebKit child path before plugin acceptance. No minimum supported plugin host version is established. See `ORCA_COMPATIBILITY.md`.

## Runtime, repositories and rollback

Application source: `/opt/data/profiles/ada/projects/ad5x-link`, branch `feat/discover-prepare-redesign`, based on checkpoint `feb3bdb`. Use `UMBREL_PREVIEW.md` for the deployed runtime commit/digest; later documentation commits are not new installed images. The historical URL `http://127.0.0.1:18393/` is container-local only and may be stopped; use the installed Umbrel URL above.

Private bootstrap configuration, state and actual engine evidence are under ignored `runtime/`; signing material is outside the repository. Never publish them. Client artifacts contain no server/admin secrets. Rebuild the APK after any shared-UI change and identify it by its checksum and signer, not only its reused development filename.

Store checkout: `/opt/data/profiles/ada/projects/umbrel-cloud-store`. Isolated preview packaging was published through merged PRs 2 and 3; original `cartercloud-ad5x-link` and `.github` tracked bytes are unchanged from the fetched baseline. A development APK copy was placed in Umbrel `/Home/Downloads/` during a historical test; it does not contain the redesigned browser assets.

To stop the deployed preview, stop only `cartercloud-ad5x-link-preview` through Umbrel; stopping a historical Uvicorn sandbox does not stop the installed app. Preserve the complete owned data directory/volume: database, original objects, snapshots, slices and print reservations. Restore database and artifacts together. Native downgrade/rollback has not been qualified. Do not delete reservations automatically, downgrade a newer DB in place, or remove unrelated applications. No printer configuration rollback is required.

## Milestone status and next gates

- **M0:** implemented.
- **M1:** monitoring/pairing API and authenticated isolated Umbrel preview implemented; camera, full phone pairing and remote handset access pending.
- **M2:** actual planar STL slicing and preview implemented; proven profile import/comparison, project/multicolor editing/qualification and printer upload-only pending.
- **M3:** local transaction foundation/mock tests implemented; real transport, complete lifecycle/reconciliation and all supervised physical acceptance pending.
- **M4:** experimental genuine Script bundle and companion exist; real host acceptance, selected sliced-plate hooks, material synchronization and shared mapping handoff pending.
- **M5:** development APK/bundle and actual CI-built/digest-pinned isolated Umbrel preview published/installed; container auth/storage/restart/recreation and native preview update verified. Native rollback, secure remote PWA, device acceptance and hardware-qualified release remain pending.

Next: verify the user's remote handset route, qualify proven profiles/nozzle and a real Orca/Android runtime, then schedule separately authorized supervised upload-only and physical test categories. Keep reservations and ambiguous starts conservative until lifecycle reconciliation is implemented. No unattended prints or claims of hardware qualification.
