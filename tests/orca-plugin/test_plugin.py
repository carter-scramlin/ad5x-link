"""Simulated embedded-orca contracts; NOT installed-host acceptance."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

ENTRY = Path(__file__).resolve().parents[2] / 'integrations/orca-plugin/ad5x_link.py'

@pytest.fixture
def plugin(monkeypatch):
    registered, permissions = [], []
    base = type('Capability', (), {'get_config': lambda self: '{}'})
    fake = types.SimpleNamespace(base=object, plugin=lambda cls: cls,
        script=types.SimpleNamespace(ScriptPluginCapabilityBase=base),
        register_capability=registered.append,
        request_permissions=lambda **kw: permissions.append(kw))
    monkeypatch.setitem(sys.modules, 'orca', fake)
    spec = importlib.util.spec_from_file_location('ad5x_link_plugin', ENTRY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, registered, permissions


def test_registration_is_explicit_script_only(plugin):
    module, registered, permissions = plugin
    module.AD5XLinkPlugin().register_capabilities()
    assert registered == [module.AD5XLink]
    assert not permissions  # no hard-coded/wildcard destinations at load time
    assert module.AD5XLink().get_default_config() == {'server': '', 'printer_id': 'ad5x'}


def test_origin_security(plugin):
    module, _, _ = plugin
    assert module.validate_server('http://192.168.1.2:8127/') == 'http://192.168.1.2:8127'
    for value in ['http://example.com', 'https://user:pass@example.com', 'https://example.com/x', 'http://169.254.1.1', 'https://example.com?token=x']:
        with pytest.raises(ValueError):
            module.validate_server(value)


def test_token_storage_is_private_and_origin_bound(plugin, tmp_path, monkeypatch):
    module, _, _ = plugin
    path = tmp_path / 'state' / 'orca-token'
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(path))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    module.save_token('https://app.example', 'abc123')
    assert path.stat().st_mode & 0o777 == 0o600
    assert module.load_token('https://app.example') == 'abc123'
    with pytest.raises(ValueError):
        module.load_token('https://other.example')
    path.chmod(0o644)
    with pytest.raises(ValueError):
        module.load_token('https://app.example')


def test_token_rejects_public_parent(plugin, tmp_path, monkeypatch):
    module, _, _ = plugin
    path = tmp_path / 'orca-token'
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(path))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    module.save_token('https://app.example', 'abc123')
    tmp_path.chmod(0o777)
    with pytest.raises(ValueError):
        module.load_token('https://app.example')


def test_api_transport_upload_and_pairing(plugin, tmp_path, monkeypatch):
    import http.server
    import threading
    import json
    module, _, _ = plugin
    seen = []
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            seen.append((self.path, dict(self.headers), body))
            payload = {'id': 'project-1'}
            if self.path == '/api/v1/pairing':
                payload = {'id': 'pair-1', 'code': '123456', 'poll_secret': 'p' * 32}
            if self.path.endswith('/token'):
                payload = {'token': 'scoped-token'}
            self.send_response(201)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())
        def log_message(self, *args):
            pass
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        api = module.AppClient(f'http://127.0.0.1:{server.server_port}')
        assert api.begin_pairing()['code'] == '123456'
        assert api.finish_pairing({'id': 'pair-1', 'poll_secret': 'p' * 32}) == 'scoped-token'
        monkeypatch.setenv('AD5X_TOKEN', 'scoped-token')
        artifact = tmp_path / 'plate.gcode.3mf'
        original = b'PK\\x03\\x04original-archive'
        artifact.write_bytes(original)
        assert api.upload(artifact)['id'] == 'project-1'
        assert seen[-1][0] == '/api/v1/projects'
        assert seen[-1][1]['Authorization'] == 'Bearer scoped-token'
        assert original in seen[-1][2]
        assert b'plate.gcode.3mf' in seen[-1][2]
        assert json.loads(seen[0][2])['scopes'] == ['printer:read', 'projects:read', 'projects:write']
        assert [item[0] for item in seen] == ['/api/v1/pairing', '/api/v1/pairing/pair-1/token', '/api/v1/projects']
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_cancel_never_contacts_network(plugin, monkeypatch):
    module, _, _ = plugin
    module.orca.host = types.SimpleNamespace(ui=types.SimpleNamespace(show_dialog=lambda **kw: None))
    module.orca.ExecutionResult = types.SimpleNamespace(skipped=lambda message: message)
    monkeypatch.setattr(module.AppClient, 'request', lambda *a, **k: pytest.fail('network on cancel'))
    assert module.AD5XLink().execute() == 'Cancelled; no print requested.'


def test_ui_export_runs_only_after_explicit_choice(plugin, monkeypatch, tmp_path):
    module, _, _ = plugin
    destination = tmp_path / 'project.3mf'
    responses = iter([{'action': 'export', 'path': str(destination)}])
    exported = []
    def export(path):
        exported.append(path)
        Path(path).write_bytes(b'project')
    module.orca.host = types.SimpleNamespace(
        ui=types.SimpleNamespace(show_dialog=lambda **kw: next(responses), message=lambda *a, **kw: 'yes'),
        plater=lambda: types.SimpleNamespace(export_3mf_copy=export))
    module.orca.ExecutionResult = types.SimpleNamespace(success=lambda message='', data='': (message, data))
    cap = module.AD5XLink()
    monkeypatch.setattr(cap, 'get_config', lambda: '{"server":"http://127.0.0.1"}')
    monkeypatch.setattr(module.AppClient, 'upload', lambda self, path: {'id': 'same-project'})
    result = cap.execute()
    assert len(exported) == 1
    assert Path(exported[0]).parent != destination.parent
    assert Path(exported[0]).name == destination.name
    assert not Path(exported[0]).parent.exists()  # only owned staging is cleaned
    assert 'same-project' in result[0]
    assert 'http://127.0.0.1' in result[1]
    assert destination.read_bytes() == b'project'


def test_real_app_pair_upload_readback_and_revoke(plugin, tmp_path, monkeypatch):
    """Real FastAPI/SQLite + real loopback HTTP; printer remains MOCK."""
    import hashlib
    import httpx
    import socket
    import threading
    import time
    import uvicorn
    from services.api.app import create_app
    module, _, _ = plugin
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'isolated-test-admin')
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(tmp_path / 'private/orca-token'))
    sock = socket.socket()
    sock.bind(('127.0.0.1', 0))
    server = uvicorn.Server(uvicorn.Config(create_app(data_dir=tmp_path / 'app'), log_level='error'))
    thread = threading.Thread(target=server.run, kwargs={'sockets': [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started
        api = module.AppClient(f'http://127.0.0.1:{sock.getsockname()[1]}')
        pairing = api.begin_pairing()
        with pytest.raises(ValueError, match='409'):
            api.finish_pairing(pairing)
        with httpx.Client(base_url=api.server, trust_env=False) as admin:
            headers = {'Authorization': 'Bearer isolated-test-admin'}
            assert admin.post('/api/v1/pairing/' + pairing['id'] + '/approve', headers=headers, json={'code': pairing['code']}).status_code == 200
            module.save_token(api.server, api.finish_pairing(pairing))
            artifact = tmp_path / 'cube.stl'
            original = b'solid cube\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid cube\n'
            artifact.write_bytes(original)
            project = api.upload(artifact)
            readback = api.request('GET', '/api/v1/projects/' + project['id'])
            assert readback['id'] == project['id']
            assert readback['id'] == hashlib.sha256(original).hexdigest()
            assert api.request('GET', '/api/v1/printers/ad5x/status')['mode'] == 'mock'
            assert len(api.request('GET', '/api/v1/printers/ad5x/filaments')['slots']) == 4
            token_id = admin.get('/api/v1/tokens', headers=headers).json()['tokens'][0]['id']
            assert admin.delete('/api/v1/tokens/' + token_id, headers=headers).status_code == 204
            with pytest.raises(ValueError, match='401'):
                api.request('GET', '/api/v1/projects/' + project['id'])
    finally:
        server.should_exit = True
        thread.join(10)
        sock.close()
    assert not thread.is_alive()


def test_bundle_contains_one_entry_with_metadata(tmp_path):
    import subprocess
    import zipfile
    import tomllib
    root = ENTRY.parent
    subprocess.run([sys.executable, str(root / 'build_bundle.py'), '--output', str(tmp_path)], check=True)
    bundle = tmp_path / 'ad5x-link-orca-0.1.0.dev0.zip'
    with zipfile.ZipFile(bundle) as archive:
        entries = [name for name in archive.namelist() if name.endswith(('.py', '.whl'))]
        assert entries == ['ad5x-link/ad5x_link.py']
        source = archive.read(entries[0]).decode()
        metadata = source.split('# /// script\n', 1)[1].split('# ///', 1)[0]
        parsed = tomllib.loads('\n'.join(line.removeprefix('# ') for line in metadata.splitlines()))
        assert parsed['dependencies'] == []
        assert parsed['tool']['orcaslicer']['plugin']['version'] == '0.1.0.dev0'
    assert (tmp_path / 'SHA256SUMS').is_file()


def run_export(module, monkeypatch, destination, exporter, *, confirm=None):
    """Real capability, host boundary stub only; real filesystem throughout."""
    uploads = []
    module.orca.host = types.SimpleNamespace(
        ui=types.SimpleNamespace(
            show_dialog=lambda **kw: {'action': 'export', 'path': str(destination)},
            message=confirm or (lambda *a, **kw: 'yes')),
        plater=lambda: types.SimpleNamespace(export_3mf_copy=exporter))
    module.orca.ExecutionResult = types.SimpleNamespace(
        success=lambda *a, **kw: 'success', failure=lambda *a, **kw: 'failure')
    module.orca.PluginResult = types.SimpleNamespace(RecoverableError='error')
    cap = module.AD5XLink()
    monkeypatch.setattr(cap, 'get_config', lambda: '{"server":"http://127.0.0.1"}')
    def upload(self, path):
        uploads.append(Path(path).read_bytes())
        return {'id': 'project-1'}
    monkeypatch.setattr(module.AppClient, 'upload', upload)
    return cap.execute(), uploads


@pytest.mark.parametrize('entry', ['file', 'dangling', 'symlink', 'directory'])
def test_export_preserves_existing_entries(plugin, monkeypatch, tmp_path, entry):
    module, _, _ = plugin
    destination = tmp_path / 'project.3mf'
    target = tmp_path / 'user-data'
    if entry == 'file':
        destination.write_bytes(b'user data')
    elif entry == 'directory':
        destination.mkdir()
    else:
        if entry == 'symlink':
            target.write_bytes(b'user data')
        destination.symlink_to(target)
    result, uploads = run_export(module, monkeypatch, destination,
        lambda path: pytest.fail('existing destination reached exporter'))
    assert result == 'failure'
    assert uploads == []
    if entry == 'file':
        assert destination.read_bytes() == b'user data'
    elif entry == 'directory':
        assert destination.is_dir()
    else:
        assert destination.is_symlink()
        assert target.exists() == (entry == 'symlink')
        if target.exists():
            assert target.read_bytes() == b'user data'
    assert not list(tmp_path.glob('.ad5x-export-*'))


@pytest.mark.parametrize('timing', ['confirmation', 'export', 'publication'])
@pytest.mark.parametrize('entry', ['file', 'dangling'])
def test_export_destination_race_never_replaces(plugin, monkeypatch, tmp_path, timing, entry):
    module, _, _ = plugin
    destination = tmp_path / 'project.3mf'
    target = tmp_path / 'must-not-be-created'
    staged_paths = []
    def race():
        if entry == 'file':
            destination.write_bytes(b'competitor')
        else:
            destination.symlink_to(target)
    def confirm(*a, **kw):
        if timing == 'confirmation':
            race()
        return 'yes'
    def export(path):
        staged_paths.append(Path(path))
        assert Path(path).parent.stat().st_mode & 0o777 == 0o700
        assert Path(path).parent.stat().st_dev == tmp_path.stat().st_dev
        Path(path).write_bytes(b'exported')
        if timing == 'export':
            race()
    if timing == 'publication':
        original_link = module.os.link
        def link(*a, **kw):
            race()
            return original_link(*a, **kw)
        monkeypatch.setattr(module.os, 'link', link)
    result, uploads = run_export(module, monkeypatch, destination, export, confirm=confirm)
    assert result == 'failure'
    assert uploads == []
    if entry == 'file':
        assert destination.read_bytes() == b'competitor'
    else:
        assert destination.is_symlink()
        assert not target.exists()
    assert all(not path.parent.exists() for path in staged_paths)


@pytest.mark.parametrize('entry', ['symlink', 'directory', 'fifo'])
def test_export_rejects_nonregular_host_output(plugin, monkeypatch, tmp_path, entry):
    import os
    module, _, _ = plugin
    destination = tmp_path / 'project.3mf'
    target = tmp_path / 'user-data'
    target.write_bytes(b'user data')
    def export(path):
        if entry == 'symlink':
            Path(path).symlink_to(target)
        elif entry == 'directory':
            Path(path).mkdir()
        else:
            os.mkfifo(path)
    result, uploads = run_export(module, monkeypatch, destination, export)
    assert result == 'failure'
    assert uploads == []
    assert not destination.exists()
    assert target.read_bytes() == b'user data'
    assert not list(tmp_path.glob('.ad5x-export-*'))


@pytest.mark.parametrize('entry', ['symlink', 'directory', 'fifo'])
def test_token_rejects_nonregular_files(plugin, monkeypatch, tmp_path, entry):
    import os
    module, _, _ = plugin
    path = tmp_path / 'token'
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(path))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    if entry == 'symlink':
        target = tmp_path / 'target'
        target.write_text('{"server":"https://app.example","token":"abc123"}')
        target.chmod(0o600)
        path.symlink_to(target)
    elif entry == 'directory':
        path.mkdir(mode=0o700)
    else:
        os.mkfifo(path, 0o600)
    with pytest.raises((ValueError, OSError)):
        module.load_token('https://app.example')


def test_token_symlink_swap_at_open_is_rejected(plugin, monkeypatch, tmp_path):
    module, _, _ = plugin
    path = tmp_path / 'token'
    target = tmp_path / 'target'
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(path))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    module.save_token('https://app.example', 'original')
    target.write_text('{"server":"https://app.example","token":"replacement"}')
    target.chmod(0o600)
    original_open = module.os.open
    def swapping_open(name, flags, *a, **kw):
        if name == path.name:
            path.unlink()
            path.symlink_to(target)
        return original_open(name, flags, *a, **kw)
    monkeypatch.setattr(module.os, 'open', swapping_open)
    monkeypatch.setattr(module.os, 'supports_dir_fd', module.os.supports_dir_fd | {swapping_open})
    with pytest.raises((ValueError, OSError)):
        module.load_token('https://app.example')


def test_token_save_rejects_symlink_parent(plugin, monkeypatch, tmp_path):
    module, _, _ = plugin
    private = tmp_path / 'private'
    private.mkdir(mode=0o700)
    alias = tmp_path / 'alias'
    alias.symlink_to(private, target_is_directory=True)
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(alias / 'token'))
    with pytest.raises((ValueError, OSError)):
        module.save_token('https://app.example', 'abc123')
    assert not (private / 'token').exists()


def test_token_parent_swap_stays_in_opened_directory(plugin, monkeypatch, tmp_path):
    module, _, _ = plugin
    parent = tmp_path / 'private'
    path = parent / 'token'
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(path))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    module.save_token('https://app.example', 'original')
    replacement = tmp_path / 'replacement'
    replacement.mkdir(mode=0o700)
    other = replacement / 'token'
    other.write_text('{"server":"https://app.example","token":"replacement"}')
    other.chmod(0o600)
    original_open = module.os.open
    def swapping_open(name, flags, *a, **kw):
        if name == path.name:
            parent.rename(tmp_path / 'moved')
            parent.symlink_to(replacement, target_is_directory=True)
        return original_open(name, flags, *a, **kw)
    monkeypatch.setattr(module.os, 'open', swapping_open)
    monkeypatch.setattr(module.os, 'supports_dir_fd', module.os.supports_dir_fd | {swapping_open})
    assert module.load_token('https://app.example') == 'original'


def test_nonposix_requires_environment_token(plugin, monkeypatch, tmp_path):
    module, _, _ = plugin
    monkeypatch.setenv('AD5X_ORCA_TOKEN_FILE', str(tmp_path / 'token'))
    monkeypatch.delenv('AD5X_TOKEN', raising=False)
    monkeypatch.setattr(module, 'os', types.SimpleNamespace(**{**vars(module.os), 'name': 'nt'}))
    with pytest.raises(ValueError, match='AD5X_TOKEN'):
        module.load_token('https://app.example')
    monkeypatch.setenv('AD5X_TOKEN', 'env-token')
    assert module.load_token('https://app.example') == 'env-token'


def test_entry_exists():
    assert ENTRY.is_file(), 'Genuine Orca plugin entry is missing'
