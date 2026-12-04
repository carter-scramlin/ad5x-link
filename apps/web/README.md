# AD5X Link web

React / TypeScript / Vite monitoring PWA. All requests use relative `/api/v1` URLs and require a user-entered bearer token. Token is kept only in sessionStorage, never localStorage. No unauthenticated mock bypass. No printer actions exist in this client.

## Run

```sh
npm ci
npm test
npm run build
npm run dev -- --port 5173
```

The Vite development proxy defaults to `http://127.0.0.1:8000`; set `API_PROXY_TARGET` before starting Vite to override it. Production serves `dist/` on the same origin as the API. Never embed admin tokens in build variables.

## Contract

- GET `/printers/ad5x/status`: mode, connected, state, temperatures (extruder/bed actual/target), progress as fraction 0–1 or null, current_layer, filename, revision, slots. Slots are matched by explicit slot number, never array order. Missing sensor data remains Unknown.
- POST `/projects`: multipart `file`; returns project `{id,filename,kind}`. GET `/projects/{id}` verifies persisted import before showing success.
- GET `/projects`: expects a bare array or `{projects: [...]}`. The backend list route is implemented and verified through the running same-origin API; library uploads and details persist across an API process restart.
- Planar slicing uses the authenticated `/slicing/profiles`, `/slicing/snapshots`, `/projects/{id}/slices` and `/slices/{id}` status/cancel/preview/metadata/artifact routes described in `../../docs/SLICING.md`. Uploads automatically select the returned original; library entries have a Prepare action. Choose printer, process, engine slot, filament, nozzle and layer height explicitly, capture a snapshot, then slice. Engine slots/tools are not physical IFS mappings.
- The SVG preview draws only actual API-returned positive-extrusion G0/G1 segments (maximum 50,000), with an observed-height slider and tool-index color legend. Truncation, omitted G2/G3 arcs and custom start/end extrusion are disclosed. Estimates come only from parsed G-code comments; engine result metadata and artifact SHA-256 are shown separately. G-code download uses the bearer request helper, never a token in a URL.
- Profiles remain unqualified for physical AD5X printing. Printer controls, load/unload and metadata editing remain disabled. 3MF remains stored intact but its editing/slicing is explicitly blocked until plate/settings/object/material preservation is qualified. No sample profiles, geometry or estimates exist in the live path.
- Slice polling is serial and lifecycle-aborted; a read failure pauses polling for explicit retry rather than resubmitting. Slice cancellation awaits terminal readback and never cancels a printer. Project replacement is blocked during pending slice work; pending imports also disable profile changes, snapshot capture and slicing of the previously selected project. Changing browser tabs preserves active slice state; disconnect clears it and aborts client work (does not cancel a remote software job). Reload/history recovery is not implemented in this UI.
- Engine profile and preview responses are validated before committing them to UI state. Collections, strings, nested nozzle/slot/message shapes and finite numeric fields are bounded; preview segments/layers are capped at 50,000 and coordinates/heights at ±1,000,000 mm (a rendering guard, not printer-bed qualification). Invalid data produces an explicit error, with no substitute profiles or geometry. Selected-plane fitting and the empty-plane fallback are unchanged.
- Native G-code download is disabled: the Android transport has a 2 MiB response limit and no qualified native file-save flow. The authenticated browser blob download remains available; it does not qualify the artifact for physical printing.

## PWA and validation

Manifest, SVG/192/512 PNG icons and a network-first service worker are included. `/api/` responses are never cached. Service worker only registers for production on a secure origin. HTTP LAN origins show the secure-origin warning. Android installation/background behavior is not hardware-verified.

Unit verification: `npm test` passed 24 tests and `npm run build` passed after slicing integration. Frontend HTTP profiles/jobs/geometry are explicitly test fixtures, not a claim of browser-to-real-engine acceptance. The live client contains no fallback profiles or preview data. Requests combine lifecycle cancellation with a 12-second deadline; polling cannot overlap, failed refreshes clear connected telemetry, and old token sessions cannot repopulate the library. Tests cover explicit snapshot payloads, layered SVG geometry, unsupported/truncated preview warnings, cancellation and stale-response aborts, pending-result locks, read-only retries and authenticated artifact download. The NODE_OPTIONS flag disables Node 26 native Web Storage interference in Vitest workers.

The browser harness exercised the new profile form with **test-only HTTP fixtures** at 360/390/430/1440 px, found native-select/fieldset overflow, and verified its CSS fix at all four widths with no console errors. Width results are in ignored `test-results/slicing-responsive-fixture.json`. This is responsive UI evidence, not actual engine acceptance; parent/backend acceptance remains documented in `../../docs/SLICING.md`.

Responsive Playwright suite: `npx playwright test` covers 360/390/430/1440 px, tab navigation, four-slot unknown sensors, dark/light screenshots, and no horizontal overflow. Its own browser execution was blocked: bundled Chromium absent; browser-install attempts timed out. This Playwright suite is not claimed passing.

The parent subsequently exercised the **running real-printer API** through the separate browser harness at 360/390/430/1280 px, checked all four widths for horizontal overflow, viewed the live four-slot screen, navigated Library and verified the persisted upload, and switched to light mode. Actual screenshots and width results are in `../../docs/evidence/`. These browser checks are not an Android handset/remote-access test.
