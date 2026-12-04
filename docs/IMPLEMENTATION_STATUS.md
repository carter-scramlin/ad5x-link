# Implementation status — recovered slicing / client checkpoint

**Product incomplete.** This checkpoint implements real software slicing and client packages, not a hardware-qualified printing product or a deployed/released Umbrel app. `PRODUCT_SPEC.md` remains the acceptance contract.

## Implemented and exercised

- Same-origin React/TypeScript and FastAPI, with deterministic mock and real GET-only printer monitoring kept visibly distinct.
- Authenticated four-slot status with explicit physical-ID/lane conversion and unknown active-slot handling; hashed/revocable scoped tokens and approval-based pairing API.
- Immutable original-file library with bounded content inspection, structural XML budgets, archive defenses, stable hashes and SQLite persistence. Large uploads require authorization before acquiring admission/reading bodies; admission, idle timeout and overall deadline are bounded.
- Actual pinned Pancake 0.5.8 planar STL slicing: original upload → exact engine/library/profile snapshot → slice submission/poll/cancel → artifact/hash/metadata/preview. Engine submissions are not automatically retried after an ambiguous result. Snapshots install atomically without replacing an identity; corrupt existing identities fail closed.
- Real browser UI profile selection/snapshot/slice/preview flow against that engine. The toolpath view uses observed extrusion planes, tool colors and the selected plane's geometry, with explicit truncation/qualification warnings. All physical starts remain disabled.
- Persisted job intent/mapping/preflight/confirmation/idempotency plus mock-only start transactions. Cross-process printer locking/reservations and interrupted/START_UNKNOWN recovery are tested. The service is now installed in the main app; no real transport exists. Reservation reconciliation/release and a complete physical lifecycle are still missing.
- Development-signed Android APK with bundled shared UI, private-origin transport, native pairing/Keystore implementation and picker/share code. Actual build/signature checks succeed; on-device acceptance has not succeeded.
- Experimental Orca Python Script bundle with scoped pairing, status and explicit project/exported-artifact upload. Its transport and simulated-host contract tests pass; actual host loading/export has not passed.

## Latest parent-run evidence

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

Application source: `/opt/data/profiles/ada/projects/ad5x-link`, branch `feat/ad5x-link-development`. The prior checkpoint is `94353f8`; this document accompanies the independently reviewed slicing/client continuation (use `git log -1` for its exact commit). The tested URL `http://127.0.0.1:18393/` is container-local only, not a phone-accessible deployment; the test server is not supervised and may be stopped between sessions.

Private bootstrap configuration, state and actual engine evidence are under ignored `runtime/`; signing material is outside the repository. Never publish them. Client artifacts contain no server/admin secrets. Rebuild the APK after any shared-UI change and identify it by its checksum and signer, not only its reused development filename.

Store checkout: `/opt/data/profiles/ada/projects/umbrel-cloud-store`, development branch, documentation-only local commit `6c89d6b`. No installable root entry or production update was published. A development APK copy was placed in Umbrel `/Home/Downloads/` during a test attempt; that earlier copy may not match the newest rebuilt artifact.

To undo this app runtime, stop only its Uvicorn process. Preserve the complete owned data directory/volume: database, original objects, snapshots, slices and print reservations. Restore database and artifacts together. Do not delete or expire reservations automatically, downgrade a newer DB in place, or remove unrelated applications. No printer configuration rollback is required.

## Milestone status and next gates

- **M0:** implemented.
- **M1:** monitoring/pairing API implemented; authenticated isolated Umbrel deployment, camera, full phone pairing and remote handset access pending.
- **M2:** actual planar STL slicing and preview implemented; proven profile import/comparison, project/multicolor editing/qualification and printer upload-only pending.
- **M3:** local transaction foundation/mock tests implemented; real transport, complete lifecycle/reconciliation and all supervised physical acceptance pending.
- **M4:** experimental genuine Script bundle and companion exist; real host acceptance, selected sliced-plate hooks, material synchronization and shared mapping handoff pending.
- **M5:** development APK, bundle, Dockerfile/Compose and checks configuration exist; container runtime/upgrade/rollback, secure remote PWA, device acceptance, release pipeline execution and GitHub/store publication pending.

Next: build/run isolated services using a valid main-Umbrel deployment route; complete GitHub authorization when ready to publish; validate container ownership/auth/isolation/persistence; qualify proven profiles/nozzle and a real Orca/Android runtime; then schedule supervised upload-only and physical test categories. Keep reservations and ambiguous starts conservative until lifecycle reconciliation is implemented. No unattended prints and no premature production release.
