from fastapi.testclient import TestClient
from services.api.app import create_app


def test_jobs_are_installed_once_with_auth_and_real_operations_disabled(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'job-integration-admin')
    monkeypatch.delenv('AD5X_PANCAKE_URL', raising=False)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert client.get('/api/v1/jobs/capabilities').status_code == 401
        headers = {'Authorization': 'Bearer job-integration-admin'}
        response = client.get('/api/v1/jobs/capabilities', headers=headers)
        assert response.status_code == 200
        assert response.json()['real_start'] is False
        assert response.json()['real_upload'] is False
        assert client.get('/api/v1/jobs', headers=headers).json() == {'jobs': []}
        assert client.post('/api/v1/jobs', headers=headers,
                           json={'slice_id': 'not-a-slice', 'physical_printer_eligible': True}).status_code == 422
        creates = [route for route in app.routes if getattr(route, 'path', '') == '/api/v1/jobs' and 'POST' in getattr(route, 'methods', set())]
        assert len(creates) == 1


def test_failed_job_storage_keeps_public_health_sanitized_and_fails_closed(tmp_path, monkeypatch):
    from services.api import jobs
    monkeypatch.setenv('AD5X_MODE', 'mock')
    def unavailable(*args, **kwargs):
        raise OSError('test private storage path unavailable')
    monkeypatch.setattr(jobs, 'install_jobs', unavailable)
    with TestClient(create_app(tmp_path)) as client:
        response = client.get('/api/v1/health/ready')
        assert response.status_code == 503
        assert response.json()['detail']['code'] == 'storage_unavailable'
        assert client.get('/api/v1/jobs').status_code == 503
        assert client.post('/api/v1/jobs/anything/start', json={}).status_code == 503
        assert 'private storage' not in response.text
