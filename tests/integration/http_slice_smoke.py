"""Operator-run real HTTP app → native planar engine test. Never sends to a printer."""
import hashlib
import json
from pathlib import Path
import time
import httpx
from services.worker.pancake_smoke import cube_stl

root = Path(__file__).resolve().parents[2]
private = dict(line.split('=', 1) for line in (root / 'runtime/dev.env').read_text().splitlines())
with httpx.Client(base_url='http://127.0.0.1:18393', headers={'Authorization': 'Bearer ' + private['AD5X_ADMIN_TOKEN']}, timeout=30, trust_env=False) as client:
    assert client.get('/api/v1/capabilities').json()['slicing'] is True
    response = client.get('/api/v1/slicing/profiles')
    response.raise_for_status()
    document = response.json()['library']['document']
    printers = [p for p in document['printers'] if p.get('model') == 'Flashforge AD5X']
    assert len(printers) == 1, 'explicit operator profile choice required'
    printer = printers[0]
    selection = {'printer': printer['id'], 'filaments': [printer['slots'][0]['filament']], 'slots': [printer['slots'][0]['id']], 'print': printer['process'], 'layerHeight': 0.2}
    response = client.post('/api/v1/slicing/snapshots', json={'selection': selection, 'nozzle': printer['nozzles'][0]['diameter']})
    response.raise_for_status()
    snapshot = response.json()['id']
    response = client.post('/api/v1/projects', files={'file': ('application-native-slice-test.stl', cube_stl())})
    response.raise_for_status()
    project = response.json()['id']
    response = client.post(f'/api/v1/projects/{project}/slices', json={'snapshot_id': snapshot})
    response.raise_for_status()
    identifier = response.json()['id']
    deadline = time.monotonic() + 150
    while True:
        response = client.get(f'/api/v1/slices/{identifier}')
        response.raise_for_status()
        state = response.json()
        if state['status'] != 'slicing': break
        assert time.monotonic() < deadline
        time.sleep(.2)
    assert state['status'] == 'completed', state
    artifact = client.get(f'/api/v1/slices/{identifier}/artifact')
    artifact.raise_for_status()
    assert hashlib.sha256(artifact.content).hexdigest() == state['artifact_sha256']
    preview = client.get(f'/api/v1/slices/{identifier}/preview').json()
    assert preview['segments'] and state['physical_printer_eligible'] is False
    evidence = {'slice_id': identifier, 'project_id': project, 'snapshot_id': snapshot, 'artifact_bytes': len(artifact.content), 'artifact_sha256': state['artifact_sha256'], 'preview_segments': len(preview['segments']), 'physical_printer_eligible': False, 'printer_mutations': 0}
    (root / 'runtime/main-app-slice-evidence.json').write_text(json.dumps(evidence, indent=2))
    print(json.dumps(evidence, indent=2))
