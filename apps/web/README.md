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
- Slicing, printer controls, load/unload and metadata editing remain disabled with reasons. No fake preview, duration, camera, or background notification claims.

## PWA and validation

Manifest, SVG/192/512 PNG icons and a network-first service worker are included. `/api/` responses are never cached. Service worker only registers for production on a secure origin. HTTP LAN origins show the secure-origin warning. Android installation/background behavior is not hardware-verified.

Unit verification: `npm test` passed 13 tests after independent-review fixes. Requests combine lifecycle cancellation with a 12-second deadline; polling cannot overlap, failed refreshes clear connected telemetry, and old token sessions cannot repopulate the library. The NODE_OPTIONS flag disables Node 26 native Web Storage interference in Vitest workers.

Responsive Playwright suite: `npx playwright test` covers 360/390/430/1440 px, tab navigation, four-slot unknown sensors, dark/light screenshots, and no horizontal overflow. Its own browser execution was blocked: bundled Chromium absent; browser-install attempts timed out. This Playwright suite is not claimed passing.

The parent subsequently exercised the **running real-printer API** through the separate browser harness at 360/390/430/1280 px, checked all four widths for horizontal overflow, viewed the live four-slot screen, navigated Library and verified the persisted upload, and switched to light mode. Actual screenshots and width results are in `../../docs/evidence/`. These browser checks are not an Android handset/remote-access test.
