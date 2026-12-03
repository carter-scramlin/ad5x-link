import json
import subprocess
import sys
from services.api.app import create_app


def test_export_command(tmp_path):
    path = tmp_path / 'openapi.json'
    result = subprocess.run([sys.executable, '-m', 'services.api.export_openapi', '--output', str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert json.loads(path.read_text()) == create_app().openapi()
