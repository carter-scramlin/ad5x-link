import json
import httpx
from fastapi.testclient import TestClient
from services.api.app import create_app


def test_live_maps_observed_ids_not_order(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'test-monitor-admin')
    monkeypatch.setenv('AD5X_MODE', 'live')
    monkeypatch.setenv('AD5X_PRINTER_URL', 'http://printer:7125')
    calls = []
    def upstream(request):
        calls.append(request)
        if request.url.path == '/printer/info':
            return httpx.Response(200, json={'result': {'state': 'ready'}})
        if request.url.path == '/server/database/item':
            return httpx.Response(200, json={'result': {'value': {'lane4': {'lane': '3'}, 'lane1': {'lane': '0'}}}})
        return httpx.Response(200, json={'result': {'status': {
            'print_stats': {'state': 'printing', 'filename': 'real.gcode', 'info': {'current_layer': 8}},
            'virtual_sdcard': {'progress': .25}, 'extruder': {'temperature': 210, 'target': 215},
            'heater_bed': {'temperature': 59, 'target': 60},
            'zmod_color': {'active_tool_id': 0, 'channel': 3, 'slots': [
                {'ID': '4', 'Material': 'PETG', 'HEX': 'FFFFFF', 'hasFilament': True},
                {'ID': '1', 'Material': 'PLA', 'HEX': '067749', 'hasFilament': False}]}}}})
    with TestClient(create_app(data_dir=tmp_path, transport=httpx.MockTransport(upstream))) as c:
        value = c.get('/api/v1/printers/ad5x/status', headers={'Authorization': 'Bearer test-monitor-admin'}).json()
        assert value['mode'] == 'live'
        assert value['state'] == 'printing'
        assert value['current_layer'] == 8
        assert value['slots'][0] == {'slot': 1, 'lane_id': 'lane1', 'material': 'PLA', 'color': '#067749', 'present': False, 'active': None}
        assert value['slots'][1]['material'] is None
        assert value['slots'][3]['material'] == 'PETG'
        assert all(r.method == 'GET' and r.url.host == 'printer' for r in calls)
        assert c.get('/api/v1/health/ready').status_code == 200


def test_live_unreachable_is_not_simulated(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'test-monitor-admin')
    monkeypatch.setenv('AD5X_MODE', 'live')
    monkeypatch.setenv('AD5X_PRINTER_URL', 'http://printer:7125')
    def upstream(request):
        raise httpx.ConnectError('secret upstream details', request=request)
    with TestClient(create_app(data_dir=tmp_path, transport=httpx.MockTransport(upstream))) as c:
        r = c.get('/api/v1/printers/ad5x/status', headers={'Authorization': 'Bearer test-monitor-admin'})
        assert r.json()['connected'] is False
        assert r.json()['state'] == 'offline'
        assert 'secret' not in r.text
        assert c.get('/api/v1/health/ready').status_code == 503
