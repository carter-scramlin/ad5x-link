# Discovery summary

Read-only discovery for the initial development checkpoint. The authoritative acceptance contract is preserved verbatim in PRODUCT_SPEC.md. Detailed infrastructure/source-pin evidence is in DISCOVERY_INFRA.md.

## Verified environment and decisions

- Source root: `/opt/data/profiles/ada/projects/ad5x-link`; branch `feat/ad5x-link-development`. No applicable AGENTS.md was found in source ancestors. Unrelated repositories and other Hermes profiles were not modified.
- Main Umbrel: `10.0.0.19`, private Tailscale `100.88.74.101`, x86-64 i3-10100, 16 GB, umbrelOS 2.1.0-beta.2. Home Assistant Umbrel is a different device and is not the slicing target.
- Printer origin was discovered from the existing active-profile setup report, then verified live: `http://10.0.0.42:7125`. GET info/objects/status worked without printer API auth from this container. No external exposure was added.
- Moonraker reported ready/standby, empty filename and zero heater targets. This does not by itself establish native firmware idle for maintenance; none was attempted.
- `zmod_color` exposes explicitly numbered slot IDs 1–4 with Material, HEX and hasFilament. lane_data independently exposes lane1–lane4 with lane values 0–3. Adapter conversion checks both namespaces and handles reordered/missing slots. Active physical slot semantics remain unknown/null.
- Observed slot metadata: PLA in all four; colors #067749, #898989, #75D9F3, #FFFFFF. Sensor presence reported true in the observed response. Human comparison at the printer remains pending.
- Initial object listing had no AFC objects. No AFC-enabling macro, display-mode switch, restart or firmware update was run.
- Installed nozzle diameter, proven slicer profiles, installed Orca release and exact ZMod version are not established. Klipper info reports software_version `?`; do not invent a version from prior reports.
- PancakeSlicer 0.5.8 is operational at internal `/api/healthz` and reports source revision `6b565e20d5d3edd76d657907d56d4903fb0d9c0f`. Trident app metadata says ready, but its server logs `/entrypoint.sh: Permission denied` and its health endpoint is unreachable. Neither deployment was changed.
- Community store is `carter-scramlin/umbrel-cloud-store`, base `6c3d3f13d553899973e4e67d6c44a032276c1405`. Its existing app IDs/proxy/mount conventions were inspected. A separate local store development branch contains a documentation-only release proposal, not an installable entry.

## Chosen design

Use the requested React/TypeScript PWA, FastAPI, SQLite and Compose architecture. Serve UI/API on one origin. Keep deterministic mocks separate from live adapter failures (no fallback to simulated success). Use application bearer authentication even when future Umbrel proxy auth exists. All physical operations remain disabled until transactional start/mapping contracts and supervised tests are implemented.

Pancake is the best current engine candidate because its running binary/source identity and API were inspected, but **selection is not final until a real planar slice smoke test with approved profiles**. The standalone worker currently proves bounded process management only; it is not wired to that engine. Do not copy Pancake's entire UI or treat its generic printer sending as AD5X IFS mapping.

## Access and remaining discovery

- No Docker daemon socket, Compose plugin or scoped SSH execution is available locally.
- Arcane internal login is reachable. One app-metadata credential attempt and one securely saved user credential attempt were rejected; no further attempts were made. A valid Arcane session or scoped execution route is required for container deployment.
- No GitHub write credential is configured; no remote application repository, registry publication, pushed branch or draft PR exists.
- Camera remains unverified. Earlier repair evidence showed decodable but nearly black frames, not usable live monitoring. We do not report camera support from an old endpoint entry.
- Remote Android/PWA installation, secure origin, handset permissions and background delivery are untested. Existing Tailscale/OctoEverywhere availability is not proof of app access.

## Source references

- ZMod docs: https://wiki.zmod.link/AD5X/ and https://wiki.zmod.link/Global/
- Moonraker: https://moonraker.readthedocs.io/en/latest/external_api/printer/
- Pancake pin: https://github.com/ZimengXiong/PancakeSlicer/tree/6b565e20d5d3edd76d657907d56d4903fb0d9c0f
- Trident pin: https://github.com/mugenoesis/Trident/tree/780c84bc23e861bdb9dc339e765dddf922f33e6b
- Orca wiki inspected commit: `69e710b7d15773d427c471b258d72d96131d5cf9`; see ORCA_COMPATIBILITY.md.
