# Capability matrix

Statuses describe this application, not everything the underlying printer can do. A readable macro name is not a verified action contract.

| Capability | Status | Evidence / limitation |
|---|---|---|
| Deterministic mock printer | Simulated | Separate mode; never hardware evidence |
| Moonraker status access | Hardware read-only verified | GET `/printer/info`, `/printer/objects/list`, `/printer/objects/query` at configured printer during discovery |
| Current print progress, temperatures | Read-only API available | Standby, empty filename and zero heater targets observed; active-print values not yet compared |
| Native-firmware readiness corroboration | Untested this session | No maintenance or actuation is allowed on Moonraker standby alone |
| IFS slot namespace and sensor interpretation | Read-only contract verified | Explicit physical IDs and independent lane_data checked; reordered/missing fixture tests pass. Human slot comparison pending; active state null |
| AFC compatibility panel | Not observed | Initial object listing contained no AFC objects; no panel-enabling macro or restart performed |
| Camera | Discovery pending | Earlier repair report noted decodable but nearly black image; does not prove current usable video |
| Printer upload-only | Not implemented | Application-library upload is not printer upload |
| Physical mapping / start transaction | Not implemented | All physical print eligibility remains false |
| Load/unload, pause/resume/cancel | Not implemented | No physical commands sent or hardware tests performed |
| Safe fixed-process worker | Process tests verified | Timeout/cancel/process-group cleanup/log bounds/lock/snapshots; subprocess tests are not slicer tests |
| Real Orca-based engine slice | Untested | No selected engine until source contract and real slice smoke pass |
| Proven profile import and comparison | Pending access | Do not substitute generic printer start code |
| Companion explicit-export uploader | Transport tests verified | Uploads only to application project library |
| Installable Orca plugin | Not implemented | Installed release unknown; upstream evolving API inspected only |
| Secure remote Android access | Untested | Existing private network availability is not an end-to-end phone test |
| Android APK / share intents / push | Not implemented | No native wrapper artifact or background-notification claim |

Physical acceptance remains pending until supervised authorization for each category. No firmware, screen mode, slicer settings, purge extension, OctoApp or OctoEverywhere configuration was changed.
