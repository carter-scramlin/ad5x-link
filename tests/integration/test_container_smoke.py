"""Docker/HTTP harness regressions, not evidence of a live image run."""
import hashlib
import io
import json
from contextlib import ExitStack, contextmanager
from email import policy
from email.parser import BytesParser
from email.message import Message
from urllib.parse import urlsplit
import unittest
import urllib.error
from unittest.mock import patch
from tests.integration import container_smoke


class Harness:
    def __init__(self, *, empty_library=False, lose_at=None, corrupt_at=None, accept_invalid_at=None):
        self.empty_library = empty_library
        self.lose_at = lose_at
        self.corrupt_at = corrupt_at
        self.accept_invalid_at = accept_invalid_at
        self.phase = 0
        self.starts = []
        self.commands = []
        self.requests = []
        self.ports = []
        self.original = None
        self.project = None
        self.denials = []
        self.cleanup_commands = []
        self.cleanup_fail = False

    def cleanup(self, command, **kwargs):
        self.cleanup_commands.append(command)
        return container_smoke.subprocess.CompletedProcess(command, int(self.cleanup_fail), '', 'cleanup failed')

    def docker(self, *args):
        self.commands.append(args)
        if args[0] == 'restart':
            self.phase = 1
        if args[0] == 'inspect':
            if args[2] == '{{.Config.User}}':
                return '10001:10001'
            port = str(41000 + self.phase * 1000)
            self.ports.append(port)
            return json.dumps({'8080/tcp': [{'HostIp': '127.0.0.1', 'HostPort': port}]})
        if args[0] == 'exec':
            # Model the readback from a fake owned file; this is not live-image
            # evidence. No local or live container files are read by this harness.
            self.assert_original_command(args)
            assert isinstance(self.original, bytes)
            return (b'corrupted original' if self.phase == self.corrupt_at else self.original).hex()
        return 'owned-resource'

    def assert_original_command(self, args):
        assert self.project is not None
        assert '/data/objects/' + self.project['id'] in args[-1]

    def start(self, command, env):
        self.commands.append(tuple(command[1:]))
        self.starts.append((command, env))
        if len(self.starts) > 1:
            self.phase = 2

    def urlopen(self, request, timeout):
        path = urlsplit(request.full_url).path
        assert urlsplit(request.full_url).port == 41000 + self.phase * 1000, 'stale dynamic binding'
        self.requests.append((self.phase, path, request.get_method()))
        if path in ('/', '/api/v1/health/live'):
            return io.BytesIO(b'<html></html>')
        assert path == '/api/v1/projects' or path.startswith('/api/v1/projects/'), 'printer/slicer call'
        token = self.starts[0][1]['AD5X_ADMIN_TOKEN']
        if request.get_header('Authorization') != 'Bearer ' + token:
            if self.phase == self.accept_invalid_at and request.has_header('Authorization'):
                return io.BytesIO(b'{"projects":[]}')
            self.denials.append((self.phase, request.get_header('Authorization')))
            raise urllib.error.HTTPError(request.full_url, 401, 'Unauthorized', Message(), io.BytesIO())
        if request.get_method() == 'POST':
            message = BytesParser(policy=policy.default).parsebytes(
                ('Content-Type: ' + request.get_header('Content-type') + '\r\n\r\n').encode() + request.data)
            parts = list(message.iter_parts())
            assert len(parts) == 1 and parts[0].get_param('name', header='content-disposition') == 'file'
            self.original = parts[0].get_payload(decode=True)
            assert isinstance(self.original, bytes)
            assert self.original.startswith(b'solid ') and b'facet normal ' in self.original and b'endsolid' in self.original
            self.project = {'id': hashlib.sha256(self.original).hexdigest(),
                            'filename': parts[0].get_filename(), 'kind': 'stl', 'size': len(self.original), 'plates': []}
            return io.BytesIO(json.dumps(self.project).encode())
        present = self.project is not None and not self.empty_library and self.phase != self.lose_at
        if path == '/api/v1/projects':
            return io.BytesIO(json.dumps({'projects': [self.project] if present else []}).encode())
        if not present:
            raise urllib.error.HTTPError(request.full_url, 404, 'Not found', Message(), io.BytesIO())
        return io.BytesIO(json.dumps(self.project).encode())

    @contextmanager
    def patched(self):
        with ExitStack() as stack:
            stack.enter_context(patch.object(container_smoke, 'docker', side_effect=self.docker))
            stack.enter_context(patch.object(container_smoke.subprocess, 'check_call', side_effect=self.start))
            stack.enter_context(patch.object(container_smoke.subprocess, 'run', side_effect=self.cleanup))
            stack.enter_context(patch.object(container_smoke.urllib.request, 'urlopen', side_effect=self.urlopen))
            stack.enter_context(patch.object(container_smoke.time, 'sleep'))
            yield


class ContainerHarnessTests(unittest.TestCase):
    def test_state_loss_after_restart_or_recreation_fails_without_success(self):
        for phase in (1, 2):
            with self.subTest(phase=phase):
                harness = Harness(lose_at=phase)
                output = io.StringIO()
                with harness.patched(), patch('sys.stdout', output), self.assertRaisesRegex(AssertionError, 'Persistent project'):
                    container_smoke.main('local-ci-image')
                self.assertNotIn('"container_smoke": "passed"', output.getvalue())
                self.assertEqual(len(harness.cleanup_commands), 3)

    def test_corrupted_original_after_restart_or_recreation_fails(self):
        for phase in (1, 2):
            with self.subTest(phase=phase):
                harness = Harness(corrupt_at=phase)
                with harness.patched(), self.assertRaisesRegex(AssertionError, 'original bytes'):
                    container_smoke.main('local-ci-image')

    def test_accepted_invalid_authentication_fails_at_every_lifecycle_phase(self):
        for phase in range(3):
            with self.subTest(phase=phase):
                harness = Harness(accept_invalid_at=phase)
                with harness.patched(), self.assertRaisesRegex(AssertionError, 'access was accepted'):
                    container_smoke.main('local-ci-image')

    def test_named_initialization_helper_and_only_owned_resource_cleanup(self):
        harness = Harness()
        with harness.patched():
            container_smoke.main('local-ci-image')
        init = next(c for c in harness.commands if c[0] == 'run' and '--entrypoint' in c)
        self.assertIn('--name', init)
        helper = init[init.index('--name') + 1]
        application = harness.starts[0][0][harness.starts[0][0].index('--name') + 1]
        self.assertEqual(helper, application + '-init')
        self.assertEqual(harness.cleanup_commands, [
            ['docker', 'rm', '--force', application],
            ['docker', 'rm', '--force', helper],
            ['docker', 'volume', 'rm', application + '-data'],
        ])

    def test_cleanup_failure_fails_gate_without_printing_success(self):
        harness = Harness()
        harness.cleanup_fail = True
        output = io.StringIO()
        with harness.patched(), patch('sys.stdout', output), self.assertRaisesRegex(RuntimeError, 'cleanup'):
            container_smoke.main('local-ci-image')
        self.assertNotIn('"container_smoke": "passed"', output.getvalue())

    def test_cleanup_failure_reports_without_masking_original_exception(self):
        harness = Harness(empty_library=True)
        harness.cleanup_fail = True
        errors = io.StringIO()
        with harness.patched(), patch('sys.stderr', errors), self.assertRaisesRegex(AssertionError, 'Persistent project'):
            container_smoke.main('local-ci-image')
        self.assertIn('cleanup', errors.getvalue())
        self.assertEqual(len(harness.cleanup_commands), 3)

    def test_empty_library_cannot_claim_persistence(self):
        harness = Harness(empty_library=True)
        with harness.patched(), self.assertRaises(AssertionError):
            container_smoke.main('local-ci-image')

    def test_restart_uses_observed_current_port_not_original_dynamic_binding(self):
        harness = Harness()
        with harness.patched():
            container_smoke.main('local-ci-image')
        self.assertEqual(harness.ports, ['41000', '42000', '43000'])
        self.assertEqual(len(harness.starts), 2)
        mounts = [command[command.index('--volume') + 1] for command, _ in harness.starts]
        self.assertEqual(mounts[0], mounts[1])
        assert harness.project is not None
        for phase in range(3):
            self.assertIn((phase, '/api/v1/projects/' + harness.project['id'], 'GET'), harness.requests)
        self.assertEqual(len([c for c in harness.commands if c[0] == 'exec']), 3)
        self.assertEqual(len([r for r in harness.requests if r[2] == 'POST']), 1)

    def test_missing_and_wrong_token_denied_in_every_lifecycle_phase(self):
        harness = Harness()
        with harness.patched():
            container_smoke.main('local-ci-image')
        for phase in range(3):
            attempts = [auth for step, auth in harness.denials if step == phase]
            self.assertEqual(len(attempts), 2)
            self.assertIn(None, attempts)
            self.assertTrue(any(auth is not None for auth in attempts))
