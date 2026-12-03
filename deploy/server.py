"""Same-origin app entry; no extra proxy or printer access path."""
import os
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from services.api.app import create_app


def create_server(web_root=None):
    app = create_app()
    root = Path(web_root or os.environ.get('AD5X_WEB_DIST', 'apps/web/dist'))
    if not root.joinpath('index.html').is_file():
        raise RuntimeError('Web build missing; run npm ci && npm run build in apps/web first.')
    app.mount('/', StaticFiles(directory=root, html=True), name='web')
    return app
