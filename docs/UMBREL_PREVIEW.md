# Umbrel Preview deployment checkpoint

The redesign is a separate CarterCloud app, `cartercloud-ad5x-link-preview`, on port **8394**. The existing `cartercloud-ad5x-link` beta, its database, source, workflows and port are preserved. Image namespace: `ghcr.io/carter-scramlin/ad5x-link-preview`.

## Published and installed

- Source repository: https://github.com/carter-scramlin/ad5x-link
- Store pull request: https://github.com/carter-scramlin/umbrel-cloud-store/pull/2 (merged).
- Deployed source commit: `12e9dadc8087fab8e5594e5942048a2ce15a838a`.
- Deployed image digest: `sha256:076e3adbae3477170a3d519c941bffd05da45344a96ead08001bcaddf496aec0`.
- Actual image/runtime/publication run: https://github.com/carter-scramlin/ad5x-link/actions/runs/47556714950 — passed.
- Source Checks: https://github.com/carter-scramlin/ad5x-link/actions/runs/47556714933 — passed.
- Independently read anonymous registry manifest/config; verified digest, `linux/amd64`, nonroot user and source/revision labels. No ARM qualification is implied.
- Authoritative Umbrel manifest schema, raw/rendered Compose schemas and actual Compose config passed. Six packaging tests and independent security/logic reviews passed.
- Umbrel MCP reports installed version `0.1.0-dev.2`, state `ready`, URL `http://umbrel.local:8394`; LAN equivalent `http://10.0.0.19:8394`.
- Native readback confirms generated application credential acceptance, missing/wrong-token rejection, protected public proxy redirect, private persistent storage, default mock/empty printer origin, and dependency on the existing Pancake instance only.
- Real native browser search/import saved Printables model `3161`, file `49068`, `3dbenchy.stl`, 11,285,384 bytes, content ID `6ab57f1c3f8e86bc3cbd302c6fa6270acf06277c6335454e922419c25d42e97e` with source/author/license attribution.
- Restarted only this newly installed preview. Exact imported metadata/provenance and stable app credential survived; missing/wrong tokens were rejected afterward. Native original bytes were not read directly. Actual-image CI separately verifies exact original bytes/hash across restart and container recreation against the same owned volume.
- Private credentials remain outside source, verification output and evidence. Native lifecycle evidence is in the operator's durable `artifacts/ad5x-native-preview/native-lifecycle.json`.

## Slicing compatibility gate

Native installation revealed an independently updated PancakeSlicer **0.5.11**, at image digest `sha256:9ad89e87979ffa490f9581fa027a0d30f2ca994edc3dd57511cc70661a7591e4`. The deployed adapter accepts only the previously verified 0.5.8 identity and therefore correctly fails closed with `engine_identity_mismatch`.

Qualification of 0.5.11 independently checked its source archive and complete binary/resources/source/publication identity against upstream release assets and the public tag. The full-tuple allowlist preserves the old identity and rejects mixed identities. Version 0.5.8 retains legacy multipart submission; verified 0.5.11 uses its required typed JSON submission. The parent reran both actual software-engine integration tests successfully, including per-job settings and unchanged library, plus the full Python suite: **530 passed, 2 skipped, 36 subtests**. This is not yet a deployed fix. Native browser qualification and a newly tested/digest-pinned deployment remain required. Do not downgrade, restart or reconfigure the existing Pancake app to accommodate this adapter.

## Test and audit boundaries

Before compatibility changes, full Python suite: 311 passed, 2 opt-in skipped, 36 subtests; web: 160 passed, build passed, four responsive widths passed. Cross-realm download tests exercise actual MIME/size/bytes on Node 22.20.0 and Node 26.12.1.

Vite is 7.3.8 and Vitest 3.2.7. Production-only npm audit returned zero findings. The full developer dependency audit retains one moderate and two critical affected package records, including Vitest 3's unpatched tinypool 1.x. Those Node dependencies are absent from the final static production image, but remain a developer/CI risk requiring a controlled Vitest 4 migration rather than a forced transitive override.

## Safety boundary

Software slicing, native installation and upstream qualification are not physical-printer qualification. Printer upload/start/control and filament actions remain disabled. No physical printer mutation was performed. Dashboard login and app bearer authentication remain independently enabled; retrieve the generated app password from Umbrel's credentials dialog rather than putting it in documentation or sharing it with clients.
