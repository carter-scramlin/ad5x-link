# AD5X Link native Orca plugin (development)

This is a real `@orca.plugin` / `orca.base` package registering an explicit **Script** capability. It is not a postprocessor, print host emulator or automatic printer agent. Run it from Orca's Plugins dialog. No dependencies are downloaded by this plugin.

**Host acceptance is pending; see `docs/ORCA_COMPATIBILITY.md`.** No minimum supported version is claimed. Do not replace a working stable installation just for this development integration. The existing `integrations/companion/ad5x_upload.py` remains supported as the explicit-export fallback.

## Install

1. Obtain the versioned ZIP and verify its `SHA256SUMS` (for example `sha256sum -c SHA256SUMS`).
2. Close Orca. Locate its own data directory (not the application binary directory); use Orca's configuration/data-directory menu, or your `--datadir` path.
3. Extract **only** the `ad5x-link` directory into `<Orca data dir>/orca_plugins/`. The result must be `orca_plugins/ad5x-link/ad5x_link.py`. Do not copy this source/build directory wholesale: Orca requires exactly one `.py` or `.whl` entry in each plugin directory.
4. Restart Orca and inspect Plugins / Diagnostics. Enable the AD5X Link Script capability if required. In its Config tab set `{"server":"https://your-trusted-app-origin","printer_id":"ad5x"}`. A private LAN IP or localhost may use HTTP. Config contains no token.
5. Select the capability and Run. Runtime audit prompts request the actual app origin and files as used. Declining them must block the operation. Never grant unrelated paths or destinations.

## Pair and token handling

Choose Pair, then have the already-authenticated **local app administrator** approve the displayed pairing ID and six-digit code within five minutes. This uses the real `/api/v1/pairing` approval contract. If the current shared UI has no administrator approval control, use its documented authenticated API; the plugin cannot approve itself. Choose "Approved: retrieve token" afterwards. A pending/expired pairing fails without storing a token.

The token gets only `printer:read`, `projects:read`, `projects:write`. No printer credentials or control scopes are requested. On Linux/POSIX the returned token is stored in a **0700 directory / 0600 file**, bound to the exact app origin. Default: `~/.local/share/ad5x-link/orca-token`. Set `AD5X_ORCA_TOKEN_FILE` before starting Orca to choose another dedicated private location. This is a private plaintext bearer file, **not encryption or an OS keychain**. The public Orca config never receives it. Do not put it in presets, synced folders, URLs, command arguments or source control. Non-POSIX hosts (or POSIX runtimes without no-follow/directory-FD support) **must** use an externally supplied `AD5X_TOKEN`; token-file loading is refused. These hosts have not been qualified. Token files are opened atomically without following symlinks, checked via the open file descriptor for regular-file type, ownership and private permissions, and confined to an opened, owner-private parent directory. Symlinked token-parent directories are rejected.

Alternatively inherit a scoped `AD5X_TOKEN` from a trusted launcher environment. Such a token is intentionally used only against the origin you configure; never point the plugin at an untrusted origin. `AD5X_SERVER` is an optional origin fallback. Do not use the app administrator token as the plugin token. An existing pairing file is not overwritten: revoke its token and remove the file before pairing again.

## Explicit workflow

- **Refresh status/materials:** authenticated GET of app status and four-slot metadata, shown read-only. It does not rewrite presets, process tuning, or tool/slot assignments.
- **Upload exported artifact only:** export the selected sliced plate normally in Orca; paste its absolute `.gcode`, `.gcode.3mf` or project path. Confirm the upload-only dialog. Original archive bytes and extension are retained. No slicing or print callback triggers upload automatically.
- **Export project copy and upload:** choose a NEW absolute `.3mf` path. Orca's documented `plater().export_3mf_copy(path)` includes unsaved project changes without changing the active project save state. This is the **whole project**, not an invented selected-plate/G-code API. The copy is intentionally retained for recovery. The host exports into a new private **0700 staging directory beside the destination**, on the same filesystem; allow audit access to that generated directory and the chosen final path only. Symlink/nonregular host output is refused. The regular copy is published with an atomic no-replace hard link: existing entries (including dangling symlinks) and destinations created during export are never overwritten. Filesystems without hard-link support fail closed. Only owned staging is cleaned; user destination entries are never deleted, even after upload failure. Server-side classification remains authoritative.
- Results report the same content-addressed project ID as the phone/web Library. Copy the displayed app origin into your browser, authenticate separately, choose Library and that ID. There is currently no implemented project/mapping deep link or safe browser-token handoff, so this plugin does not invent one. Mapping/preflight/start remain gated by the shared app's actual capabilities. **Upload success never means a print was prepared or started.**

The client rejects redirects, uses verified HTTPS, bypasses environment proxies, has a 15-second socket-operation timeout, bounds responses to 1 MiB and input artifacts to 100 MiB. The server's own default input limit is smaller and authoritative. Network operations run synchronously in the explicit Script invocation; slow requests can temporarily block Orca's UI. This development version deliberately requests no thread/process grants. Socket-operation timeouts are not a strict overall transfer deadline. A lost upload response is ambiguous: inspect Library before retrying; never automatically retry/start.

## Revoke / remove / rollback

Revoke the token ID using the local administrator's authenticated app token management API. Then remove the dedicated private token file (and empty private directory if desired). Close Orca, remove `orca_plugins/ad5x-link/`, and restart it. Remove inherited `AD5X_TOKEN`/`AD5X_SERVER`/`AD5X_ORCA_TOKEN_FILE` settings from your launcher. Do not delete shared Orca config or profiles. No firmware, macros, slicer profiles or postprocessing settings are changed by installation.

## Build and test

```sh
PYTHONPATH=. .venv/bin/pytest tests/orca-plugin -q
python integrations/orca-plugin/build_bundle.py
```

Tests distinguish an intentionally simulated embedded `orca` module, real loopback HTTP recorder transport, and real FastAPI/SQLite pairing/upload/readback/revocation with a **mock printer**. None establishes desktop hook acceptance or hardware acceptance.
