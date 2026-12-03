"""Internal fixed-command runner. No printer transport or verified slicing adapter."""
from dataclasses import dataclass
from pathlib import Path
import base64
import hashlib
import json
import fcntl
import os
import selectors
import signal
import subprocess
import tempfile
import time


@dataclass(frozen=True)
class RunnerConfig:
    argv: tuple[str, ...]
    engine_version: str
    max_log_bytes: int = 65536
    timeout_seconds: float = 60

    def __post_init__(self):
        if not isinstance(self.argv, tuple) or not self.argv or not all(isinstance(arg, str) and '\x00' not in arg for arg in self.argv) or not Path(self.argv[0]).is_absolute():
            raise ValueError('server_argv_requires_absolute_executable')
        if not self.engine_version or not (0 < self.timeout_seconds <= 86400):
            raise ValueError('invalid_engine_version_or_timeout')
        if not isinstance(self.max_log_bytes, int) or not (0 <= self.max_log_bytes <= 16 * 1024 * 1024):
            raise ValueError('invalid_log_limit')


@dataclass(frozen=True)
class RunResult:
    status: str
    returncode: int | None
    log_path: Path
    snapshot_path: Path
    snapshot_sha256: str
    log_truncated: bool = False
    physical_printer_eligible: bool = False


class Runner:
    def __init__(self, config: RunnerConfig, root: Path):
        self.config = config
        self.root = root

    def run(self, profiles, *, cancel=None):
        profiles = dict(profiles)
        if len(profiles) > 16 or any(not isinstance(name, str) or not 1 <= len(name) <= 64 or not isinstance(raw, bytes) or len(raw) > 1024 * 1024 for name, raw in profiles.items()):
            raise ValueError('profile_limits')
        for raw in profiles.values():
            try:
                value = json.loads(raw)
            except RecursionError:
                raise ValueError('profile_nesting_limit') from None
            except (ValueError, UnicodeError):
                raise ValueError('profile_invalid_json') from None
            self._validate_profile(value)
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / '.slice.lock').open('a+b') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('slice_busy') from None
            return self._run_locked(profiles, cancel=cancel)

    def _run_locked(self, profiles, *, cancel):
        directory = Path(tempfile.mkdtemp(prefix='run-', dir=self.root))
        snapshot_path = directory / 'identity.json'
        snapshot = {
            'engine': {'argv': list(self.config.argv), 'version': self.config.engine_version,
                       'executable_sha256': hashlib.sha256(Path(self.config.argv[0]).read_bytes()).hexdigest()},
            'profiles': {name: {'bytes_base64': base64.b64encode(raw).decode('ascii'),
                                'sha256': hashlib.sha256(raw).hexdigest()} for name, raw in profiles.items()},
            'verification': 'unverified',
        }
        snapshot_raw = json.dumps(snapshot, sort_keys=True, separators=(',', ':')).encode()
        snapshot_path.write_bytes(snapshot_raw)
        snapshot_hash = hashlib.sha256(snapshot_raw).hexdigest()
        log_path = directory / 'process.log'
        truncated = False
        written = 0
        status = None
        with log_path.open('wb') as log:
            if cancel is not None and cancel.is_set():
                return RunResult('cancelled', None, log_path, snapshot_path, snapshot_hash)
            process = subprocess.Popen(self.config.argv, cwd=directory, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, shell=False, start_new_session=True)
            assert process.stdout is not None
            deadline = time.monotonic() + self.config.timeout_seconds
            drain_deadline = None
            try:
                with process.stdout, selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while selector.get_map() or process.poll() is None:
                        if status is None and cancel is not None and cancel.is_set():
                            status = 'cancelled'
                            self._kill_group(process)
                        if status is None and time.monotonic() >= deadline:
                            status = 'timed_out'
                            self._kill_group(process)
                        if status is not None:
                            if drain_deadline is None:
                                drain_deadline = time.monotonic() + 0.1
                            if time.monotonic() >= drain_deadline:
                                # Escaped sessions may retain stdout indefinitely. This
                                # bounds pipe cleanup, not descendant containment.
                                if selector.get_map():
                                    selector.unregister(process.stdout)
                                    process.stdout.close()
                                    truncated = True
                                break
                        for key, _ in selector.select(0.02):
                            chunk = os.read(key.fd, 8192)
                            if not chunk:
                                selector.unregister(key.fd)
                                continue
                            remaining = max(0, self.config.max_log_bytes - written)
                            log.write(chunk[:remaining])
                            written += min(len(chunk), remaining)
                            truncated |= len(chunk) > remaining
                process.wait()
            finally:
                self._kill_group(process)
                process.wait()
        return RunResult(status or ('completed' if process.returncode == 0 else 'failed'), process.returncode, log_path, snapshot_path, snapshot_hash, truncated)

    @classmethod
    def _validate_profile(cls, value, depth=0):
        if isinstance(value, (dict, list)) and depth >= 64:
            raise ValueError('profile_nesting_limit')
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = ''.join(c for c in key.lower() if c.isalnum())
                if 'postprocess' in normalized or 'script' in normalized or 'command' in normalized:
                    if child not in (None, '', [], False):
                        raise ValueError('profile_script_forbidden')
                cls._validate_profile(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                cls._validate_profile(child, depth + 1)

    @staticmethod
    def _kill_group(process):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
