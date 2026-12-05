import hashlib
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from services.api.app import create_app

AUTH = {'Authorization': 'Bearer secret-admin'}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'secret-admin')
    monkeypatch.setattr('socket.getaddrinfo', lambda *a, **kw: [(2, 1, 6, '', ('93.184.216.34', 443))])
    with TestClient(create_app(data_dir=tmp_path)) as c:
        yield c


def test_real_provider_shapes_are_normalized_without_forwarding_auth(client):
    def upstream(request):
        assert 'authorization' not in request.headers
        if request.url.path == '/graphql/':
            return httpx.Response(200, json={'data': {'searchPrints2': {'items': [
                {'id': '3161', 'name': '3D BENCHY', 'user': {'publicUsername': 'Prusa Research'},
                 'image': {'filePath': 'media/prints/3161/benchy.jpg'}, 'license': {'name': 'CC0'}}]}}})
        return httpx.Response(200, json={'total': 2, 'hits': [
            {'id': 40146, 'title': 'Benchy', 'designCreator': {'name': 'Bambu Lab'},
             'cover': 'https://makerworld.bblmw.com/benchy.jpg', 'license': 'BY-ND'}]})
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    value = client.get('/api/v1/models/search?q=benchy', headers=AUTH).json()
    assert value['items'] == [
        {'id': '3161', 'source': 'printables', 'title': '3D BENCHY', 'author': 'Prusa Research',
         'thumbnail_url': 'https://media.printables.com/media/prints/3161/benchy.jpg',
         'source_url': 'https://www.printables.com/model/3161', 'license': 'CC0', 'download_mode': 'direct'},
        {'id': '40146', 'source': 'makerworld', 'title': 'Benchy', 'author': 'Bambu Lab',
         'thumbnail_url': 'https://makerworld.bblmw.com/benchy.jpg', 'source_url': 'https://makerworld.com/en/models/40146',
         'license': 'BY-ND', 'download_mode': 'browser'}]
    assert value['has_more'] is True
    assert [s['status'] for s in value['sources']] == ['available', 'browser_only']


STL = b'solid triangle\nfacet normal 0 0 1\nendsolid triangle\n'


def printables_upstream(request):
    assert 'authorization' not in request.headers
    if request.url.path == '/graphql/':
        body = json.loads(request.content)
        if 'getDownloadLink' in body['query']:
            return httpx.Response(200, json={'data': {'getDownloadLink': {'ok': True, 'output': {'link': 'https://files.printables.com/media/prints/3161/model.stl'}}}})
        return httpx.Response(200, json={'data': {'print': {'id': '3161', 'name': '3D BENCHY',
            'user': {'publicUsername': 'Prusa Research'}, 'license': {'name': 'CC0'},
            'stls': [{'id': '49068', 'name': 'model.stl'}]}}})
    return httpx.Response(200, content=STL)


def test_public_files_import_preserves_original_and_provenance(client, tmp_path):
    client.app.state.model_sources.transport = httpx.MockTransport(printables_upstream)
    assert client.get('/api/v1/models/printables/3161/files').status_code == 401
    files = client.get('/api/v1/models/printables/3161/files', headers=AUTH)
    assert files.status_code == 200
    assert files.json() == {'files': [{'id': '49068', 'name': 'model.stl', 'size_bytes': None, 'kind': 'stl', 'importable': True}],
                            'source_url': 'https://www.printables.com/model/3161'}
    body = {'source': 'printables', 'model_id': '3161', 'file_id': '49068'}
    assert client.post('/api/v1/models/import', json=body).status_code == 401
    result = client.post('/api/v1/models/import', json=body, headers=AUTH)
    assert result.status_code == 201, result.text
    project = result.json()
    assert project == {'id': hashlib.sha256(STL).hexdigest(), 'filename': 'model.stl', 'kind': 'stl', 'size': len(STL), 'plates': []}
    assert (tmp_path / 'objects' / project['id']).read_bytes() == STL
    assert client.get('/api/v1/projects/' + project['id'], headers=AUTH).json() == project
    provenance = client.get('/api/v1/projects/' + project['id'] + '/source', headers=AUTH)
    assert provenance.status_code == 200
    assert provenance.json()['sources'] == [body | {'title': '3D BENCHY', 'author': 'Prusa Research', 'license': 'CC0',
        'source_url': 'https://www.printables.com/model/3161', 'filename': 'model.stl'}]
    assert client.post('/api/v1/models/import', json=body, headers=AUTH).json() == project
    assert len(client.get('/api/v1/projects/' + project['id'] + '/source', headers=AUTH).json()['sources']) == 1
    assert client.get('/api/v1/models/makerworld/40146/files', headers=AUTH).json()['files'] == []
    assert client.post('/api/v1/models/import', json=body | {'source': 'makerworld'}, headers=AUTH).status_code == 409


@pytest.mark.parametrize('link', [
    'http://files.printables.com/model.stl', 'https://127.0.0.1/model.stl',
    'https://files.printables.com.evil.test/model.stl', 'https://files.printables.com@evil.test/model.stl',
    'https://files.printables.com:8443/model.stl', 'https://files.printables.com/media/../secret',
    'https://files.printables.com/media/%2e%2e/secret', 'https://files.printables.com/media/%2fsecret',
    'https://files.printables.com/media/prints/3161/%00secret',
])
def test_unsafe_download_destinations_are_rejected_before_fetch(client, link):
    calls = []
    def upstream(request):
        calls.append(str(request.url))
        response = printables_upstream(request)
        if request.url.path == '/graphql/' and 'getDownloadLink' in json.loads(request.content)['query']:
            return httpx.Response(200, json={'data': {'getDownloadLink': {'ok': True, 'output': {'link': link}}}})
        return response
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 502
    assert len(calls) == 2
    assert client.get('/api/v1/projects', headers=AUTH).json()['projects'] == []


def test_download_is_stream_bounded_before_materializing(client):
    service = client.app.state.model_sources
    service.max_download = 32
    def upstream(request):
        if request.url.path == '/graphql/':
            return printables_upstream(request)
        return httpx.Response(200, content=STL * 10)
    service.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 413
    assert client.get('/api/v1/projects', headers=AUTH).json()['projects'] == []


def test_provider_response_bound(client):
    service = client.app.state.model_sources
    service.max_metadata = 32
    service.transport = httpx.MockTransport(lambda r: httpx.Response(200, json={'data': {'searchPrints2': {'items': []}}, 'padding': 'x' * 1000}))
    result = client.get('/api/v1/models/search?q=benchy&source=printables', headers=AUTH)
    assert result.json()['sources'][0]['status'] == 'unavailable'


def test_redirect_private_destination_never_requested(client):
    calls = []
    def upstream(request):
        calls.append(str(request.url))
        if request.url.path == '/graphql/':
            return printables_upstream(request)
        return httpx.Response(302, headers={'location': 'http://127.0.0.1/secret'})
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 502
    assert len(calls) == 3


def test_private_dns_rejected_before_transport(client, monkeypatch):
    monkeypatch.setattr('socket.getaddrinfo', lambda *a, **kw: [(2, 1, 6, '', ('127.0.0.1', 443))])
    calls = []
    client.app.state.model_sources.transport = httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(503))
    value = client.get('/api/v1/models/search?q=benchy&source=printables', headers=AUTH).json()
    assert value['sources'][0]['status'] == 'unavailable'
    assert calls == []


def test_provider_rate_limit_is_bounded(client):
    service = client.app.state.model_sources
    service.transport = httpx.MockTransport(lambda r: httpx.Response(503))
    for _ in range(30):
        assert client.get('/api/v1/models/search?q=benchy&source=printables', headers=AUTH).status_code == 200
    result = client.get('/api/v1/models/search?q=benchy&source=printables', headers=AUTH)
    assert result.status_code == 429


def test_provider_concurrency_is_bounded(client):
    service = client.app.state.model_sources
    # The existing limiter must be occupied by real in-flight calls, not a queue.
    import threading
    entered, release = threading.Event(), threading.Event()
    def upstream(request):
        entered.set()
        release.wait(5)
        return httpx.Response(503)
    service.transport = httpx.MockTransport(upstream)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(client.get, '/api/v1/models/search?q=x&source=printables', headers=AUTH)
        assert entered.wait(2)
        second = pool.submit(client.get, '/api/v1/models/search?q=y&source=printables', headers=AUTH)
        import time
        time.sleep(.1)
        try:
            assert client.get('/api/v1/models/search?q=z&source=printables', headers=AUTH).status_code == 429
        finally:
            release.set()
        assert first.result().status_code == 200
        assert second.result().status_code == 200


@pytest.mark.parametrize('body', [
    {'source': 'https://evil.test', 'model_id': '3161', 'file_id': '49068'},
    {'source': 'printables', 'model_id': '../3161', 'file_id': '49068'},
    {'source': 'printables', 'model_id': '3161', 'file_id': '49068', 'url': 'https://evil.test'},
])
def test_import_accepts_only_provider_identifiers(client, body):
    assert client.post('/api/v1/models/import', json=body, headers=AUTH).status_code == 422


def test_read_write_scopes_are_separate(client):
    from services.api.auth import digest
    with client.app.state.store.db() as db:
        for scope in ['projects:read', 'projects:write', 'printer:read']:
            db.execute('INSERT INTO tokens(id,token_hash,name,scopes) VALUES(?,?,?,?)',
                (scope, digest(scope), scope, json.dumps([scope])))
    client.app.state.model_sources.transport = httpx.MockTransport(printables_upstream)
    body = {'source': 'printables', 'model_id': '3161', 'file_id': '49068'}
    for scope in ['projects:write', 'printer:read']:
        auth = {'Authorization': 'Bearer ' + scope}
        assert client.get('/api/v1/models/search?q=benchy', headers=auth).status_code == 403
        assert client.get('/api/v1/models/printables/3161/files', headers=auth).status_code == 403
    for scope in ['projects:read', 'printer:read']:
        assert client.post('/api/v1/models/import', json=body, headers={'Authorization': 'Bearer ' + scope}).status_code == 403
    result = client.post('/api/v1/models/import', json=body, headers={'Authorization': 'Bearer projects:write'})
    assert result.status_code == 201
    assert client.get('/api/v1/projects/' + result.json()['id'] + '/source', headers={'Authorization': 'Bearer printer:read'}).status_code == 403


@pytest.mark.parametrize('name', ['../model.stl', 'folder/model.stl', 'C:model.stl', 'evil.step'])
def test_unsafe_or_unsupported_file_not_imported(client, name):
    def upstream(request):
        response = printables_upstream(request)
        if request.url.path == '/graphql/' and 'getDownloadLink' not in json.loads(request.content)['query']:
            data = response.json()
            data['data']['print']['stls'][0]['name'] = name
            return httpx.Response(200, json=data)
        pytest.fail('must not mint or download unsafe file')
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    listing = client.get('/api/v1/models/printables/3161/files', headers=AUTH).json()
    assert listing['files'][0]['importable'] is False
    assert client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH).status_code == 415


def test_openapi_describes_model_contract(client):
    schema = client.app.openapi()
    search = schema['paths']['/api/v1/models/search']['get']['responses']['200']['content']['application/json']['schema']
    assert search == {'$ref': '#/components/schemas/ModelSearch'}
    assert set(schema['components']['schemas']['ModelItem']['required']) == {'id', 'source', 'title', 'author', 'thumbnail_url', 'source_url', 'license', 'download_mode'}


@pytest.mark.parametrize('payload', [
    {'data': {'searchPrints2': {'items': 'not a list'}}},
    {'data': {'searchPrints2': {'items': [{'id': '3161', 'name': None, 'image': 'oops', 'license': None}]}}},
    {'errors': [{'message': 'Unavailable'}]},
    {'data': {'searchPrints2': {'items': [{'id': '3161', 'name': 'Benchy', 'user': 'wrong', 'license': None}]}}},
])
def test_malformed_provider_response_is_an_explicit_unavailable_source(client, payload):
    client.app.state.model_sources.transport = httpx.MockTransport(lambda r: httpx.Response(200, json=payload))
    result = client.get('/api/v1/models/search?q=x&source=printables', headers=AUTH)
    assert result.status_code == 200
    assert result.json()['sources'][0]['status'] == 'unavailable'


def test_thumbnail_urls_are_fixed_cdn_only(client):
    client.app.state.model_sources.transport = httpx.MockTransport(lambda r: httpx.Response(200, json={'total': 1, 'hits': [
        {'id': 40146, 'title': 'Benchy', 'cover': 'javascript:alert(1)', 'designCreator': {'name': 'Author'}}]}))
    result = client.get('/api/v1/models/search?q=x&source=makerworld', headers=AUTH)
    assert result.json()['items'][0]['thumbnail_url'] is None


def test_import_uses_content_classifier_not_provider_extension(client):
    def upstream(request):
        if request.url.path == '/graphql/':
            return printables_upstream(request)
        return httpx.Response(200, content=b'not an STL')
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 415
    assert client.get('/api/v1/projects', headers=AUTH).json()['projects'] == []


def test_download_deadline_rejects_trickling_response(client, monkeypatch):
    import time
    real_clock = time.monotonic
    offset = [0]
    monkeypatch.setattr('services.api.model_sources.time.monotonic', lambda: real_clock() + offset[0])
    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            offset[0] += 30
            yield STL
    def upstream(request):
        if request.url.path == '/graphql/':
            return printables_upstream(request)
        return httpx.Response(200, stream=Trickle())
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 502
    assert client.get('/api/v1/projects', headers=AUTH).json()['projects'] == []


def test_chunked_download_is_bounded_without_content_length(client):
    class Oversized(httpx.SyncByteStream):
        def __iter__(self):
            yield STL
            yield STL
    def upstream(request):
        if request.url.path == '/graphql/':
            return printables_upstream(request)
        return httpx.Response(200, stream=Oversized())
    service = client.app.state.model_sources
    service.max_download = len(STL)
    service.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 413


def test_stuck_dns_does_not_create_unbounded_resolution_queue(client):
    class Stuck:
        count = 0
        def submit(self, *a, **kw):
            self.count += 1
            return self
        def result(self, timeout):
            raise TimeoutError()
        def cancel(self):
            return False
    resolver = Stuck()
    client.app.state.model_sources.resolver = resolver
    for _ in range(3):
        result = client.get('/api/v1/models/search?q=x&source=printables', headers=AUTH)
        assert result.json()['sources'][0]['status'] == 'unavailable'
    assert resolver.count == 2


def test_bad_attribution_is_rejected_before_original_is_written(client):
    def upstream(request):
        if request.url.path == '/graphql/' and 'getDownloadLink' not in json.loads(request.content)['query']:
            payload = printables_upstream(request).json()
            payload['data']['print']['user'] = 'not an author object'
            return httpx.Response(200, json=payload)
        return printables_upstream(request)
    client.app.state.model_sources.transport = httpx.MockTransport(upstream)
    result = client.post('/api/v1/models/import', json={'source': 'printables', 'model_id': '3161', 'file_id': '49068'}, headers=AUTH)
    assert result.status_code == 502
    assert client.get('/api/v1/projects', headers=AUTH).json()['projects'] == []


def test_search_requires_scope_and_reports_upstream_failure(client):
    assert client.get('/api/v1/models/search?q=benchy').status_code == 401
    service = client.app.state.model_sources
    service.transport = httpx.MockTransport(lambda r: httpx.Response(503))
    result = client.get('/api/v1/models/search?q=benchy', headers=AUTH)
    assert result.status_code == 200
    assert result.json() == {'items': [], 'sources': [
        {'id': 'printables', 'label': 'Printables', 'status': 'unavailable', 'message': 'Provider unavailable; try again later.'},
        {'id': 'makerworld', 'label': 'MakerWorld', 'status': 'unavailable', 'message': 'Provider unavailable; try again later.'},
    ], 'has_more': False}
