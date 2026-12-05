"""Anonymous model discovery. Provider failures are explicit, never sample data."""
import asyncio
import io
import os
import ipaddress
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore, Lock
from collections import deque
import json
import re
import httpx
from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, Field
from services.api.auth import fail
from services.api.models import Project
from fastapi import Header, Query
from typing import Literal
from urllib.parse import urlsplit, unquote

LABELS = {'printables': 'Printables', 'makerworld': 'MakerWorld'}
GRAPHQL = 'https://api.printables.com/graphql/'
MAKER_SEARCH = 'https://api.bambulab.com/v1/search-service/select/design2'


class ModelSources:
    def __init__(self):
        self.transport = None
        self.network_slots = BoundedSemaphore(2)
        self.dns_slots = BoundedSemaphore(2)
        self.import_slot = BoundedSemaphore(1)
        self.rate_lock = Lock()
        self.requests = deque()
        self.imports = deque()
        self.max_download = min(int(os.environ.get('AD5X_MAX_UPLOAD_BYTES', 32 * 1024 * 1024)), 32 * 1024 * 1024)

    max_metadata = 2 * 1024 * 1024
    resolver = ThreadPoolExecutor(max_workers=2, thread_name_prefix='model-dns')

    def admit(self, importing=False):
        now = time.monotonic()
        with self.rate_lock:
            for queue in (self.requests, self.imports):
                while queue and queue[0] <= now - 60:
                    queue.popleft()
            if len(self.requests) >= 30 or (importing and len(self.imports) >= 5):
                fail(429, 'model_provider_rate_limited')
            self.requests.append(now)
            if importing:
                self.imports.append(now)

    def fetch(self, method, url, download=False, **kwargs):
        if not self.network_slots.acquire(blocking=False):
            fail(429, 'model_provider_busy')
        try:
            return self._fetch(method, url, download, **kwargs)
        finally:
            self.network_slots.release()

    def _fetch(self, method, url, download=False, **kwargs):
        parsed = validate_url(url, download)
        # Pin a verified public IP while retaining original TLS SNI/certificate checks.
        # No second DNS lookup can rebind this connection to an internal address.
        if not self.dns_slots.acquire(blocking=False):
            raise ValueError('provider_dns_busy')

        def resolve():
            try:
                return socket.getaddrinfo(parsed.hostname, 443, 0, socket.SOCK_STREAM)
            finally:
                self.dns_slots.release()

        try:
            lookup = self.resolver.submit(resolve)
        except BaseException:
            self.dns_slots.release()
            raise
        try:
            addresses = lookup.result(timeout=3)
        except (TimeoutError, OSError) as exc:
            if lookup.cancel():
                self.dns_slots.release()
            raise ValueError('provider_dns_failed') from exc
        ips = [a[4][0] for a in addresses]
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ValueError('unsafe_provider_address')
        target = httpx.URL(url).copy_with(host=ips[0])
        deadline = time.monotonic() + 25
        limit = self.max_download if download else self.max_metadata
        with httpx.Client(transport=self.transport, timeout=10, trust_env=False, follow_redirects=False) as client:
            with client.stream(method, target, headers={'Host': parsed.hostname, 'Accept-Encoding': 'identity',
                    'User-Agent': 'AD5X-Link/0.1 (public model discovery)'},
                    extensions={'sni_hostname': parsed.hostname}, **kwargs) as response:
                # Redirects are rejected, not silently followed (including same-CDN redirects).
                response.raise_for_status()
                if response.headers.get('content-encoding', 'identity').lower() != 'identity':
                    raise ValueError('compressed_provider_response')
                if int(response.headers.get('content-length', '0')) > limit:
                    if download:
                        fail(413, 'model_download_too_large')
                    raise ValueError('provider_response_too_large')
                data = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() > deadline:
                        raise ValueError('provider_deadline')
                    if len(data) + len(chunk) > limit:
                        if download:
                            fail(413, 'model_download_too_large')
                        raise ValueError('provider_response_too_large')
                    data.extend(chunk)
                return bytes(data)

    def request_json(self, method, url, **kwargs):
        payload = json.loads(self.fetch(method, url, **kwargs))
        if not isinstance(payload, dict) or payload.get('errors'):
            raise ValueError('invalid_provider_response')
        return payload

    def detail(self, identifier):
        payload = self.request_json('POST', GRAPHQL, json={'query':
            'query Detail($id: ID!) { print(id: $id) { id name license { name } user { publicUsername } stls { id name } } }',
            'variables': {'id': identifier}})
        detail = payload['data']['print']
        if not detail:
            fail(404, 'model_not_found')
        if str(detail['id']) != identifier or not isinstance(detail['stls'], list) or len(detail['stls']) > 256:
            raise ValueError('invalid_model_detail')
        # Validate attribution before any original can be written.
        ModelItem.model_validate({'id': identifier, 'source': 'printables', 'title': detail['name'],
            'author': (detail.get('user') or {}).get('publicUsername', 'Unknown'),
            'license': (detail.get('license') or {}).get('name'), 'thumbnail_url': None,
            'source_url': source_url('printables', identifier), 'download_mode': 'direct'})
        for row in detail['stls']:
            ModelFile.model_validate(file_value(row))
        return detail

    def download(self, identifier, file_id):
        detail = self.detail(identifier)
        selected = next((f for f in detail['stls'] if str(f['id']) == file_id), None)
        if selected is None:
            fail(404, 'model_file_not_found')
        file = file_value(selected)
        if not file['importable']:
            fail(415, 'unsupported_model_file')
        result = self.request_json('POST', GRAPHQL, json={'query':
            'mutation Link($id: ID!, $printId: ID!) { getDownloadLink(id: $id, printId: $printId, fileType: stl, source: model_detail) { ok output { link } } }',
            'variables': {'id': file_id, 'printId': identifier}})['data']['getDownloadLink']
        if not result['ok']:
            raise ValueError('download_unavailable')
        content = self.fetch('GET', result['output']['link'], download=True)
        return detail, file['name'], content

    def search(self, source, q):
        if source == 'printables':
            payload = self.request_json('POST', GRAPHQL, json={'query':
                'query Search($query: String!, $limit: Int) { searchPrints2(query: $query, limit: $limit) { items { id name image { filePath } license { name } user { publicUsername } } } }',
                'variables': {'query': q, 'limit': 21}})
            rows = payload['data']['searchPrints2']['items']
            more = len(rows) > 20
        else:
            payload = self.request_json('GET', MAKER_SEARCH, params={'keyword': q, 'limit': 21})
            rows = payload['hits']
            more = payload.get('total', len(rows)) > 20 or payload.get('total', 0) > len(rows)
        if not isinstance(rows, list):
            raise ValueError('invalid_provider_response')
        items = []
        for row in rows[:20]:
            identifier = str(row['id'])
            if not identifier.isascii() or not identifier.isdecimal() or len(identifier) > 16:
                raise ValueError('invalid_id')
            printable = source == 'printables'
            thumb = ('https://media.printables.com/' + row['image']['filePath']) if printable and row.get('image') else row.get('cover')
            items.append({'id': identifier, 'source': source, 'title': row['name'] if printable else row['title'],
                          'author': (row.get('user') or {}).get('publicUsername', 'Unknown') if printable else (row.get('designCreator') or {}).get('name', 'Unknown'),
                          'thumbnail_url': thumbnail_url(thumb, source), 'source_url': source_url(source, identifier),
                          'license': (row.get('license') or {}).get('name') if printable else row.get('license'),
                          'download_mode': 'direct' if printable else 'browser'})
        return [ModelItem.model_validate(item).model_dump() for item in items], bool(more)


def thumbnail_url(url, source):
    if not isinstance(url, str) or len(url) > 4096 or any(ord(c) < 33 for c in url) or '\\' in url:
        return None
    parsed = urlsplit(url)
    hosts = {'media.printables.com'} if source == 'printables' else {'makerworld.bblmw.com', 'public-cdn.bblmw.com'}
    try:
        if (parsed.scheme == 'https' and parsed.hostname in hosts and parsed.port in (None, 443)
                and parsed.username is None and parsed.password is None):
            return url
    except ValueError:
        pass
    return None


def validate_url(url, download=False):
    if not isinstance(url, str) or len(url) > 4096 or any(ord(c) < 33 for c in url) or '\\' in url:
        raise ValueError('unsafe_provider_url')
    parsed = urlsplit(url)
    hosts = {'files.printables.com'} if download else {'api.printables.com', 'api.bambulab.com'}
    if (parsed.scheme != 'https' or parsed.hostname not in hosts or parsed.port not in (None, 443)
            or parsed.username is not None or parsed.password is not None or parsed.fragment):
        raise ValueError('unsafe_provider_url')
    decoded = unquote(parsed.path)
    if (any(ord(c) < 32 for c in decoded) or '\\' in decoded
            or any(p in ('.', '..') for p in decoded.split('/')) or re.search(r'%2f|%5c|%25', parsed.path, re.I)):
        raise ValueError('unsafe_provider_path')
    if download and not parsed.path.startswith('/media/prints/'):
        raise ValueError('unsafe_provider_path')
    if not download and url not in (GRAPHQL, MAKER_SEARCH):
        raise ValueError('unsafe_provider_path')
    return parsed


class ModelItem(BaseModel):
    id: str
    source: Literal['printables', 'makerworld']
    title: str
    author: str
    thumbnail_url: str | None
    source_url: str
    license: str | None
    download_mode: Literal['direct', 'browser']


class ModelSource(BaseModel):
    id: Literal['printables', 'makerworld']
    label: str
    status: Literal['available', 'unavailable', 'browser_only']
    message: str


class ModelSearch(BaseModel):
    items: list[ModelItem]
    sources: list[ModelSource]
    has_more: bool


class ModelFile(BaseModel):
    id: str
    name: str
    size_bytes: int | None
    kind: Literal['stl', 'project3mf', 'unsupported']
    importable: bool


class ModelFiles(BaseModel):
    files: list[ModelFile]
    source_url: str
    message: str | None = None


class ImportModel(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source: Literal['printables', 'makerworld']
    model_id: str = Field(pattern=r'^[0-9]{1,16}$')
    file_id: str = Field(pattern=r'^[0-9]{1,16}$')


def file_value(row):
    name = row['name']
    safe = bool(name and len(name) <= 200 and not any(c in name for c in '/\\:') and not any(ord(c) < 32 for c in name) and name not in ('.', '..'))
    kind = 'stl' if name.lower().endswith('.stl') else 'project3mf' if name.lower().endswith('.3mf') else 'unsupported'
    return {'id': str(row['id']), 'name': name, 'size_bytes': None, 'kind': kind, 'importable': safe and kind != 'unsupported'}


def source_url(source, identifier):
    return ('https://www.printables.com/model/' if source == 'printables' else 'https://makerworld.com/en/models/') + identifier


def install_model_sources(app, store, authorize):
    service = app.state.model_sources = ModelSources()
    def provenance_table(db):
        db.execute('CREATE TABLE IF NOT EXISTS model_provenance (project_id TEXT NOT NULL, source TEXT NOT NULL, model_id TEXT NOT NULL, file_id TEXT NOT NULL, metadata TEXT NOT NULL, PRIMARY KEY(project_id, source, model_id, file_id))')

    @app.get('/api/v1/models/{source}/{model_id}/files', response_model=ModelFiles, response_model_exclude_unset=True)
    def files(source: Literal['printables', 'makerworld'], model_id: str,
              authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        service.admit()
        if not re.fullmatch(r'[0-9]{1,16}', model_id):
            fail(422, 'invalid_model_id')
        if source == 'makerworld':
            return {'files': [], 'source_url': source_url(source, model_id),
                    'message': 'Download in MakerWorld with your own account, then upload the original here. No cloud tokens are accepted.'}
        try:
            detail = service.detail(model_id)
            return {'files': [file_value(f) for f in detail['stls']], 'source_url': source_url(source, model_id)}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            fail(502, 'model_provider_unavailable')

    @app.post('/api/v1/models/import', status_code=201, response_model=Project)
    async def import_model(body: ImportModel, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        if body.source == 'makerworld':
            fail(409, 'browser_download_required')
        service.admit(importing=True)
        if not service.import_slot.acquire(blocking=False):
            fail(429, 'model_import_busy')
        task = asyncio.create_task(perform_import(body, authorization))

        def finished(task):
            service.import_slot.release()
            if not task.cancelled():
                task.exception()

        task.add_done_callback(finished)
        return await asyncio.shield(task)

    async def perform_import(body, authorization):
        try:
            detail, filename, content = await asyncio.to_thread(service.download, body.model_id, body.file_id)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            fail(502, 'model_provider_unavailable')
        original = UploadFile(filename=filename, file=io.BytesIO(content))
        try:
            project = await app.state.import_original(file=original, authorization=authorization)
        finally:
            await original.close()
        metadata = body.model_dump() | {'title': detail['name'], 'author': (detail.get('user') or {}).get('publicUsername', 'Unknown'),
            'license': (detail.get('license') or {}).get('name'), 'source_url': source_url(body.source, body.model_id), 'filename': filename}
        with store.db() as db:
            provenance_table(db)
            db.execute('INSERT OR IGNORE INTO model_provenance VALUES(?,?,?,?,?)',
                       (project['id'], body.source, body.model_id, body.file_id, json.dumps(metadata)))
        return project

    @app.get('/api/v1/projects/{identifier}/source')
    def provenance(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        with store.db() as db:
            provenance_table(db)
            if not db.execute('SELECT 1 FROM projects WHERE id=?', (identifier,)).fetchone():
                fail(404, 'project_not_found')
            return {'sources': [json.loads(row['metadata']) for row in db.execute(
                'SELECT metadata FROM model_provenance WHERE project_id=? ORDER BY source,model_id,file_id LIMIT 100', (identifier,))]}


    @app.get('/api/v1/models/search', response_model=ModelSearch)
    def search(q: str = Query(min_length=1, max_length=120), source: Literal['all', 'printables', 'makerworld'] = 'all',
               authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        service.admit()
        items, sources, has_more = [], [], False
        for provider in LABELS if source == 'all' else [source]:
            try:
                results, more = service.search(provider, q)
                items.extend(results)
                has_more |= more
                status, message = ('available', 'Public model search and import.') if provider == 'printables' else ('browser_only', 'Search available; download in MakerWorld, then upload the original here.')
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                status, message = 'unavailable', 'Provider unavailable; try again later.'
            sources.append({'id': provider, 'label': LABELS[provider], 'status': status, 'message': message})
        return {'items': items, 'sources': sources, 'has_more': has_more}
