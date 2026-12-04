import hashlib
import copy
from pathlib import Path

import pytest
from fastapi import HTTPException
from services.api.auth import Store


class Slices:
    def __init__(self, root):
        self.path = root / 'result.gcode'
        self.path.write_text('; test-only inert artifact\nT7\nT2\n')
        self.state = {'id': 'slice', 'status': 'completed', 'project_id': 'a'*64,
                      'snapshot_id': 'b'*64, 'artifact_sha256': hashlib.sha256(self.path.read_bytes()).hexdigest(),
                      'physical_printer_eligible': False}
    def get(self, identifier):
        return copy.deepcopy(self.state)
    def file(self, identifier, name):
        return self.path
    def snapshot(self, identifier):
        return {'verification': 'unproven'}


@pytest.fixture
def env(tmp_path):
    from services.api.jobs import Jobs
    store = Store(tmp_path / 'db')
    slices = Slices(tmp_path)
    status = {'mode': 'mock', 'connected': True, 'state': 'standby', 'revision': 'r1',
              'slots': [{'slot': 4, 'lane_id': 'lane4', 'present': True},
                        {'slot': 1, 'lane_id': 'lane1', 'present': True}]}
    service = Jobs(store, lambda printer: copy.deepcopy(status), slices)
    return service, store, slices, status


def test_completed_slice_creates_immutable_persisted_job(env):
    from services.api.jobs import Jobs
    jobs, store, slices, status = env
    job = jobs.create('slice', 'ad5x')
    assert job['artifact_sha256'] == slices.state['artifact_sha256']
    assert job['project_id'] == 'a'*64
    assert job['snapshot_id'] == 'b'*64
    assert job['requested_tools'] == [2, 7]
    assert job['tools_source'] == 'gcode_tool_commands'
    assert job['physical_printer_eligible'] is False
    assert Jobs(store, lambda p: status, slices).get(job['id']) == job
    with store.db() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == 1


def code(exc):
    return exc.value.detail['code']
