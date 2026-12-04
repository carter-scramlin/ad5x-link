import asyncio
import json
from services.api.limits import RequestLimit


def test_competing_upload_is_rejected_before_reading_its_body_and_slot_released():
    async def run():
        entered, release = asyncio.Event(), asyncio.Event()
        async def app(scope, receive, send):
            await receive()
            entered.set()
            await release.wait()
            await send({'type': 'http.response.start', 'status': 204, 'headers': []})
            await send({'type': 'http.response.body', 'body': b''})
        middleware = RequestLimit(app, 1024)
        scope = {'type': 'http', 'method': 'POST', 'path': '/api/v1/projects', 'headers': []}
        async def receive():
            return {'type': 'http.request', 'body': b'small upload', 'more_body': False}
        first_output, second_output = [], []
        async def first_send(message): first_output.append(message)
        async def second_send(message): second_output.append(message)
        first = asyncio.create_task(middleware(scope, receive, first_send))
        await entered.wait()
        read_count = 0
        async def second_receive():
            nonlocal read_count
            read_count += 1
            return await receive()
        second = asyncio.create_task(middleware(scope, second_receive, second_send))
        await asyncio.sleep(.01)
        try:
            assert second.done(), 'competing upload waited instead of rejecting admission'
            assert second_output[0]['status'] == 429
            assert json.loads(second_output[1]['body'])['detail']['code'] == 'upload_busy'
            assert read_count == 0
        finally:
            release.set()
            await first
            await second
        third_output = []
        async def third_send(message): third_output.append(message)
        await middleware(scope, receive, third_send)
        assert third_output[0]['status'] == 204
    asyncio.run(run())


def test_stalled_upload_times_out_and_releases_admission():
    async def run():
        called = []
        async def app(scope, receive, send):
            called.append(True)
        middleware = RequestLimit(app, 1024, read_timeout=.01)
        scope = {'type': 'http', 'method': 'POST', 'path': '/api/v1/projects', 'headers': []}
        output = []
        async def receive():
            await asyncio.sleep(60)
        async def send(message): output.append(message)
        await asyncio.wait_for(middleware(scope, receive, send), timeout=1)
        assert output[0]['status'] == 408
        assert not called
        assert middleware.upload_slot.acquire(blocking=False)
        middleware.upload_slot.release()
    asyncio.run(run())


def test_snapshot_import_has_its_own_bound_without_relaxing_other_json_routes():
    async def run():
        async def app(scope, receive, send):
            await receive()
            await send({'type': 'http.response.start', 'status': 204, 'headers': []})
            await send({'type': 'http.response.body', 'body': b''})
        middleware = RequestLimit(app, 1024)
        async def receive(): return {'type': 'http.request', 'body': b'x' * 100000, 'more_body': False}
        for path, expected in [('/api/v1/slicing/snapshots/import', 204), ('/api/v1/pairing', 413)]:
            output = []
            async def send(message): output.append(message)
            await middleware({'type': 'http', 'method': 'POST', 'path': path, 'headers': []}, receive, send)
            assert output[0]['status'] == expected
    asyncio.run(run())


def test_trickled_upload_has_an_overall_deadline():
    async def run():
        async def app(scope, receive, send):
            raise AssertionError('unfinished request reached app')
        middleware = RequestLimit(app, 1024, read_timeout=.2, total_timeout=.02)
        scope = {'type': 'http', 'method': 'POST', 'path': '/api/v1/projects', 'headers': []}
        output = []
        async def receive():
            await asyncio.sleep(.005)
            return {'type': 'http.request', 'body': b'x', 'more_body': True}
        async def send(message): output.append(message)
        await asyncio.wait_for(middleware(scope, receive, send), timeout=1)
        assert output[0]['status'] == 408
    asyncio.run(run())

import pytest


@pytest.mark.parametrize('path', ['/api/v1/projects', '/api/v1/slicing/snapshots/import'])
@pytest.mark.parametrize('header,status', [(None, 401), ('Bearer read-only', 403), ('Bearer bogus', 401)])
def test_production_auth_precedes_body_and_admission(tmp_path, monkeypatch, path, header, status):
    from services.api.app import create_app
    from services.api.auth import digest
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admission-test')
    monkeypatch.setenv('AD5X_MODE', 'mock')
    monkeypatch.delenv('AD5X_PANCAKE_URL', raising=False)
    app = create_app(data_dir=tmp_path)
    with app.state.store.db() as db:
        db.execute('INSERT INTO tokens(id,token_hash,name,scopes) VALUES(?,?,?,?)',
                   ('read-only', digest('read-only'), 'test', '["projects:read"]'))
    async def run():
        output, reads = [], []
        scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                 'method': 'POST', 'scheme': 'http', 'path': path, 'raw_path': path.encode(),
                 'query_string': b'', 'headers': [(b'authorization', header.encode())] if header else [],
                 'client': ('test', 1), 'server': ('test', 80)}
        async def receive():
            reads.append(True)
            await asyncio.sleep(60)
        async def send(message): output.append(message)
        # If an unauthenticated upload gets as far as receive it stays stalled;
        # a legitimate upload must nevertheless be admitted immediately.
        bad = asyncio.create_task(app(scope, receive, send))
        await asyncio.sleep(.01)
        import httpx
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url='http://test') as client:
            good = await client.post('/api/v1/projects', headers={'Authorization': 'Bearer admission-test'},
                                     files={'file': ('tiny.gcode', b'G28\n')})
        try:
            assert good.status_code == 201, good.text
            assert bad.done(), 'unauthorized request waited for its body'
            await bad
            assert output[0]['status'] == status
            assert reads == []
        finally:
            if not bad.done(): bad.cancel()
            await asyncio.gather(bad, return_exceptions=True)
    try:
        asyncio.run(run())
    finally:
        app.state.slicing.close()
