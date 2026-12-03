# Worker regression tests

Run from the repository root:

```sh
python -m unittest discover -s tests/worker -v
```

The escaped-session regressions cover both timeout and cancellation. A harmless
Python descendant starts a new session, inherits stdout, and only sleeps for
1.5 seconds. The runner must return in under 0.8 seconds rather than wait for
that descendant's natural exit. The tests also check retained log output and
that a subsequent run can acquire the slice lock. On Linux, the test process
temporarily enables child-subreaper mode, then explicitly kills and reaps the
escaped PID in a finally block, including on assertion failure, and restores
the previous subreaper setting.

## Actual guarantees and limitations

- Timeout/cancellation kills the original process group and drains output for
  at most approximately 100 ms more (plus polling/scheduling and direct-child
  reaping). If stdout remains inherited, it is unregistered and closed rather
  than waiting for EOF. Abandoned output sets `log_truncated=True`.
- This is not process containment. A descendant that creates another session
  can survive the original process-group kill. Deployment must enforce process
  containment, resource limits, filesystem/network isolation, and cleanup (for
  example using a properly configured container/cgroup). These tests expressly
  do not claim the runner killed the escaped descendant.
- Timeout starts after process creation; executable hashing, snapshot writes,
  process creation, OS scheduling, and an uninterruptible direct-child wait are
  not hard real-time bounded by this pipe-drain fix.
- Malformed JSON/encoding is reported as `ValueError('profile_invalid_json')`.
  Profile validation allows at most 64 nested containers and reports deeper
  profiles as `ValueError('profile_nesting_limit')`; parser `RecursionError` is
  normalized to the same controlled nesting error. Parsing is still subject to
  the existing 1 MiB per-profile byte cap and occurs before depth validation.
- This suite exercises the internal fixed-command harness only. It proves
  neither real slicing compatibility nor physical-printer safety/eligibility.
