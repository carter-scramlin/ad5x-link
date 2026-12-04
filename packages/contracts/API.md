# AD5X Link API — monitoring, library, slicing and job intent

- ASGI: `services.api.ad5x_api.main:app`, **working directory repository root**.
- Dependencies: `services/api/requirements.txt`; tests: `.venv/bin/python -m pytest tests/api -q`.
- Base `/api/v1`, printer ID `ad5x`. OpenAPI `/openapi.json`; exported `packages/contracts/openapi.json`.
- Env: `AD5X_MODE=mock` (default deterministic) or `live`; live requires `AD5X_PRINTER_URL=http://10.0.0.42:7125`. Only operator-configured origin is used; no client URL/proxy support. `AD5X_DATA_DIR` sets persistent DB/object root (default `data`). `AD5X_ADMIN_TOKEN` grants local admin API bearer; no default credential. `AD5X_MAX_UPLOAD_BYTES` defaults 33554432 (32 MiB).

## Monitoring (bearer required, scope `printer:read`)
Status, filaments, capabilities and events require `Authorization: Bearer <token>` with `printer:read` (or admin bearer). Missing/invalid tokens return 401; valid tokens without the scope return 403. Only sanitized health endpoints are public. Frontend must attach the header to every monitoring request and request `printer:read` during pairing.
GET `/health/live` → `{status:'alive'}`. GET `/health/ready` → `{status:'ready',mode:'mock'|'live'}`; 503 when storage unavailable or live printer unavailable.
GET `/capabilities` returns the monitoring/control flags below; `slicing` becomes true only when the configured engine's identity/health checks pass, and false when absent or unavailable. Status snapshots carry the last checked capability result. Slicing availability is not physical profile eligibility. False never means successful simulated action.
GET `/printers/ad5x/status` →
```json
{"mode":"mock","connected":true,"state":"standby","temperatures":{"extruder":{"actual":21.5,"target":0.0},"bed":{"actual":19.5,"target":0.0}},"progress":0.0,"current_layer":null,"filename":null,"revision":"mock-v1","slots":[{"slot":1,"lane_id":"lane1","material":"PLA","color":"#067749","present":true,"active":null},{"slot":2,"lane_id":"lane2","material":"PLA","color":"#898989","present":true,"active":null},{"slot":3,"lane_id":"lane3","material":"PLA","color":"#75D9F3","present":true,"active":null},{"slot":4,"lane_id":"lane4","material":"PLA","color":"#FFFFFF","present":true,"active":null}],"capabilities":{"monitoring":true,"controls":false,"filament_actions":false,"slicing":false,"printer_upload":false,"camera":false,"reason":"Read-only milestone; physical actions are not implemented."}}
```
Progress is a 0..1 fraction from virtual_sdcard, not a percentage. Unknown live readings are null. Offline status stays HTTP 200 with mode live, connected false, state offline, unknown readings/slots; never falls back to mock. Revision is a stable hash of slot metadata (not temperatures). `active` always null until physical-active-slot semantics are verified. Slots are mapped by explicit zmod_color ID 1..4, not array position. lane1..lane4 resolved only when corresponding lane_data.lane equals explicit zero-based observed mapping. Camera not discovered/implemented; false is conservative, not a claim hardware lacks one.
GET `/printers/ad5x/filaments` → `{mode,connected,revision,slots}`. Fixed upstream GET responses are streamed with a 1 MiB decoded-body limit and closed on success or rejection; oversized required responses yield offline status, while oversized optional lane metadata remains unknown.

## Pairing and auth
Bearer only, no cookies, no CORS relaxation. Admin approval must be done from a trusted local admin session using the configured admin bearer; the API cannot prove physical proximity. Do not expose it directly to the Internet.
1. POST `/pairing` JSON `{name:'phone',scopes:['projects:read','projects:write','printer:read']}` → 201 `{id,code,poll_secret,expires_in:300}`. Max ten unexpired requests globally; 429 thereafter.
2. POST `/pairing/{id}/approve`, admin Authorization header, JSON `{code:'123456'}` → `{status:'approved'}`.
3. POST `/pairing/{id}/token`, JSON `{poll_secret:'...'}` → `{id,token,scopes}` exactly once. 409 pending; 410 expired/consumed. Keep token secret; only its hash is persisted.
4. GET `/tokens`, admin only → `{tokens:[{id,name,scopes,revoked}]}`; DELETE `/tokens/{id}`, admin only → 204 and immediate revocation.
The env admin bearer also works for project/events access. No printer credentials are returned. Scopes are `projects:read`, `projects:write`, `printer:read`.

## Library
Authenticated multipart POST `/projects`, field **file** → 201 top-level `{id,filename,kind,size,plates}`. `id` is SHA256 of original bytes; duplicate uploads return original stored record. `kind`: `stl`, `gcode`, `project3mf`, `sliced3mf`. File extension is not authoritative. `plates` contains sorted archive member paths for sliced plates, e.g. `Metadata/plate_1.gcode`; no plate extraction/print action occurs. Original archive/model bytes preserve assignments/profiles unchanged; semantic slicing compatibility is NOT validated.
GET `/projects` → `{projects:[...]}` (most recent 100 records). GET `/projects/{id}` → same top-level project record. Both require projects:read. Upload requires projects:write. Errors use `{detail:{code:string}}` (validation errors use standard FastAPI 422).
Limits: 32 MiB original by default; raw body cap includes 64 KiB multipart overhead; 1024 archive members, 64 MiB/member, 128 MiB expanded total, max compression ratio 100. Model XML is validated incrementally without an element tree: at most 100,000 elements, depth 64 (root counts as one), and 8 MiB accumulated UTF-8 character data plus attribute names/values per model; excess returns 413 `model_limits`. One classification worker per API instance runs off the event loop, including when an uploading request is cancelled. Unsafe filenames, traversal/absolute/Windows paths, symlinks, encrypted/duplicate archive members, invalid model XML/root, DTD/entity declarations, non-UTF8 or unknown model encodings, invalid plate G-code are rejected. Corrupt ZIP/DEFLATE data returns 400 `unsafe_archive`. Never extract or execute archive paths. SQLite user_version migration 1 refuses future schema versions.

Large project uploads and snapshot imports authorize `projects:write` before admission or body reads. One large-upload slot per API instance rejects competing requests with 429 `upload_busy`; idle reads expire after 15 seconds and complete request-body reception after 120 seconds (408 `request_timeout`). Snapshot imports have a separate 12 MiB raw bound; other JSON mutation bodies retain the 64 KiB cap.

## Events and physical controls
GET `/events` requires printer:read bearer; SSE `event: status` with JSON status every five seconds. `?once=true` returns one snapshot and closes. Use fetch streaming because native EventSource cannot set Authorization. Tokens must never be placed in URLs.
Known filament mutations return authenticated 501 `unsupported_read_only`; no unknown route is forwarded to a printer. Job control routes have their own typed unsupported/error behavior. No real printer POST, macro, heating, firmware/configuration change, upload or print start exists.

## Planar slicing and persisted job intent

- Slicing contracts: `docs/SLICING.md`. `/slicing/profiles`, `/slicing/snapshots` (capture/import/export), POST `/projects/{project_id}/slices`, GET `/slices/{id}`, POST cancellation, and authenticated artifact/preview/metadata downloads are installed in the main application. Read/library scopes apply; all physical eligibility is false.
- Job contracts: `docs/JOBS.md`. Local create/list/read, revision-aware mapping/preflight, expiring confirmation and persistent idempotent mock start are installed. These existing read/library scopes authorize intent and simulation only, never physical operations. Live starts remain disabled even for a server-qualified flag.
- Generated OpenAPI is exported after integration; frontend TypeScript types are currently maintained manually. A generated schema does not constitute container, hardware, plugin-host or phone acceptance.
