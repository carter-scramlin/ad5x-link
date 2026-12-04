"""Independent security-review regressions; never contact a real printer."""
import os
from pathlib import Path
import subprocess
import sys
import textwrap

import pytest


def test_structural_model_bomb_is_bounded_http(tmp_path):
    script = textwrap.dedent('''
        import io, json, os, resource, sys, zipfile
        from fastapi.testclient import TestClient
        from services.api.app import create_app
        resource.setrlimit(resource.RLIMIT_AS, (384 * 1024**2, 384 * 1024**2))
        os.environ['AD5X_ADMIN_TOKEN'] = 'review-test'
        os.environ['AD5X_MODE'] = 'mock'
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as z:
            with z.open('3D/3dmodel.model', 'w') as member:
                member.write(b'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">')
                for _ in range(4000):
                    member.write(b'<a/>' * 1000)
                member.write(b'</model>')
        content = out.getvalue()
        assert len(content) < 32 * 1024**2
        with TestClient(create_app(data_dir=sys.argv[1])) as client:
            response = client.post('/api/v1/projects', headers={'Authorization': 'Bearer review-test'}, files={'file': ('bomb.3mf', content)})
            assert response.status_code in (413, 415), response.text
        from pathlib import Path
        assert not list((Path(sys.argv[1]) / 'objects').glob('*'))
        assert resource.getrusage(resource.RUSAGE_SELF).ru_maxrss < 224 * 1024
        print(json.dumps({'status': response.status_code, 'peak_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
    ''')
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path)], capture_output=True, text=True, timeout=45,
                            env={k: v for k, v in os.environ.items() if not k.startswith('AD5X_')})
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout.strip())


def test_classification_is_serialized_off_event_loop(tmp_path, monkeypatch):
    import asyncio
    import threading
    import time
    import httpx
    from services.api import projects
    from services.api.app import create_app
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'review-test')
    monkeypatch.setenv('AD5X_MODE', 'mock')
    real_classify = projects.classify
    active = peak = 0
    ran_on_loop = []
    lock = threading.Lock()

    def classify(content):
        nonlocal active, peak
        try:
            asyncio.get_running_loop()
            ran_on_loop.append(True)
        except RuntimeError:
            pass
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(.05)
            return real_classify(content)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(projects, 'classify', classify)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(data_dir=tmp_path)), base_url='http://test') as client:
            replies = await asyncio.gather(*(client.post('/api/v1/projects', headers={'Authorization': 'Bearer review-test'}, files={'file': ('test.gcode', b'G28\n')}) for _ in range(3)))
            assert sorted(r.status_code for r in replies) == [201, 429, 429]
    asyncio.run(exercise())
    assert not ran_on_loop, 'classification blocks the API event loop'
    assert peak == 1, 'classification concurrency must be bounded to one'


def test_cancelled_upload_does_not_release_running_classifier(tmp_path, monkeypatch):
    import asyncio
    import threading
    import httpx
    from services.api import projects
    from services.api.app import create_app
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'review-test')
    monkeypatch.setenv('AD5X_MODE', 'mock')
    started, release = threading.Event(), threading.Event()
    active = peak = 0
    lock = threading.Lock()
    real_classify = projects.classify

    def classify(content):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        started.set()
        try:
            assert release.wait(5)
            return real_classify(content)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(projects, 'classify', classify)

    async def exercise():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(data_dir=tmp_path)), base_url='http://test') as client:
            async def upload():
                return await client.post('/api/v1/projects', headers={'Authorization': 'Bearer review-test'}, files={'file': ('test.gcode', b'G28\n')})
            first = asyncio.create_task(upload())
            assert await asyncio.to_thread(started.wait, 5)
            first.cancel()
            second = asyncio.create_task(upload())
            try:
                await asyncio.sleep(.1)
            finally:
                release.set()
            replies = await asyncio.gather(first, second, return_exceptions=True)
            assert isinstance(replies[0], asyncio.CancelledError)
            assert replies[1].status_code == 201
    asyncio.run(exercise())
    assert peak == 1, 'cancelled request released its slot while classifier was still running'


def test_corrupt_deflate_is_controlled_unsafe_archive(tmp_path, monkeypatch):
    import io
    import struct
    import zipfile
    from fastapi.testclient import TestClient
    from services.api.app import create_app
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'review-test')
    monkeypatch.setenv('AD5X_MODE', 'mock')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('Metadata/plate_1.gcode', b'G28\n')
    content = bytearray(out.getvalue())
    name_length, extra_length = struct.unpack_from('<HH', content, 26)
    content[30 + name_length + extra_length] = 7  # Invalid DEFLATE block type.
    with TestClient(create_app(data_dir=tmp_path)) as client:
        response = client.post('/api/v1/projects', headers={'Authorization': 'Bearer review-test'}, files={'file': ('corrupt.3mf', bytes(content))})
        assert response.status_code == 400
        assert response.json()['detail']['code'] == 'unsafe_archive'
    assert not list((tmp_path / 'objects').glob('*'))


@pytest.mark.parametrize('payload,status', [
    (b'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">' + b'<a>' * 64 + b'</a>' * 64 + b'</model>', 413),
    (b'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">' + b'x' * (8 * 1024**2 + 1) + b'</model>', 413),
    (b'<?xml version="1.0" encoding="UNKNOWN"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"/>', 415),
    (b'<?xml version="1.0" encoding="ISO-8859-1"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"/>', 415),
    (b'<!DOCTYPE model><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"/>', 415),
    (b'<other/>', 415),
    (b'\xef\xbb\xbf<?xml version="1.0" encoding="UTF-8"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><resources/><build/></model>', 201),
    (b'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">' + b'<a/>' * 99999 + b'</model>', 201),
], ids=['depth', 'text', 'unknown-encoding', 'non-utf8', 'doctype', 'root', 'valid-bom', 'element-boundary'])
def test_incremental_model_budgets_and_valid_utf8(tmp_path, monkeypatch, payload, status):
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from services.api.app import create_app
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'review-test')
    monkeypatch.setenv('AD5X_MODE', 'mock')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_STORED) as z:
        z.writestr('3D/3dmodel.model', payload)
    with TestClient(create_app(data_dir=tmp_path)) as client:
        response = client.post('/api/v1/projects', headers={'Authorization': 'Bearer review-test'}, files={'file': ('project.3mf', out.getvalue())})
        assert response.status_code == status, response.text
    if status != 201:
        assert not list((tmp_path / 'objects').glob('*'))


def test_printer_response_is_capped_before_buffering_and_closed():
    import httpx
    from services.api.printer import live_status

    class Oversized(httpx.SyncByteStream):
        def __init__(self):
            self.chunks = 0
            self.closed = False

        def __iter__(self):
            for _ in range(100):
                self.chunks += 1
                yield b' ' * 65536

        def close(self):
            self.closed = True

    stream = Oversized()
    calls = []

    def upstream(request):
        calls.append(request)
        return httpx.Response(200, stream=stream)

    value = live_status('http://printer:7125', {}, httpx.MockTransport(upstream))
    assert value['connected'] is False
    assert stream.closed
    assert stream.chunks <= 17, 'oversized response was fully read before enforcing the limit'
    assert len(calls) == 1
    assert calls[0].method == 'GET'
    assert calls[0].url.path == '/printer/info'
