# Orca compatibility and recovery verification

## Exact upstream identity

- Wiki source commit [`69e710b7d15773d427c471b258d72d96131d5cf9`](https://github.com/OrcaSlicer/OrcaSlicer/wiki); plugin documentation lives under `developer_reference/plugin_development/` in the wiki checkout.
- Official Linux AppImage inspected: `OrcaSlicer-v2.5.3.AppImage`, SHA-256 `9f267beb0d6264d0326c888616d2a5a81461acb847de1c44a5a3178b3049b89a`.
- Source checkout/build identity: `40c05129f566f3aef354ef4f9a6b3761fc678365`; real binary `--help` returned `OrcaSlicer-2.5.3`, and GUI logs reported version `2.5.3 build 40c05129`.

These identify the attempted host, **not a minimum compatible release**. A supported minimum version has not been established.

The documented embedded-Python API includes `orca.base`, `@orca.plugin`, `register_capabilities`, `orca.script.ScriptPluginCapabilityBase`, host UI dialogs and `plater().export_3mf_copy(path)`. The plugin uses explicit Script invocation, not a G-code postprocessor or invented selected-plate export callback. Single-file packages carry PEP 723 metadata and reside under the chosen Orca data directory's `orca_plugins/<plugin>/`. Upstream examples are illustrative; source/API availability alone does not prove runtime acceptance. Permission auditing is not a complete sandbox, and `requires-python` metadata was documented as not enforced by the loader.

## Deliverable and independently executed tests

Bundle: `integrations/orca-plugin/dist/ad5x-link-orca-0.1.0.dev0.zip`

SHA-256: `d2680b6d40263ded1baa2f39475f48eb37cbb251552eec2a8601eff7b3f4db2d`

```sh
PYTHONPATH=. .venv/bin/pytest tests/orca-plugin -q
```

Latest recovery/fix verification: **30 tests passed**. These cover a deliberately simulated embedded `orca` module, registration and metadata, origin/token restrictions, real loopback HTTP transport, and real FastAPI/SQLite pairing approval, scoped token retrieval, unchanged artifact upload, content-addressed library readback, status/four-slot reads and revocation with a **mock printer**. The test suite also builds/inspects the ZIP. It does not substitute a fake plugin-host run for real host acceptance.

## Actual GUI/host attempt and blocker

The previous interrupted agent extracted the official AppImage and downloaded runtime packages into the isolated scratch dependency tree. It placed the plugin only in `/opt/data/profiles/ada/cache/scratch/ad5x-orca-host/orca_plugins/ad5x-link/`. Its logs do not establish successful discovery or execution.

Recovery independently reran the real binary's CLI help successfully after adding extracted dependency directories, including `lib/orca-runtime`, to `LD_LIBRARY_PATH`. The former bot desktop `:20` was unavailable, so an isolated Xvfb display `:32` was started. No user's desktop Orca, presets, printer or normal Orca data directory was changed.

The real GUI reached the system-CA confirmation dialog, visible in a captured screenshot. Continuing with the existing system certificate bundle proceeded past that dialog but the host exited with code **133**:

```text
Unable to spawn a new child process: Failed to spawn child process
“/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1/WebKitNetworkProcess”
(No such file or directory)
```

WebKit executables were extracted in the private dependency tree, not the hard-coded system location expected by this distro library. A second isolated launch with `WEBKIT_EXEC_PATH` pointing to that tree failed with the same actual error. No privileged system installation or symlink was attempted. The GUI/host attempts were stopped; no success is inferred from starting the process or copying the plugin into its directory.

**Real plugin discovery, permission prompts, Script execution, host dialog APIs, and `export_3mf_copy` acceptance remain unverified.** Until those execute in a working Orca desktop, this is an experimental bundle with a tested client/transport, not a host-qualified installable release.

## Capability status

| Capability | Evidence/status |
|---|---|
| Real app pairing, scoped library upload, readback, revocation | Passed real HTTP/API tests, mock printer |
| Official 2.5.3 CLI startup/version | Passed |
| Official 2.5.3 GUI startup | Reached certificate dialog, then blocked by missing system-path WebKit child executable |
| Plugin installation/discovery/load in host | Not verified |
| Whole-project copy export including unsaved edits | Implemented against documented API; host invocation not verified |
| Automatic selected sliced plate export | Not implemented; export normally, then explicitly upload artifact |
| Upload sliced G-code/3MF without modifying archive bytes | HTTP/client tests passed; GUI invocation not verified |
| Profile/material synchronization | Not implemented; read-only status/material display only |
| Shared mapping/preflight/start integration | No plugin deep link or start action; use separately authenticated app Library |
| Physical printer actions | Never requested by plugin/test; no hardware acceptance |

See `integrations/orca-plugin/README.md` for experimental installation/removal, audit grants, explicit workflow, token storage and rollback. Its existing host-acceptance warning remains accurate. Tokens are kept outside Orca public config, bound to the exact API origin; POSIX token-file permissions are not an OS keychain. Never supply an administrator token or install into the user's desktop without separate acceptance/authorization.
