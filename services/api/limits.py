"""Bound raw request bytes BEFORE multipart parsing, including chunked bodies."""
import asyncio
from starlette.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.datastructures import Headers
from threading import BoundedSemaphore


class RequestLimit:
    def __init__(self, app, upload_limit, read_timeout: float = 15, total_timeout: float = 120, authorize=None):
        self.app = app
        self.authorize = authorize
        self.upload_limit = upload_limit
        self.read_timeout = read_timeout
        self.total_timeout = total_timeout
        self.upload_slot = BoundedSemaphore(1)

    async def __call__(self, scope, receive, send):
        large_upload = (scope['type'] == 'http' and scope['method'] == 'POST'
                        and scope['path'] in ('/api/v1/projects', '/api/v1/slicing/snapshots/import'))
        if not large_upload:
            return await self._limited(scope, receive, send)
        if self.authorize is not None:
            try:
                self.authorize(Headers(scope=scope).get('authorization'), 'projects:write')
            except HTTPException as exc:
                return await JSONResponse({'detail': exc.detail}, status_code=exc.status_code,
                                          headers=exc.headers)(scope, receive, send)
        if not self.upload_slot.acquire(blocking=False):
            return await JSONResponse({'detail': {'code': 'upload_busy'}}, status_code=429)(scope, receive, send)
        try:
            return await self._limited(scope, receive, send)
        finally:
            self.upload_slot.release()

    async def _limited(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH'):
            return await self.app(scope, receive, send)
        if scope['path'] == '/api/v1/projects':
            limit = self.upload_limit + 65536
        elif scope['path'] == '/api/v1/slicing/snapshots/import':
            limit = 12 * 1024 * 1024
        else:
            limit = 65536
        headers = dict(scope.get('headers', []))
        async def reject():
            await JSONResponse({'detail': {'code': 'request_too_large'}}, status_code=413)(scope, receive, send)
        try:
            if int(headers.get(b'content-length', b'0')) > limit:
                return await reject()
        except ValueError:
            return await JSONResponse({'detail': {'code': 'invalid_content_length'}}, status_code=400)(scope, receive, send)
        body = bytearray()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.total_timeout
        while True:
            try:
                remaining = max(0, deadline - loop.time())
                message = await asyncio.wait_for(receive(), timeout=min(self.read_timeout, remaining))
            except TimeoutError:
                return await JSONResponse({'detail': {'code': 'request_timeout'}}, status_code=408)(scope, receive, send)
            if message['type'] == 'http.disconnect':
                return
            body.extend(message.get('body', b''))
            if len(body) > limit:
                return await reject()
            if not message.get('more_body', False):
                break
        delivered = False
        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
            return await receive()
        return await self.app(scope, replay, send)
