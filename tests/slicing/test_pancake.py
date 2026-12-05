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


# Independently pinned release identities, not copied from adapter constants.
# v0.5.11 qualification.json in PancakeSlicer-linux-x64-qualification.zip:
# https://github.com/ZimengXiong/PancakeSlicer/releases/tag/v0.5.11
# ZIP SHA256: 9fb31d7550539f4b58e97bae0890dd8c22060472931bad9529ba46f9ea0026d7
# Source archive digest reproduced with git archive --format=tar.gz v0.5.11.
IDENTITIES = {
    '0.5.8': (
        '6b565e20d5d3edd76d657907d56d4903fb0d9c0f',
        'f5180e5ecdf4ac914c303ff0eebc66c5ff01b1ff1cc0f6e8fb0b8e59c3818cec',
        'f65f4cc0971700fc3505f5f8474ab220794fff8361246d9ab30dbdf9d00125de',
        '091d881003be2ac3cc2e61b59b33f0023d7de0a714ce528d76d8e17afe2f9b06',
        'c705e8304592c902205c13e4e28c9d7af974d365',
    ),
    '0.5.11': (
        '4a1592a0db934765c4da382a38e1fccdd57c977a',
        'ca892321264e92bf5d7a3943503eb3965c349e9e3e0a204aef8121772419dc7e',
        '6277833e9c95c2004246f309814234c0b5d9c0bf60ef80a02f16a923ac1065b1',
        'cfeeb50d15685b1180ac90517a010a42286e220075b7d3adfe14d1553b7e198e',
        'c7a885ea6027f708e16298ab7d90d25064be7c53',
    ),
}


def engine_identity(version):
    revision, archive, binary, resources, source = IDENTITIES[version]
    return ({'revision': revision, 'source_sha256': archive},
            {'engine_state': 'qualified', 'artifact_manifest': {
                'publication_main_sha': revision, 'binary_sha256': binary,
                'resources_sha256': resources, 'source_sha': source}})


@pytest.mark.parametrize('version', IDENTITIES)
def test_engine_identity_accepts_complete_verified_release(version):
    about, health = engine_identity(version)
    assert pancake.validate_identity(about, health) == {
        'about': about, 'manifest': health['artifact_manifest']}


IDENTITY_FIELDS = (
    ('about', 'revision'), ('about', 'source_sha256'),
    ('manifest', 'publication_main_sha'), ('manifest', 'binary_sha256'),
    ('manifest', 'resources_sha256'), ('manifest', 'source_sha'),
)


@pytest.mark.parametrize('mask', range(1, 63))
def test_engine_identity_rejects_every_mixed_release_tuple(mask):
    about, health = engine_identity('0.5.8')
    new_about, new_health = engine_identity('0.5.11')
    for index, (section, key) in enumerate(IDENTITY_FIELDS):
        if mask & (1 << index):
            target = about if section == 'about' else health['artifact_manifest']
            source = new_about if section == 'about' else new_health['artifact_manifest']
            target[key] = source[key]
    with pytest.raises(ValueError, match='^engine_identity_mismatch$'):
        pancake.validate_identity(about, health)


@pytest.mark.parametrize('version', IDENTITIES)
@pytest.mark.parametrize('section,key', IDENTITY_FIELDS)
@pytest.mark.parametrize('bad', [None, '', 'foreign', '0' * 64, [], {}, True, 1])
def test_engine_identity_rejects_changed_or_malformed_fields(version, section, key, bad):
    about, health = engine_identity(version)
    target = about if section == 'about' else health['artifact_manifest']
    target[key] = bad
    with pytest.raises(ValueError, match='^engine_identity_mismatch$'):
        pancake.validate_identity(about, health)


@pytest.mark.parametrize('version', IDENTITIES)
@pytest.mark.parametrize('section,key', IDENTITY_FIELDS)
def test_engine_identity_rejects_missing_fields(version, section, key):
    about, health = engine_identity(version)
    del (about if section == 'about' else health['artifact_manifest'])[key]
    with pytest.raises(ValueError, match='^engine_identity_mismatch$'):
        pancake.validate_identity(about, health)


@pytest.mark.parametrize('version', IDENTITIES)
@pytest.mark.parametrize('state', [None, False, True, 'ready', 'unqualified', 'Qualified', {}, []])
def test_engine_identity_requires_qualified_state(version, state):
    about, health = engine_identity(version)
    health['engine_state'] = state
    with pytest.raises(ValueError, match='^engine_identity_mismatch$'):
        pancake.validate_identity(about, health)


@pytest.mark.parametrize('version', IDENTITIES)
@pytest.mark.parametrize('section', ['about', 'health', 'manifest'])
@pytest.mark.parametrize('bad', [None, [], 'qualified', True, 1])
def test_engine_identity_rejects_malformed_containers(version, section, bad):
    about, health = engine_identity(version)
    if section == 'about':
        about = bad
    elif section == 'health':
        health = bad
    else:
        health['artifact_manifest'] = bad
    with pytest.raises(ValueError, match='^engine_identity_mismatch$'):
        pancake.validate_identity(about, health)


def fake_engine(version='0.5.8'):
    calls = []
    about, health = engine_identity(version)
    manifest = health['artifact_manifest']
    selection = {'printer': 'profile:p', 'filaments': ['profile:f'], 'slots': ['slot:a'], 'print': 'profile:q', 'layerHeight': 0.2}
    def handle(req):
        calls.append((req.method, req.url.path, req.content))
        path = req.url.path
        if path == '/api/about':
            return httpx.Response(200, json=about)
        if path == '/api/healthz':
            return httpx.Response(200, json=health)
        if path == '/api/library':
            return httpx.Response(200, json={'document': {'revision': 1}})
        if path == '/api/library/export':
            v = json.loads(req.content)
            return httpx.Response(200, json=machine() if v['type'] == 'machine' else {'type': v['type']})
        if path.startswith('/api/blobs/'):
            return httpx.Response(201)
        if path == '/api/jobs':
            # Verified 0.5.11 server/jobspec.go:createJob decodes JSON only.
            if version == '0.5.11':
                if req.headers.get('content-type') != 'application/json':
                    return httpx.Response(400, json={'code': 'invalid_file_upload'})
                spec = json.loads(req.content)
                assert spec == {
                    'library': selection,
                    'files': [{'name': 'tiny.stl', 'sha256': hashlib.sha256(b'stl fixture').hexdigest()}],
                    'force_planar': True, 'output': 'gcode',
                    'filename': req.headers['Idempotency-Key'],
                }
            else:
                assert req.headers['content-type'].startswith('multipart/form-data; boundary=')
            return httpx.Response(202, json={'id': 'job1', 'state': 'queued'})
        if path.endswith('/download'):
            return httpx.Response(200, content=b'; layer num/total_layer_count: 1/1\nG90\nM83\nG1 X0 Y0 Z0.2\nG1 X2 Y3 E1\n')
        if path.endswith('/cancel'):
            return httpx.Response(200, json={'id': 'job1', 'state': 'cancelled'})
        return httpx.Response(200, json={'id': 'job1', 'state': 'done', 'request': {'force_planar': True, 'submission': {'library': selection, 'artifact': {key: manifest[key] for key in ('binary_sha256', 'resources_sha256', 'source_sha')}, 'profiles': {'printer': {'Config': machine()}}}}, 'record': {'test_fixture': True, 'inputs': {'mode': 'off'}}})
    return httpx.MockTransport(handle), calls, selection


@pytest.mark.parametrize('version', IDENTITIES)
def test_planar_slice_snapshots_real_request_contract_and_artifact(tmp_path, version):
    transport, calls, selection = fake_engine(version)
    worker = pancake.Pancake('http://engine:6868', tmp_path, transport=transport, poll_seconds=0)
    snapshot = worker.snapshot(selection, 0.4)
    result = worker.run(b'stl fixture', 'tiny.stl', snapshot)
    assert result['status'] == 'completed'
    assert result['physical_printer_eligible'] is False
    artifact = (tmp_path / result['id'] / 'result.gcode').read_bytes()
    assert hashlib.sha256(artifact).hexdigest() == result['artifact_sha256']
    post = next(body for method, path, body in calls if path == '/api/jobs')
    if version == '0.5.8':
        assert b'name="force_planar"' in post and b'name="files"' in post
        assert b'name="library"' in post
    else:
        spec = json.loads(post)
        assert spec['force_planar'] is True
        assert spec['library'] == selection
        assert spec['files'] == [{'name': 'tiny.stl', 'sha256': hashlib.sha256(b'stl fixture').hexdigest()}]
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
