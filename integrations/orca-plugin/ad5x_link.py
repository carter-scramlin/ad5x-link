# /// script
# requires-python = ">=3.12"
# dependencies = []
# [tool.orcaslicer.plugin]
# name = "AD5X Link"
# description = "Explicit project export and library upload; never starts a printer."
# author = "AD5X Link contributors"
# version = "0.1.0.dev0"
# ///
"""Native Orca script capability. Host acceptance is tracked separately."""
import orca
import ipaddress
import json
import os
import re
import stat
from pathlib import Path
from urllib.parse import urlsplit


def validate_server(value):
    url = urlsplit(value)
    if url.scheme not in {'http', 'https'} or not url.hostname:
        raise ValueError('Choose a LAN HTTP or trusted HTTPS origin.')
    if url.username or url.password or url.query or url.fragment or url.path not in {'', '/'}:
        raise ValueError('Origin must not contain credentials, paths, queries or fragments.')
    if url.scheme == 'http' and url.hostname != 'localhost':
        try:
            address = ipaddress.ip_address(url.hostname)
        except ValueError:
            raise ValueError('HTTP requires a private LAN IP or localhost.') from None
        if not (address.is_private or address.is_loopback) or address.is_link_local or address.is_unspecified or address.is_multicast:
            raise ValueError('HTTP requires a private LAN IP or localhost.')
    _ = url.port
    return value.rstrip('/')


def token_path():
    return Path(os.environ.get('AD5X_ORCA_TOKEN_FILE', str(Path.home() / '.local/share/ad5x-link/orca-token')))


def open_token_directory(path):
    if os.name != 'posix' or not hasattr(os, 'O_NOFOLLOW') or os.open not in os.supports_dir_fd:
        raise ValueError('Private token files require POSIX no-follow support; use AD5X_TOKEN.')
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    info = os.fstat(fd)
    if info.st_uid != os.getuid() or info.st_mode & 0o077:
        os.close(fd)
        raise ValueError('Token directory must be owned by you with mode 0700.')
    return fd


def save_token(server, token):
    path = token_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    parent_fd = open_token_directory(path)
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        fd = os.open(path.name, flags, 0o600, dir_fd=parent_fd)
        with os.fdopen(fd, 'w') as stream:
            json.dump({'server': server, 'token': token}, stream)
    finally:
        os.close(parent_fd)


def load_token(server):
    token = os.environ.get('AD5X_TOKEN')
    if not token:
        path = token_path()
        parent_fd = open_token_directory(path)
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
            with os.fdopen(fd) as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError('Token file must be regular, owned by you with mode 0600.')
                data = json.load(stream)
        finally:
            os.close(parent_fd)
        if data.get('server') != server:
            raise ValueError('Pair again for this app origin.')
        token = data.get('token')
    if not isinstance(token, str) or not token or len(token) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in token):
        raise ValueError('Provide a valid scoped token.')
    return token


class AppClient:
    """Only app-library/pairing/read APIs; no printer action transport."""
    def __init__(self, server):
        self.server = validate_server(server)

    def request(self, method, path, body=None, *, authenticated=True, content_type='application/json'):
        import http.client
        import ssl
        url = urlsplit(self.server)
        connection = (http.client.HTTPSConnection(url.hostname, url.port, timeout=15, context=ssl.create_default_context())
                      if url.scheme == 'https' else http.client.HTTPConnection(url.hostname, url.port, timeout=15))
        headers = {'Accept': 'application/json', 'Content-Type': content_type}
        if authenticated:
            headers['Authorization'] = 'Bearer ' + load_token(self.server)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            # http.client does not follow redirects; never relay a bearer to Location.
            if response.status not in {200, 201}:
                raise ValueError(f'App HTTP {response.status}; no print requested.')
            data = response.read(1024 * 1024 + 1)
            if len(data) > 1024 * 1024:
                raise ValueError('App response exceeded limit.')
            payload = json.loads(data)
            if not isinstance(payload, dict):
                raise ValueError('Invalid app response.')
            return payload
        finally:
            connection.close()

    def begin_pairing(self):
        return self.request('POST', '/api/v1/pairing', json.dumps({
            'name': 'Orca AD5X Link', 'scopes': ['printer:read', 'projects:read', 'projects:write']}).encode(), authenticated=False)

    def finish_pairing(self, pairing):
        identifier = pairing['id']
        if not re.fullmatch(r'[A-Za-z0-9_-]+', identifier):
            raise ValueError('Invalid pairing identifier.')
        payload = self.request('POST', '/api/v1/pairing/' + identifier + '/token',
                               json.dumps({'poll_secret': pairing['poll_secret']}).encode(), authenticated=False)
        token = payload.get('token')
        if not isinstance(token, str) or not token or any(ord(c) < 33 or ord(c) > 126 for c in token):
            raise ValueError('Invalid pairing response.')
        return token

    def upload(self, artifact):
        import uuid
        artifact = Path(artifact)
        with artifact.open('rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= 100 * 1024 * 1024:
                raise ValueError('Choose a regular nonempty artifact up to 100 MiB.')
            data = stream.read(100 * 1024 * 1024 + 1)
        if len(data) > 100 * 1024 * 1024:
            raise ValueError('Artifact exceeded limit.')
        boundary = 'ad5x-' + uuid.uuid4().hex
        name = re.sub(r'[^A-Za-z0-9._-]', '_', artifact.name)
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                'Content-Type: application/octet-stream\r\n\r\n').encode() + data + f'\r\n--{boundary}--\r\n'.encode()
        payload = self.request('POST', '/api/v1/projects', body, content_type='multipart/form-data; boundary=' + boundary)
        if not isinstance(payload.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]+', payload['id']):
            raise ValueError('Invalid project response; check Library before retrying.')
        return payload


def export_and_upload(api, destination):
    import tempfile
    if os.path.lexists(destination) or destination.suffix.lower() != '.3mf':
        raise ValueError('Choose a NEW .3mf path; existing entries are never overwritten.')
    # The host never receives the final path. A private sibling keeps the export
    # on the destination filesystem; link() publishes atomically without replace.
    with tempfile.TemporaryDirectory(prefix='.ad5x-export-', dir=destination.parent) as directory:
        staged = Path(directory) / destination.name
        orca.host.plater().export_3mf_copy(str(staged))
        if not stat.S_ISREG(staged.lstat().st_mode):
            raise ValueError('Project export must be a regular file, not a symlink.')
        os.link(staged, destination, follow_symlinks=False)
        # Read the private original, not a final path another process can swap.
        return api.upload(staged)


class AD5XLink(orca.script.ScriptPluginCapabilityBase):
    def get_name(self):
        return 'AD5X Link'

    def get_default_config(self):
        return {'server': '', 'printer_id': 'ad5x'}

    def execute(self):
        import html
        page = '''<h2>AD5X Link</h2>
<p>Library only. No print, motion, heating or filament actions are sent.</p>
<p>Set the app origin in this capability's Config tab first.</p>
<label>Absolute exported artifact path, or NEW .3mf path for project copy<br>
<input id="path" style="width:95%" placeholder="/home/you/plate.gcode.3mf"></label>
<p>Project copy exports all project plates/profiles, not a selected sliced plate.
For a sliced plate, export it normally in Orca and choose Upload exported artifact.</p>
<button onclick="orca.submit({action:'pair'})">Pair</button>
<button onclick="orca.submit({action:'status'})">Refresh status / materials</button><br><br>
<button onclick="orca.submit({action:'upload',path:document.getElementById('path').value})">Upload exported artifact only</button>
<button onclick="orca.submit({action:'export',path:document.getElementById('path').value})">Export project copy and upload</button>
<button onclick="orca.close()">Cancel</button>'''
        choice = orca.host.ui.show_dialog(html=page, title='AD5X Link', width=720, height=490)
        if not choice:
            return orca.ExecutionResult.skipped('Cancelled; no print requested.')
        try:
            config = json.loads(self.get_config())
            api = AppClient(config.get('server') or os.environ.get('AD5X_SERVER', ''))
            action = choice.get('action')
            if action == 'pair':
                if token_path().exists():
                    raise ValueError('A pairing file already exists. Revoke and remove it before pairing again.')
                pairing = api.begin_pairing()
                # Poll secret/token never enter HTML, URL, public config or result data.
                approved = orca.host.ui.show_dialog(
                    html='<h2>Approve pairing in your authenticated app</h2><p>Pairing ID: ' + html.escape(pairing['id']) +
                    '</p><p>Code: <strong>' + html.escape(pairing['code']) +
                    '</strong></p><p>Expires in five minutes. Have the local app administrator approve this ID and code.</p>' +
                    '<button onclick="orca.submit({approved:true})">Approved: retrieve token</button><button onclick="orca.close()">Cancel</button>',
                    title='AD5X Link pairing', width=640, height=330)
                if not approved:
                    return orca.ExecutionResult.skipped('Pairing cancelled.')
                save_token(api.server, api.finish_pairing(pairing))
                return orca.ExecutionResult.success('Paired with read/library scopes only. Token stored privately, not in Orca config.')
            if action == 'status':
                printer = config.get('printer_id', 'ad5x')
                if not re.fullmatch(r'[A-Za-z0-9_-]+', printer):
                    raise ValueError('Invalid printer ID.')
                status = api.request('GET', '/api/v1/printers/' + printer + '/status')
                filaments = api.request('GET', '/api/v1/printers/' + printer + '/filaments')
                # Read-only display; never change process tuning or infer tool/physical-slot mappings.
                orca.host.ui.show_dialog(html='<h2>App status and materials</h2><pre>' + html.escape(
                    json.dumps({'status': status, 'filaments': filaments}, indent=2)) + '</pre>',
                    title='AD5X Link status', width=720, height=620)
                return orca.ExecutionResult.success('Status refreshed; no presets changed.')
            if action not in {'upload', 'export'}:
                raise ValueError('Unknown action.')
            artifact = Path(choice.get('path', ''))
            if not artifact.is_absolute():
                raise ValueError('Choose an absolute artifact path.')
            if orca.host.ui.message('Upload only to the app Library? Printing requires a separate supported app confirmation.',
                                    title='AD5X Link', buttons='yes_no', icon='question') != 'yes':
                return orca.ExecutionResult.skipped('Cancelled; no print requested.')
            if action == 'export':
                project = export_and_upload(api, artifact)
            else:
                project = api.upload(artifact)
            message = 'Stored project ' + project['id'] + '. Open the shared app, authenticate separately and choose Library. No print requested.'
            # No invented project/mapping deep link: current app has no such route.
            return orca.ExecutionResult.success(message + '\n' + api.server, data=api.server)
        except Exception:
            # Never surface exception payloads, server response bodies, tokens or paths.
            return orca.ExecutionResult.failure(orca.PluginResult.RecoverableError,
                'AD5X Link could not finish. Check origin, pairing approval/token permissions, file path, audit grants and app reachability. '
                'Check Library before retrying an uncertain upload. No print requested.')


@orca.plugin
class AD5XLinkPlugin(orca.base):
    def register_capabilities(self):
        # Runtime audit prompts are restricted to the configured origin and chosen files.
        # No network, filesystem, process or thread access is needed for discovery.
        orca.register_capability(AD5XLink)
