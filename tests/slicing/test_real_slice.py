"""Opt-in real integration. Setting URL authorizes a new isolated engine slice, NOT send."""
import hashlib
import json
import os
from pathlib import Path
import time

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from services.api.auth import Store
from services.api.projects import install_projects
from services.api.slicing import install_slicing
from services.worker.pancake import Pancake, canonical
from services.worker.pancake_smoke import cube_stl


@pytest.mark.skipif(not os.environ.get('AD5X_TEST_PANCAKE_URL'), reason='real engine opt-in required')
def test_real_original_upload_planar_slice_and_download(tmp_path):
    root = Path(os.environ.get('AD5X_TEST_EVIDENCE_DIR', str(tmp_path / 'slices')))
    worker = Pancake(os.environ['AD5X_TEST_PANCAKE_URL'], root)
    app = FastAPI()
    store = Store(tmp_path / 'api')
    def authorize(header, scope):
        if header != 'Bearer integration-test': raise HTTPException(401)
    install_projects(app, store, authorize)
    manager = install_slicing(app, store, authorize, worker=worker)
    try:
        with TestClient(app) as client:
            headers = {'Authorization': 'Bearer integration-test'}
            response = client.get('/api/v1/slicing/profiles', headers=headers)
            assert response.status_code == 200, response.text
            document = response.json()['library']['document']
            printers = [p for p in document['printers'] if p.get('model') == 'Flashforge AD5X']
            assert len(printers) == 1, 'explicit profile selection required'
            printer = printers[0]
            selection = {'printer': printer['id'], 'filaments': [printer['slots'][0]['filament']],
                         'slots': [printer['slots'][0]['id']], 'print': printer['process'], 'layerHeight': 0.2}
            response = client.post('/api/v1/slicing/snapshots', headers=headers,
                                   json={'selection': selection, 'nozzle': printer['nozzles'][0]['diameter']})
            assert response.status_code == 201, response.text
            snapshot_id = response.json()['id']
            model = cube_stl()
            response = client.post('/api/v1/projects', headers=headers, files={'file': ('tiny-real.stl', model)})
            assert response.status_code == 201, response.text
            project = response.json()
            response = client.post('/api/v1/projects/' + project['id'] + '/slices', headers=headers, json={'snapshot_id': snapshot_id})
            assert response.status_code == 202, response.text
            identifier = response.json()['id']
            deadline = time.monotonic() + 180
            while True:
                state = client.get('/api/v1/slices/' + identifier, headers=headers).json()
                if state['status'] != 'slicing': break
                assert time.monotonic() < deadline, state
                time.sleep(.2)
            assert state['status'] == 'completed', state
            artifact = client.get('/api/v1/slices/' + identifier + '/artifact', headers=headers)
            assert artifact.status_code == 200
            assert hashlib.sha256(artifact.content).hexdigest() == state['artifact_sha256']
            preview = client.get('/api/v1/slices/' + identifier + '/preview', headers=headers).json()
            assert len(preview['segments']) > 100
            metadata = client.get('/api/v1/slices/' + identifier + '/metadata', headers=headers).json()
            assert metadata['inputs']['mode'] == 'off'
            assert state['physical_printer_eligible'] is False
            summary = state | {'artifact_path': str(root / identifier / 'result.gcode'), 'profiles': selection,
                               'preview_segments': len(preview['segments']), 'layers': preview['layers']}
            (root / identifier / 'real-api-summary.json').write_bytes(canonical(summary))
            print(json.dumps(summary, indent=2))
    finally:
        manager.close()
