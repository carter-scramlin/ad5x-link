"""Original-project → pinned planar slice API; no print/upload transport.

Parent integration: install_slicing(app, store, authorize) after install_projects,
before registering unsupported routes; remove the old POST projects/{id}/slices stub.
"""
import hashlib
import json
import logging
import os
import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
from fastapi import Header
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from services.api.auth import fail
from services.worker.pancake import Pancake, canonical


class SnapshotRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    selection: dict
    nozzle: float = Field(ge=0.1, le=1.2)
    settings: dict | None = None


class SliceRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    snapshot_id: str = Field(pattern='^[a-f0-9]{64}$')


class Slicing:
    def __init__(self, store, worker):
        self.store, self.worker = store, worker
        self.root = store.directory / 'slices' if worker is None else worker.root
        self.snapshots = store.directory / 'profile-snapshots'
        self.snapshots.mkdir(parents=True, exist_ok=True)
        self.root.mkdir(parents=True, exist_ok=True)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ad5x-slice')
        self.slot = threading.Lock()
        self.states = {}
        self.cancels = {}
        self.state_lock = threading.Lock()

    def require_worker(self):
        if self.worker is None:
            fail(503, 'slicing_not_configured')
        return self.worker

    def save_snapshot(self, snapshot):
        raw = canonical(snapshot)
        if len(raw) > 12 * 1024 * 1024:
            fail(413, 'snapshot_limit')
        identifier = hashlib.sha256(raw).hexdigest()
        path = self.snapshots / (identifier + '.json')
        # Write and sync privately, then install atomically without replacing an identity.
        temporary = self.snapshots / ('.' + identifier + '.' + uuid.uuid4().hex + '.tmp')
        try:
            with temporary.open('xb') as out:
                os.chmod(temporary, 0o600)
                out.write(raw)
                out.flush()
                os.fsync(out.fileno())
            try:
                os.link(temporary, path)
            except FileExistsError:
                if hashlib.sha256(path.read_bytes()).hexdigest() != identifier:
                    fail(409, 'snapshot_hash_mismatch')
            # Persist the newly installed directory entry before reporting success.
            directory_fd = os.open(self.snapshots, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        finally:
            temporary.unlink(missing_ok=True)
        return {'id': identifier, 'physical_printer_eligible': False, 'verification': snapshot['verification']}

    def snapshot(self, identifier):
        if not re.fullmatch('[a-f0-9]{64}', identifier):
            fail(404, 'snapshot_not_found')
        try:
            raw = (self.snapshots / (identifier + '.json')).read_bytes()
        except FileNotFoundError:
            fail(404, 'snapshot_not_found')
        if hashlib.sha256(raw).hexdigest() != identifier:
            fail(409, 'snapshot_hash_mismatch')
        return json.loads(raw)

    def create(self, project_id, snapshot_id):
        worker = self.require_worker()
        with self.store.db() as db:
            row = db.execute('SELECT * FROM projects WHERE id=?', (project_id,)).fetchone()
        if row is None:
            fail(404, 'project_not_found')
        # STL is the verified path. 3MF editing/plate/material preservation is not yet qualified.
        # Reject it explicitly rather than silently discarding project profiles or object assignments.
        if row['kind'] != 'stl':
            fail(422, 'project_slicing_not_qualified' if row['kind'] == 'project3mf' else 'already_sliced')
        if not self.slot.acquire(blocking=False):
            fail(409, 'slice_busy')
        try:
            snapshot = self.snapshot(snapshot_id)
            raw = (self.store.directory / 'objects' / project_id).read_bytes()
            if hashlib.sha256(raw).hexdigest() != project_id:
                fail(409, 'original_hash_mismatch')
        except BaseException:
            self.slot.release()
            raise
        identifier = uuid.uuid4().hex
        cancel = threading.Event()
        value = {'id': identifier, 'project_id': project_id, 'snapshot_id': snapshot_id,
                 'status': 'slicing', 'physical_printer_eligible': False}
        with self.state_lock:
            self.states[identifier] = value
            self.cancels[identifier] = cancel
        def update(state):
            # Keep large preview/record separate from polling responses.
            with self.state_lock:
                self.states[identifier] = value | {k: v for k, v in state.items() if k not in ('preview', 'metadata')}
        def execute():
            try:
                worker.run(raw, 'original.stl', snapshot, identifier=identifier, cancel=cancel, on_update=update)
            except Exception as exc:
                code = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else 'engine_unavailable'
                if not re.fullmatch('[a-z_]{1,80}', code): code = 'slice_failed'
                update({'status': 'failed', 'error_code': code})
            finally:
                try:
                    with self.state_lock:
                        terminal = self.states[identifier]
                        self.cancels.pop(identifier, None)
                    directory = self.root / identifier
                    directory.mkdir(exist_ok=True, mode=0o700)
                    temporary = directory / 'api-state.tmp'
                    temporary.write_bytes(canonical(terminal))
                    temporary.replace(directory / 'api-state.json')
                except OSError:
                    with self.state_lock:
                        self.states[identifier] = self.states[identifier] | {
                            'persistence_error_code': 'slice_state_persistence_failed'}
                    raise
                finally:
                    self.slot.release()
        def observe(future):
            exc = future.exception()
            if exc is not None:
                logging.getLogger(__name__).error('slice_state_persistence_failed',
                                                  exc_info=(type(exc), exc, exc.__traceback__))
        try:
            self.executor.submit(execute).add_done_callback(observe)
        except BaseException:
            self.slot.release()
            raise
        return value

    def get(self, identifier):
        if not re.fullmatch('[a-f0-9]{32}', identifier):
            fail(404, 'slice_not_found')
        with self.state_lock:
            if identifier in self.states:
                return dict(self.states[identifier])
        path = self.root / identifier / 'api-state.json'
        if not path.is_file():
            path = self.root / identifier / 'state.json'
        if not path.is_file(): fail(404, 'slice_not_found')
        value = json.loads(path.read_bytes())
        if value.get('status') == 'slicing':
            value.update(status='interrupted', error_code='worker_restart_requires_new_slice')
        return {k: v for k, v in value.items() if k not in ('preview', 'metadata')}

    def cancel(self, identifier):
        value = self.get(identifier)
        with self.state_lock:
            cancel = self.cancels.get(identifier)
            if cancel is not None: cancel.set()
        return value | {'cancel_requested': cancel is not None}

    def file(self, identifier, filename):
        value = self.get(identifier)
        if value['status'] != 'completed': fail(409, 'slice_not_ready')
        path = self.root / identifier / filename
        if not path.is_file(): fail(404, 'slice_artifact_missing')
        if filename == 'result.gcode' and hashlib.sha256(path.read_bytes()).hexdigest() != value['artifact_sha256']:
            fail(409, 'artifact_hash_mismatch')
        return path

    def close(self):
        with self.state_lock:
            for cancel in self.cancels.values(): cancel.set()
        self.executor.shutdown(wait=True, cancel_futures=False)
        if self.worker is not None: self.worker.client.close()


def install_slicing(app, store, authorize, *, worker=None):
    url = os.environ.get('AD5X_PANCAKE_URL', '')
    if worker is None and url:
        worker = Pancake(url, store.directory / 'slices', token=os.environ.get('AD5X_PANCAKE_TOKEN'),
                         timeout=float(os.environ.get('AD5X_SLICE_TIMEOUT', '120')))
    service = Slicing(store, worker)
    app.state.slicing = service

    def engine_call(fn):
        try:
            return fn()
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            code = str(exc)
            if not re.fullmatch('[a-z_]{1,80}', code): code = 'invalid_snapshot'
            fail(422, code)
        except (httpx.HTTPError, OSError):
            fail(503, 'slicing_engine_unavailable')

    @app.get('/api/v1/slicing/profiles')
    def profiles(authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        engine = service.require_worker()
        return engine_call(lambda: {'engine': engine.identity(), 'library': json.loads(engine.request('GET', '/api/library')),
                                    'physical_printer_eligible': False})

    @app.get('/api/v1/slicing/settings')
    def settings(authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        if service.worker is None:
            return {'available': False, 'fields': [], 'reason': 'slicing_not_configured'}
        try:
            service.worker.identity()
        except (ValueError, KeyError, TypeError, httpx.HTTPError, OSError):
            return {'available': False, 'fields': [], 'reason': 'slicing_engine_unavailable_or_unpinned'}
        return {'available': True, 'fields': ['infill_percent', 'wall_loops', 'supports'],
                'defaults': {'supports': 'profile'},
                'contract': {'channel': 'library.project.process',
                             'infill_percent': {'min': 0, 'max': 100, 'key': 'sparse_infill_density', 'unit': '%'},
                             'wall_loops': {'min': 1, 'max': 12, 'type': 'integer', 'key': 'wall_loops'},
                             'supports': {'values': ['profile', 'off', 'on'], 'key': 'enable_support'}},
                'physical_printer_eligible': False}

    @app.post('/api/v1/slicing/snapshots', status_code=201)
    def capture(body: SnapshotRequest, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return engine_call(lambda: service.save_snapshot(service.require_worker().snapshot(body.selection, body.nozzle, settings=body.settings)))

    @app.post('/api/v1/slicing/snapshots/import', status_code=201)
    def import_snapshot(body: dict, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        def perform():
            service.require_worker().validate_snapshot(body)
            return service.save_snapshot(body)
        return engine_call(perform)

    @app.get('/api/v1/slicing/snapshots/{identifier}')
    def export_snapshot(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return service.snapshot(identifier)

    @app.post('/api/v1/projects/{project_id}/slices', status_code=202)
    def create(project_id: str, body: SliceRequest, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return service.create(project_id, body.snapshot_id)

    @app.get('/api/v1/slices/{identifier}')
    def status(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return service.get(identifier)

    @app.post('/api/v1/slices/{identifier}/cancel', status_code=202)
    def cancel(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return service.cancel(identifier)

    @app.get('/api/v1/slices/{identifier}/artifact')
    def artifact(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return FileResponse(service.file(identifier, 'result.gcode'), media_type='text/plain', filename='slice-' + identifier + '.gcode',
                            headers={'X-Physical-Printer-Eligible': 'false', 'Cache-Control': 'no-store'})

    @app.get('/api/v1/slices/{identifier}/preview')
    def preview(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return Response(service.file(identifier, 'preview.json').read_bytes(), media_type='application/json')

    @app.get('/api/v1/slices/{identifier}/metadata')
    def metadata(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        path = service.file(identifier, 'engine-job.json')
        return json.loads(path.read_bytes()).get('record', {})

    return service
