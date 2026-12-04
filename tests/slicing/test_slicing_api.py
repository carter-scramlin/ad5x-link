import time
from fastapi import FastAPI
from fastapi.testclient import TestClient
from services.api.auth import Store
from services.api.projects import install_projects
from services.worker import pancake
from tests.slicing.test_pancake import fake_engine


def test_uploaded_original_slice_poll_download_and_snapshot_roundtrip(tmp_path):
    from services.api.slicing import install_slicing
    transport, calls, selection = fake_engine()
    app = FastAPI()
    store = Store(tmp_path)
    def authorize(header, scope):
        from fastapi import HTTPException
        if header != 'Bearer test':
            raise HTTPException(401)
    install_projects(app, store, authorize)
    worker = pancake.Pancake('http://engine', tmp_path / 'slices', transport=transport, poll_seconds=0)
    manager = install_slicing(app, store, authorize, worker=worker)
    with TestClient(app) as c:
        assert c.get('/api/v1/slicing/profiles').status_code == 401
        h = {'Authorization': 'Bearer test'}
        response = c.post('/api/v1/slicing/snapshots', headers=h, json={'selection': selection, 'nozzle': 0.4})
        assert response.status_code == 201, response.text
        snapshot_id = response.json()['id']
        export = c.get('/api/v1/slicing/snapshots/' + snapshot_id, headers=h).json()
        assert c.post('/api/v1/slicing/snapshots/import', headers=h, json=export).json()['id'] == snapshot_id
        model = b'solid tiny\nfacet normal 0 0 0\nendsolid tiny\n'
        project = c.post('/api/v1/projects', headers=h, files={'file': ('test.stl', model)}).json()
        response = c.post('/api/v1/projects/' + project['id'] + '/slices', headers=h, json={'snapshot_id': snapshot_id})
        assert response.status_code == 202, response.text
        sid = response.json()['id']
        for _ in range(100):
            value = c.get('/api/v1/slices/' + sid, headers=h).json()
            if value['status'] != 'slicing': break
            time.sleep(.01)
        assert value['status'] == 'completed', value
        assert value['physical_printer_eligible'] is False
        assert c.get('/api/v1/slices/' + sid + '/artifact', headers=h).status_code == 200
        assert c.get('/api/v1/slices/' + sid + '/preview', headers=h).json()['segments']
        assert c.get('/api/v1/slices/' + sid + '/metadata', headers=h).json()['test_fixture'] is True
    manager.close()
