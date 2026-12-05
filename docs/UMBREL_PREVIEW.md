# Umbrel Preview deployment checkpoint

This redesign is separate from the older bundled beta in CarterCloud. The intended fresh-install ID is `cartercloud-ad5x-link-preview`; do not replace the existing `cartercloud-ad5x-link` entry or reuse its database. The preview image namespace is `ghcr.io/carter-scramlin/ad5x-link-preview`.

## Executed verification

- Source repository: https://github.com/carter-scramlin/ad5x-link
- Local full Python suite after harness fixes: 311 passed, 2 opt-in skipped, 36 subtests passed.
- Web tests: 160 passed; TypeScript/Vite build passed; four responsive browser widths passed after starting the required local server.
- Cross-realm artifact-download tests were reproduced and repaired on Node 22.20.0, and exercised on Node 26.12.1. They verify actual MIME type, size and bytes rather than assuming a particular Blob realm.
- GitHub run 47554674844 built the actual container and passed startup, nonroot/read-only-root operation, unauthenticated-access rejection, authenticated library access and restart checks. Docker assigned host port 32768 initially and 32769 after restart; the harness now observes the current binding. Its regression test is explicitly mocked and does not replace this real container result. Independent review correctly found that comparing empty libraries before/after restart did not establish durable storage. A strengthened gate must write and read back a real harmless model across both restart and container recreation against the same volume before claiming persistence.
- Preview image tags include the complete source commit SHA; installation must additionally pin the published digest rather than consume a mutable development tag.
- The same run could not upload into the pre-existing legacy image namespace (`permission_denied: write_package`). A separate preview image namespace avoids changing that legacy package's access settings. Successful publication and anonymous pull must still be read back.

## Dependency audit boundaries

Vite was updated to 7.3.8 and Vitest to 3.2.7. The production-only npm audit returned zero findings. The full developer dependency audit still reports one moderate and two critical affected package records, including Vitest 3's unpatched tinypool 1.x dependency. Those records are not shipped in the final static web image, but remain a developer/CI risk and must not be described as an entirely clean dependency audit. Remediation requires a controlled Vitest 4 migration rather than an incompatible forced transitive override.

## Remaining qualification

A successful image build is not an Umbrel installation. Verify the preview image digest/provenance and anonymous pull, package schema and Compose, then native installation readiness, private generated credential login, persistence and existing Pancake connectivity. Never claim a physical print: printer upload/start/control remain disabled. No existing app or its configuration should be replaced for this fresh preview install.
