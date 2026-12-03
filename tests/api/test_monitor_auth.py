from fastapi.testclient import TestClient
from services.api.app import create_app


def test_monitor_requires_printer_read_scope(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    admin = {'Authorization': 'Bearer admin'}
    with TestClient(create_app(data_dir=tmp_path)) as c:
        for path in ['/capabilities', '/printers/ad5x/status', '/printers/ad5x/filaments', '/events?once=true']:
            assert c.get('/api/v1' + path).status_code == 401
            assert c.get('/api/v1' + path, headers=admin).status_code == 200
        def pair(scopes):
            p = c.post('/api/v1/pairing', json={'scopes': scopes}).json()
            assert c.post(f"/api/v1/pairing/{p['id']}/approve", headers=admin, json={'code': p['code']}).status_code == 200
            r = c.post(f"/api/v1/pairing/{p['id']}/token", json={'poll_secret': p['poll_secret']})
            assert r.status_code == 200, r.text
            return {'Authorization': 'Bearer ' + r.json()['token']}
        schema = c.get('/openapi.json').json()
        for path in ['/capabilities', '/printers/{printer_id}/status', '/printers/{printer_id}/filaments', '/events']:
            assert schema['paths']['/api/v1' + path]['get']['security'] == [{'HTTPBearer': []}]
        monitor = pair(['printer:read'])
        projects = pair(['projects:read'])
        for path in ['/capabilities', '/printers/ad5x/status', '/printers/ad5x/filaments', '/events?once=true']:
            assert c.get('/api/v1' + path, headers=monitor).status_code == 200
            assert c.get('/api/v1' + path, headers=projects).status_code == 403
        assert c.get('/api/v1/projects', headers=monitor).status_code == 403
        for path in ['/health/live', '/health/ready']:
            assert c.get('/api/v1' + path).status_code == 200
