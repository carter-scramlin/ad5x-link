import io
import zipfile
import httpx
from fastapi.testclient import TestClient
from services.api.app import create_app


def test_utf16_entities_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    out = io.BytesIO()
    model = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE model [<!ENTITY x "expanded">]><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">&x;</model>'
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('3D/3dmodel.model', model.encode('utf-16'))
    with TestClient(create_app(data_dir=tmp_path)) as c:
        r = c.post('/api/v1/projects', headers={'Authorization': 'Bearer admin'}, files={'file': ('attack.3mf', out.getvalue())})
        assert r.status_code == 415
        assert r.json()['detail']['code'] == 'invalid_model'


def test_observed_live_fixture(tmp_path, monkeypatch):
    import json
    from pathlib import Path
    fixture = json.loads((Path(__file__).parents[2] / 'fixtures/printers/ad5x/observed-readonly.json').read_text())
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'test-monitor-admin')
    monkeypatch.setenv('AD5X_MODE', 'live')
    monkeypatch.setenv('AD5X_PRINTER_URL', 'http://printer:7125')
    def upstream(request):
        assert request.method == 'GET'
        path = request.url.raw_path.decode()
        return httpx.Response(200, json=fixture[path])
    with TestClient(create_app(data_dir=tmp_path, transport=httpx.MockTransport(upstream))) as c:
        status = c.get('/api/v1/printers/ad5x/status', headers={'Authorization': 'Bearer test-monitor-admin'}).json()
        assert status['connected'] is True
        assert status['state'] == 'standby'
        assert [s['lane_id'] for s in status['slots']] == ['lane1', 'lane2', 'lane3', 'lane4']
        assert [s['color'] for s in status['slots']] == ['#067749', '#898989', '#75D9F3', '#FFFFFF']


def test_openapi_export_is_current():
    import json
    from pathlib import Path
    schema = json.loads((Path(__file__).parents[2] / 'packages/contracts/openapi.json').read_text())
    assert schema == create_app().openapi()
