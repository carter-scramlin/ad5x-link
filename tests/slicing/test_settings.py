import hashlib
import json

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.auth import Store
from services.api.slicing import install_slicing
from services.worker import pancake
from tests.slicing.test_pancake import fake_engine


OVERRIDES = {'sparse_infill_density': '37%', 'wall_loops': '4', 'enable_support': '1'}
SETTINGS = {'infill_percent': 37, 'wall_loops': 4, 'supports': 'on'}


def engine(tmp_path):
    transport, calls, selection = fake_engine()
    original = transport.handler
    def handle(req):
        if req.url.path == '/api/resolve':
            calls.append((req.method, req.url.path, req.content))
            values = json.loads(req.content).get('project', {}).get('process', {})
            return httpx.Response(200, json={'print': {'status': {'ok': True}, 'values': values,
                'layers': {k: {'project': v} for k, v in values.items()}}})
        if req.url.path == '/api/library/export':
            response = original(req)
            body = json.loads(req.content)
            if body['type'] == 'process':
                return httpx.Response(200, json=response.json() | body['selection'].get('project', {}).get('process', {}))
            return response
        response = original(req)
        if req.url.path.endswith('/download'):
            return httpx.Response(200, content=response.content + b'; sparse_infill_density = 37%\n; wall_loops = 4\n; enable_support = 1\n')
        if req.url.path == '/api/jobs/job1':
            value = response.json()
            value['request']['submission']['library'] = selection | {'project': {'process': OVERRIDES}}
            value['request']['submission']['overrides'] = sorted([k, v] for k, v in OVERRIDES.items())
            return httpx.Response(200, json=value)
        return response
    return pancake.Pancake('http://engine', tmp_path, transport=httpx.MockTransport(handle), poll_seconds=0), calls, selection


def test_resolver_empty_script_provenance_is_not_an_executable(tmp_path):
    worker, calls, selection = engine(tmp_path)
    original = worker.client._transport.handler
    def handle(req):
        response = original(req)
        if req.url.path == '/api/resolve':
            value = response.json()
            value['print']['values']['post_process'] = []
            value['print']['layers']['post_process'] = {'base': []}
            return httpx.Response(200, json=value)
        return response
    worker.client._transport = httpx.MockTransport(handle)
    worker.snapshot(selection, .4, settings=SETTINGS)


@pytest.mark.parametrize('footer', [b'', b'; wall_loops = 2\n', b'; wall_loops = 4\n; wall_loops = 2\n'])
def test_gcode_settings_must_match_captured_override(tmp_path, footer):
    worker, calls, selection = engine(tmp_path)
    original = worker.client._transport.handler
    def handle(req):
        if req.url.path.endswith('/download'):
            return httpx.Response(200, content=b'G1 X1 E1\n; sparse_infill_density = 37%\n; enable_support = 1\n' + footer)
        return original(req)
    worker.client._transport = httpx.MockTransport(handle)
    snapshot = worker.snapshot(selection, .4, settings=SETTINGS)
    with pytest.raises(ValueError, match='artifact_settings_mismatch'):
        worker.run(b'fixture', 'tiny.stl', snapshot)
    assert not list(tmp_path.glob('*/result.gcode'))


def test_settings_capture_effective_provenance_hash_and_multipart(tmp_path):
    worker, calls, selection = engine(tmp_path)
    snapshot = worker.snapshot(selection, .4, settings=SETTINGS)
    assert snapshot['settings'] == SETTINGS
    effective = snapshot['effective_settings']
    assert effective['overrides'] == OVERRIDES
    assert effective['sources'] == {k: 'project' for k in OVERRIDES}
    assert snapshot['effective_settings_sha256'] == hashlib.sha256(pancake.canonical(effective)).hexdigest()
    assert json.loads(pancake.unpack(snapshot['profiles']['process']))['wall_loops'] == '4'
    assert worker.run(b'fixture', 'tiny.stl', snapshot)['status'] == 'completed'
    body = next(body for method, path, body in calls if path == '/api/jobs')
    assert b'"project": {"process":' in body
    assert b'"wall_loops": "4"' in body
    assert not any(method == 'PUT' and path == '/api/library' for method, path, _ in calls)
    assert snapshot['physical_printer_eligible'] is False


@pytest.mark.parametrize('settings', [
    {'infill_percent': -1}, {'infill_percent': 101}, {'infill_percent': True},
    {'infill_percent': '20'}, {'infill_percent': float('nan')}, {'infill_percent': float('inf')},
    {'wall_loops': 0}, {'wall_loops': 13}, {'wall_loops': 2.0}, {'wall_loops': True},
    {'supports': 'auto'}, {'supports': None}, {'post_process': '/bin/evil'},
    {'project': {'process': {'wall_loops': '3'}}}, {'machine_start_gcode': 'G28'}, [],
])
def test_settings_strict_whitelist_before_engine_io(tmp_path, settings):
    worker, calls, selection = engine(tmp_path)
    with pytest.raises(ValueError, match='invalid_slice_settings'):
        worker.snapshot(selection, .4, settings=settings)
    assert calls == []


def test_settings_capability_is_unavailable_without_engine(tmp_path, monkeypatch):
    monkeypatch.delenv('AD5X_PANCAKE_URL', raising=False)
    app = FastAPI()
    manager = install_slicing(app, Store(tmp_path), lambda *_: None)
    try:
        with TestClient(app) as client:
            assert client.get('/api/v1/slicing/settings').json() == {
                'available': False, 'fields': [], 'reason': 'slicing_not_configured'}
    finally:
        manager.close()


def test_settings_capability_fails_closed_for_unpinned_engine(tmp_path):
    worker, calls, selection = engine(tmp_path / 'slices')
    worker.client._transport = httpx.MockTransport(lambda req: httpx.Response(200, json={}))
    app = FastAPI()
    manager = install_slicing(app, Store(tmp_path / 'api'), lambda *_: None, worker=worker)
    try:
        with TestClient(app) as client:
            assert client.get('/api/v1/slicing/settings').json() == {
                'available': False, 'fields': [], 'reason': 'slicing_engine_unavailable_or_unpinned'}
    finally:
        manager.close()


def test_api_settings_contract_and_capture(tmp_path):
    worker, calls, selection = engine(tmp_path / 'slices')
    app = FastAPI()
    from fastapi import HTTPException
    def authorize(header, scope):
        if header != 'Bearer test':
            raise HTTPException(401)
    manager = install_slicing(app, Store(tmp_path / 'api'), authorize, worker=worker)
    try:
        with TestClient(app) as client:
            assert client.get('/api/v1/slicing/settings').status_code == 401
            headers = {'Authorization': 'Bearer test'}
            value = client.get('/api/v1/slicing/settings', headers=headers).json()
            assert value['available'] is True
            assert value['fields'] == ['infill_percent', 'wall_loops', 'supports']
            response = client.post('/api/v1/slicing/snapshots', headers=headers,
                json={'selection': selection, 'nozzle': .4, 'settings': SETTINGS})
            assert response.status_code == 201, response.text
            snapshot = client.get('/api/v1/slicing/snapshots/' + response.json()['id'], headers=headers).json()
            assert snapshot['settings'] == SETTINGS
            for invalid in ({'post_process': 'evil'}, {'wall_loops': True}, {'supports': None}):
                assert client.post('/api/v1/slicing/snapshots', headers=headers,
                    json={'selection': selection, 'nozzle': .4, 'settings': invalid}).status_code == 422
    finally:
        manager.close()


@pytest.mark.parametrize('field', ['settings', 'effective_settings', 'effective_settings_sha256'])
def test_tampered_settings_snapshot_fails_before_upload(tmp_path, field):
    worker, calls, selection = engine(tmp_path)
    snapshot = worker.snapshot(selection, .4, settings=SETTINGS)
    snapshot[field] = {} if field != 'effective_settings_sha256' else '0' * 64
    with pytest.raises(ValueError, match='profile_or_engine_changed'):
        worker.run(b'fixture', 'tiny.stl', snapshot)
    assert not any(path.startswith('/api/blobs/') for _, path, _ in calls)


@pytest.mark.parametrize('part', ['values', 'layers', 'export', 'script', 'submission'])
def test_resolver_or_submission_cannot_silently_ignore_settings(tmp_path, part):
    worker, calls, selection = engine(tmp_path)
    original = worker.client._transport.handler
    def handle(req):
        response = original(req)
        value = response.json() if response.content and not req.url.path.endswith('/download') else {}
        if req.url.path == '/api/resolve':
            if part == 'values': value['print']['values']['wall_loops'] = '2'
            if part == 'layers': value['print']['layers']['wall_loops'] = {'record': '4'}
            if part == 'script': value['print']['values']['post_process'] = '/bin/evil'
        if part == 'export' and req.url.path == '/api/library/export' and json.loads(req.content)['type'] == 'process':
            value['wall_loops'] = '2'
        if part == 'submission' and req.url.path == '/api/jobs/job1':
            value['request']['submission']['overrides'] = [['wall_loops', '2']]
        return httpx.Response(response.status_code, json=value) if value else response
    worker.client._transport = httpx.MockTransport(handle)
    with pytest.raises(ValueError, match='submission_settings_mismatch' if part == 'submission' else
                       'profile_script_forbidden' if part == 'script' else 'settings_override_unavailable'):
        snapshot = worker.snapshot(selection, .4, settings=SETTINGS)
        worker.run(b'fixture', 'tiny.stl', snapshot)


@pytest.mark.parametrize('settings, expected', [
    ({}, {}), ({'supports': 'profile'}, {}), ({'supports': 'off'}, {'enable_support': '0'}),
    ({'infill_percent': 0, 'wall_loops': 1}, {'sparse_infill_density': '0%', 'wall_loops': '1'}),
    ({'infill_percent': 100, 'wall_loops': 12}, {'sparse_infill_density': '100%', 'wall_loops': '12'}),
    ({'infill_percent': 12.5}, {'sparse_infill_density': '12.5%'}),
])
def test_settings_boundaries_and_profile_inheritance(tmp_path, settings, expected):
    worker, calls, selection = engine(tmp_path)
    snapshot = worker.snapshot(selection, .4, settings=settings)
    assert snapshot['effective_settings']['overrides'] == expected
    worker.validate_snapshot(snapshot)
