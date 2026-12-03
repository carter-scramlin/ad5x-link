import hashlib
import sqlite3
from fastapi.testclient import TestClient
from services.api.app import create_app


def test_pairing_requires_admin_persists_scopes_revokes(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'local-admin-secret')
    admin = {'Authorization': 'Bearer local-admin-secret'}
    with TestClient(create_app(data_dir=tmp_path)) as c:
        assert c.get('/api/v1/projects').status_code == 401
        p = c.post('/api/v1/pairing', json={'name': 'phone', 'scopes': ['projects:read']}).json()
        assert len(p['code']) == 6
        assert c.post(f"/api/v1/pairing/{p['id']}/token", json={'poll_secret': p['poll_secret']}).status_code == 409
        assert c.post(f"/api/v1/pairing/{p['id']}/approve", json={'code': p['code']}).status_code == 401
        assert c.post(f"/api/v1/pairing/{p['id']}/approve", headers=admin, json={'code': p['code']}).status_code == 200
        result = c.post(f"/api/v1/pairing/{p['id']}/token", json={'poll_secret': p['poll_secret']}).json()
        token = result['token']
        assert c.post(f"/api/v1/pairing/{p['id']}/token", json={'poll_secret': p['poll_secret']}).status_code == 410
    with TestClient(create_app(data_dir=tmp_path)) as c:
        auth = {'Authorization': 'Bearer ' + token}
        assert c.get('/api/v1/projects', headers=auth).status_code == 200
        assert c.post('/api/v1/projects', headers=auth, files={'file': ('a.gcode', b'G28\n')}).status_code == 403
        assert c.delete('/api/v1/tokens/' + result['id'], headers=admin).status_code == 204
        assert c.get('/api/v1/projects', headers=auth).status_code == 401
    db = sqlite3.connect(tmp_path / 'ad5x.sqlite3')
    dump = '\n'.join(db.iterdump())
    assert token not in dump and 'local-admin-secret' not in dump and p['poll_secret'] not in dump
