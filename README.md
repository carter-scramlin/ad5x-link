# AD5X Link — development checkpoint

A working **read-only** React/TypeScript + FastAPI app with deterministic mock and real ZMod monitoring, four IFS slots and a persistent original-file library. Slicing and all physical controls are explicitly disabled. This is not the completed product described in `docs/PRODUCT_SPEC.md`.

## Run locally

From this repository root:

```sh
python -m venv .venv
.venv/bin/python -m pip install -r services/api/requirements.txt
npm --prefix apps/web ci
npm --prefix apps/web run build
# Set AD5X_ADMIN_TOKEN privately to a strong randomly generated bootstrap token.
# Do not put it in source, build variables, command arguments or screenshots.
export AD5X_MODE=mock
export AD5X_DATA_DIR="$PWD/runtime/data"
.venv/bin/uvicorn deploy.server:create_server --factory --host 127.0.0.1 --port 18393 --no-access-log
```

For live GET-only monitoring, set `AD5X_MODE=live` and operator-configured `AD5X_PRINTER_URL` to the verified Moonraker origin. Do not pass printer destinations from clients. Enter the app token in the browser; it stays in tab session storage. Pairing approval and scoped-token management API are documented in `packages/contracts/API.md`; pairing has no complete phone approval UI yet.

Current session runtime: `http://127.0.0.1:18393/` **inside the Murmur container only**. This is not reachable from your phone merely by replacing localhost with the Umbrel address. No externally accessible development URL has been established. Runtime is not supervised across Murmur updates/restarts.

## Checks

```sh
.venv/bin/python -m pytest tests/api -q
.venv/bin/python -W error -m unittest discover -s tests/worker -v
.venv/bin/python -m unittest discover -s tests/companion -v
.venv/bin/python -m unittest discover -s tests/deploy -v
npm --prefix apps/web test
npm --prefix apps/web run build
```

`tests/integration/http_smoke.py` is an operator-run live HTTP check using the private local `runtime/dev.env`. It stores a benign fixture **in the application library only**, never the printer. `--check-persistence` checks readback after an API process restart.

## Packaging and recovery

`Dockerfile` builds the UI and serves both UI/API from one nonroot process. `deploy/compose.dev.yml` uses its own named data volume and binds loopback by default. It passed Compose schema validation; **the image was not built or run** because no Docker daemon is accessible in this sandbox. The Compose plugin is also absent here. CI configuration exists but has not run on GitHub.

Before real Umbrel deployment, obtain authenticated Arcane/scoped execution access, verify a free port, build/run the image, then test authentication/persistence on that runtime. Do not remove existing applications or use their volumes. Arcane custom published ports do not inherit Umbrel app-proxy authentication.

Backup: stop only this app and copy the entire data directory/volume including SQLite and content-addressed objects. Restore them together. Migration v1 is idempotent; a newer schema is refused. Rollback source with a previous coherent commit and restore a matching database copy if migrations change. Never downgrade a newer DB in place. Do not delete the named volume as an uninstall shortcut.

For this local checkpoint, stop the recorded `uvicorn deploy.server:create_server` process only. Restart with the same private environment and `AD5X_DATA_DIR`. No printer configuration was touched, so no printer restoration is required.

See `docs/IMPLEMENTATION_STATUS.md`, `docs/DISCOVERY.md`, `docs/CAPABILITY_MATRIX.md`, and `docs/ORCA_COMPATIBILITY.md` for evidence, unfinished scope and exact blockers.
