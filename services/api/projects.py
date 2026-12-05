"""Bounded content classification and immutable original-input library; no execution."""
import asyncio
import codecs
import hashlib
import io
import json
import os
import re
import stat
import struct
import zipfile
import zlib
from pathlib import PurePosixPath
from xml.parsers import expat
from fastapi import Header, UploadFile, File
from services.api.auth import fail
from services.api.models import Project


def gcode(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        return False
    return '\0' not in text and bool(re.search(r'(?m)^\s*(?:N\d+\s+)?[GMT]\d+(?:\s|$)', text))


def validate_model(stream):
    """Validate incrementally without constructing/retaining an XML element tree."""
    parser = expat.ParserCreate(namespace_separator='}')
    decoder = codecs.getincrementaldecoder('utf-8-sig')()
    elements = depth = text_bytes = 0

    def text(value):
        nonlocal text_bytes
        text_bytes += len(value.encode('utf-8'))
        if text_bytes > 8 * 1024 * 1024:
            fail(413, 'model_limits')

    def start(name, attributes):
        nonlocal elements, depth
        elements += 1
        depth += 1
        if elements > 100_000 or depth > 64:
            fail(413, 'model_limits')
        if elements == 1 and name != 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02}model':
            fail(415, 'invalid_model')
        for key, value in attributes.items():
            text(key)
            text(value)

    def end(name):
        nonlocal depth
        depth -= 1

    def reject(*args):
        fail(415, 'invalid_model')

    def declaration(version, encoding, standalone):
        if encoding and encoding.lower() not in ('utf-8', 'utf8'):
            reject()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = text
    parser.StartDoctypeDeclHandler = reject
    parser.EntityDeclHandler = reject
    parser.XmlDeclHandler = declaration
    try:
        while chunk := stream.read(16384):
            parser.Parse(decoder.decode(chunk), False)
        parser.Parse(decoder.decode(b'', final=True), True)
    except (UnicodeError, expat.ExpatError):
        fail(415, 'invalid_model')


def classify(content):
    if zipfile.is_zipfile(io.BytesIO(content)):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as z:
                entries = z.infolist()
                total, seen = 0, set()
                if len(entries) > 1024:
                    fail(413, 'archive_limits')
                for entry in entries:
                    name = entry.filename
                    path = PurePosixPath(name)
                    if (not name or '\\' in name or ':' in name or path.is_absolute() or '..' in path.parts
                        or name in seen or any(ord(c) < 32 for c in name)
                        or stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1):
                        fail(400, 'unsafe_archive')
                    seen.add(name)
                    total += entry.file_size
                    if (entry.file_size > 64 * 1024 * 1024 or total > 128 * 1024 * 1024
                        or entry.file_size > max(entry.compress_size, 1) * 100):
                        fail(413, 'archive_limits')
                plates = sorted(n for n in seen if re.fullmatch(r'Metadata/plate_[0-9]+\.gcode', n))
                # Read every member to check CRC/decompression; never extract archive paths.
                for entry in entries:
                    if entry.filename.endswith('.model'):
                        with z.open(entry) as stream:
                            validate_model(stream)
                        continue
                    member = z.read(entry)
                    if len(member) != entry.file_size:
                        fail(400, 'unsafe_archive')
                    if entry.filename in plates and not gcode(member):
                        fail(415, 'invalid_gcode')
                if plates:
                    return 'sliced3mf', plates
                if '3D/3dmodel.model' in seen:
                    return 'project3mf', []
        except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError):
            fail(400, 'unsafe_archive')
    if len(content) >= 84 and len(content) == 84 + struct.unpack('<I', content[80:84])[0] * 50:
        return 'stl', []
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        fail(415, 'unsupported_format')
    if '\0' not in text and text.lstrip().startswith('solid ') and 'facet normal ' in text and 'endsolid' in text:
        return 'stl', []
    if gcode(content):
        return 'gcode', []
    fail(415, 'unsupported_format')


def project_value(row):
    return dict(row) | {'plates': json.loads(row['plates'])}


def install_projects(app, store, authorize):
    max_bytes = int(os.environ.get('AD5X_MAX_UPLOAD_BYTES', 32 * 1024 * 1024))
    classification_slot = asyncio.Semaphore(1)

    @app.post('/api/v1/projects', status_code=201, response_model=Project)
    async def upload(file: UploadFile = File(...), authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:write')
        filename = file.filename or ''
        if not filename or len(filename) > 200 or any(c in filename for c in '/\\:') or any(ord(c) < 32 for c in filename) or filename in ('.', '..'):
            fail(400, 'unsafe_filename')
        content = bytearray()
        while chunk := await file.read(65536):
            if len(content) + len(chunk) > max_bytes:
                fail(413, 'upload_too_large')
            content.extend(chunk)
        content = bytes(content)
        await classification_slot.acquire()
        try:
            classification = asyncio.create_task(asyncio.to_thread(classify, content))
        except BaseException:
            classification_slot.release()
            raise

        def finished(task):
            # A disconnected/cancelled request must not free a still-running worker.
            classification_slot.release()
            if not task.cancelled():
                task.exception()

        classification.add_done_callback(finished)
        kind, plates = await asyncio.shield(classification)
        identifier = hashlib.sha256(content).hexdigest()
        objects = store.directory / 'objects'
        objects.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Atomic install avoids readers seeing partial bytes; names never originate from client.
        temporary = objects / (identifier + '.' + os.urandom(8).hex() + '.tmp')
        try:
            with temporary.open('xb') as output:
                os.chmod(temporary, 0o600)
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            try:
                os.link(temporary, objects / identifier)
            except FileExistsError:
                pass
        finally:
            temporary.unlink(missing_ok=True)
        with store.db() as db:
            db.execute('INSERT OR IGNORE INTO projects VALUES(?,?,?,?,?)', (identifier, filename, kind, len(content), json.dumps(plates)))
            return project_value(db.execute('SELECT * FROM projects WHERE id=?', (identifier,)).fetchone())

    # Reuse exactly the upload validation/classifier/immutable writer for provider originals.
    app.state.import_original = upload

    @app.get('/api/v1/projects/{identifier}', response_model=Project)
    def detail(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        with store.db() as db:
            row = db.execute('SELECT * FROM projects WHERE id=?', (identifier,)).fetchone()
            if not row:
                fail(404, 'project_not_found')
            return project_value(row)
