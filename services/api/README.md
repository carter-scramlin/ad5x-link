# API development

From repository root:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r services/api/requirements.txt
AD5X_MODE=mock AD5X_DATA_DIR=./data .venv/bin/uvicorn services.api.ad5x_api.main:app --host 127.0.0.1 --port 8080
.venv/bin/python -m pytest tests/api -q
```

For real read-only monitoring add `AD5X_MODE=live AD5X_PRINTER_URL=http://10.0.0.42:7125`. Supply `AD5X_ADMIN_TOKEN` as a strong server secret through environment, not client configuration or committed files. Persistent storage is `AD5X_DATA_DIR` (SQLite and content-addressed originals). Production should retain authenticated Umbrel proxy/private-network access. Status, filaments, capabilities and SSE require bearer scope `printer:read` (or the admin bearer), including when bypassing the proxy. Only sanitized health endpoints are public; library/actions also require bearer. Frontend must send Authorization headers and request `printer:read` when pairing. No remote deployment or HTTPS path has been verified here.

Contract, auth handshake, examples and exact limitations: `packages/contracts/API.md`. OpenAPI is served at `/openapi.json` and exported in `packages/contracts/openapi.json`. Regenerate with:

```sh
.venv/bin/python -m services.api.export_openapi --output packages/contracts/openapi.json
```

Tests exercised deterministic mock, observed live fixture, shuffled explicit slot IDs, missing slots, malformed/disconnected upstream, authentication and scoped/revoked tokens, pairing expiry/rate limits, restart persistence, database schema guard, stable original-byte hashes, STL/G-code/project3MF/sliced3MF detection, traversal/zip-bomb/XML-entity/raw-body defenses, SSE snapshot and explicit read-only control rejection. The fixture was collected through GET only. No physical actuation tests were run.

Backup/restore: stop API, copy the entire data directory (DB plus objects); restore together. Migration 1 is idempotent, commits atomically, and newer schema versions fail readiness rather than being overwritten. Do not downgrade an existing newer DB without restoring a backup. Uploads are immutable by SHA256, no deletion API yet. Recovery of unreferenced objects and library pagination are future work.
