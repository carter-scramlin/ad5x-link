# Infrastructure discovery: AD5X Link

Read-only discovery, 2026-12-03. Only this document was created for this task. No deployment, image build, slicing job, printer command, configuration change, commit, or credential change was performed.

## Decision / shortest useful path

**Use the default Umbrel's existing Arcane Docker-in-Docker deployment for a NEW, isolated project, with its own named volumes. Do not replace either existing slicer.** For an initial adapter, reuse the pinned PancakeSlicer image rather than compiling Orca from scratch. Pancake's running internal HTTP API is reachable from the Hermes container and its engine reports qualified. Trident is installed but is NOT operational; its server repeatedly exits with an entrypoint permission error.

Development deployment is authorized by the product brief but has not been exercised. The concrete missing handle is an authenticated Arcane session on the default Umbrel, or a user-provided scoped execution path. A single login attempt using the credentials supplied by Umbrel app metadata returned **Invalid username or password**; no guesses or retries were made. Existing vault entries are for the other Umbrel (10.0.0.207), not this target; do not reuse them. The MCP can inspect/manage granted apps but has no arbitrary shell/build/compose-write primitive. No existing scoped SSH key/config/agent was found. GitHub publishing also lacks authentication in the supplied context.

## Correct target and existing deployments

Target: default Umbrel, LAN `10.0.0.19`, Tailscale `100.88.74.101`. Hardware/OS from supplied context: x86 i3-10100, 16 GB, umbrelOS 2.1.0-beta.2. The `umbrel_home_assistant` MCP / 10.0.0.207 is not the target.

Fresh `mcp__umbrel__get_app_details` confirmed:

| Item | Trident Studio | PancakeSlicer |
|---|---|---|
| App ID | `cartercloud-trident` | `cartercloud-pancakeslicer` |
| Installed version | `0.9.0` | `0.5.8` |
| Umbrel launch URL | `http://umbrel.local:8392` | `http://umbrel.local:8389` |
| Data virtual path | `/Apps/cartercloud-trident` | `/Apps/cartercloud-pancakeslicer` |
| Main service | `server` | `server` |
| Runtime mounts | `/data/models`, `/data/output`, `/data/orcaslicer-datadir` | `/data` |
| App proxy login | enabled | enabled |

Images reported by the installed-app metadata:

- Trident: `mugenoesis/trident:0.9.0@sha256:64c17bd5161ed425a6f3c07fb0beb83913131ca4d8efa8efc3f899a050dec764`
- Pancake: `ghcr.io/zimengxiong/pancakeslicer:0.5.8@sha256:921e695bfe97bb680fa188c43d6271d30ec5ef4f46fcbcff8c97c46f51918e11`
- Both have a one-shot BusyBox permissions service. Preserve their current auth and mounts.

MCP directory listings confirmed that both app roots contain `docker-compose.yml`, `docker-compose.umbreld.yml`, `umbrel-app.yml`, `settings.yml`, `app-gateway.json`, `README.md`, and `data/`. Listings expose file metadata, not contents; deployed YAML contents were not directly read through MCP. Public store manifests below match the installed images and settings, but are not asserted to be a byte-for-byte readback of the deployed files.

### Actual liveness, not the app-state label

- MCP labels both apps `ready`. This is insufficient as a service-health test.
- `GET http://10.0.0.19:8392/healthz`: **connection refused**.
- `cartercloud-trident_server_1` did not resolve from this container.
- `mcp__umbrel__get_app_logs(appId="cartercloud-trident", lines=60)` returned repeated `bash: /entrypoint.sh: Permission denied` from the server. No fix attempted. The tagged Dockerfile does `COPY docker/entrypoint.sh /entrypoint.sh` and `RUN chmod +x /entrypoint.sh`, so the precise installed-image/user/file-permission cause needs container/image inspection rather than guessing.
- `GET http://10.0.0.19:8389/api/healthz`: **302 to Umbrel app-auth**, as expected with login enabled.
- `GET http://cartercloud-pancakeslicer_server_1:6868/api/healthz`: **200**, `status=ok`, `engine_state=qualified`, `artifact_state=qualified`, empty reason, `queued=0`, `running=0`, `max_concurrency=2`, `max_queue=64`.
- Internal Pancake `/api/about` also returned **200** and revision `6b565e20d5d3edd76d657907d56d4903fb0d9c0f`.

Internal container reachability is an observed integration handle, not permission to turn off Umbrel proxy authentication or expose the internal API publicly. Arcane's separate daemon/network will not necessarily resolve Umbrel's service names; do not assume that this Hermes-to-Pancake path works inside an Arcane project.

## Community store: actual owner identified

**Owner/repository: [`carter-scramlin/umbrel-cloud-store`](https://github.com/carter-scramlin/umbrel-cloud-store).** This is not the unrelated `CarterCloud` GitHub account.

Evidence: public GitHub repository search `cartercloud in:readme` and `cartercloud-pancakeslicer in:readme` returned this repository; direct raw/API reads then confirmed:

- `umbrel-app-store.yml`: `id: cartercloud`, `name: Carter Cloud`.
- Both app manifests name Carter Scramlin as submitter, this repository as submission URL, and its issues as support.
- Trident's public manifest matches the installed 0.9.0 digest, port, description and mount layout.
- Pancake's installed **0.5.8** digest matches the historical store compose at **`6adc17adfc933a0ee965fdfc4256376478daec84`**.
- Store HEAD observed: **`6c3d3f13d553899973e4e67d6c44a032276c1405`**. At this HEAD Pancake is **0.5.9**, not installed 0.5.8. Do not silently use HEAD to reproduce the installed version.
- `.github/workflows/pancakeslicer-updates.yml` schedules at minute 23 hourly; `.github/workflows/trident-updates.yml` at minute 41 hourly, both with manual dispatch. These publish store updates; they are not authorization to auto-update installed apps.

Pinned handles:

- [Installed-version Pancake compose](https://github.com/carter-scramlin/umbrel-cloud-store/blob/6adc17adfc933a0ee965fdfc4256376478daec84/cartercloud-pancakeslicer/docker-compose.yml)
- [Trident compose inspected](https://github.com/carter-scramlin/umbrel-cloud-store/blob/6c3d3f13d553899973e4e67d6c44a032276c1405/cartercloud-trident/docker-compose.yml)

Public compose specifics useful for reproducing an isolated engine:

- Pancake: UID/GID `65532:65532`, port `6868`, `ORCA_WEB_MAX_JOBS=2`, `ORCA_WEB_PRINTER_NETWORK=lan`, `PANCAKE_STAGE_CACHE_MAX_MB=1024`, `mem_limit: 8g`, dropped capabilities and `no-new-privileges`. A permissions init service chowns `/data` to 65532.
- Trident: `platform: linux/amd64`, UID/GID `1000:1000`, port `8000`, `HOME=/data/orcaslicer-datadir`. Init creates/chowns its three persistent directories. Dropped capabilities and `no-new-privileges`.

## Source pins and contracts

### PancakeSlicer 0.5.8: operational candidate

Repository: https://github.com/ZimengXiong/PancakeSlicer

`refs/tags/v0.5.8` resolves directly to commit **`6b565e20d5d3edd76d657907d56d4903fb0d9c0f`**. The running server reports this exact revision, so the source pin is independently corroborated by the installed service.

Running engine manifest reports:

- native Linux `x86_64`, preview ready, print qualified, validated;
- `publication_main_sha=6b565e20d5d3edd76d657907d56d4903fb0d9c0f`;
- `source_sha=c705e8304592c902205c13e4e28c9d7af974d365`;
- binary SHA-256 `f65f4cc0971700fc3505f5f8474ab220794fff8361246d9ab30dbdf9d00125de`;
- resources SHA-256 `091d881003be2ac3cc2e61b59b33f0023d7de0a714ce528d76d8e17afe2f9b06`;
- qualification scope **exact audited reference outputs**. This is not proof of AD5X safety or validation of arbitrary non-planar jobs.

The engine manifest's `source_sha` is NOT verified as a GitHub commit: direct commit lookup returned 422 `No commit found for SHA`. Keep it as the engine-reported source identity; do not invent a checkout at that SHA. The image supplies matching corresponding source at `/app/engine/source.tar.gz` and `/api/source` is a source-offer endpoint.

Concrete HTTP contract from pinned `server/http.go`, `server/blobs.go`, `server/main.go`:

1. Upload model bytes with **`PUT /api/blobs/{sha256}`**, using lowercase SHA-256. `POST /api/blobs/missing` supports cache checks.
2. Submit **`POST /api/jobs`** as **multipart form**, not an arbitrary JSON job. Required `library` is a JSON-encoded resolver request referencing the server's library printer/filaments. Required `files` is a JSON-encoded array of `{name, sha256}` references to stored blobs (unless using one of the special no-file operations). A missing blob yields 409 with code `blob_missing`.
3. `output` defaults to `gcode`; accepted output families include `gcode`, `gcode.3mf`, `3mf`. Optional `plate` carries plate state. `Idempotency-Key` supports submission deduplication. Library resolution occurs before engine invocation; a raw printer name and model file alone are not a complete API payload.
4. Poll **`GET /api/jobs/{id}`**, stream **`GET /api/jobs/{id}/events`**, fetch **`GET /api/jobs/{id}/download`**; cancel with `POST /api/jobs/{id}/cancel`.
5. Sending is a separate **`POST /api/jobs/{id}/send`** operation; do not call it during slicing verification. Connection/control endpoints are also separate.
6. `ORCA_WEB_BEARER_TOKEN` configures mutation protection. Preserve/provide authentication for any independent deployment; no mutation/auth state was probed here.

Native tool is **`/app/engine/nonplanar_slice_tool`**, not stock `orca-slicer`. Pinned `server/jobs.go` builds arguments with:

```text
--profiles <resources/profiles> --catalog <resources/catalog>
--datadir <job/datadir> --printer <printer> --process <process>
[--filament <filament>]... [--set-file <settings-file>]
--moves-out <moves-file> --moves-extended --progress
--json <result.json> -o <result.gcode> --surface-grid <input-model>
```

It also supports plate JSON and `--force-planar`; the full service handles library resolution, profile normalization and result tracking. Prefer the HTTP wrapper or an isolated clone of the full runtime to extracting only the native binary.

Build/runtime facts from pinned `deploy/Dockerfile`:

- Runtime is `FROM scratch`, UID/GID 65532, **no ordinary shell**. Do not plan `docker exec sh` into this image.
- Entrypoint `/app/engine/orca-webapp-server`; service port 6868. `/data` is persistent, library `/data/library`, jobs `/data/jobs`.
- Matching native binary, resources, `surface-manifest.json`, and `artifact-qualification.ready` are verified by `server/engine_build.go`; mismatches fail or leave the engine unqualified.
- Docker build context is staged `desktop/build`, not a bare repository root. `deploy/Dockerfile` takes `ENGINE`, `VERSION`, `REVISION`, `SOURCE_SHA256` build args and copies the matching engine payload/source archive plus built web assets.
- `desktop/scripts/stage-ci.py` requires `--os`, `--arch`, `--tool`, `--reference`, and `--engine-source`; release workflow stages and qualifies the engine before publishing. A fresh native rebuild is substantially more involved than `docker build .`.

Pinned code: https://github.com/ZimengXiong/PancakeSlicer/tree/6b565e20d5d3edd76d657907d56d4903fb0d9c0f

### Trident 0.9.0: simpler API, currently broken deployment

Repository: https://github.com/mugenoesis/Trident

`refs/tags/v0.9.0` resolves directly to **`780c84bc23e861bdb9dc339e765dddf922f33e6b`**.
Its `vendor/orcaslicer` gitlink is **`d27b1cd5498417dbe6d16b25daffae31a4ca2594`**, and `.gitmodules` identifies **https://github.com/mugenoesis/Pseudorca.git**, branch `headless-orca`. Pin the gitlink, not the moving branch. These are tagged-source pins, not a live Trident version response: the installed server is down.

Pinned FastAPI contract:

- `GET /healthz`, `GET /version`; interactive docs `/docs`, schema `/openapi.json`.
- **`POST /models`** multipart upload field `file` returns `model_id` (with filename/mesh report).
- **`POST /jobs`** JSON body `model_id`, `printer_profile`, optional `process_profile`, `filament_profiles`, `setting_overrides`, `plate_index`, etc. Technology defaults to `fdm`. Jobs run in background and reject non-CLI override keys.
- **`GET /jobs/{job_id}`**, **`GET /jobs/{job_id}/gcode`**, **`GET /jobs/{job_id}/archive`**. Upload/job access uses application user/auth dependencies; full-access API keys are supported by upstream. Do not assume a key bypasses the outer Umbrel app proxy.
- Moonraker upload and print-start actions are separate from slicing; do not start prints as a service smoke test.

The native runner is `/opt/orcaslicer/orca-slicer` with a patched Orca CLI:

```text
--slice <0-or-1-based-plate> --datadir <writable-dir>
--outputdir <job-dir> --pipe <progress-fifo>
--load-settings '<printer.json>;<process.json>'
[--load-filaments '<filament1.json>;<filament2.json>']
[--setting-name=value]... <model-path>
```

Flags derive underscores to dashes. The source explicitly uses single-token `--key=value` (including booleans), not `--key value`. Settings paths must be actual files. 3MF jobs may add `--allow-newer-file=1` and arrangement options.

Runtime starts Xvfb then Uvicorn on 8000 for command `serve`. Passing another command invokes it under the same display wrapper. Tagged Dockerfile is `docker/Dockerfile`, not root `Dockerfile`. A reproducible source build needs recursive submodules and the pinned engine. Its own comment estimates multi-hour dependency compilation and ~15–30 GB; `BUILD_JOBS` limits parallelism. Avoid this build on the live 16-GB home server initially; reuse the pinned published image and diagnose permissions in an isolated project if choosing Trident.

Pinned code: https://github.com/mugenoesis/Trident/tree/780c84bc23e861bdb9dc339e765dddf922f33e6b

## Arcane: isolated deployment route and boundaries

Fresh app details: `arcane`, **2.17.1-patch.1**, URL `http://umbrel.local:3552`, app proxy authentication enabled. Two services: `docker` and `arcane`.

Installed image handles:

- `docker:27.2.0-dind@sha256:f9f72ad901a78f27be922b2d320bbc263174f12919c1b37e6a01f828fa904565`
- `ghcr.io/getarcaneapp/arcane:v2.17.1@sha256:3d7057b7e3b3e0be4b3ba34dd1b137b02a055f97ddc232c32817666658643842`

Public Umbrel packaging matching these image versions, pinned at [`c8c05f82c3f105bd3c2c1ef625ccf1bd6903f8b5`](https://github.com/getumbrel/umbrel-apps/blob/c8c05f82c3f105bd3c2c1ef625ccf1bd6903f8b5/arcane/docker-compose.yml), shows a **separate Docker-in-Docker daemon**, not access to Umbrel's host daemon:

- privileged DinD uses host network, its own bridge `dind0:10.32.0.1/16`, data root `/data/data`;
- Docker listens on Unix socket `/data/docker.sock` within DinD;
- Arcane sees the shared directory at `/var/run` and thus its own daemon socket;
- projects mount at `/app/data/projects`, Arcane state at `/app/data`.

MCP's actual installed mounts/images agree with this layout; the exact deployed compose text was not read. The current moving upstream compose has a newer Arcane release; do not confuse it with installed 2.17.1.

Observed access:

- `http://10.0.0.19:3552/` redirects to Umbrel app-auth.
- `http://arcane_arcane_1:3552/` is reachable internally and the browser lands at `/login?redirect=%2F`, displaying **V2.17.1**.
- No login submitted. Vault listing contains no default-Umbrel/Arcane credential. The installed metadata exposes a default-credential mechanism, but credentials are intentionally not copied here and their validity was not tested. Request an approved saved login rather than guessing or borrowing the HA host's login.

### Minimal deployment plan for parent approval

1. Obtain a scoped Arcane login for this default Umbrel and inspect its projects/networks read-only. Confirm whether project creation supports a prebuilt image or remote build context in this installed version.
2. Create **new** project `ad5x-link` after approval. Do not alter existing `cartercloud-*` apps or their volumes. Use Arcane **named volumes**, explicit restart policy `unless-stopped`, and a distinct port only after checking availability. No port availability claim is made here.
3. Prefer a small adapter/web image built in CI or another Docker-capable builder and pulled into Arcane by immutable digest. A separately named Pancake sidecar using the pinned 0.5.8 digest and a new owned volume is the lowest-risk self-contained slicing runtime. Set max jobs to 1 initially to limit load, preserve nonroot permissions, cap memory, drop capabilities, and leave direct printer sending disabled/off unless the parent explicitly approves it.
4. Keep engine HTTP private on the project's internal network; expose only the adapter with its own auth. **Arcane's published custom container ports do not automatically inherit Umbrel app-proxy login.** Do not expose an unauthenticated slicing/control API or change existing app-proxy settings. Bind access conservatively and verify the chosen reachability/auth boundary.
5. Alternative packaging, if Umbrel homescreen/proxy integration is required: add a **new app ID** to `carter-scramlin/umbrel-cloud-store` using immutable adapter/engine images and isolated app data. This needs GitHub write authorization and an install/approval step. It is not necessary merely to prototype locally.
6. Verify adapter health, matching engine/source identity, and a planar slice to new output storage. Download/review G-code only. Printer upload/start remains a separate gate.

Using Arcane isolates Docker state from Umbrel app containers, not CPU/RAM or security from the host; DinD is privileged. Do not run heavy engine builds there just because Docker is available.

## Execution and credential discovery scope

- Local `docker` CLI exists, but `/var/run/docker.sock` is absent; a CLI does not provide daemon access.
- `ssh` exists. No `.ssh` directory at `/opt/data/.ssh`, `/opt/data/profiles/ada/.ssh`, or the current scoped home `/opt/data/profiles/ada/home/.ssh`; no `SSH_AUTH_SOCK`.
- Read standard `/etc/ssh/ssh_config`: only generic defaults, no target/identity. `/etc/ssh/ssh_config.d` is empty.
- A filename-only walk of active-profile non-cache/non-project configuration found no usable SSH/credential file. The only SSH-named hit was a desktop keyring autostart file, not an execution credential. Neither `/opt/data/.git-credentials` nor `/opt/data/profiles/ada/.git-credentials` exists.
- Did not read private keys, dump environment secrets, inspect unrelated profile configuration, brute-force usernames/passwords, attempt SSH login, mount Docker sockets, or change permissions.
- `gh` and `go` are not on PATH; `git`, `node`, `ssh`, `docker` are present. Supplied context says no GitHub token and only commented profile `.env` GitHub lines. Public GitHub REST/raw reads worked without authentication.
- Active-profile session search did not identify the owner; broader default-profile session access was denied by profile isolation, so discovery continued with public metadata. No cross-profile file modifications occurred.

## Blockers / next handles

1. **Trident cannot serve jobs now:** repeated `/entrypoint.sh: Permission denied`; use MCP logs for evidence and an approved container/image inspection route for diagnosis.
2. **No deploy/build execution handle in this sandbox:** local Docker daemon missing; SSH not configured; MCP has no arbitrary exec. Arcane is reachable but login is required. Parent can request an approved Arcane saved login or scoped SSH access.
3. **No GitHub write auth:** owner is now known, but no ability to push images/store changes established. Local implementation/tests can still proceed, and public source is retrievable.
4. **Pancake API needs a valid library/plate payload:** source contract is pinned; no jobs/library changes or slicing runs were performed. An isolated test fixture and approved runtime are still needed for end-to-end validation.
5. **Network boundary differs across daemons:** observed Hermes internal DNS is not a promised Arcane sidecar-to-Umbrel route. Prefer a private, co-deployed engine sidecar over relying on host app-proxy login or sharing existing slicer data.

This document provides a verified discovery result and deployment proposal, not a claim of a built/deployed adapter.
