"""SQLite migration and short-lived local-admin-approved pairing."""
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import NoReturn
from fastapi import Header, HTTPException
from pydantic import BaseModel, Field

SCOPES = {'projects:read', 'projects:write', 'printer:read'}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def fail(status, code) -> NoReturn:
    raise HTTPException(status, detail={'code': code})


class PairRequest(BaseModel):
    name: str = Field(default='client', min_length=1, max_length=80)
    scopes: list[str] = Field(default_factory=lambda: ['projects:read', 'projects:write', 'printer:read'], max_length=3)


class Approval(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class Poll(BaseModel):
    poll_secret: str = Field(min_length=20, max_length=128)


class Store:
    def __init__(self, directory):
        self.directory = directory

    @contextmanager
    def db(self):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self.directory / 'ad5x.sqlite3'
        db = sqlite3.connect(path, timeout=10)
        os.chmod(path, 0o600)
        db.row_factory = sqlite3.Row
        try:
            version = db.execute('PRAGMA user_version').fetchone()[0]
            if version > 1:
                raise sqlite3.DatabaseError('unsupported_schema_version')
            if version < 1:
                db.executescript((Path(__file__).parent / 'migrations' / '001_initial.sql').read_text())
            yield db
            db.commit()
        finally:
            db.close()


def install_auth(app, store):
    admin_hash = digest(os.environ['AD5X_ADMIN_TOKEN']) if os.environ.get('AD5X_ADMIN_TOKEN') else None

    def authorize(authorization, scope=None, admin=False):
        token = authorization[7:] if authorization and authorization.startswith('Bearer ') else ''
        if not token:
            fail(401, 'authentication_required')
        hashed = digest(token)
        if admin_hash and hmac.compare_digest(hashed, admin_hash):
            return 'admin'
        if admin:
            fail(401, 'admin_required')
        with store.db() as db:
            row = db.execute('SELECT * FROM tokens WHERE token_hash=? AND revoked=0', (hashed,)).fetchone()
        if row is None:
            fail(401, 'invalid_token')
        if scope and scope not in json.loads(row['scopes']):
            fail(403, 'insufficient_scope')
        return row['id']

    @app.post('/api/v1/pairing', status_code=201)
    def pairing(body: PairRequest):
        if not set(body.scopes) <= SCOPES:
            fail(422, 'invalid_scope')
        now = time.time()
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT count(*) FROM pairings WHERE expires>?', (now,)).fetchone()[0] >= 10:
                fail(429, 'pairing_rate_limited')
            identifier, secret, code = secrets.token_urlsafe(18), secrets.token_urlsafe(32), f'{secrets.randbelow(1000000):06}'
            expires = now + 300
            db.execute('INSERT INTO pairings(id,code_hash,poll_hash,expires,name,scopes) VALUES(?,?,?,?,?,?)',
                       (identifier, digest(code), digest(secret), expires, body.name, json.dumps(body.scopes)))
        return {'id': identifier, 'code': code, 'poll_secret': secret, 'expires_in': 300}

    @app.post('/api/v1/pairing/{identifier}/approve')
    def approve(identifier: str, body: Approval, authorization: str | None = Header(default=None)):
        authorize(authorization, admin=True)
        with store.db() as db:
            row = db.execute('SELECT * FROM pairings WHERE id=?', (identifier,)).fetchone()
            if not row or row['expires'] <= time.time() or row['consumed']:
                fail(410, 'pairing_expired')
            if not hmac.compare_digest(row['code_hash'], digest(body.code)):
                fail(403, 'invalid_code')
            db.execute('UPDATE pairings SET approved=1 WHERE id=?', (identifier,))
        return {'status': 'approved'}

    @app.post('/api/v1/pairing/{identifier}/token')
    def retrieve(identifier: str, body: Poll):
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM pairings WHERE id=?', (identifier,)).fetchone()
            if not row or row['expires'] <= time.time() or row['consumed']:
                fail(410, 'pairing_expired')
            if not hmac.compare_digest(row['poll_hash'], digest(body.poll_secret)):
                fail(403, 'invalid_poll_secret')
            if not row['approved']:
                fail(409, 'pairing_pending')
            token, token_id = secrets.token_urlsafe(36), secrets.token_urlsafe(18)
            db.execute('INSERT INTO tokens(id,token_hash,name,scopes) VALUES(?,?,?,?)', (token_id, digest(token), row['name'], row['scopes']))
            db.execute('UPDATE pairings SET consumed=1 WHERE id=?', (identifier,))
        return {'id': token_id, 'token': token, 'scopes': json.loads(row['scopes'])}

    @app.get('/api/v1/tokens')
    def tokens(authorization: str | None = Header(default=None)):
        authorize(authorization, admin=True)
        with store.db() as db:
            return {'tokens': [dict(row) | {'scopes': json.loads(row['scopes']), 'revoked': bool(row['revoked'])}
                               for row in db.execute('SELECT id,name,scopes,revoked FROM tokens ORDER BY rowid DESC LIMIT 100')]}

    @app.delete('/api/v1/tokens/{identifier}', status_code=204)
    def revoke(identifier: str, authorization: str | None = Header(default=None)):
        authorize(authorization, admin=True)
        with store.db() as db:
            if db.execute('UPDATE tokens SET revoked=1 WHERE id=?', (identifier,)).rowcount == 0:
                fail(404, 'token_not_found')

    @app.get('/api/v1/projects')
    def projects(authorization: str | None = Header(default=None)):
        authorize(authorization, 'projects:read')
        with store.db() as db:
            return {'projects': [dict(row) | {'plates': json.loads(row['plates'])} for row in db.execute('SELECT * FROM projects ORDER BY rowid DESC LIMIT 100')]}

    return authorize
