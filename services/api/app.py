"""AD5X Link read-only monitoring API. No printer mutation transport exists."""
import asyncio
import json
import os
import sqlite3
import httpx
from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Header, Request, Depends
from fastapi.security import HTTPBearer
from fastapi.responses import StreamingResponse
from services.api.models import PrinterStatus, Filaments, Capabilities

CAPABILITIES = {'monitoring': True, 'controls': False, 'filament_actions': False,
                'slicing': False, 'printer_upload': False, 'camera': False,
                'reason': 'Read-only milestone; physical actions are not implemented.'}


def mock_status():
    slots = [{'slot': i, 'lane_id': f'lane{i}', 'material': 'PLA',
              'color': color, 'present': True, 'active': None}
             for i, color in enumerate(['#067749', '#898989', '#75D9F3', '#FFFFFF'], 1)]
    return {'mode': 'mock', 'connected': True, 'state': 'standby',
            'temperatures': {'extruder': {'actual': 21.5, 'target': 0.0},
                             'bed': {'actual': 19.5, 'target': 0.0}},
            'progress': 0.0, 'current_layer': None, 'filename': None,
            'revision': 'mock-v1', 'slots': slots, 'capabilities': CAPABILITIES}


def create_app(data_dir=None, transport=None):
    from services.api.printer import live_status
    mode = os.environ.get('AD5X_MODE', 'mock')
    if mode not in ('mock', 'live'):
        raise ValueError('AD5X_MODE must be mock or live')
    printer_url = os.environ.get('AD5X_PRINTER_URL', '')
    if mode == 'live' and not printer_url:
        raise ValueError('AD5X_PRINTER_URL required in live mode')
    def get_status():
        value = mock_status() if mode == 'mock' else live_status(printer_url, CAPABILITIES, transport)
        value['capabilities'] = dict(app.state.active_capabilities)
        return value
    @asynccontextmanager
    async def lifespan(application):
        try:
            yield
        finally:
            await asyncio.to_thread(application.state.slicing.close)

    app = FastAPI(title='AD5X Link API', version='0.1.0', lifespan=lifespan)
    app.state.active_capabilities = dict(CAPABILITIES)
    monitoring_auth = [Depends(HTTPBearer(auto_error=False, description='Requires printer:read scope, or the local admin bearer.'))]
    app.state.data_dir = Path(data_dir or os.environ.get('AD5X_DATA_DIR', 'data'))
    from services.api.auth import Store, install_auth
    app.state.store = Store(app.state.data_dir)
    app.state.authorize = install_auth(app, app.state.store)
    from services.api.projects import install_projects
    install_projects(app, app.state.store, app.state.authorize)
    from services.api.model_sources import install_model_sources
    install_model_sources(app, app.state.store, app.state.authorize)
    from services.api.slicing import install_slicing
    install_slicing(app, app.state.store, app.state.authorize)
    from services.api.limits import RequestLimit
    app.add_middleware(RequestLimit, authorize=app.state.authorize, upload_limit=int(os.environ.get('AD5X_MAX_UPLOAD_BYTES', 32 * 1024 * 1024)))

    @app.get('/api/v1/health/live')
    def health_live():
        return {'status': 'alive'}

    @app.get('/api/v1/health/ready')
    def health_ready():
        try:
            with app.state.store.db() as db:
                db.execute('SELECT 1')
        except (sqlite3.Error, OSError):
            raise HTTPException(503, detail={'code': 'storage_unavailable'}) from None
        if app.state.jobs is None:
            raise HTTPException(503, detail={'code': 'storage_unavailable'})
        if not get_status()['connected']:
            raise HTTPException(503, detail={'code': 'printer_unavailable'})
        return {'status': 'ready', 'mode': mode}

    @app.get('/api/v1/capabilities', response_model=Capabilities, dependencies=monitoring_auth)
    def capabilities(authorization: str | None = Header(default=None)):
        app.state.authorize(authorization, 'printer:read')
        result = dict(CAPABILITIES)
        worker = app.state.slicing.worker
        if worker is not None:
            try:
                worker.identity()
                result['slicing'] = True
            except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
                pass
        app.state.active_capabilities = result
        return result

    def status_for(printer_id):
        if printer_id != 'ad5x':
            raise HTTPException(404, detail={'code': 'printer_not_found'})
        return get_status()

    from services.api.jobs import install_jobs
    try:
        install_jobs(app, app.state.store, app.state.authorize, status_for, app.state.slicing)
    except (sqlite3.Error, OSError):
        app.state.jobs = None
        def unavailable_jobs():
            raise HTTPException(503, detail={'code': 'storage_unavailable'})
        for path in ['/api/v1/jobs', '/api/v1/jobs/{unavailable_path:path}']:
            app.add_api_route(path, unavailable_jobs, methods=['GET', 'POST', 'PUT', 'PATCH', 'DELETE'],
                              include_in_schema=False)

    @app.get('/api/v1/printers/{printer_id}/status', response_model=PrinterStatus, dependencies=monitoring_auth)
    def status(printer_id: str, authorization: str | None = Header(default=None)):
        app.state.authorize(authorization, 'printer:read')
        return status_for(printer_id)

    @app.get('/api/v1/printers/{printer_id}/filaments', response_model=Filaments, dependencies=monitoring_auth)
    def filaments(printer_id: str, authorization: str | None = Header(default=None)):
        app.state.authorize(authorization, 'printer:read')
        value = status_for(printer_id)
        return {key: value[key] for key in ['mode', 'connected', 'revision', 'slots']}

    @app.get('/api/v1/events', dependencies=monitoring_auth)
    async def events(request: Request, once: bool = False, authorization: str | None = Header(default=None)):
        app.state.authorize(authorization, 'printer:read')
        async def stream():
            while True:
                app.state.authorize(authorization, 'printer:read')
                value = await asyncio.to_thread(get_status)
                yield 'event: status\ndata: ' + json.dumps(value) + '\n\n'
                if once or await request.is_disconnected():
                    break
                await asyncio.sleep(5)
        return StreamingResponse(stream(), media_type='text/event-stream', headers={'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})

    def unsupported(authorization: str | None = Header(default=None)):
        app.state.authorize(authorization)
        raise HTTPException(501, detail={'code': 'unsupported_read_only', 'message': CAPABILITIES['reason']})

    def unsupported_printer(printer_id: str, authorization: str | None = Header(default=None)):
        return unsupported(authorization)

    def unsupported_filament(printer_id: str, slot: int, authorization: str | None = Header(default=None)):
        return unsupported(authorization)

    app.add_api_route('/api/v1/printers/{printer_id}/filament-actions', unsupported_printer, methods=['POST'])
    app.add_api_route('/api/v1/printers/{printer_id}/filaments/{slot}', unsupported_filament, methods=['PATCH'])
    return app


app = create_app()
