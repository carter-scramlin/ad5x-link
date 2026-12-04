"""Persisted print intent. Real printer writes are deliberately unavailable."""
import fcntl
import hashlib
import json
import re
import time
import uuid
from contextlib import contextmanager

from services.api.auth import fail
from fastapi import Header
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictBool


class CreateJob(BaseModel):
    model_config = ConfigDict(extra='forbid')
    slice_id: str = Field(min_length=1, max_length=64)
    printer_id: str = Field(default='ad5x', pattern='^ad5x$')
    requested_tools: list[StrictInt] | None = Field(default=None, max_length=32)


class Revision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: StrictInt = Field(ge=0)


class ToolMapping(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tool: StrictInt = Field(ge=0, le=255)
    slot: StrictInt = Field(ge=1, le=4)


class MappingRequest(Revision):
    mapping: list[ToolMapping] = Field(min_length=1, max_length=32)


class ConfirmationRequest(Revision):
    acknowledged: StrictBool


def install_jobs(app, store, authorize, status_provider, slicing, adapter_factory=None):
    """Install once, after slicing; status_provider accepts printer_id. No shutdown work."""
    jobs = Jobs(store, status_provider, slicing, adapter_factory)
    app.state.jobs = jobs

    @app.get('/api/v1/jobs/capabilities')
    def capabilities(authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return {'persisted_jobs': True, 'preflight': True, 'mapping': True,
                'mock_start': True, 'real_start': False, 'real_upload': False,
                'controls': False, 'queue_autostart': False,
                'reason': 'Real transport disabled pending proven profiles and supervised hardware acceptance.'}

    @app.get('/api/v1/jobs')
    def listing(authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        with jobs.tx() as db:
            values = [json.loads(r[0]) for r in db.execute('SELECT document FROM print_jobs ORDER BY id')]
        return {'jobs': values}

    @app.post('/api/v1/jobs', status_code=201)
    def create(body: CreateJob, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return jobs.create(body.slice_id, body.printer_id, body.requested_tools)

    @app.get('/api/v1/jobs/{identifier}')
    def get(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        return jobs.get(identifier)

    @app.put('/api/v1/jobs/{identifier}/mapping')
    def mapping(identifier: str, body: MappingRequest, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return jobs.map(identifier, [m.model_dump() for m in body.mapping], body.expected_revision)

    @app.post('/api/v1/jobs/{identifier}/preflight')
    def preflight(identifier: str, body: Revision, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return jobs.preflight(identifier, body.expected_revision)

    @app.post('/api/v1/jobs/{identifier}/confirm')
    def confirm(identifier: str, body: ConfirmationRequest, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        return jobs.confirm(identifier, body.expected_revision, body.acknowledged)

    @app.post('/api/v1/jobs/{identifier}/start')
    def start(identifier: str, body: Revision, authorization: str | None = Header(default=None),
              idempotency_key: str = Header(alias='Idempotency-Key')):
        authorize(authorization, 'projects:write')
        return jobs.start(identifier, body.expected_revision, idempotency_key)

    @app.post('/api/v1/jobs/{identifier}/{action}')
    def unsupported(identifier: str, action: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        jobs.get(identifier)
        fail(501, 'job_control_unsupported')

    return jobs


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class MockAdapter:
    """In-memory test transport: no sockets, commands, macros, or hardware writes."""
    def __init__(self, fail_at=None):
        self.events, self.fail_at = [], fail_at

    def _event(self, operation, **values):
        self.events.append({'operation': operation, **values})
        if self.fail_at == operation:
            raise ConnectionError('simulated lost response')

    def upload(self, artifact, *, manual_start):
        self._event('upload', manual_start=manual_start, artifact_sha256=sha(artifact))
        return {'filename': 'mock-only.gcode'}

    def check_mapping(self, mapping):
        self._event('check_mapping', mapping=mapping)
        return True

    def start(self, filename):
        self._event('start', filename=filename)
        return {'accepted': True}


class Jobs:
    def __init__(self, store, status_provider, slicing, adapter_factory=None):
        self.store, self.status_provider, self.slicing = store, status_provider, slicing
        self.adapter_factory = adapter_factory
        self.clock = time.time
        with self.tx() as db:
            db.execute('CREATE TABLE IF NOT EXISTS print_jobs (id TEXT PRIMARY KEY, document TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS print_reservations (printer TEXT PRIMARY KEY, job TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS print_operations (key TEXT PRIMARY KEY, job TEXT NOT NULL, fingerprint TEXT NOT NULL)')
        self._recover()

    @contextmanager
    def _printer_lock(self, printer, blocking=True):
        root = self.store.directory / 'print-locks'
        root.mkdir(exist_ok=True, mode=0o700)
        with (root / sha(printer.encode())).open('a') as handle:
            flags = fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB)
            fcntl.flock(handle, flags)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _recover(self):
        with self.tx() as db:
            jobs = [json.loads(r[0]) for r in db.execute('SELECT document FROM print_jobs')]
        for candidate in jobs:
            if candidate['state'] not in ('PREPARING', 'STARTING'):
                continue
            try:
                with self._printer_lock(candidate['printer_id'], blocking=False), self.tx() as db:
                    job = self._get(db, candidate['id'])
                    if job['state'] in ('PREPARING', 'STARTING'):
                        job['state'] = 'START_UNKNOWN' if job['state'] == 'STARTING' else 'INTERRUPTED'
                        job['error_code'] = 'process_interrupted'
                        self._save(db, job)
                        db.execute('INSERT OR IGNORE INTO print_reservations VALUES (?,?)', (job['printer_id'], job['id']))
            except BlockingIOError:
                pass

    @contextmanager
    def tx(self):
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            yield db

    def _get(self, db, identifier):
        row = db.execute('SELECT document FROM print_jobs WHERE id=?', (identifier,)).fetchone()
        if row is None:
            fail(404, 'job_not_found')
        return json.loads(row[0])

    def _save(self, db, job):
        db.execute('INSERT OR REPLACE INTO print_jobs VALUES (?,?)', (job['id'], canonical(job)))

    def get(self, identifier):
        with self.tx() as db:
            return self._get(db, identifier)

    def _revision(self, job, expected):
        if type(expected) is not int or expected != job['revision']:
            fail(409, 'revision_conflict')
        if job['state'] not in ('DRAFT', 'MAPPED', 'PREFLIGHTED', 'CONFIRMED'):
            fail(409, 'job_locked')

    def _mapping(self, job, mapping, status):
        slots = {s['slot']: s for s in status['slots']}
        if len(slots) != len(status['slots']):
            fail(409, 'ambiguous_slots')
        if (not mapping or len(mapping) != len(job['requested_tools'])
            or any(type(m.get('tool')) is not int or type(m.get('slot')) is not int for m in mapping)
            or sorted(m['tool'] for m in mapping) != job['requested_tools']
            or len({m['slot'] for m in mapping}) != len(mapping)):
            fail(422, 'invalid_mapping')
        result = []
        for m in sorted(mapping, key=lambda m: m['tool']):
            slot = slots.get(m['slot'])
            if not slot or not 1 <= m['slot'] <= 4 or slot.get('lane_id') != f"lane{m['slot']}" or slot.get('present') is not True:
                fail(409, 'slot_unavailable')
            result.append({'tool': m['tool'], 'slot': m['slot'], 'lane_id': slot['lane_id']})
        return result

    def map(self, identifier, mapping, expected_revision):
        with self.tx() as db:
            job = self._get(db, identifier)
            self._revision(job, expected_revision)
            status = self.status_provider(job['printer_id'])
            job['mapping'] = self._mapping(job, mapping, status)
            job.update(revision=job['revision'] + 1, state='MAPPED')
            job.pop('preflight', None)
            job.pop('confirmation', None)
            self._save(db, job)
            return job

    def _ready(self, status):
        if status.get('connected') is not True or status.get('state') not in ('standby', 'complete', 'ready'):
            fail(409, 'printer_not_ready')

    def _artifact(self, job):
        state = self.slicing.get(job['slice_id'])
        path = self.slicing.file(job['slice_id'], 'result.gcode')
        raw = path.read_bytes()
        if (state.get('status') != 'completed' or state.get('snapshot_id') != job['snapshot_id']
            or state.get('project_id') != job['project_id'] or sha(raw) != job['artifact_sha256']):
            fail(409, 'artifact_changed')
        self.slicing.snapshot(job['snapshot_id'])
        return raw

    def _binding(self, job, status):
        return sha(canonical({'job': job['id'], 'artifact': job['artifact_sha256'], 'profile': job['snapshot_id'],
                              'project': job['project_id'], 'mapping': job['mapping'],
                              'revision': job['revision'], 'printer': job['printer_id'],
                              'mode': status.get('mode'), 'slots': status.get('slots'),
                              'status_revision': status.get('revision')}).encode())

    def preflight(self, identifier, expected_revision):
        from fastapi import HTTPException
        try:
            return self._preflight(identifier, expected_revision)
        except HTTPException as exc:
            if exc.detail['code'] not in ('revision_conflict', 'job_locked'):
                self._invalidate(identifier)
            raise

    def _preflight(self, identifier, expected_revision):
        with self.tx() as db:
            job = self._get(db, identifier)
            self._revision(job, expected_revision)
            if job['tools_source'] != 'gcode_tool_commands':
                fail(409, 'tool_metadata_unverified')
            status = self.status_provider(job['printer_id'])
            self._ready(status)
            self._artifact(job)
            self._mapping(job, job['mapping'], status)
            job.update(revision=job['revision'] + 1, state='PREFLIGHTED')
            job.pop('confirmation', None)
            job['preflight'] = {'binding': self._binding(job, status), 'expires_at': self.clock() + 120}
            self._save(db, job)
            return job

    def _fresh(self, job, status):
        preflight = job.get('preflight', {})
        self._ready(status)
        self._artifact(job)
        self._mapping(job, job['mapping'], status)
        if (preflight.get('expires_at', 0) <= self.clock()
            or preflight.get('binding') != self._binding(job, status)):
            fail(409, 'preflight_stale')

    def _invalidate(self, identifier):
        with self.tx() as db:
            job = self._get(db, identifier)
            if job['state'] in ('PREFLIGHTED', 'CONFIRMED'):
                job.update(state='MAPPED', revision=job['revision'] + 1)
                job.pop('preflight', None)
                job.pop('confirmation', None)
                self._save(db, job)

    def confirm(self, identifier, expected_revision, acknowledged):
        from fastapi import HTTPException
        try:
            with self.tx() as db:
                job = self._get(db, identifier)
                self._revision(job, expected_revision)
                if acknowledged is not True:
                    fail(422, 'explicit_confirmation_required')
                try:
                    self._fresh(job, self.status_provider(job['printer_id']))
                except HTTPException:
                    fail(409, 'preflight_stale')
                job['state'] = 'CONFIRMED'
                job['confirmation'] = {'binding': job['preflight']['binding'],
                                       'expires_at': min(self.clock() + 60, job['preflight']['expires_at'])}
                self._save(db, job)
                return job
        except HTTPException as exc:
            if exc.detail['code'] == 'preflight_stale':
                self._invalidate(identifier)
            raise

    def start(self, identifier, expected_revision, idempotency_key):
        from fastapi import HTTPException
        if not isinstance(idempotency_key, str) or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', idempotency_key):
            fail(422, 'invalid_idempotency_key')
        fingerprint = sha(canonical({'job': identifier, 'revision': expected_revision}).encode())
        printer = self.get(identifier)['printer_id']
        with self._printer_lock(printer):
            try:
                with self.tx() as db:
                    prior = db.execute('SELECT job,fingerprint FROM print_operations WHERE key=?', (idempotency_key,)).fetchone()
                    if prior:
                        if prior['job'] != identifier or prior['fingerprint'] != fingerprint:
                            fail(409, 'idempotency_conflict')
                        return self._get(db, identifier)
                    job = self._get(db, identifier)
                    self._revision(job, expected_revision)
                    status = self.status_provider(printer)
                    try:
                        self._fresh(job, status)
                    except HTTPException:
                        fail(409, 'preflight_stale')
                    confirmation = job.get('confirmation', {})
                    if (job['state'] != 'CONFIRMED' or confirmation.get('expires_at', 0) <= self.clock()
                        or confirmation.get('binding') != job['preflight']['binding']):
                        fail(409, 'confirmation_required')
                    if status.get('mode') != 'mock':
                        current = self.slicing.get(job['slice_id'])
                        if not job['physical_printer_eligible'] or current.get('physical_printer_eligible') is not True:
                            fail(403, 'profile_not_physical_eligible')
                        fail(501, 'real_adapter_disabled')
                    if db.execute('SELECT 1 FROM print_reservations WHERE printer=?', (printer,)).fetchone():
                        fail(409, 'printer_reserved')
                    adapter = self.adapter_factory(printer) if self.adapter_factory else MockAdapter()
                    if not isinstance(adapter, MockAdapter):
                        fail(501, 'unapproved_adapter')
                    db.execute('INSERT INTO print_reservations VALUES (?,?)', (printer, identifier))
                    db.execute('INSERT INTO print_operations VALUES (?,?,?)', (idempotency_key, identifier, fingerprint))
                    job.update(state='PREPARING', simulated=True)
                    self._save(db, job)
            except HTTPException as exc:
                if exc.detail['code'] == 'preflight_stale':
                    self._invalidate(identifier)
                raise
            phase = 'PREPARING'
            try:
                artifact = self._artifact(job)
                upload = adapter.upload(artifact, manual_start=False)
                if adapter.check_mapping(job['mapping']) is not True:
                    raise ValueError('mapping_not_verified')
                # Re-read immediately before the explicit start, never trust the upload phase.
                self._fresh(job, self.status_provider(printer))
                if job['confirmation']['expires_at'] <= self.clock():
                    raise ValueError('confirmation_expired')
                with self.tx() as db:
                    job['state'] = phase = 'STARTING'
                    self._save(db, job)
                response = adapter.start(upload['filename'])
                if response.get('accepted') is not True:
                    raise ValueError('start_not_confirmed')
                job['state'] = 'STARTED'
            except Exception:
                job['state'] = 'START_UNKNOWN' if phase == 'STARTING' else 'INTERRUPTED'
                job['error_code'] = 'start_reply_unknown' if phase == 'STARTING' else 'preparation_interrupted'
            with self.tx() as db:
                self._save(db, job)
            return job

    def create(self, slice_id, printer_id='ad5x', requested_tools=None):
        state = self.slicing.get(slice_id)
        if state['status'] != 'completed':
            fail(409, 'slice_not_completed')
        path = self.slicing.file(slice_id, 'result.gcode')
        raw = path.read_bytes()
        artifact = sha(raw)
        if artifact != state.get('artifact_sha256'):
            fail(409, 'artifact_hash_mismatch')
        self.slicing.snapshot(state['snapshot_id'])
        tools = sorted({int(m.group(1)) for m in re.finditer(rb'(?mi)^\s*T(\d+)\s*(?:;[^\r\n]*)?$', raw)})
        source = 'gcode_tool_commands' if tools else 'explicit_unverified'
        if requested_tools is not None:
            if (not isinstance(requested_tools, list) or not 1 <= len(requested_tools) <= 32
                or any(type(t) is not int or not 0 <= t <= 255 for t in requested_tools)
                or len(set(requested_tools)) != len(requested_tools)):
                fail(422, 'invalid_requested_tools')
            if tools and sorted(requested_tools) != tools:
                fail(422, 'requested_tools_mismatch')
        if not tools:
            if requested_tools is None:
                fail(422, 'requested_tools_required')
            tools = sorted(requested_tools)
        if len(tools) > 32 or any(t > 255 for t in tools):
            fail(422, 'invalid_requested_tools')
        job = {'id': uuid.uuid4().hex, 'slice_id': slice_id, 'printer_id': printer_id,
               'project_id': state['project_id'], 'snapshot_id': state['snapshot_id'],
               'artifact_sha256': artifact, 'physical_printer_eligible': state.get('physical_printer_eligible') is True,
               'requested_tools': tools, 'tools_source': source,
               'mapping': [], 'revision': 0, 'state': 'DRAFT', 'created_at': time.time()}
        with self.tx() as db:
            self._save(db, job)
        return job
