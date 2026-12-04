# AD5X Link — development build

React/TypeScript + FastAPI app for **live read-only AD5X monitoring, original-file storage, and server-side planar STL slicing with real G-code preview**. Includes a development-signed Android wrapper and experimental Orca Script plugin. **This is not the completed or hardware-qualified product in `docs/PRODUCT_SPEC.md`. Physical printer upload/start/control remain disabled.**

## Run locally

From repository root:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r services/api/requirements.txt
npm --prefix apps/web ci
npm --prefix apps/web run build
# Set AD5X_ADMIN_TOKEN privately to a strong random bootstrap secret.
# Never put it in source, build variables, command arguments or screenshots.
export AD5X_MODE=mock
export AD5X_DATA_DIR="$PWD/runtime/data"
.venv/bin/uvicorn deploy.server:create_server --factory --host 127.0.0.1 --port 18393 --no-access-log
```

For real GET-only monitoring, use `AD5X_MODE=live` and set the operator-controlled `AD5X_PRINTER_URL` to the verified Moonraker origin. No client-selected proxy destinations are accepted. All monitoring/library requests require application bearer authentication, including access paths outside an Umbrel proxy. The web token is kept in tab session storage.

For real software slicing, configure `AD5X_PANCAKE_URL` and, when required, `AD5X_PANCAKE_TOKEN` for a qualified private engine. Without it, slicing fails closed. The UI loads actual profile choices, captures immutable engine/profile snapshots, slices an original STL, polls/cancels software work, renders observed G0/G1 extrusion planes and downloads the unqualified artifact. **Engine slot IDs are not physical IFS slots. Engine profiles are not proven desktop/ZMod profiles.** Project 3MF is preserved in the library but not sliced rather than silently discarding its assignments/settings. See `docs/SLICING.md`.

The tested local URL is `http://127.0.0.1:18393/` **inside the Murmur container only**. It is not a published Umbrel/phone endpoint or a supervised deployment. Starting this process does not expose a host port.

## Job intent and safety

`/api/v1/jobs` persists slice provenance, tool mappings, preflight, expiring confirmation, idempotency and interrupted/ambiguous transaction states. Mock starts are explicitly simulated. Live upload/start is refused even if a client or injected factory claims eligibility. Current slices are all physically ineligible. There is no automatic queue, unsafe reservation expiry, physical lifecycle reconciler or real pause/resume/cancel. See `docs/JOBS.md` for exact API/state semantics and remaining gaps.

Pairing approval and hashed/revocable scoped-token APIs are documented in `packages/contracts/API.md`. Complete browser-admin pairing management is pending. Do not use administrator/control credentials in an Android or plugin client.

## Checks

```sh
.venv/bin/python -m pytest -q
npm --prefix apps/web test
npm --prefix apps/web run build
node --test tests/android/bridge.test.mjs
```

`tests/slicing/test_real_slice.py` is opt-in: setting `AD5X_TEST_PANCAKE_URL` explicitly authorizes an isolated new software slice, **not a printer send**. Actual engine verification produced 54,742 bytes of G-code and 259 bounded preview segments. `tests/integration/http_slice_smoke.py` exercises the running main app through HTTP using the private local runtime configuration. Profile/hardware safety is not inferred from either test.

## APK and Orca plugin

```sh
# Provision a JDK and Android SDK; JAVA_HOME and ANDROID_HOME override local defaults.
.venv/bin/python apps/android/build.py --with-tests
.venv/bin/python integrations/orca-plugin/build_bundle.py
```

The Android app bundles this React UI and uses a native origin-confined transport and Keystore token vault. Its signature/build/desktop contract checks pass; actual Android installation, launch, pairing and picker/share flows remain unverified because the available runtime attempts were blocked. It is **development-signed**, not a production-key or Play Store release. No background-notification or QR-scanner claim is made. Preserve the private signing material outside the repository to retain upgrade continuity. See `docs/ANDROID.md`.

The Orca package uses documented Python Script capability hooks for explicit export/upload and pairing. Transport/contract tests pass; real host loading/export acceptance is still pending. Do not replace a working Orca installation to test it. The explicit-export companion remains available. See `docs/ORCA_COMPATIBILITY.md` and `integrations/orca-plugin/README.md`.

## Containers, deployment and recovery

`Dockerfile` serves UI/API from one nonroot process. `deploy/compose.dev.yml` defines separate owned app/engine volumes and a pinned 0.5.8 engine on an internal-only network, with no published engine port. The app binds host loopback by default; a separate private engine token is required. Its resource limits are development bounds, not a qualified large-model capacity claim. Fresh engine-library initialization/profile transfer is not tested.

Compose schema validation passed. **The application image has not been built/run here:** no Docker daemon is accessible, and the supplied Arcane logins were rejected. No GitHub authorization was completed; device codes expired. No repository push, registry image, GitHub release, production store update or draft PR exists. CI configuration is authored but has not run remotely.

Before deployment, obtain a valid main-Umbrel Arcane/scoped execution route, verify a free port, build/run isolated services and test authentication, engine token enforcement, volume ownership, isolation and persistence. Do not replace existing slicers, mount their writable data, publish Moonraker, or assume custom Arcane ports inherit Umbrel authentication.

Backup/restore: stop only this application and preserve the entire database/object/snapshot/slice directory or owned volume. Restore DB and artifacts together. Existing schema v1 is retained; job intent creates owned tables without changing user_version. Newer schemas fail readiness and job routes safely. Do not downgrade a newer database in place or remove named volumes as an uninstall shortcut. Stop only the development Uvicorn process to undo this local runtime; no printer configuration was touched.

See `docs/IMPLEMENTATION_STATUS.md`, `docs/DISCOVERY.md`, and `docs/CAPABILITY_MATRIX.md` for milestone evidence and outstanding acceptance gates.
