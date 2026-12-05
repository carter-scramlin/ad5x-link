# Model sources

AD5X Link performs anonymous, bounded discovery; it never asks for a Bambu/Prusa cloud token, bypasses a challenge, or forwards the app bearer to a provider. Import writes only to the local immutable project library. It does not slice, deploy, upload to a printer, or start a print.

## HTTP contract

All paths are under `/api/v1`. Read routes require `projects:read`; import requires `projects:write`. The local admin bearer can use both. No caller-supplied URL is accepted. Provider/model/file identifiers are not interchangeable with download URLs.

### `GET /models/search?q=benchy&source=all`

`q` is required, 1–120 characters. `source` is `all` (default), `printables`, or `makerworld`. Results are capped at 20 per provider (40 combined); the providers are asked for 21 to detect truncation. `has_more` is a boolean indicating omitted results, **not a supported pagination cursor**. Narrow the query to find other models.

```json
{
  "items": [{
    "id": "3161",
    "source": "printables",
    "title": "3D BENCHY",
    "author": "Prusa Research",
    "thumbnail_url": "https://media.printables.com/media/prints/3161/images/20206_70fde6a0-6da1-4522-ba46-25f1bece7199/benchy.jpg",
    "source_url": "https://www.printables.com/model/3161",
    "license": "Creative Commons — Public Domain",
    "download_mode": "direct"
  }],
  "sources": [{
    "id": "printables",
    "label": "Printables",
    "status": "available",
    "message": "Public model search and import."
  }],
  "has_more": true
}
```

The example shows one observed item, not an exhaustive search response. `source`/source `id` are `printables|makerworld`; `thumbnail_url` and `license` may be null. `download_mode` is `direct|browser`. Each requested provider has one source record: `id`, `label`, `status` (`available|unavailable|browser_only`), and `message`. `all` returns both records. A failing provider contributes no items and `unavailable`; the other can still succeed. A successful empty search is available with no items, not synthetic content.

MakerWorld anonymous search is real, but its source status is `browser_only` and every result has `download_mode: "browser"`. Open its `source_url`, download with your own account in the browser, and upload that original using the existing project upload. Manual uploads do not automatically acquire provider provenance.

### `GET /models/{source}/{model_id}/files`

IDs are decimal strings of 1–16 digits. Printables enumerates public `stls` via GraphQL; it does not invent signed URLs or scrape previews. Download links are minted only for the selected file during import.

```json
{
  "files": [{"id":"49068","name":"3dbenchy.stl","size_bytes":null,"kind":"stl","importable":true}],
  "source_url":"https://www.printables.com/model/3161"
}
```

Each file has `id:string`, `name:string`, `size_bytes:int|null`, `kind:stl|project3mf|unsupported`, and `importable:bool`. Size is currently null because the verified public listing does not supply size. Names containing paths, control characters, or unsupported extensions are not importable. Declared extension is only a picker hint: the existing content classifier remains authoritative.

MakerWorld returns `files: []`, its canonical `source_url`, and `message` explaining the account/browser handoff. The service intentionally does not implement an authenticated MakerWorld downloader.

### `POST /models/import`

```json
{"source":"printables","model_id":"3161","file_id":"49068"}
```

Unknown fields (including `url` or credentials) are rejected. Re-fetches model details, verifies selected file belongs to that model, resolves the provider's real link, streams within limits, then invokes the **same** bounded upload/classifier/immutable writer used by `POST /projects`. Success is HTTP 201 with the existing Project shape: `id`, `filename`, `kind`, `size`, `plates`. Original downloaded bytes are stored under their SHA-256; no repair/re-serialization/extension-based classification occurs. Duplicate originals retain the existing project record. MakerWorld imports return HTTP 409 `browser_download_required`.

### `GET /projects/{id}/source`

Returns `{"sources":[...]}`; each attribution record has `source`, `model_id`, `file_id`, `title`, `author`, `license`, `source_url`, `filename`. Up to 100 records are returned in deterministic source/model/file order. Ordinary uploads return an empty list; missing projects return 404. Deduplicated originals may have multiple provider attributions. Records are immutable/idempotent per project/source/model/file, in a separate lazily created `model_provenance` table. Existing five-column `projects` and schema version are unchanged.

## Security and resource boundaries

- Fixed HTTPS metadata endpoints only: `api.printables.com/graphql/` and `api.bambulab.com/v1/search-service/select/design2`.
- Fixed download origin/path: `https://files.printables.com/media/prints/…`. Unexpected CDN origins fail closed; no arbitrary URL proxy or wildcard host allowlists.
- No URL userinfo, non-443 ports, fragments, traversal, encoded separators/double-encoding, backslashes, or control characters. All redirects are rejected, including same-CDN redirects; no unvalidated redirect can reach a private address.
- DNS answers must all be globally routable. Connections are pinned to the checked IP while preserving the original Host/TLS SNI and normal certificate verification, preventing a second DNS lookup/rebinding window. Ambient proxies/netrc/auth are disabled (`trust_env=False`).
- Thumbnail links are limited to HTTPS `media.printables.com`, `makerworld.bblmw.com`, and `public-cdn.bblmw.com`; the server does not fetch them.
- Metadata responses: 2 MiB; model file listings above 256 entries fail closed. Downloads: lower of configured `AD5X_MAX_UPLOAD_BYTES` and 32 MiB. Checks cover Content-Length and actual streamed bytes. Encoded/compressed responses are rejected rather than decompressed unboundedly.
- DNS wait: 3 seconds, with at most two unresolved lookups admitted even if the OS resolver stalls. HTTP connect/read/write/pool timeout: 10 seconds per operation. Body processing deadline: 25 seconds per upstream request (a currently blocked read can take up to its 10-second timeout). File import makes at most three upstream requests; no automatic retries or redirect chains.
- Two concurrent upstream calls; one complete model import through persistence/classification. The import remains admitted if its caller disconnects until its shielded task actually finishes. The shared existing classification slot still bounds CPU work.
- Per app process: 30 source search/list/import requests per rolling minute, at most 5 import attempts. No unbounded per-token rate map or wait queue. Exceeding limits returns 429.
- Import errors do not add provenance. Normal errors: 401/403 auth/scope, 422 identifiers/body, 404 unknown model/file, 409 browser handoff, 413 byte bound, 415 unsupported/invalid model, 429 rate/concurrency, 502 unsafe/unavailable provider. Search exposes upstream failure in source status rather than fabricated results.

## Live evidence

Verified directly from this runtime, then through the implemented FastAPI routes with a disposable scratch database (UTC 2026-12-05; no production restart/deploy, no printer operations):

1. Public `POST https://api.printables.com/graphql/`, `searchPrints2(query:"benchy",limit:2)` returned HTTP 200 with print `3161`, title `3D BENCHY`, author `Prusa Research`, license `Creative Commons — Public Domain`; also print `1192178`.
2. Public `print(id:3161){id name license{name} user{publicUsername} stls{id name}}` returned HTTP 200 and file `49068`, `3dbenchy.stl`.
3. Public `getDownloadLink(id:"49068",printId:"3161",fileType:stl,source:model_detail)` returned `ok:true` and `https://files.printables.com/media/prints/3161/stls/123914_1f1d8ca1-252a-4770-846f-52f1208d193d/3dbenchy.stl`.
4. That exact URL returned HTTP 200, `application/sla`, **11,285,384 bytes**, SHA-256 **`6ab57f1c3f8e86bc3cbd302c6fa6270acf06277c6335454e922419c25d42e97e`**.
5. Anonymous MakerWorld `GET https://api.bambulab.com/v1/search-service/select/design2?keyword=benchy&limit=2` returned HTTP 200, total 3203 at the time, first design `40146`, `Benchy Bambu Pla Basic`, `Bambu Lab`, license `BY-ND`.
6. Anonymous design `40146` detail and instances both returned HTTP 200; `modelId=US2262720d55a8f6`, first `profileId=21931235`. Anonymous `GET /v1/iot-service/api/user/profile/21931235?model_id=US2262720d55a8f6` returned **401** `{"code":4,"error":"Please login.","message":""}`. No token guessing or authenticated request was attempted.
7. Implemented `GET /models/search?q=benchy` returned HTTP 200, 40 normalized items, both source statuses as above, `has_more:true`. `GET /models/printables/3161/files` returned the real file. `POST /models/import` returned HTTP 201 with the exact SHA/size above and `kind:stl`. Stored bytes were independently hashed; project and attribution were read back after closing and recreating the app on that scratch database.

The third-party [plugin handoff](https://github.com/tommasobbianchi/OrcaSlicer-Model-Search-Plugin/blob/main/HANDOFF.md) and [implementation](https://github.com/tommasobbianchi/OrcaSlicer-Model-Search-Plugin/blob/main/search_engine.py) were discovery leads only. Live responses, not their claims, establish the capabilities above. These are public but undocumented provider APIs and can change. No authorized MakerWorld download is claimed; new CDN origins require explicit review and live evidence.

## Tests and integration

Run `.venv/bin/python -m pytest tests/api/test_model_sources.py -q` (37 tests) for mocked-network regression coverage: scopes, original-byte preservation, content classification, attribution/idempotency, unsafe provider identifiers/URLs/paths/names, DNS/private-address rejection, rejected redirects, byte limits with and without Content-Length, timeout/deadline, source failure/malformed responses, thumbnail origins, rate/concurrency, and OpenAPI shapes. Network mocks are test fixtures, never production fallback data.

The generated `packages/contracts/openapi.json` must be regenerated by the integrating agent after all backend changes (including concurrent slicing work); `test_openapi_export_is_current` intentionally detects a stale export. This provider change does not own that shared generated artifact.
