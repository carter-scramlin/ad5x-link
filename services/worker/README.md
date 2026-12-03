# Internal worker runner — not a slicing integration

Status: subprocess controls tested with **tiny Python test processes only**. No real engine is installed, selected, or smoke-tested by this component. Orca CLI is an **unverified adapter candidate**; no Orca flags or compatibility claims are implemented. Trident/Pancake selection remains pending source inspection and a real single-/multicolor smoke test.

## Interface and trust boundary

`Runner(RunnerConfig(argv=(absolute_executable, ...), engine_version='server-recorded-version'), persistent_worker_root).run(profiles, cancel=threading.Event())`

- Construct `RunnerConfig` exclusively from trusted server/deployment configuration. There is deliberately no per-request command, argv override, shell, URL, or engine selector. Do not deserialize client JSON into `RunnerConfig`.
- `profiles` maps short identity labels to **exact JSON bytes**, at most 16 profiles, 1 MiB each; names are not filesystem paths. Profiles are only validated and snapshotted, **not supplied to an engine yet**. Printer/process/nozzle reconciliation and trusted imported-project handling are future integration work.
- Nested nonempty post-processing/script/command settings are rejected, including spelling variants; custom start/end/filament-change G-code is retained as data. This is defense in depth, not a complete allowlist of every future engine option. A real adapter must inspect the installed engine's full script/external-resource surface and enforce a schema/allowlist before consuming untrusted projects.
- Fixed argv uses `shell=False`, a fresh working directory and POSIX process session. Combined stdout/stderr is continuously drained, retaining only the configured leading bytes on disk (default 64 KiB; max 16 MiB) and reporting truncation.
- Deadline (default 60 seconds; max 24 hours) and cancellation kill the process group with SIGKILL, then reap the direct child. Already-cancelled requests do not spawn. Progress remains indeterminate: no invented percentages.
- A nonblocking `flock` on `<worker_root>/.slice.lock` enforces one active run across runner instances/processes sharing that root. Busy requests raise `RuntimeError('slice_busy')`. All workers must use the same durable local root; this is not a distributed lock.
- `RunResult` contains status, exit code, log path, snapshot path/hash and truncation flag. `completed` means **test/engine process exit zero**, not a validated slice. `physical_printer_eligible` is always false. There is no mock slicing/G-code generation and no upload or printer actuation.
- Every attempted execution snapshots fixed argv, configured version label, executable SHA-256, and base64 exact profile bytes with individual SHA-256 hashes. The whole deterministic JSON snapshot has its own SHA-256. `verification` is always `unverified`; the configured version string is not independently queried. Keep engine binaries/images immutable to avoid executable replacement between hashing and exec. Snapshot is provenance, not a signed authenticity proof.

## Deployment work still required

This module is **not an OS security sandbox**. Enforce an unprivileged isolated container, read-only pinned engine and root filesystem, restricted mounts/network, CPU/memory/PID/output quotas and capability restrictions before any real adapter is enabled. Process-group termination does not contain a malicious process that deliberately escapes its group. Environment is currently inherited: deployment must not expose API/printer secrets to the worker.

The runner bounds its own per-run log and input snapshot sizes, not arbitrary files a child may produce or cumulative retained history. The host must enforce disk quotas and retention. Protect the worker root against untrusted symlinks/writes. No Docker socket, printer credentials or printer network access is needed. API integration, job persistence, engine artifacts/preview validation, resource sizing and actual slicing remain incomplete.

## Verification / TDD evidence

From repository root, system Python only:

```sh
python3 -m unittest discover -s tests/worker -v
```

Each vertical slice was introduced test-first, run RED, implemented, then rerun GREEN:

| Slice | Observed RED | GREEN suite size |
|---|---|---:|
| Fixed argv/exit/log and ineligibility | `ModuleNotFoundError: No module named 'runner'` (module absent) | 1 |
| Bounded noisy stdout/stderr | unexpected `max_log_bytes` configuration | 2 |
| Deadline/process group | unexpected `timeout_seconds` configuration | 3 |
| Running cancellation | unexpected `cancel` argument | 4 |
| Shared lock | `RuntimeError not raised` | 5 |
| Exact identity snapshot/hash | missing `snapshot_path` | 6 |
| Profile host-script rejection | `ValueError not raised` | 7 |
| Server config validation | `ValueError not raised` | 8 |
| Pre-cancellation/no spawn | `-9 is not None` (spawned then killed) | 9 |
| Profile input bounds | wrong JSON error / `ValueError not raised` | 10 |

Tests invoke actual harmless Python processes, including a sleeping subprocess tree and a noisy process. They do not substitute fabricated engine outputs for a real slice. A real engine smoke test and semantic comparison against proven AD5X desktop profiles remain required before M2 can be claimed.
