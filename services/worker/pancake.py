"""Pinned Pancake 0.5.8/0.5.11 planar-only adapter. No printer transport."""
import base64
import hashlib
import json
import math
import fcntl
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
import httpx


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def pack(raw):
    return {'bytes_base64': base64.b64encode(raw).decode(), 'sha256': hashlib.sha256(raw).hexdigest()}


def mapping(value):
    if not isinstance(value, dict):
        raise ValueError('invalid_snapshot')
    return value


def unpack(entry):
    mapping(entry)
    raw = base64.b64decode(entry['bytes_base64'], validate=True)
    if len(raw) > 2 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != entry['sha256']:
        raise ValueError('snapshot_hash_mismatch')
    return raw


def validate_machine(value, nozzle):
    mapping(value)
    if value.get('printer_model') != 'Flashforge AD5X':
        raise ValueError('foreign_printer')
    # Compare bounded numeric values before any implicit int-to-float conversion.
    if (isinstance(nozzle, bool) or not isinstance(nozzle, (int, float))
        or not 0.1 <= nozzle <= 1.2 or not math.isfinite(nozzle)):
        raise ValueError('invalid_nozzle')
    try:
        raw = value['nozzle_diameter']
        if not isinstance(raw, list) or len(raw) != 1:
            raise ValueError('nozzle_mismatch')
        n = raw[0]
        # Orca profiles encode diameters as strings; numeric JSON must be bounded
        # before float(), which can overflow on arbitrarily large JSON integers.
        if isinstance(n, str):
            if not 1 <= len(n) <= 32:
                raise ValueError('nozzle_mismatch')
            n = float(n)
        if (isinstance(n, bool) or not isinstance(n, (int, float))
            or not 0.1 <= n <= 1.2 or not math.isfinite(n)):
            raise ValueError('nozzle_mismatch')
        diameters = [float(n)]
    except (KeyError, TypeError, ValueError):
        raise ValueError('nozzle_mismatch') from None
    if diameters != [nozzle]:
        raise ValueError('nozzle_mismatch')


REVISION = '6b565e20d5d3edd76d657907d56d4903fb0d9c0f'
BINARY = 'f65f4cc0971700fc3505f5f8474ab220794fff8361246d9ab30dbdf9d00125de'
RESOURCES = '091d881003be2ac3cc2e61b59b33f0023d7de0a714ce528d76d8e17afe2f9b06'

# Complete tuples only: about revision, source archive SHA256, publication
# revision, binary SHA256, resources SHA256, engine source SHA. Never combine
# independently accepted fields or trust a self-reported version/image tag.
# 0.5.11: https://github.com/ZimengXiong/PancakeSlicer/releases/tag/v0.5.11
# qualification.json from PancakeSlicer-linux-x64-qualification.zip, SHA256
# 9fb31d7550539f4b58e97bae0890dd8c22060472931bad9529ba46f9ea0026d7.
# Archive SHA256 reproduced from the public tag with git archive --format=tar.gz.
QUALIFIED_IDENTITIES = (
    (REVISION, 'f5180e5ecdf4ac914c303ff0eebc66c5ff01b1ff1cc0f6e8fb0b8e59c3818cec',
     REVISION, BINARY, RESOURCES, 'c705e8304592c902205c13e4e28c9d7af974d365'),
    ('4a1592a0db934765c4da382a38e1fccdd57c977a',
     'ca892321264e92bf5d7a3943503eb3965c349e9e3e0a204aef8121772419dc7e',
     '4a1592a0db934765c4da382a38e1fccdd57c977a',
     '6277833e9c95c2004246f309814234c0b5d9c0bf60ef80a02f16a923ac1065b1',
     'cfeeb50d15685b1180ac90517a010a42286e220075b7d3adfe14d1553b7e198e',
     'c7a885ea6027f708e16298ab7d90d25064be7c53'),
)


def validate_identity(about, health):
    if not isinstance(about, dict) or not isinstance(health, dict):
        raise ValueError('engine_identity_mismatch')
    manifest = health.get('artifact_manifest', {})
    if not isinstance(manifest, dict):
        raise ValueError('engine_identity_mismatch')
    identity = (about.get('revision'), about.get('source_sha256'),
                manifest.get('publication_main_sha'), manifest.get('binary_sha256'),
                manifest.get('resources_sha256'), manifest.get('source_sha'))
    if identity not in QUALIFIED_IDENTITIES or health.get('engine_state') != 'qualified':
        raise ValueError('engine_identity_mismatch')
    return {'about': about, 'manifest': manifest}


def validate_submission(job, snapshot):
    request = job.get('request', {})
    submission = request.get('submission', {})
    library = submission.get('library', {})
    manifest = snapshot['engine']['manifest']
    artifact = submission.get('artifact', {})
    if (not submission or request.get('force_planar') is not True
        or any(library.get(k) != v for k, v in snapshot['selection'].items())
        or library.get('project', {}) != Pancake.resolver_selection(snapshot).get('project', {})
        or any(artifact.get(k) != manifest.get(k) for k in ('binary_sha256', 'resources_sha256', 'source_sha'))
        or job.get('record', {}).get('inputs', {}).get('mode') != 'off'):
        raise ValueError('submission_identity_mismatch')
    machine = dict(submission.get('profiles', {}).get('printer', {}).get('Config', {}))
    # The pinned engine serializes a single nozzle as a scalar in this record.
    if isinstance(machine.get('nozzle_diameter'), str):
        machine['nozzle_diameter'] = [machine['nozzle_diameter']]
    validate_machine(machine, snapshot['nozzle'])
    if 'settings' in snapshot:
        pairs = submission.get('overrides', [])
        effective = snapshot['effective_settings']['overrides']
        for key, value in effective.items():
            if [p for p in pairs if isinstance(p, list) and len(p) == 2 and p[0] == key] != [[key, value]]:
                raise ValueError('submission_settings_mismatch')


def preview(raw, max_segments=50000):
    """Bounded linear-extrusion preview, not a G-code interpreter/safety checker."""
    position = [0., 0., 0.]
    e, tool, absolute, absolute_e = 0., 0, True, True
    segments, estimates, layers = [], {}, set()
    truncated = False
    unsupported = set()
    for line in raw.decode('utf-8', errors='replace').splitlines():
        if line.startswith(';'):
            if 'estimated printing time' in line or 'filament used' in line:
                key, sep, value = line[1:].partition('=')
                if sep and len(estimates) < 32:
                    estimates[key.strip()[:100]] = value.strip()[:200]
            continue
        code = line.partition(';')[0].strip().upper()
        if not code:
            continue
        cmd = code.split()[0]
        if cmd == 'G90': absolute = True
        elif cmd == 'G91': absolute = False
        elif cmd == 'M82': absolute_e = True
        elif cmd == 'M83': absolute_e = False
        elif re.fullmatch(r'T[0-9]+', cmd): tool = int(cmd[1:])
        elif cmd in ('G0', 'G1', 'G92'):
            values = {k: float(v) for k, v in re.findall(r'([XYZE])([+-]?(?:\d+(?:\.\d*)?|\.\d+))', code)}
            if not all(math.isfinite(v) and abs(v) < 1e7 for v in values.values()):
                raise ValueError('invalid_gcode_coordinates')
            if cmd == 'G92':
                position = [values.get(k, position[i]) for i, k in enumerate('XYZ')]
                e = values.get('E', e)
                continue
            target = [values.get(k, position[i]) if absolute else position[i] + values.get(k, 0.) for i, k in enumerate('XYZ')]
            new_e = values.get('E', e) if absolute_e else e + values.get('E', 0.)
            if new_e > e and target != position:
                if len(segments) < max_segments:
                    segments.append({'from': position, 'to': target, 'tool': tool, 'z': target[2]})
                    layers.add(target[2])
                else:
                    truncated = True
            position, e = target, new_e
        elif cmd in ('G2', 'G3'):
            unsupported.add(cmd)
    return {'segments': segments, 'layers': sorted(layers), 'truncated': truncated,
            'unsupported_motion': sorted(unsupported), 'estimates': estimates,
            'kind': 'linear_extrusion_only', 'physical_printer_eligible': False}


class Pancake:
    def __init__(self, base_url, root, *, token=None, transport=None, timeout=120, poll_seconds=0.5):
        url = urlsplit(base_url)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('', '/'):
            raise ValueError('invalid_engine_url')
        if not 0 < timeout <= 3600 or not 0 <= poll_seconds <= 5:
            raise ValueError('invalid_slice_limits')
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(base_url=base_url.rstrip('/'), transport=transport, timeout=10, follow_redirects=False,
                                   trust_env=False, headers={'Authorization': 'Bearer ' + token} if token else {})
        self.timeout, self.poll_seconds = timeout, poll_seconds

    def request(self, method, path, *, limit=2 * 1024 * 1024, **kwargs):
        request_deadline = time.monotonic() + 10
        with self.client.stream(method, path, **kwargs) as response:
            response.raise_for_status()
            # Never follow a redirect, including to a LAN printer or credentials sink.
            if response.status_code >= 300:
                raise ValueError('engine_redirect_forbidden')
            data = bytearray()
            for chunk in response.iter_bytes():
                if time.monotonic() > request_deadline:
                    raise TimeoutError('engine_request_deadline')
                if len(data) + len(chunk) > limit:
                    raise ValueError('engine_response_limit')
                data.extend(chunk)
            return bytes(data)

    def identity(self):
        about = json.loads(self.request('GET', '/api/about'))
        health = json.loads(self.request('GET', '/api/healthz'))
        return validate_identity(about, health)

    @staticmethod
    def validate_selection(selection):
        mapping(selection)
        allowed = {'printer', 'filaments', 'slots', 'print', 'layerHeight'}
        if (set(selection) != allowed or not isinstance(selection['filaments'], list)
            or not isinstance(selection['slots'], list)
            or not 1 <= len(selection['filaments']) <= 4 or len(selection['slots']) != len(selection['filaments'])
            or not all(isinstance(v, str) and 1 <= len(v) <= 200 for v in [selection['printer'], selection['print'], *selection['filaments'], *selection['slots']])
            or not isinstance(selection['layerHeight'], (int, float)) or not 0.05 <= selection['layerHeight'] <= 0.6):
            raise ValueError('invalid_profile_selection')
    @staticmethod
    def setting_overrides(settings):
        if not isinstance(settings, dict) or set(settings) - {'infill_percent', 'wall_loops', 'supports'}:
            raise ValueError('invalid_slice_settings')
        out = {}
        if 'infill_percent' in settings:
            n = settings['infill_percent']
            if isinstance(n, bool) or not isinstance(n, (int, float)) or not 0 <= n <= 100 or not math.isfinite(n):
                raise ValueError('invalid_slice_settings')
            out['sparse_infill_density'] = format(n, '.15g') + '%'
        if 'wall_loops' in settings:
            n = settings['wall_loops']
            if type(n) is not int or not 1 <= n <= 12:
                raise ValueError('invalid_slice_settings')
            out['wall_loops'] = str(n)
        if 'supports' in settings:
            if settings['supports'] not in ('profile', 'off', 'on'):
                raise ValueError('invalid_slice_settings')
            if settings['supports'] != 'profile':
                out['enable_support'] = '1' if settings['supports'] == 'on' else '0'
        return out

    @staticmethod
    def resolver_selection(snapshot):
        selection = dict(snapshot['selection'])
        if 'settings' in snapshot:
            selection['project'] = {'process': Pancake.setting_overrides(snapshot['settings'])}
        return selection

    def snapshot(self, selection, nozzle, *, settings=None):
        self.validate_selection(selection)
        overrides = self.setting_overrides(settings) if settings is not None else None
        resolved_selection = dict(selection)
        if overrides is not None:
            resolved_selection['project'] = {'process': overrides}
        identity = self.identity()
        library = self.request('GET', '/api/library')
        profiles = {}
        for kind in ['machine', 'process'] + ['filament'] * len(selection['filaments']):
            slot = sum(k.startswith('filament:') for k in profiles) if kind == 'filament' else 0
            raw = self.request('POST', '/api/library/export', json={'kind': 'current', 'selection': resolved_selection, 'type': kind, 'slot': slot})
            value = json.loads(raw)
            if kind == 'machine':
                validate_machine(value, nozzle)
            self.validate_scripts(value)
            profiles[f'filament:{slot}' if kind == 'filament' else kind] = pack(raw)
        extra = {}
        if overrides is not None:
            answer = json.loads(self.request('POST', '/api/resolve', json=resolved_selection))['print']
            self.validate_scripts(mapping(answer.get('values')))
            exported = json.loads(unpack(profiles['process']))
            if answer.get('status', {}).get('ok') is not True or any(
                answer.get('values', {}).get(k) != v or answer.get('layers', {}).get(k, {}).get('project') != v
                or exported.get(k) != v for k, v in overrides.items()
            ):
                raise ValueError('settings_override_unavailable')
            effective = {'overrides': overrides, 'sources': {k: 'project' for k in overrides}}
            extra = {'settings': dict(settings), 'effective_settings': effective,
                     'effective_settings_sha256': hashlib.sha256(canonical(effective)).hexdigest()}
        if self.request('GET', '/api/library') != library:
            raise ValueError('profile_changed')
        return {'schema': 1, 'engine': identity, 'selection': selection, 'nozzle': nozzle,
                'library': pack(library), 'profiles': profiles, 'physical_printer_eligible': False,
                'verification': 'engine_feasibility_only_not_proven_AD5X', **extra}

    @staticmethod
    def validate_scripts(value):
        # Embedded printer G-code is data. Host post-process executables are forbidden.
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = ''.join(c for c in key.lower() if c.isalnum())
                if ('postprocess' in normalized or normalized in ('command', 'script')) and child not in ('', [], None, False):
                    raise ValueError('profile_script_forbidden')
                Pancake.validate_scripts(child)
        elif isinstance(value, list):
            for child in value: Pancake.validate_scripts(child)

    def validate_snapshot(self, snapshot):
        mapping(snapshot)
        if snapshot.get('schema') != 1:
            raise ValueError('snapshot_schema_mismatch')
        profiles = mapping(snapshot['profiles'])
        engine = mapping(snapshot['engine'])
        mapping(engine['about'])
        mapping(engine['manifest'])
        self.validate_selection(snapshot['selection'])
        nozzle = snapshot['nozzle']
        if isinstance(nozzle, bool) or not isinstance(nozzle, (int, float)):
            raise ValueError('invalid_nozzle')
        validate_machine(mapping(json.loads(unpack(profiles['machine']))), nozzle)
        for entry in profiles.values():
            self.validate_scripts(mapping(json.loads(unpack(entry))))
        mapping(json.loads(unpack(snapshot['library'])))
        live = self.snapshot(snapshot['selection'], snapshot['nozzle'], settings=snapshot.get('settings'))
        if canonical(live) != canonical(snapshot):
            raise ValueError('profile_or_engine_changed')

    def run(self, model, filename, snapshot, *, cancel=None, on_update=None, identifier=None):
        if not isinstance(model, bytes) or not 0 < len(model) <= 32 * 1024 * 1024:
            raise ValueError('model_limit')
        if not re.fullmatch(r'[A-Za-z0-9_. -]{1,150}\.(?:stl|3mf)', filename, flags=re.I):
            raise ValueError('unsafe_filename')
        if filename.lower().endswith('.3mf'):
            raise ValueError('project_slicing_not_qualified')
        identifier = identifier or uuid.uuid4().hex
        if not re.fullmatch('[a-f0-9]{32}', identifier):
            raise ValueError('invalid_slice_id')
        with (self.root / '.slice.lock').open('a+b') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('slice_busy') from None
            return self._run(model, filename, snapshot, identifier, cancel, on_update)

    def _run(self, model, filename, snapshot, identifier, cancel, on_update):
        marker = self.root / '.remote-active.json'
        terminal = {'done', 'error', 'failed', 'cancelled', 'canceled'}
        if marker.exists():
            old = json.loads(marker.read_bytes()).get('id')
            if old is None:
                raise RuntimeError('slice_submission_unknown')
            if not isinstance(old, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,100}', old):
                raise RuntimeError('slice_submission_unknown')
            previous = json.loads(self.request('GET', '/api/jobs/' + old))
            if previous.get('state') not in terminal:
                raise RuntimeError('slice_busy_remote_unconfirmed')
            marker.unlink()
        self.validate_snapshot(snapshot)
        directory = self.root / identifier
        directory.mkdir(mode=0o700, exist_ok=False)
        (directory / 'snapshot.json').write_bytes(canonical(snapshot))
        digest = hashlib.sha256(model).hexdigest()
        result = {'id': identifier, 'status': 'slicing', 'input_sha256': digest,
                  'snapshot_sha256': hashlib.sha256(canonical(snapshot)).hexdigest(),
                  'physical_printer_eligible': False}
        remote = None
        def update():
            temporary = directory / 'state.tmp'
            temporary.write_bytes(canonical(result))
            temporary.replace(directory / 'state.json')
            if on_update: on_update(dict(result))
        update()
        deadline = time.monotonic() + self.timeout
        try:
            if cancel is not None and cancel.is_set():
                result['status'] = 'cancelled'
                return result
            self.request('PUT', '/api/blobs/' + digest, content=model)
            spec = {'library': self.resolver_selection(snapshot), 'files': [{'name': filename, 'sha256': digest}],
                    'force_planar': True, 'output': 'gcode', 'filename': 'ad5x-link-' + identifier}
            # validate_snapshot has already matched the entire pinned identity.
            # 0.5.8 accepts multipart fields; 0.5.11 createJob requires typed JSON.
            marker.write_bytes(canonical({'id': None, 'key': 'ad5x-link-' + identifier}))
            headers = {'Idempotency-Key': 'ad5x-link-' + identifier}
            if snapshot['engine']['about']['revision'] == REVISION:
                fields = {key: json.dumps(value) if key in ('library', 'files') else
                          '1' if key == 'force_planar' else value for key, value in spec.items()}
                raw_job = self.request('POST', '/api/jobs',
                                       files={key: (None, value) for key, value in fields.items()}, headers=headers)
            else:
                raw_job = self.request('POST', '/api/jobs', json=spec, headers=headers)
            job = json.loads(raw_job)
            remote = job['id']
            if not isinstance(remote, str) or not re.fullmatch('[a-zA-Z0-9_-]{1,100}', remote):
                raise ValueError('invalid_remote_job_id')
            marker.write_bytes(canonical({'id': remote}))
            result['engine_job_id'] = remote
            log_size = 0
            with (directory / 'worker.log').open('wb') as log:
                while True:
                    job = json.loads(self.request('GET', '/api/jobs/' + remote))
                    state = job.get('state')
                    result.update(engine_state=state, progress=job.get('progress'), stage=job.get('stage'))
                    line = canonical({k: job.get(k) for k in ('state', 'stage', 'progress', 'error_code')}) + b'\n'
                    remaining = max(0, 65536 - log_size)
                    log.write(line[:remaining]); log_size += min(remaining, len(line))
                    result['log_truncated'] = len(line) > remaining
                    update()
                    if state in terminal:
                        marker.unlink(missing_ok=True)
                        break
                    if (cancel is not None and cancel.is_set()) or time.monotonic() >= deadline:
                        result['status'] = 'cancelled' if cancel is not None and cancel.is_set() else 'timed_out'
                        self.request('POST', '/api/jobs/' + remote + '/cancel')
                        confirmation = json.loads(self.request('GET', '/api/jobs/' + remote))
                        result['remote_cancel_confirmed'] = confirmation.get('state') in terminal
                        if result['remote_cancel_confirmed']: marker.unlink(missing_ok=True)
                        return result
                    time.sleep(self.poll_seconds)
            (directory / 'engine-job.json').write_bytes(canonical(job))
            if state != 'done':
                result.update(status='cancelled' if state in ('canceled', 'cancelled') else 'failed', error_code=job.get('error_code', 'engine_slice_failed'))
                return result
            validate_submission(job, snapshot)
            self.validate_snapshot(snapshot)
            raw = self.request('GET', '/api/jobs/' + remote + '/download', limit=64 * 1024 * 1024)
            if b'\x00' in raw or not re.search(rb'(?m)^G[01]\s', raw):
                raise ValueError('invalid_gcode_artifact')
            for key, value in snapshot.get('effective_settings', {}).get('overrides', {}).items():
                observed = re.findall(rb'(?m)^; ' + re.escape(key.encode()) + rb' = ([^\r\n]*)\r?$', raw)
                if not observed or any(item.decode() != value for item in observed):
                    raise ValueError('artifact_settings_mismatch')
            (directory / 'result.gcode').write_bytes(raw)
            extracted = preview(raw)
            (directory / 'preview.json').write_bytes(canonical(extracted))
            result.update(status='completed', artifact_sha256=hashlib.sha256(raw).hexdigest(), artifact_bytes=len(raw),
                          preview=extracted, metadata=job.get('record', {}))
            return result
        except Exception:
            result.update(status='failed', error_code='slice_failed')
            # Submission is not retried; uncertain remote work keeps the persistent busy marker.
            if remote and marker.exists():
                try: self.request('POST', '/api/jobs/' + remote + '/cancel')
                except Exception: pass
            raise
        finally:
            update()
