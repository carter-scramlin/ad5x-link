import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


class DeploymentTests(unittest.TestCase):
    def test_static_shell_and_api_share_origin(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'index.html').write_text('<html>AD5X Link shell</html>')
            with patch.dict(os.environ, {'AD5X_DATA_DIR': str(root / 'data'), 'AD5X_MODE': 'mock'}):
                self.assertTrue(Path('deploy/server.py').exists(), 'same-origin deployment entry is missing')
                from deploy.server import create_server
                from fastapi.testclient import TestClient
                with TestClient(create_server(root)) as client:
                    self.assertEqual(client.get('/').status_code, 200)
                    self.assertIn('AD5X Link shell', client.get('/').text)
                    self.assertEqual(client.get('/api/v1/health/live').json(), {'status': 'alive'})
                    self.assertEqual(client.get('/api/v1/not-a-route').status_code, 404)
