import io
import zipfile
import pytest
from fastapi.testclient import TestClient
from services.api.app import create_app


def zip_bytes(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            z.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize('name,content,code', [
    ('../escape.gcode', b'G28\n', 'unsafe_filename'),
    ('bad.3mf', zip_bytes([('../escape', b'x'), ('Metadata/plate_1.gcode', b'G28\n')]), 'unsafe_archive'),
    ('bad.3mf', zip_bytes([('C:/escape', b'x'), ('Metadata/plate_1.gcode', b'G28\n')]), 'unsafe_archive'),
    ('bad.3mf', zip_bytes([('foo\\escape', b'x'), ('Metadata/plate_1.gcode', b'G28\n')]), 'unsafe_archive'),
    ('bomb.3mf', zip_bytes([('Metadata/plate_1.gcode', b'G1 X1\n' * 20000)]), 'archive_limits'),
    ('bad.3mf', zip_bytes([('3D/3dmodel.model', b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><model>&e;</model>')]), 'invalid_model'),
    ('bad.3mf', zip_bytes([('Metadata/plate_1.gcode', b'not gcode')]), 'invalid_gcode'),
    ('bad.gcode', b'\x00G28\n', 'unsupported_format'),
    ('bad.3mf', zip_bytes([('3D/3dmodel.model', b'not XML')]), 'invalid_model'),
])
def test_rejects_unsafe_upload_without_storing(tmp_path, monkeypatch, name, content, code):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        response = c.post('/api/v1/projects', headers={'Authorization': 'Bearer admin'}, files={'file': (name, content)})
        assert response.status_code in (400, 413, 415), response.text
        assert response.json()['detail']['code'] == code
        assert not list((tmp_path / 'objects').glob('*'))


def test_size_limit_is_streamed(tmp_path, monkeypatch):
    monkeypatch.setenv('AD5X_ADMIN_TOKEN', 'admin')
    monkeypatch.setenv('AD5X_MAX_UPLOAD_BYTES', '64')
    with TestClient(create_app(data_dir=tmp_path)) as c:
        r = c.post('/api/v1/projects', headers={'Authorization': 'Bearer admin'}, files={'file': ('large.gcode', b'G1 X1\n' * 100)})
        assert r.status_code == 413
        assert not list((tmp_path / 'objects').glob('*'))
