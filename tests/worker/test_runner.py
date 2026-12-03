import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'services' / 'worker'))
from runner import Runner, RunnerConfig


class RunnerTests(unittest.TestCase):
    def test_profile_input_is_bounded_before_parsing_or_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = Runner(RunnerConfig(argv=(sys.executable, '-c', 'pass'), engine_version='test'), Path(directory))
            cases = ({'printer': b' ' * (1024 * 1024 + 1)}, {str(i): b'{}' for i in range(17)}, {'x' * 65: b'{}'})
            for profiles in cases:
                with self.subTest(size=len(profiles)), self.assertRaisesRegex(ValueError, 'profile_limits'):
                    runner.run(profiles)
            self.assertEqual(list(Path(directory).glob('run-*')), [])

    def test_malformed_profile_json_has_controlled_error_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = Runner(RunnerConfig(argv=(sys.executable, '-c', 'pass'), engine_version='test'), Path(directory))
            for raw in (b'{', b'\xff'):
                with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, '^profile_invalid_json$'):
                    runner.run({'printer': raw})
            self.assertEqual(list(Path(directory).glob('run-*')), [])

    def test_profile_nesting_is_bounded_with_controlled_error(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = Runner(RunnerConfig(argv=(sys.executable, '-c', 'pass'), engine_version='test'), Path(directory))
            for depth in (65, 10000):
                raw = b'[' * depth + b'0' + b']' * depth
                with self.subTest(depth=depth), self.assertRaisesRegex(ValueError, '^profile_nesting_limit$'):
                    runner.run({'printer': raw})
            self.assertEqual(list(Path(directory).glob('run-*')), [])
            raw = b'[' * 64 + b'0' + b']' * 64
            self.assertEqual(runner.run({'printer': raw}).status, 'completed')
            # Brackets and braces inside strings do not count as containers.
            raw = json.dumps({'label': '[' * 100 + '{' * 100}).encode()
            self.assertEqual(runner.run({'printer': raw}).status, 'completed')

    def test_precancelled_run_does_not_spawn(self):
        import threading
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory) / 'spawned'
            cancel = threading.Event()
            cancel.set()
            config = RunnerConfig(argv=(sys.executable, '-c', f'from pathlib import Path; Path({str(marker)!r}).touch()'), engine_version='test')
            result = Runner(config, Path(directory)).run({}, cancel=cancel)
            self.assertEqual(result.status, 'cancelled')
            self.assertFalse(marker.exists())
            self.assertIsNone(result.returncode)

    def test_invalid_server_configuration_is_rejected(self):
        for changes in ({'argv': ('python3',)}, {'argv': 'python3'}, {'timeout_seconds': 0}, {'timeout_seconds': float('nan')}, {'max_log_bytes': -1}, {'max_log_bytes': 1000000000}, {'engine_version': ''}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                values = dict(argv=(sys.executable, '-c', 'pass'), engine_version='test')
                values.update(changes)
                RunnerConfig(**values)

    def test_rejects_nested_profile_host_scripts_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            runner = Runner(RunnerConfig(argv=(sys.executable, '-c', 'raise RuntimeError("must not run")'), engine_version='test'), Path(directory))
            for key in ('post_process', 'post-process', 'PostProcess', 'post_processing_scripts', 'before_slice_script', 'command'):
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'profile_script_forbidden'):
                    runner.run({'process': json.dumps({'nested': [{key: 'touch /unsafe'}]}).encode()})
            self.assertEqual(list(Path(directory).glob('run-*')), [])

    def test_snapshot_preserves_exact_profile_bytes_and_engine_identity(self):
        import base64
        with tempfile.TemporaryDirectory() as directory:
            raw = b'{ "start_gcode": "G28", "nozzle_diameter": ["0.4"] }\n'
            config = RunnerConfig(argv=(sys.executable, '-c', 'print("test only")'), engine_version='test-v1')
            result = Runner(config, Path(directory)).run({'printer': raw})
            snapshot_raw = result.snapshot_path.read_bytes()
            snapshot = json.loads(snapshot_raw)
            self.assertEqual(result.snapshot_sha256, hashlib.sha256(snapshot_raw).hexdigest())
            self.assertEqual(base64.b64decode(snapshot['profiles']['printer']['bytes_base64']), raw)
            self.assertEqual(snapshot['profiles']['printer']['sha256'], hashlib.sha256(raw).hexdigest())
            self.assertEqual(snapshot['engine']['argv'], list(config.argv))
            self.assertEqual(snapshot['engine']['version'], 'test-v1')
            self.assertEqual(snapshot['engine']['executable_sha256'], hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest())
            self.assertEqual(snapshot['verification'], 'unverified')

    def test_one_slice_lock_shared_between_runner_instances(self):
        import fcntl
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = RunnerConfig(argv=(sys.executable, '-c', 'print("test process")'), engine_version='test')
            with (root / '.slice.lock').open('a+b') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                with self.assertRaisesRegex(RuntimeError, 'slice_busy'):
                    Runner(config, root).run({})
            self.assertEqual(Runner(config, root).run({}).status, 'completed')

    def test_cancel_running_process(self):
        import threading
        import time
        with tempfile.TemporaryDirectory() as directory:
            cancel = threading.Event()
            config = RunnerConfig(argv=(sys.executable, '-c', 'import time; time.sleep(30)'), engine_version='test')
            timer = threading.Timer(0.1, cancel.set)
            timer.start()
            try:
                start = time.monotonic()
                result = Runner(config, Path(directory)).run({}, cancel=cancel)
                self.assertEqual(result.status, 'cancelled')
                self.assertLess(time.monotonic() - start, 2)
            finally:
                timer.join()

    def test_timeout_kills_process_group_even_when_child_holds_pipe(self):
        import time
        with tempfile.TemporaryDirectory() as directory:
            config = RunnerConfig(argv=(sys.executable, '-c', 'import subprocess,sys,time; subprocess.Popen([sys.executable,"-c","import time; time.sleep(30)"]); time.sleep(30)'), engine_version='test', timeout_seconds=0.15)
            start = time.monotonic()
            result = Runner(config, Path(directory)).run({})
            self.assertEqual(result.status, 'timed_out')
            self.assertLess(time.monotonic() - start, 2)
            self.assertNotEqual(result.returncode, 0)

    def test_timeout_bounds_drain_when_escaped_descendant_holds_stdout(self):
        self._assert_escaped_descendant_drain_is_bounded(cancelled=False)

    def test_cancellation_bounds_drain_when_escaped_descendant_holds_stdout(self):
        self._assert_escaped_descendant_drain_is_bounded(cancelled=True)

    def _assert_escaped_descendant_drain_is_bounded(self, *, cancelled):
        import ctypes
        import os
        import signal
        import threading
        import time

        # Adopt and reap the harmless escaped grandchild, even on a RED failure.
        libc = ctypes.CDLL(None, use_errno=True)
        previous = ctypes.c_int()
        self.assertEqual(libc.prctl(37, ctypes.byref(previous), 0, 0, 0), 0)
        self.assertEqual(libc.prctl(36, 1, 0, 0, 0), 0)
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                pid_path = root / 'escaped.pid'
                child = 'import time; time.sleep(1.5)'
                script = (
                    'import subprocess,sys,time; from pathlib import Path; '
                    f'p=subprocess.Popen([sys.executable,"-c",{child!r}], start_new_session=True); '
                    f'Path({str(pid_path)!r}).write_text(str(p.pid)); '
                    'print("before termination", flush=True); time.sleep(30)'
                )
                cancel = threading.Event()
                def cancel_after_spawn():
                    deadline = time.monotonic() + 3
                    while not pid_path.exists() and time.monotonic() < deadline:
                        time.sleep(0.005)
                    time.sleep(0.15)
                    cancel.set()

                timer = threading.Thread(target=cancel_after_spawn) if cancelled else None
                config = RunnerConfig(argv=(sys.executable, '-c', script), engine_version='test',
                                      timeout_seconds=5 if cancelled else 0.15)
                try:
                    if timer:
                        timer.start()
                    start = time.monotonic()
                    result = Runner(config, root).run({}, cancel=cancel)
                    elapsed = time.monotonic() - start
                    self.assertTrue(pid_path.exists(), 'escaped descendant must actually start')
                    self.assertEqual(result.status, 'cancelled' if cancelled else 'timed_out')
                    self.assertLess(elapsed, 0.8, 'inherited stdout must not extend cleanup indefinitely')
                    self.assertIn(b'before termination', result.log_path.read_bytes())
                    # The runner cannot kill a new-session descendant: containment is external.
                    os.kill(int(pid_path.read_text()), 0)
                    next_config = RunnerConfig(argv=(sys.executable, '-c', 'pass'), engine_version='test')
                    self.assertEqual(Runner(next_config, root).run({}).status, 'completed')
                finally:
                    if timer:
                        timer.join()
                    if pid_path.exists():
                        pid = int(pid_path.read_text())
                        try:
                            os.kill(pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        os.waitpid(pid, 0)
        finally:
            self.assertEqual(libc.prctl(36, previous.value, 0, 0, 0), 0)

    def test_log_is_bounded_without_blocking_noisy_child(self):
        with tempfile.TemporaryDirectory() as directory:
            config = RunnerConfig(argv=(sys.executable, '-c', 'import os; os.write(1, b"x" * 300000); os.write(2, b"y" * 300000)'), engine_version='test', max_log_bytes=1024)
            result = Runner(config, Path(directory)).run({})
            self.assertEqual(result.status, 'completed')
            self.assertEqual(result.log_path.stat().st_size, 1024)
            self.assertTrue(result.log_truncated)

    def test_fixed_server_argv_runs_literal_arguments_and_reports_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            config = RunnerConfig(argv=(sys.executable, '-c', 'import sys; print(sys.argv[1]); sys.exit(7)', '$(touch SHOULD_NOT_EXIST)'), engine_version='test-process-v1')
            result = Runner(config, Path(directory)).run({})
            self.assertEqual(result.status, 'failed')
            self.assertEqual(result.returncode, 7)
            self.assertIn(b'$(touch SHOULD_NOT_EXIST)', result.log_path.read_bytes())
            self.assertFalse((Path(directory) / 'SHOULD_NOT_EXIST').exists())
            self.assertFalse(result.physical_printer_eligible)


if __name__ == '__main__':
    unittest.main()
