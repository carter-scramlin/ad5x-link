import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from services.api.auth import Store
from services.api.slicing import Slicing


def manager(tmp_path):
    service = Slicing(Store(tmp_path), SimpleNamespace(root=tmp_path / 'slices'))
    with service.store.db() as db:
        db.execute("INSERT INTO projects(id,filename,kind,size,plates) VALUES(?,?,?,?,?)", ('a' * 64, 'tiny.stl', 'stl', 1, '[]'))
    return service


def test_busy_slice_does_not_read_snapshot_or_original(tmp_path, monkeypatch):
    service = manager(tmp_path)
    reads = []
    def read(path):
        reads.append(path)
        return b'x'
    monkeypatch.setattr(Path, 'read_bytes', read)
    service.slot.acquire()
    try:
        with pytest.raises(HTTPException) as exc:
            service.create('a' * 64, 'b' * 64)
        assert exc.value.detail['code'] == 'slice_busy'
        assert reads == []
    finally:
        service.slot.release()
        service.executor.shutdown()

@pytest.mark.parametrize('operation', ['mkdir', 'write_bytes', 'replace'])
def test_terminal_disk_failure_releases_slot_preserves_failure(tmp_path, monkeypatch, caplog, operation):
    from concurrent.futures import ThreadPoolExecutor
    service = manager(tmp_path)
    raw = b'fixture'
    project_id = hashlib.sha256(raw).hexdigest()
    with service.store.db() as db:
        db.execute("UPDATE projects SET id=?", (project_id,))
    (tmp_path / 'objects').mkdir()
    (tmp_path / 'objects' / project_id).write_bytes(raw)
    monkeypatch.setattr(service, 'snapshot', lambda identifier: {})
    def run(*args, **kwargs):
        raise ValueError('profile_or_engine_changed')
    service.worker.run = run
    real = getattr(Path, operation)
    def broken(path, *args, **kwargs):
        if path.parent == service.root or path.name == 'api-state.tmp':
            raise OSError('test disk full')
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, operation, broken)
    value = service.create(project_id, 'b' * 64)
    service.executor.shutdown(wait=True)
    try:
        assert service.slot.acquire(blocking=False), 'terminal persistence stranded admission lock'
        service.slot.release()
        assert service.get(value['id'])['error_code'] == 'profile_or_engine_changed'
        assert service.get(value['id'])['persistence_error_code'] == 'slice_state_persistence_failed'
        assert 'slice_state_persistence_failed' in caplog.text
    finally:
        service.executor.shutdown()

@pytest.mark.parametrize('bad', [None, [], 7, 'scalar'])
@pytest.mark.parametrize('boundary', ['outer', 'profiles', 'machine', 'process', 'filament:0',
                                     'library', 'selection', 'engine', 'about', 'manifest', 'entry'])
def test_malformed_snapshot_returns_422_without_engine_calls(tmp_path, bad, boundary):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.slicing import install_slicing
    from services.worker import pancake
    from tests.slicing.test_pancake import fake_engine
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path / 'slices', transport=transport)
    snapshot = worker.snapshot(selection, .4)
    if boundary == 'outer': snapshot = bad
    elif boundary in ('machine', 'process', 'filament:0'):
        snapshot['profiles'][boundary] = pancake.pack(pancake.canonical(bad))
    elif boundary == 'library': snapshot['library'] = pancake.pack(pancake.canonical(bad))
    elif boundary in ('about', 'manifest'): snapshot['engine'][boundary] = bad
    elif boundary == 'entry': snapshot['profiles']['process'] = bad
    else: snapshot[boundary] = bad
    calls.clear()
    app = FastAPI()
    service = install_slicing(app, Store(tmp_path), lambda *args: None, worker=worker)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post('/api/v1/slicing/snapshots/import', content=pancake.canonical(snapshot),
                                   headers={'Content-Type': 'application/json'})
        assert response.status_code == 422, response.text
        assert calls == []
    finally:
        service.close()

@pytest.mark.parametrize('boundary', ['nozzle', 'machine'])
def test_oversized_nozzle_import_returns_422_without_engine_calls(tmp_path, boundary):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from services.api.slicing import install_slicing
    from services.worker import pancake
    from tests.slicing.test_pancake import fake_engine, machine
    transport, calls, selection = fake_engine()
    worker = pancake.Pancake('http://engine', tmp_path / 'slices', transport=transport)
    snapshot = worker.snapshot(selection, .4)
    if boundary == 'nozzle':
        snapshot['nozzle'] = 10 ** 400
    else:
        snapshot['profiles']['machine'] = pancake.pack(pancake.canonical(machine(nozzle=10 ** 400)))
    calls.clear()
    app = FastAPI()
    service = install_slicing(app, Store(tmp_path), lambda *args: None, worker=worker)
    try:
        with TestClient(app, raise_server_exceptions=False) as client:
            response = client.post('/api/v1/slicing/snapshots/import', content=pancake.canonical(snapshot),
                                   headers={'Content-Type': 'application/json'})
        assert response.status_code == 422, response.text
        assert response.json()['detail']['code'] == ('invalid_nozzle' if boundary == 'nozzle' else 'nozzle_mismatch')
        assert calls == []
        assert list(service.snapshots.iterdir()) == []
    finally:
        service.close()


def test_existing_corrupt_snapshot_is_not_reported_as_success(tmp_path):
    from services.worker.pancake import canonical
    service = manager(tmp_path)
    snapshot = {'verification': 'test', 'payload': 'pinned'}
    identifier = hashlib.sha256(canonical(snapshot)).hexdigest()
    final = service.snapshots / (identifier + '.json')
    final.write_bytes(b'truncated')
    try:
        with pytest.raises(HTTPException) as error:
            service.save_snapshot(snapshot)
        assert error.value.status_code == 409
        assert error.value.detail['code'] == 'snapshot_hash_mismatch'
        assert final.read_bytes() == b'truncated'
        assert list(service.snapshots.iterdir()) == [final]
    finally:
        service.executor.shutdown()


def test_snapshot_install_syncs_parent_directory(tmp_path, monkeypatch):
    import os
    import stat
    from services.worker.pancake import canonical
    service = manager(tmp_path)
    snapshot = {'verification': 'test', 'payload': 'pinned'}
    raw = canonical(snapshot)
    final = service.snapshots / (hashlib.sha256(raw).hexdigest() + '.json')
    synced = []
    real_fsync = os.fsync
    def fsync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            assert final.read_bytes() == raw
            synced.append('directory')
        else:
            synced.append('file')
        return real_fsync(fd)
    monkeypatch.setattr(os, 'fsync', fsync)
    try:
        result = service.save_snapshot(snapshot)
        assert result['id'] == final.stem
        assert synced == ['file', 'directory']
        assert list(service.snapshots.iterdir()) == [final]
    finally:
        service.executor.shutdown()


def test_snapshot_partial_write_never_exposes_final_path(tmp_path, monkeypatch):
    from services.worker.pancake import canonical
    service = manager(tmp_path)
    snapshot = {'verification': 'test', 'payload': 'pinned'}
    raw = canonical(snapshot)
    final = service.snapshots / (hashlib.sha256(raw).hexdigest() + '.json')
    real_open = Path.open
    class InterruptedWrite:
        def __init__(self, out): self.out = out
        def __enter__(self): return self
        def __exit__(self, *args): self.out.close()
        def write(self, data):
            self.out.write(data[:5])
            self.out.flush()
            assert not final.exists(), 'partial content exposed at immutable snapshot path'
            raise OSError('disk full')
    def opened(path, mode='r', *args, **kwargs):
        out = real_open(path, mode, *args, **kwargs)
        return InterruptedWrite(out) if mode == 'xb' and path.parent == service.snapshots else out
    monkeypatch.setattr(Path, 'open', opened)
    try:
        with pytest.raises(OSError, match='disk full'):
            service.save_snapshot(snapshot)
        assert not final.exists()
        assert list(service.snapshots.iterdir()) == []
    finally:
        service.executor.shutdown()
