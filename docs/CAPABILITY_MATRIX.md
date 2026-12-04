# Capability matrix

These statuses describe AD5X Link, not everything the underlying firmware or engine can do. Component tests are not hardware, container, phone or plugin-host acceptance.

| Capability | Status | Evidence / limitation |
|---|---|---|
| Deterministic mock AD5X | Simulated | Explicit mode; never used as live fallback |
| Moonraker status and temperatures | Read-only hardware observed | GET-only status at configured printer; active-print values not compared |
| Four IFS slots / namespaces | Read-only contract tested | Explicit physical IDs and independently checked lane_data; reordered/missing fixtures; active slot remains unknown |
| Native-firmware idle / empty build plate | Untested | Moonraker standby alone does not authorize maintenance or printing |
| AFC controller API / filament actions | Not implemented | No panel-enabling macros/restarts or guessed driver commands |
| Camera | Unverified / no app proxy | Prior dark frames do not establish a current usable feed |
| Original model/project/G-code library | Implemented/tested | Immutable hashes, archive/XML bounds, authenticated admission and persistence; originals retained |
| Planar STL slicing | Real engine and HTTP/UI verified | Pinned Pancake 0.5.8, actual G-code and extrusion preview; profiles remain physically unqualified |
| Exact engine/profile snapshot export/import | Implemented/tested | Immutable local snapshots and drift checks; does not install profiles into the existing engine |
| Project 3MF slicing/editing/multicolor | Not qualified | Original bytes retained; slicing rejected rather than silently losing foreign settings/material assignments |
| Real G-code preview / observed-height slider | Implemented/tested | Bounded positive G0/G1 extrusion, tool colors, selected-plane fit; explicit truncation/arc/safety limitations |
| Proven desktop/ZMod profile comparison / nozzle | Pending access | An AD5X-named profile is not sufficient safety provenance |
| Persisted jobs / mapping / preflight / confirmation | Implemented/tested local intent | Immutable provenance, stale revisions and binding checks; not a thermal/material/collision safety analyzer |
| Start idempotency and interrupted/unknown reconciliation | Mock transaction infrastructure | SQLite and threaded callers tested; real observed reconciliation/lifecycle/reservation release not implemented |
| Real printer upload, mapping commit, start | Disabled | Physical eligibility false; no real transport or unattended actions |
| Real pause/resume/cancel/load/unload | Disabled | No corresponding physical command tests performed |
| Explicit-export companion | Implemented/tested | Uploads only to application library, never printer |
| Genuine Orca Script package | Experimental bundle | Documented hooks and 30 transport/contract tests; actual 2.5.3 host loading/export blocked before qualification |
| Android APK build/signature | Verified development build | Shared UI bundled, v2/v3 signing; not a production-key release |
| Android install/launch/Keystore/picker/share | Unverified runtime | Source/JDK/bridge checks are not device acceptance; emulator/VM attempts did not establish successful install/launch |
| Background notifications / QR scanning | Not implemented | No reliable delivery or native capability claims |
| Isolated Compose topology | Schema verified only | Separate volumes, internal engine network, no published engine port; actual runtime/permissions/auth/isolation unverified |
| Phone-accessible Umbrel deployment / secure remote PWA | Blocked/unverified | Valid deployment authentication required; container-local URL is not a hosted app |
| Registry images / GitHub release / store PR | Not published | GitHub authorization expired; no invented remote handles |

Physical acceptance requires supervised authorization for each category. Firmware, display mode, purge extensions, established profiles, OctoApp and OctoEverywhere were preserved.
