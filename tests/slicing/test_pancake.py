import base64
import hashlib
import json
import httpx
import pytest


def machine(model='Flashforge AD5X', nozzle='0.4'):
    return {'printer_model': model, 'nozzle_diameter': [nozzle]}


def test_snapshot_rejects_foreign_machine_and_nozzle():
    for value, code in [(machine('Bambu X1'), 'foreign_printer'), (machine(nozzle='0.6'), 'nozzle_mismatch')]:
        with pytest.raises(ValueError, match=code):
            pancake.validate_machine(value, 0.4)


def test_snapshot_exact_bytes_are_hash_checked():
    raw = json.dumps(machine()).encode()
    entry = pancake.pack(raw)
    assert base64.b64decode(entry['bytes_base64']) == raw
    assert pancake.unpack(entry) == raw
    entry['bytes_base64'] = base64.b64encode(raw + b' ').decode()
    with pytest.raises(ValueError, match='snapshot_hash_mismatch'):
        pancake.unpack(entry)

from services.worker import pancake


def fake_engine():
    calls = []
    selection = {'printer': 'profile:p', 'filaments': ['profile:f'], 'slots': ['slot:a'], 'print': 'profile:q', 'layerHeight': 0.2}
    def handle(req):
        calls.append((req.method, req.url.path, req.content))
        path = req.url.path
        if path == '/api/about':
            return httpx.Response(200, json={'revision': pancake.REVISION, 'source_sha256': 'f5180e5ecdf4ac914c303ff0eebc66c5ff01b1ff1cc0f6e8fb0b8e59c3818cec'})
        if path == '/api/healthz':
            return httpx.Response(200, json={'engine_state': 'qualified', 'artifact_manifest': {'publication_main_sha': pancake.REVISION, 'binary_sha256': pancake.BINARY, 'resources_sha256': pancake.RESOURCES, 'source_sha': 'c705e8304592c902205c13e4e28c9d7af974d365'}})
        if path == '/api/library':
            return httpx.Response(200, json={'document': {'revision': 1}})
        if path == '/api/library/export':
            v = json.loads(req.content)
            return httpx.Response(200, json=machine() if v['type'] == 'machine' else {'type': v['type']})
        if path.startswith('/api/blobs/'):
            return httpx.Response(201)
        if path == '/api/jobs':
            return httpx.Response(202, json={'id': 'job1', 'state': 'queued'})
        if path.endswith('/download'):
            return httpx.Response(200, content=b'; layer num/total_layer_count: 1/1\nG90\nM83\nG1 X0 Y0 Z0.2\nG1 X2 Y3 E1\n')
        if path.endswith('/cancel'):
            return httpx.Response(200, json={'id': 'job1', 'state': 'cancelled'})
        return httpx.Response(200, json={'id': 'job1', 'state': 'done', 'request': {'force_planar': True, 'submission': {'library': selection, 'artifact': {'binary_sha256': pancake.BINARY, 'resources_sha256': pancake.RESOURCES, 'source_sha': 'c705e8304592c902205c13e4e28c9d7af974d365'}, 'profiles': {'printer': {'Config': machine()}}}}, 'record': {'test_fixture': True, 'inputs': {'mode': 'off'}}})
    return httpx.MockTransport(handle), calls, selection


def test_planar_slice_snapshots_real_request_contract_and_artifact(tmp_path):
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine:6868', tmp_path, transport=transport, poll_seconds=0)
    snapshot = worker.snapshot(selection, 0.4)
    result = worker.run(b'stl fixture', 'tiny.stl', snapshot)
    assert result['status'] == 'completed'
    assert result['physical_printer_eligible'] is False
    artifact = (tmp_path / result['id'] / 'result.gcode').read_bytes()
    assert hashlib.sha256(artifact).hexdigest() == result['artifact_sha256']
    post = next(body for method, path, body in calls if path == '/api/jobs')
    assert b'name="force_planar"' in post and b'name="files"' in post
    assert b'name="library"' in post
    assert all('/send' not in path and 'printer-connections' not in path for _, path, _ in calls)
    assert result['preview']['segments'][0]['to'] == [2.0, 3.0, 0.2]


def test_changed_snapshot_is_rejected_before_blob_upload(tmp_path):
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine:6868', tmp_path, transport=transport)
    snapshot = worker.snapshot(selection, 0.4)
    snapshot['profiles']['machine'] = pancake.pack(json.dumps(machine(nozzle='0.6')).encode())
    with pytest.raises(ValueError, match='nozzle_mismatch'):
        worker.run(b'fixture', 'tiny.stl', snapshot)
    assert not any(path.startswith('/api/blobs/') for _, path, _ in calls)



def test_preview_handles_orca_leading_decimal_extrusion_and_z():
    result = pancake.preview(b'G90\nM83\nG1 X10 Y10 Z.2\nG1 X11 E.123\nG1 Y11 E.125\n')
    assert len(result['segments']) == 2
    assert result['layers'] == [0.2]


def test_unknown_submission_blocks_second_job(tmp_path):
    transport, calls, selection = fake_engine()
    original = transport.handler
    def handle(req):
        if req.url.path == '/api/jobs':
            raise httpx.ReadTimeout('response lost')
        return original(req)
    worker = pancake.Pancake('http://engine', tmp_path, transport=httpx.MockTransport(handle))
    snapshot = worker.snapshot(selection, 0.4)
    with pytest.raises(httpx.ReadTimeout):
        worker.run(b'fixture', 'tiny.stl', snapshot)
    with pytest.raises(RuntimeError, match='slice_submission_unknown'):
        worker.run(b'fixture', 'tiny.stl', snapshot)


def test_slice_cancellation_and_timeout_confirm_remote_state(tmp_path):
    import threading
    for reason in ('cancelled', 'timed_out'):
        root = tmp_path / reason
        transport, calls, selection = fake_engine()
        original = transport.handler
        cancel = threading.Event()
        cancelled = False
        def handle(req):
            nonlocal cancelled
            if req.url.path.endswith('/cancel'):
                cancelled = True
            if req.url.path == '/api/jobs/job1':
                if reason == 'cancelled': cancel.set()
                return httpx.Response(200, json={'id': 'job1', 'state': 'cancelled' if cancelled else 'running'})
            return original(req)
        worker = pancake.Pancake('http://engine', root, transport=httpx.MockTransport(handle), timeout=.001, poll_seconds=.001)
        snapshot = worker.snapshot(selection, 0.4)
        result = worker.run(b'fixture', 'tiny.stl', snapshot, cancel=cancel)
        assert result['status'] == reason
        assert result['remote_cancel_confirmed'] is True
        assert not (root / '.remote-active.json').exists()


def test_scripts_forbidden_but_start_gcode_preserved():
    with pytest.raises(ValueError, match='profile_script_forbidden'):
        pancake.Pancake.validate_scripts({'post_process': ['/bin/evil']})
    pancake.Pancake.validate_scripts({'machine_start_gcode': 'M190 S50\nG28'})


def test_worker_busy_and_response_limits(tmp_path):
    import fcntl
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path, transport=transport)
    snapshot = worker.snapshot(selection, 0.4)
    with (tmp_path / '.slice.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='slice_busy'):
            worker.run(b'fixture', 'tiny.stl', snapshot)
    with pytest.raises(ValueError, match='engine_response_limit'):
        worker.request('GET', '/api/library', limit=1)


def test_snapshot_drift_and_engine_drift_fail_closed(tmp_path):
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path, transport=transport)
    snapshot = worker.snapshot(selection, 0.4)
    snapshot['engine']['about']['revision'] = 'foreign'
    with pytest.raises(ValueError, match='profile_or_engine_changed'):
        worker.run(b'fixture', 'tiny.stl', snapshot)


def test_missing_or_foreign_submission_rejected():
    with pytest.raises(ValueError, match='submission_identity_mismatch'):
        pancake.validate_submission({'request': {'force_planar': True}}, {'selection': {}, 'engine': {'manifest': {}}})


def test_unqualified_3mf_never_reaches_engine(tmp_path):
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path, transport=transport)
    snapshot = worker.snapshot(selection, 0.4)
    with pytest.raises(ValueError, match='project_slicing_not_qualified'):
        worker.run(b'project archive', 'foreign.3mf', snapshot)
    assert not any(path.startswith('/api/blobs/') for _, path, _ in calls)


def test_engine_identity_rejects_changed_corresponding_source(tmp_path):
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path, transport=transport)
    about = json.loads(worker.request('GET', '/api/about'))
    health = json.loads(worker.request('GET', '/api/healthz'))
    health['artifact_manifest']['source_sha'] = 'foreign'
    with pytest.raises(ValueError, match='engine_identity_mismatch'):
        pancake.validate_identity(about, health)


def test_engine_identity_rejects_unpinned_revision():
    with pytest.raises(ValueError, match='engine_identity_mismatch'):
        pancake.validate_identity({'revision': 'foreign'}, {'artifact_manifest': {}})
