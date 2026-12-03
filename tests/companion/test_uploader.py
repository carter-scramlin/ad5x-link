import importlib.util
from pathlib import Path
import tempfile
import httpx
import unittest

ROOT = Path(__file__).resolve().parents[2]


class CompanionTests(unittest.TestCase):
    def test_remote_public_and_credential_urls_are_rejected(self):
        path = ROOT / 'integrations/companion/ad5x_upload.py'
        self.assertTrue(path.exists(), 'companion uploader is not implemented')
        spec = importlib.util.spec_from_file_location('ad5x_upload', path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for url in ['http://example.com', 'https://user:password@example.com', 'file:///etc/passwd', 'http://127.0.0.1/path', 'http://127.0.0.1/?token=oops']:
            with self.subTest(url=url), self.assertRaises(ValueError):
                mod.validate_server(url)
        self.assertEqual(mod.validate_server('http://10.0.0.19:8393/'), 'http://10.0.0.19:8393')
        self.assertEqual(mod.validate_server('https://my-umbrel.example'), 'https://my-umbrel.example')

    def test_upload_only_posts_project_and_never_prints(self):
        spec = importlib.util.spec_from_file_location('ad5x_upload', ROOT / 'integrations/companion/ad5x_upload.py')
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(hasattr(mod, 'upload'), 'upload-only workflow is missing')
        calls = []
        def handle(request):
            calls.append((request.method, request.url.path))
            self.assertEqual(request.headers['authorization'], 'Bearer test-scoped-token')
            self.assertIn(b'G1 X1', request.content)
            return httpx.Response(201, json={'id': 'project-123', 'kind': 'gcode'})
        with tempfile.TemporaryDirectory() as folder:
            artifact = Path(folder) / 'exported.gcode'
            artifact.write_text('; exported plate\nG1 X1\n')
            with httpx.Client(transport=httpx.MockTransport(handle)) as client:
                result = mod.upload('http://127.0.0.1:8393', 'test-scoped-token', artifact, client=client)
            self.assertEqual(result['id'], 'project-123')
        self.assertEqual(calls, [('POST', '/api/v1/projects')])

    def test_redirects_never_forward_bearer_to_another_origin(self):
        spec = importlib.util.spec_from_file_location('ad5x_upload', ROOT / 'integrations/companion/ad5x_upload.py')
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for status in (301, 302, 307, 308):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as folder:
                artifact = Path(folder) / 'exported.gcode'
                artifact.write_text('G1 X1\n')
                calls = []
                def handle(request):
                    calls.append(str(request.url))
                    return httpx.Response(status, headers={'Location': 'https://other.invalid/capture'})
                with httpx.Client(transport=httpx.MockTransport(handle), follow_redirects=True) as client:
                    with self.assertRaises(ValueError):
                        mod.upload('http://127.0.0.1:8393', 'test-scoped-token', artifact, client=client)
                self.assertEqual(calls, ['http://127.0.0.1:8393/api/v1/projects'])

    def test_cli_help_is_runnable_without_credentials(self):
        import subprocess
        import sys
        result = subprocess.run([sys.executable, str(ROOT / 'integrations/companion/ad5x_upload.py'), '--help'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0)
        self.assertIn('--server', result.stdout)
        self.assertIn('never starts', result.stdout)
