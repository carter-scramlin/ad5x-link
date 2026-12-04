import sqlite3
import pytest
from fastapi.testclient import TestClient
from services.api.app import create_app


def test_database_migration_versions_and_future_rejection(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    auth = {'Authorization': 'Bearer admin'}
    with TestClient(create_app(data_dir=tmp_path)) as c:
        assert c.get('/api/v1/projects', headers=auth).status_code == 200
    with sqlite3.connect(tmp_path / 'ad5x.sqlite3') as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 1
        db.execute('PRAGMA user_version=99')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        response = c.get('/api/v1/health/ready')
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'storage_unavailable'


def test_raw_request_limit_precedes_multipart_parsing(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_MAX_UPLOAD_BYTES', '64')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'raw-limit-test')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        r = c.post('/api/v1/projects', content=b'x' * 70000,
                   headers={'Content-Type': 'multipart/form-data; boundary=x', 'Authorization': 'Bearer raw-limit-test'})
        assert r.status_code == 413
        assert r.json()['detail']['code'] == 'request_too_large'
