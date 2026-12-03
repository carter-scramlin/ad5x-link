# AD5X Link — Codex development brief
Prepared December 3, 2026. Working product name; rename if an existing project already provides a suitable identity.

## 1. Direct instruction to Codex: begin implementation
You are implementing this project, not merely proposing it. You have my authorization to inspect my Umbrel, relevant GitHub repositories, existing community app store, printer integrations, and available development tools. Identify the actual repositories and deployment conventions from the environment. Do not guess my GitHub username, repository names, IP addresses, credentials, printer nozzle, or installed software versions.

Start development immediately after a short read-only discovery. Make reasonable engineering decisions without repeatedly asking me to choose frameworks or approve routine reversible work. Create a development branch, implement runnable code, build containers, run relevant checks, and deploy an isolated development instance on Umbrel when accessible. Preserve existing working applications and printer configuration. Prepare and validate the community-store changes on a branch and open a draft PR when supported. Do not merge or publish a production store update as part of initial development.

This brief is the requested scope and acceptance contract. Record it as docs/PRODUCT_SPEC.md and track progress in docs/IMPLEMENTATION_STATUS.md. Do not spend the entire session writing more plans. The first working deliverable must connect to a mock printer and, when access exists, show read-only status from my real printer.

If access to one external system fails, continue independent implementation using mocks. Report the precise blocker and the work completed. Never label simulations as real printer verification.

## 2. User and outcome
I have a Flashforge Adventurer AD5X running ZMod with its four-slot IFS. I use Android and want the simplest possible Bambu-style experience, including remote slicing, upload, filament mapping, printer control, and monitoring. I already use OctoApp and OctoEverywhere; preserve their usefulness. My Umbrel server should perform slicing and run the integration service. My GitHub community app store should offer the server application and normal Umbrel update notifications.

Desired phone flow:
Import a model → choose a few settings → Slice → inspect preview and four-slot mapping → Print → monitor.

Desired desktop flow:
Use Orca normally → send through AD5X Link → confirm mapping in Orca when supported, or use the shared mobile/web confirmation screen → monitor the same job on the phone.

No mandatory paid cloud, new vendor account, port forwarding, or recurring subscription. Network access from outside home must be supported through an already-working private access method when possible.

The comparison to Bambu describes ease of use. It does not authorize claims of Bambu affiliation, copying proprietary components, or claims that arbitrary MakerWorld profiles work unchanged.

## 3. Discovery: bounded and actionable
Read applicable AGENTS.md files and relevant repository instructions before edits. Inspect:
- Existing community-store structure, app IDs, metadata schema, images, ports, app proxy, authentication, data mounts, and release workflows.
- Existing Trident/Pancake/OctoEverywhere deployments; reuse working pieces when appropriate.
- Umbrel OS version, CPU architecture, free memory/storage, occupied ports, container tooling and network reachability.
- Printer model, ZMod/component versions, Moonraker API/authentication, state, available objects/macros, AFC compatibility objects, native screen mode, and camera endpoints.
- Installed Orca version if accessible, plugin API actually present in that build, sample plugins, and the current official API.
- Existing proven printer, filament, process profiles and installed purge-related extensions.

Only read the minimum configuration needed; redact secrets from outputs. Use read-only requests during discovery. Do not restart Klipper, change display mode, update firmware, or run macros to discover capabilities.

Write docs/DISCOVERY.md with facts, versions, chosen design, missing access, and links to source commits. Then implement. If discovery cannot reach the hardware, use capability fixtures and continue.

## 4. Product structure and technology
Default architecture:
1. React + TypeScript responsive installable PWA.
2. Python FastAPI integration API, matching the Python Orca plugin ecosystem.
3. SQLite with migrations for one-household usage.
4. Isolated slicer worker with an adapter interface.
5. Python Orca plugin plus version-compatible companion fallback.
6. Docker Compose packaging for Umbrel.

Use an existing project stack if it materially reduces complexity; document the reason once. Avoid Kubernetes, Redis, a separate database server, or microservices without a concrete need.

PWA first gives an immediately usable Android home-screen app. After the core workflow works, provide a Capacitor Android wrapper/APK for Android share intents, QR pairing, and notifications where justified. Keep one shared UI. Explicitly distinguish installed PWA capabilities from native-wrapper capabilities. Basic file-picker import is required even if sharing to the app is unavailable.

Keep the phone thin. Slicing, job storage and printer credentials live on Umbrel. The printer runs its existing firmware.

Suggested repository layout:
- apps/web
- services/api
- services/worker
- integrations/orca-plugin
- packages/contracts
- fixtures/printers/ad5x
- deploy/umbrel
- docs
- tests

Use one repository for the application unless the existing organization favors another structure. Keep the community-store entry in its existing repository. Do not duplicate a Git-backed source project into unrelated storage.

## 5. One simple interface
Bottom navigation: Print, Filament, Printer, Library.

Print:
- Android file picker and drag/drop on larger screens.
- STL and project 3MF first. OBJ/STEP when the selected engine supports them reliably.
- Plate selection, move/rotate/scale, copies, arrange and bed-fit checks.
- Simple controls: quality, strength, supports, material and colors.
- Real G-code preview with layer slider and tool colors; estimates labeled as estimates.
- Advanced settings collapsible; preserve expert access without overwhelming the default screen.
- Existing per-object material assignments from 3MF must survive import.
- Add manual per-object material assignment. Painting may follow as a later feature; do not claim full Orca editing until implemented.
- Explain incompatible imported project settings instead of silently using another printer's start code.

Filament:
- Four numbered slots with color, material, presence and active/loading status.
- Edit material/color, load, unload, inspect errors and access supported recovery actions.
- Show actual sensor state separately from saved slot metadata.
- Optional Spoolman integration; never required to print.
- External spool shown only when the installed configuration genuinely supports it.
- Auto-refill configuration only when supported by the detected ZMod behavior; never emulate it by issuing unverified tool changes.

Printer:
- Progress, current layer when available, estimated completion, temperature targets/actuals and camera if installed.
- Pause, resume and cancel, with readable state and errors.
- Fan/speed/flow, heat presets, home/jog, bed mesh and console under Advanced.
- Distinguish cancel from emergency stop. Confirm destructive emergency-stop actions.
- Disable unavailable controls with a clear reason.
- An AD5X camera must not be assumed to exist.
- Link to existing Fluidd/Mainsail for troubleshooting, without forcing normal print preparation into another app.

Library:
- Original model/project, selected plate, profile snapshot, sliced artifact and print history.
- Search, thumbnails, recent jobs, reprint and delete.
- Reprint must refresh mapping and preflight against current printer state.
- Distinguish application library from files already on the printer.

Visual requirements: uncluttered portrait UI, dark/light mode, large touch controls, readable color labels for accessibility, clear offline status and no raw stack traces in user flows. Test at 360/390/430 px widths and desktop.

## 6. ZMod and IFS adapter
Implement a versioned PrinterAdapter with discovery, status subscription, files, preflight, mapping, print control, filament actions and camera discovery.

Use the actual ZMod/AFC objects and macros on the installed printer. Do not install AFC-Klipper or Happy Hare merely because ZMod presents compatible data. Do not assume compatibility data equals the complete original controller API.

Official ZMod documentation describes:
- An AFC panel for IFS slot state and actions in Fluidd/Mainsail.
- Enabling that panel through SAVE_ZMOD_DATA AFC=1 followed by Klipper restart.
- Orca slot metadata in Moonraker lane_data.
- Display-mode requirements for Orca filament sync and the FlashForge emulator.

These are discovery leads, not permission to run configuration macros during development. Verify current source and installed behavior. Keep a capability matrix that distinguishes supported, unsupported, untested and simulated features.

Important indexing rule: slicer tool T0/T1/etc., user-facing slots 1–4, lane_data keys and AFC lane identifiers are different namespaces. Convert explicitly in one tested adapter. Never infer physical slot from array position alone.

Read IFS actions from verified upstream contracts. Do not invent macro names or parameters. Avoid low-level IFS driver commands when a supported higher-level operation exists. Track asynchronous action completion from observed state; an accepted API request is not proof loading succeeded.

Preserve the existing purge solution and profiles. Do not add or combine bambufy, lessWaste and nopoop automatically.

## 7. Slicing backend and profile integrity
Reuse a headless Orca-based engine. Evaluate the current locally available Trident setup and PancakeSlicer source/build interfaces. Select the one that provides the cleanest testable adapter for:
- Custom ZMod/AD5X profiles.
- Multicolor project/plate import.
- Per-object tool assignments.
- CLI or authenticated internal API.
- G-code export and metadata extraction.
- CPU/memory limits on this server.

PancakeSlicer is a reasonable starting candidate, but no selection is final until source/API inspection and a real slice smoke test. Do not blindly embed its entire UI or pretend it provides dedicated AD5X IFS mapping. Keep the public mobile UI consistent.

Use flat-layer slicing. Non-planar features are outside this project's default scope.

Pin engine image/source versions. Keep exact printer/filament/process snapshots and engine version with every job. Preserve custom start/end G-code, filament-change behavior, nozzle size, build volume, purge settings, temperatures and exclusion settings from proven profiles. Imported profiles are data, not instructions to execute arbitrary scripts.

Do not assume desktop and server profiles automatically sync. Implement explicit versioned export/import and record conflicts. The app shows the active profile name and version. Reject jobs whose nozzle or target printer cannot be reconciled.

Slice in a restricted worker process/container. Support cancellation, timeouts, bounded logs, progress when the engine provides it and indeterminate progress otherwise. Initially allow one slice at a time and set limits based on the discovered Umbrel resources.

## 8. File handling
Detect content, not just filename:
- STL/model files need slicing.
- Project 3MF may contain models, profiles, plates and material assignments.
- Sliced gcode.3mf is an archive/container, not automatically plain G-code.
- Plain G-code is already sliced.

For sliced archives, verify the exact installed ZMod upload pathway. Preserve supported archives or safely extract the selected plate as required. Retain metadata needed for mapping. Never rename an archive to .gcode and send it.

Apply archive extraction limits, path traversal protection, file size limits and bounded parsing. Preserve original inputs. Store generated artifacts by stable IDs/hashes. Do not overwrite a running printer job's file.

Unsupported printer-specific binary formats must fail clearly. Show plate selection when multiple plates exist. Do not slice foreign start macros blindly.

## 9. Reliable mapping and print start
A single service owns start transactions for both clients.

State machine:
DRAFT → SLICING → READY → PREFLIGHT → UPLOADING → STARTING → PRINTING → COMPLETED.
Also represent PAUSED, CANCELLED, ERROR, START_UNKNOWN and INTERRUPTED explicitly.

Each job stores:
- Printer identity, model/project hash, plate ID.
- Engine/profile versions and sliced artifact hash.
- Requested tool/material/color list.
- Tool-to-physical-slot mapping and slot-state revision.
- Preflight result, upload destination and request IDs.
- Observed printer job identity and timestamps.

Print action:
1. Obtain a per-printer operation lock and inspect actual printer readiness.
2. Re-read current IFS/material/nozzle state.
3. Match colors/materials and ask only for unresolved choices; show a compact summary.
4. Require explicit user confirmation for that physical print.
5. Validate supported temperatures, file/profile compatibility and mapped slot availability.
6. Upload with auto-start disabled.
7. Wait for upload completion and whatever preprocessing/metadata readiness the installed pathway requires.
8. Recheck state and mapping revision; invalidate confirmation if relevant state changed.
9. Commit mapping using the supported ZMod pathway, with the print start coupled to mapping when supported. Verify accepted state.
10. Start once and observe the printer transition to the expected job.

Never depend on a second hidden Fluidd prompt that the phone cannot render. Handle supported action prompts or expose a clear blocking state before starting.

Use backend idempotency keys to reject duplicate taps. Moonraker start is not assumed to offer exactly-once semantics: if the response is lost, reconcile printer state and filename before retrying. An ambiguous result becomes START_UNKNOWN and prevents automatic retries. A WebSocket reconnect must never start or resume a print.

A software queue is a list of pending jobs. Do not automatically start the next job on an occupied build plate.

## 10. Orca plugin and stable fallback
Build a genuine installable Python plugin where the chosen Orca release supports the documented API. Orca's current documentation describes plugin capabilities including printer connections, scripts and pages, but the API is evolving. Inspect the exact installed release/source and examples before implementation. Record a minimum compatible version and do not promise support across all Orca releases.

Plugin goals:
- Pair with the Umbrel app via short-lived code/QR or scoped token.
- Show connection and printer status.
- Sync supported material/color metadata without overwriting process tuning.
- Send the current exported plate, with requested tools and profile identity.
- Offer Upload only and Prepare/Print flows.
- Display mapping confirmation in a supported plugin UI, or open the shared authenticated confirmation page.
- Show upload/preparation/start progress and useful errors.
- Associate the result with the same job visible on the phone.

Use only actual supported capability hooks. Avoid an indefinite Orca fork. Do not make a G-code post-processing hook send physical print commands, since slicing/export can run more than once.

For Orca builds without required plugin hooks:
- Ship a companion uploader that accepts an explicitly exported artifact and opens the mapping page.
- A narrow compatible upload endpoint may be provided only after inspecting the exact Orca host contract and testing it.
- Do not implement a pretend full Moonraker server or route unknown compatibility endpoints directly to the printer.
- Native direct Orca-to-ZMod remains an optional documented bypass and does not masquerade as an app-tracked transaction.

Provide installation/uninstallation instructions, version checks, least-privilege permission declarations and a packaged plugin artifact. The basic mobile printing workflow must not depend on installing an alpha desktop release.

## 11. Backend API: proposed contracts
Implement versioned /api/v1 endpoints with generated schema/types:
- GET /health/live and /health/ready.
- GET /capabilities and /printers/{id}/status.
- POST /pairing and scoped client/token management.
- GET /printers/{id}/filaments.
- PATCH /printers/{id}/filaments/{slot}.
- POST /printers/{id}/filament-actions with typed action and slot.
- POST /projects and GET /projects/{id}.
- POST /projects/{id}/slices and GET /slices/{id}.
- POST /jobs and GET /jobs/{id}.
- POST /jobs/{id}/preflight.
- PUT /jobs/{id}/mapping with expected state revision.
- POST /jobs/{id}/start with confirmation token and idempotency key.
- POST /jobs/{id}/pause, /resume and /cancel.
- GET /events using authenticated WebSocket or SSE.
- Authenticated camera proxy/discovery where the actual stream permits it.

These are our service endpoints, not claims about existing Moonraker or slicer endpoints. Separate internal worker interfaces from the public API. Use typed errors such as printer_busy, stale_mapping, unsupported_format and start_unknown.

## 12. Authentication and remote access
The phone talks to the Umbrel service; the service talks to the printer. Pairing is one-time, expires quickly, requires approval from an already authenticated local session, and never reveals printer credentials.

Respect Umbrel app-proxy authentication; determine actual behavior rather than assuming it protects every route. Add application authentication for access paths that bypass that proxy. Store only hashed/revocable app tokens, keep printer secrets server-side and redact logs. Use CSRF/origin protections appropriate to the session model and rate-limit pairing/login.

Reuse existing Tailscale/NetBird/private access if reachable. Provide a tested remote path to this app; remote access to the printer alone does not expose the slicer. OctoEverywhere support for the printer does not automatically provide a tunnel to an arbitrary Umbrel app. Do not claim compatibility without a test.

No unauthenticated Moonraker exposure and no router port forwarding. Installable PWA features require a browser-trusted secure origin; detect and explain this, while normal browser access can remain usable locally. Android wrapper networking and notifications must be tested separately.

Limit printer/slicer proxy destinations to explicitly configured hosts; permit intended LAN access while rejecting arbitrary client-provided URLs and unsafe redirects. Keep normal API routes distinct from any advanced console.

Web push/native push requires an explicit supported transport and permission. In-app events are milestone one; do not present them as reliable background notifications.

## 13. Umbrel community store and releases
Follow the existing store's conventions exactly. Implement:
- A unique stable app ID, icon and accurate listing/screenshots.
- Compose services, app proxy routing, health checks, persistent data and resource limits.
- Persistent database, uploads, models, G-code, profiles, settings and credentials in appropriate app data mounts.
- Recovery/migration and backup instructions.
- No unnecessary privileged mode, host filesystem mounts, Docker socket or internet exposure.
- amd64 first if that is my server; publish arm64 only after building and validating compatible dependencies.

Publishing pipeline:
1. Pull requests run meaningful checks and image builds.
2. A tested application release tag builds immutable versioned images to the existing registry.
3. Generate changelog, checksums, plugin bundle and Android APK when implemented.
4. A separate least-privilege workflow opens a PR in the community-store repository updating app version and pinned image digest/tag.
5. Validate the manifest/Compose and migrate a copy of representative data.
6. When an approved store change is merged, Umbrel can discover the normal app update through its store-refresh mechanism.
7. Test upgrade and documented rollback; do not promise instantaneous update discovery.

Do not use floating :latest tags as the release strategy. Do not install Watchtower to bypass Umbrel updates. Track upstream slicer/plugin changes with scheduled checks or dependency PRs, then test compatibility before releasing our app. Upstream releases should trigger review, not an untested production upgrade. Use short-lived/scoped credentials and handle forks without exposing secrets. Do not expand GitHub token scope without need.

Do not let automated upgrades interrupt an active print. Add an app update precheck where supported, and document any Umbrel platform limitation honestly. Maintain compatibility across server/plugin versions or block mismatched clients clearly.

## 14. Development milestones and completion evidence
M0 — Discover and scaffold:
- Discovery notes, preserved config backups where read access permits, development branch.
- Runnable UI/API and deterministic mock AD5X adapter.
- Mock vs real mode visibly distinguished.

M1 — Real monitoring and packaging:
- Read-only printer status and discovered camera.
- Four-slot live display with unknown values handled correctly.
- Isolated Umbrel development deployment and basic authenticated pairing.
- Phone screenshots, health checks and restart persistence.

M2 — Real file preparation:
- Model/project upload, imported proven profiles, a real engine slice, preview, estimates and history.
- Existing G-code and sliced archive handling.
- Upload-only integration with printer, without starting a physical job.
- Correct tool/slot mapping UI with stale-state rejection.

M3 — Control and end-to-end printing:
- Typed printer/filament actions and transaction-based print start.
- Mock/hardware contract verification before physical actuation.
- Manual hardware tests with the user present and explicit authorization for each test category.
- Record the difference between verified behavior and remaining hardware tests.

M4 — Desktop integration:
- Installable Orca plugin on one verified release.
- Companion fallback and shared job/mapping flow.
- Plugin/server compatibility matrix.

M5 — Deliverable release:
- Versioned container build, store draft PR, install/upgrade/rollback docs.
- Installable PWA with tested secure remote access.
- Android APK wrapper with share import and background notifications only once implemented and tested.
- Demo recording or screenshots and honest remaining limitations.

Complete milestones in order, but keep moving when a blocked hardware test does not prevent independent coding. Do not call the whole product complete after scaffolding, UI mockups, a file upload, or a successful container build.

## 15. Tests that matter
Automated:
- Exact conversions among tools, displayed slots and actual lane identifiers.
- Sparse tools, reordered slots, missing filament, unknown material and incompatible material.
- Four colors, two colors in nonadjacent slots, same-color spools and external spool if supported.
- Archive/project classification, plate selection, safe extraction and metadata preservation.
- Printer busy, stale mapping, mid-upload network loss and reconnect.
- Duplicate start requests, lost start response, simultaneous mobile/desktop requests.
- Restart persistence and database upgrade on a copied database.
- Authorization, token revocation and secret redaction.
- Slicer execution with representative small single/multicolor projects.
- At least one comparison against proven desktop output/profile settings; semantic equivalence need not be byte-identical.
- API-to-UI integration and mobile browser interaction.

Hardware acceptance, marked pending until actually performed:
- Read-only status/IFS presence and colors match the real printer.
- Upload-only round trip without auto-start.
- Single-color and four-color prints with intended slot mapping.
- Load/unload, pause/resume/cancel and supported runout handling.
- Connection loss during preparation/printing without duplicate starts.
- Actual remote phone access, camera if installed and notifications if implemented.
- Reboot/app upgrade preserves stored jobs/config and does not send printer actions.

Physical tests consume material and move/heat hardware. Development authorization is not permission to start unattended test prints or change firmware. Continue all non-actuating work while waiting for a suitable supervised test window.

## 16. Operating rules and delivery
Do not overwrite unrelated files, factory reset, flash firmware, replace the slicer's working configuration, remove existing apps or break OctoApp/OctoEverywhere. Back up touched settings and provide restoration steps. Never change the stock display mode or restart Klipper during an active print.

Prefer existing supported printer behavior over custom driver code. Keep a simulator for development and use contract tests against sanitized real responses. Never hard-code fake successful responses into production adapters.

At each checkpoint report:
- What actually works.
- What changed and where.
- Commands/checks run and their outcomes.
- Accessible development URL and build/commit.
- Hardware-tested vs simulated features.
- The next implementation step and exact blockers.

When stopping a session, commit coherent work and leave a concrete next-step list. Provide repository/branch/PR links, install location and rollback steps. Do not expose credentials.

START NOW:
1. Inspect the relevant repositories and Umbrel configuration.
2. Identify the installed printer and Orca capabilities.
3. Commit this brief and scaffold.
4. Implement mock adapter → live read-only status → four-slot UI.
5. Launch the isolated development app and continue through the milestones.

## 17. Primary references to verify during implementation
These were consulted for the brief; inspect the current versions and the installed source before coding contracts.

ZMod AD5X/IFS:
https://wiki.zmod.link/AD5X/
ZMod global/display/FlashForge/AFC settings:
https://wiki.zmod.link/Global/
ZMod source:
https://github.com/ghzserg/zmod

Orca plugin architecture:
https://github.com/OrcaSlicer/OrcaSlicer/wiki/plugin_system
Orca plugin development:
https://github.com/OrcaSlicer/OrcaSlicer/wiki/plugin_development
Orca 2.5 alpha documentation and evolving plugin API:
https://github.com/OrcaSlicer/OrcaSlicer/wiki/release_2_5_0_alpha
Orca source:
https://github.com/OrcaSlicer/OrcaSlicer

Moonraker printer API:
https://moonraker.readthedocs.io/en/latest/external_api/printer/
Moonraker files:
https://moonraker.readthedocs.io/en/latest/external_api/file_manager/

PancakeSlicer:
https://github.com/ZimengXiong/PancakeSlicer
Trident upstream candidate, availability and interfaces to verify:
https://github.com/mugenoesis/Trident

Treat listed alternatives as candidates; do not infer tested AD5X IFS support from generic Moonraker connectivity.

