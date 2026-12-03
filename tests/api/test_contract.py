import json
import sqlite3
from fastapi.testclient import TestClient
from services.api.app import create_app


def test_controls_return_explicit_unsupported(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    auth = {'Authorization': 'Bearer admin'}
    with TestClient(create_app(data_dir=tmp_path)) as c:
        for path in ['/printers/ad5x/filament-actions', '/jobs/example/start', '/jobs/example/pause', '/jobs/example/resume', '/jobs/example/cancel', '/projects/example/slices']:
            r = c.post('/api/v1' + path, headers=auth, json={})
            assert r.status_code == 501
            assert r.json()['detail']['code'] == 'unsupported_read_only'
        r = c.patch('/api/v1/printers/ad5x/filaments/1', headers=auth, json={})
        assert r.status_code == 501


def test_event_snapshot_requires_scoped_bearer(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        assert c.get('/api/v1/events?once=true').status_code == 401
        r = c.get('/api/v1/events?once=true', headers={'Authorization': 'Bearer admin'})
        assert r.headers['content-type'].startswith('text/event-stream')
        assert 'event: status\n' in r.text
        data = json.loads(r.text.split('data: ')[1].strip())
        assert data['mode'] == 'mock'


def test_pairing_expiry_and_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        p = c.post('/api/v1/pairing', json={}).json()
        with sqlite3.connect(tmp_path / 'ad5x.sqlite3') as db:
            db.execute('UPDATE pairings SET expires=0')
        assert c.post('/api/v1/pairing/' + p['id'] + '/token', json={'poll_secret': p['poll_secret']}).status_code == 410
        assert c.post('/api/v1/pairing/' + p['id'] + '/approve', headers={'Authorization': 'Bearer admin'}, json={'code': p['code']}).status_code == 410
        for _ in range(10):
            assert c.post('/api/v1/pairing', json={}).status_code == 201
        assert c.post('/api/v1/pairing', json={}).status_code == 429


def test_openapi_describes_status_and_project(tmp_path):
    with TestClient(create_app(data_dir=tmp_path)) as c:
        schema = c.get('/openapi.json').json()
        status = schema['paths']['/api/v1/printers/{printer_id}/status']['get']['responses']['200']['content']['application/json']['schema']
        assert status['$ref'].endswith('/PrinterStatus')
        project = schema['paths']['/api/v1/projects']['post']['responses']['201']['content']['application/json']['schema']
        assert project['$ref'].endswith('/Project')
