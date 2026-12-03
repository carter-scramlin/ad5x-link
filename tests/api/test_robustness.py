from fastapi.testclient import TestClient
from services.api.app import create_app
import httpx
import pytest


@pytest.mark.parametrize('raw', [
    {'result': {'status': {'extruder': {'temperature': 'not-a-number'}}}},
    {'result': {'status': {'zmod_color': {'slots': None}}}},
    {'result': {'status': None}},
    {'result': {'status': {'print_stats': {'state': None}}}},
])
def test_malformed_upstream_fails_closed(tmp_path, monkeypatch, raw):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'test-monitor-admin')
    monkeypatch.setenv('AD5X_MODE', 'live')
    monkeypatch.setenv('AD5X_PRINTER_URL', 'http://printer:7125')
    def response(request):
        if request.url.path == '/printer/info':
            return httpx.Response(200, json={'result': {'state': 'ready'}})
        if request.url.path == '/server/database/item':
            return httpx.Response(200, json={'result': {'value': {}}})
        return httpx.Response(200, json=raw)
    with TestClient(create_app(data_dir=tmp_path, transport=httpx.MockTransport(response))) as c:
        r = c.get('/api/v1/printers/ad5x/status', headers={'Authorization': 'Bearer test-monitor-admin'})
        assert r.status_code == 200
        assert r.json()['connected'] is False
        assert r.json()['state'] == 'offline'


def test_admin_can_list_safe_client_metadata(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        assert c.get('/api/v1/tokens').status_code == 401
        assert c.get('/api/v1/tokens', headers={'Authorization': 'Bearer admin'}).json() == {'tokens': []}
