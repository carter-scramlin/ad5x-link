"""Exercise the built container, including nonroot persistent storage and auth.

Requires an explicit image name and Docker daemon. Uses only mock telemetry;
never connects to a printer or slicer. Owns only its uniquely named CI resources.
"""
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True).strip()


def main(image):
    name = 'ad5x-ci-' + uuid.uuid4().hex
    volume = name + '-data'
    token = secrets.token_urlsafe(32)
    env = dict(os.environ, AD5X_ADMIN_TOKEN=token)
    docker('volume', 'create', volume)
    try:
        docker('run', '--rm', '--user', '0:0', '--entrypoint', 'sh',
               '--volume', volume + ':/data', image, '-c', 'chown 10001:10001 /data')
        subprocess.check_call(['docker', 'run', '--detach', '--name', name,
            '--read-only', '--tmpfs', '/tmp:size=32m,noexec,nosuid',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges:true',
            '--publish', '127.0.0.1::8080', '--volume', volume + ':/data',
            '--env', 'AD5X_MODE=mock', '--env', 'AD5X_ADMIN_TOKEN', image], env=env)
        assert docker('inspect', '--format', '{{.Config.User}}', name) == '10001:10001'
        binding = json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Ports}}', name))
        base = 'http://127.0.0.1:' + binding['8080/tcp'][0]['HostPort']

        def get(path, authorized=False):
            request = urllib.request.Request(base + path,
                headers={'Authorization': 'Bearer ' + token} if authorized else {})
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.read()

        for attempt in range(60):
            try:
                get('/api/v1/health/live')
                break
            except (OSError, urllib.error.URLError):
                if attempt == 59:
                    raise RuntimeError('Container did not become live') from None
                time.sleep(1)
        assert b'<html' in get('/').lower()
        try:
            get('/api/v1/projects')
            raise AssertionError('Unauthenticated library access was accepted')
        except urllib.error.HTTPError as error:
            assert error.code == 401
        before = json.loads(get('/api/v1/projects', True))
        docker('restart', name)
        restarted_binding = json.loads(docker('inspect', '--format', '{{json .NetworkSettings.Ports}}', name))
        print(json.dumps({'initial_ports': binding, 'restarted_ports': restarted_binding}))
        base = 'http://127.0.0.1:' + restarted_binding['8080/tcp'][0]['HostPort']
        after = None
        for attempt in range(60):
            try:
                after = json.loads(get('/api/v1/projects', True))
                break
            except (OSError, urllib.error.URLError):
                if attempt == 59:
                    raise RuntimeError('Container did not recover after restart') from None
                time.sleep(1)
        assert before == after
        print(json.dumps({'container_smoke': 'passed', 'nonroot': True,
            'read_only_root': True, 'authenticated_library': True,
            'storage_restart': True, 'printer_mutations': 0}))
    finally:
        subprocess.run(['docker', 'rm', '--force', name], capture_output=True, check=False)
        subprocess.run(['docker', 'volume', 'rm', volume], capture_output=True, check=False)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -m tests.integration.container_smoke IMAGE')
    main(sys.argv[1])
