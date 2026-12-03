from fastapi.testclient import TestClient


def test_mock_status_is_deterministic_and_explicit(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'test-monitor-admin')
    from services.api.app import create_app
    with TestClient(create_app(data_dir=tmp_path), headers={'Authorization': 'Bearer test-monitor-admin'}) as c:
        assert c.get('/api/v1/health/live').json() == {'status': 'alive'}
        assert c.get('/api/v1/health/ready').status_code == 200
        first = c.get('/api/v1/printers/ad5x/status').json()
        assert first == c.get('/api/v1/printers/ad5x/status').json()
        assert first['mode'] == 'mock'
        assert first['connected'] is True
        assert first['temperatures']['bed']['target'] == 0
        assert [s['slot'] for s in first['slots']] == [1, 2, 3, 4]
        assert first['capabilities']['controls'] is False
        assert c.get('/api/v1/capabilities').json()['controls'] is False
        assert c.get('/api/v1/printers/ad5x/filaments').json()['slots'] == first['slots']
        assert c.get('/api/v1/printers/unknown/status').status_code == 404
