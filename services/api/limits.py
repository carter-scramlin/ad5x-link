"""Bound raw request bytes BEFORE multipart parsing, including chunked bodies."""
from starlette.responses import JSONResponse


class RequestLimit:
    def __init__(self, app, upload_limit):
        self.app = app
        self.upload_limit = upload_limit

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] not in ('POST', 'PUT', 'PATCH'):
            return await self.app(scope, receive, send)
        limit = self.upload_limit + 65536 if scope['path'] == '/api/v1/projects' else 65536
        headers = dict(scope.get('headers', []))
        async def reject():
            await JSONResponse({'detail': {'code': 'request_too_large'}}, status_code=413)(scope, receive, send)
        try:
            if int(headers.get(b'content-length', b'0')) > limit:
                return await reject()
        except ValueError:
            return await JSONResponse({'detail': {'code': 'invalid_content_length'}}, status_code=400)(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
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
