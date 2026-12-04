import pytest
from fastapi.testclient import TestClient
from services.api.app import create_app


@pytest.mark.parametrize('bad', [None, [], 7, 'scalar'])
@pytest.mark.parametrize('boundary', ['about', 'health', 'manifest'])
def test_malformed_upstream_identity_fails_closed(tmp_path, monkeypatch, bad, boundary):
    import httpx
    from services.api import slicing
    from services.worker.pancake import Pancake
    from tests.slicing.test_pancake import fake_engine
    transport, calls, _ = fake_engine()
    original = transport.handler
    def handle(req):
        response = original(req)
        if req.url.path == ('/api/about' if boundary == 'about' else '/api/healthz'):
            if boundary == 'manifest':
                value = response.json()
                value['artifact_manifest'] = bad
            else:
                value = bad
            # Explicit content keeps JSON null distinct from an absent response body.
            import json
            return httpx.Response(200, content=json.dumps(value), headers={'Content-Type': 'application/json'})
        return response
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'integration-admin-token')
    monkeypatch.setenv('AD5X_PANCAKE_URL', 'http://engine')
    monkeypatch.setattr(slicing, 'Pancake', lambda url, root, **options: Pancake(url, root, transport=httpx.MockTransport(handle)))
    app = create_app(tmp_path)
    with TestClient(app, raise_server_exceptions=False) as client:
        headers = {'Authorization': 'Bearer integration-admin-token'}
        response = client.get('/api/v1/slicing/profiles', headers=headers)
        assert response.status_code == 422, response.text
        assert response.json()['detail']['code'] == 'engine_identity_mismatch'
        response = client.get('/api/v1/capabilities', headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()['slicing'] is False
        assert response.json()['controls'] is False
    assert all(method == 'GET' and path in ('/api/about', '/api/healthz') for method, path, _ in calls)


def test_integrated_slicing_is_authenticated_and_fails_closed_without_engine(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'integration-admin-token')
    monkeypatch.delenv('AD5X_PANCAKE_URL', raising=False)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        assert client.get('/api/v1/slicing/profiles').status_code == 401
        headers = {'Authorization': 'Bearer integration-admin-token'}
        reply = client.get('/api/v1/slicing/profiles', headers=headers)
        assert reply.status_code == 503
        assert reply.json()['detail']['code'] == 'slicing_not_configured'
        routes = [route for route in app.routes if getattr(route, 'path', '') == '/api/v1/projects/{project_id}/slices' and 'POST' in getattr(route, 'methods', set())]
        assert len(routes) == 1
        assert getattr(routes[0], 'name', '') == 'create'
        capabilities = client.get('/api/v1/capabilities', headers=headers).json()
        assert capabilities['slicing'] is False
        assert capabilities['controls'] is False


def test_slicing_capability_checks_engine_identity_not_just_configuration(tmp_path, monkeypatch):
    import httpx
    from services.api import slicing
    from services.worker.pancake import Pancake
    from tests.slicing.test_pancake import fake_engine
    transport, _, _ = fake_engine()
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'integration-admin-token')
    monkeypatch.setenv('AD5X_PANCAKE_URL', 'http://engine')
    monkeypatch.setattr(slicing, 'Pancake', lambda url, root, **options: Pancake(url, root, transport=transport))
    app = create_app(tmp_path)
    with TestClient(app) as client:
        headers = {'Authorization': 'Bearer integration-admin-token'}
        assert client.get('/api/v1/capabilities', headers=headers).json()['slicing'] is True
        def unavailable():
            raise httpx.ConnectError('test engine unavailable')
        monkeypatch.setattr(app.state.slicing.worker, 'identity', unavailable)
        capabilities = client.get('/api/v1/capabilities', headers=headers).json()
        assert capabilities['slicing'] is False
        assert capabilities['controls'] is False
