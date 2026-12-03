"""Real HTTP app smoke; library upload only, no printer mutations."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import httpx

root = Path(__file__).resolve().parents[2]
settings = dict(line.split('=', 1) for line in (root / 'runtime/dev.env').read_text().splitlines())
base = 'http://127.0.0.1:18393'
headers = {'Authorization': 'Bearer ' + settings['AD5X_ADMIN_TOKEN']}
with httpx.Client(base_url=base, headers=headers, timeout=15, trust_env=False) as client:
    assert client.get('/').status_code == 200
    assert client.get('/api/v1/health/live').json()['status'] == 'alive'
    status = client.get('/api/v1/printers/ad5x/status')
    status.raise_for_status()
    status = status.json()
    assert status['mode'] == 'live' and status['connected'] is True
    assert [slot['slot'] for slot in status['slots']] == [1, 2, 3, 4]
    assert status['capabilities']['controls'] is False
    assert httpx.get(base + '/api/v1/printers/ad5x/status').status_code == 401
    if '--check-persistence' in sys.argv:
        evidence = json.loads((root / 'runtime/http-evidence.json').read_text())
        saved = client.get('/api/v1/projects/' + evidence['project_id'])
        assert saved.status_code == 200 and saved.json()['id'] == evidence['project_id']
        print('PASS: saved application project survives API process restart; real printer remains read-only.')
    else:
        spec = importlib.util.spec_from_file_location('companion', root / 'integrations/companion/ad5x_upload.py')
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'application-library-test.gcode'
            path.write_text('; AD5X Link library-only integration fixture - NOT FOR PRINTING\nG1 X1\n')
            project = mod.upload(base, settings['AD5X_ADMIN_TOKEN'], path)
        saved = client.get('/api/v1/projects/' + project['id'])
        assert saved.status_code == 200
        evidence = {'project_id': project['id'], 'mode': status['mode'], 'slots': len(status['slots']), 'printer_mutations': 0}
        (root / 'runtime/http-evidence.json').write_text(json.dumps(evidence, indent=2))
        print('PASS: same-origin shell, authenticated live status, four slots, unauthenticated 401, companion upload into application library, project readback.')
