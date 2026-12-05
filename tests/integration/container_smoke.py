"""Exercise an explicit image with owned Docker resources and harmless model data.

No printer or slicer calls. Harness unit tests are not a live-image gate;
this module must also run against the actual built image in CI.
"""
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid


# One valid ASCII STL triangle; never sliced, executed, or sent to a printer.
ORIGINAL = (b'solid smoke\n  facet normal 0 0 1\n    outer loop\n'
            b'      vertex 0 0 0\n      vertex 1 0 0\n      vertex 0 1 0\n'
            b'    endloop\n  endfacet\nendsolid smoke\n')


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def main(image):
    name = 'ad5x-ci-' + uuid.uuid4().hex
    helper = name + '-init'
    volume = name + '-data'
    token = secrets.token_urlsafe(32)
    env = dict(os.environ, AD5X_ADMIN_TOKEN=token)
    base = ''
    expected = {'id': hashlib.sha256(ORIGINAL).hexdigest(), 'filename': 'smoke.stl',
                'kind': 'stl', 'size': len(ORIGINAL), 'plates': []}

    def start():
        subprocess.check_call(['docker', 'run', '--detach', '--name', name,
            '--read-only', '--tmpfs', '/tmp:size=32m,noexec,nosuid',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true',
            '--publish', '127.0.0.1::8080', '--volume', volume + ':/data',
            '--env', 'AD5X_MODE=mock', '--env', 'AD5X_ADMIN_TOKEN', image], env=env)
        assert docker('inspect', '--format', '{{.Config.User}}', name) == '10001:10001'

    def request(path, authorized=False, *, data=None, content_type=None, wrong_token=False):
        credential = token + '-invalid' if wrong_token else token
        headers = {'Authorization': 'Bearer ' + credential} if authorized else {}
        if content_type:
            headers['Content-Type'] = content_type
        req = urllib.request.Request(base + path, headers=headers, data=data)
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.read()

    def ready():
        nonlocal base
        binding = json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Ports}}', name))
        base = 'http://127.0.0.1:' + binding['8080/tcp'][0]['HostPort']
        for attempt in range(60):
            try:
                request('/api/v1/health/live')
                return
            except (OSError, urllib.error.URLError):
                if attempt == 59:
                    raise RuntimeError('Container did not become live') from None
                time.sleep(1)

    def verify_denials():
        for wrong_token in (False, True):
            try:
                request('/api/v1/projects', authorized=wrong_token, wrong_token=wrong_token)
            except urllib.error.HTTPError as error:
                try:
                    assert error.code == 401, 'Expected HTTP 401 for denied library access'
                finally:
                    error.close()
            else:
                raise AssertionError('Unauthenticated or wrong-token library access was accepted')

    def verify():
        verify_denials()
        projects = json.loads(request('/api/v1/projects', True))['projects']
        assert projects == [expected], 'Persistent project missing or changed'
        actual = json.loads(request('/api/v1/projects/' + expected['id'], True))
        assert actual == expected, 'Persistent project metadata changed'
        # There is no original-download HTTP route. Read only the content-addressed
        # object in our owned container, as the application's nonroot user.
        original = bytes.fromhex(docker('exec', name, 'python', '-c',
            "from pathlib import Path; print(Path('/data/objects/" + expected['id'] + "').read_bytes().hex())"))
        assert original == ORIGINAL, 'Persistent original bytes changed'
        assert hashlib.sha256(original).hexdigest() == expected['id'], 'Original hash mismatch'

    try:
        docker('volume', 'create', volume)
        # Keep the named, exited helper until finally so interrupted initialization
        # is also covered by the same explicit ownership-scoped cleanup.
        docker('run', '--name', helper, '--user', '0:0', '--entrypoint', 'sh',
               '--volume', volume + ':/data', image, '-c', 'chown 10001:10001 /data')
        start()
        ready()
        assert b'<html' in request('/').lower()
        boundary = 'ad5x-' + uuid.uuid4().hex
        body = (('--' + boundary + '\r\nContent-Disposition: form-data; name="file"; filename="smoke.stl"\r\n'
                 'Content-Type: model/stl\r\n\r\n').encode() + ORIGINAL + ('\r\n--' + boundary + '--\r\n').encode())
        imported = json.loads(request('/api/v1/projects', True, data=body,
                                     content_type='multipart/form-data; boundary=' + boundary))
        assert imported == expected, 'Unexpected imported project metadata'
        verify()
        docker('restart', name)
        ready()
        verify()
        docker('rm', '--force', name)
        start()
        ready()
        verify()
    finally:
        original_error = sys.exc_info()[0] is not None
        failures = []
        for args in (('rm', '--force', name), ('rm', '--force', helper), ('volume', 'rm', volume)):
            try:
                result = subprocess.run(['docker', *args], capture_output=True, text=True,
                                        check=False, timeout=30)
                if result.returncode:
                    failures.append(args[-1] + ': exit ' + str(result.returncode))
            except (OSError, subprocess.SubprocessError) as error:
                failures.append(args[-1] + ': ' + type(error).__name__)
        if failures:
            # Do not echo subprocess output: it may contain sensitive daemon data.
            message = 'Owned resource cleanup failed: ' + '; '.join(failures)
            print(message, file=sys.stderr)
            if not original_error:
                raise RuntimeError(message)
    print(json.dumps({'container_smoke': 'passed', 'nonroot': True,
        'read_only_root': True, 'authenticated_library': True,
        'storage_restart': True, 'storage_recreate': True,
        'original_sha256': expected['id'], 'printer_mutations': 0}))


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -m tests.integration.container_smoke IMAGE')
    main(sys.argv[1])
