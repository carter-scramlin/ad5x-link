import pytest
from fastapi import HTTPException
from test_jobs import env
from test_start import confirmed


def test_verified_artifact_bytes_are_exact_bytes_uploaded_no_second_file_read(env):
    from services.api.jobs import MockAdapter
    jobs, _, slices, _ = env
    adapter = MockAdapter()
    jobs.adapter_factory = lambda p: adapter
    job = confirmed(env)
    good = slices.path.read_bytes()
    class RacingFile:
        reads = 0
        def read_bytes(self):
            self.reads += 1
            return b'corrupted between check and use' if self.reads == 3 else good
    slices.path = RacingFile()
    result = jobs.start(job['id'], job['revision'], 'race')
    uploads = [e for e in adapter.events if e['operation'] == 'upload']
    assert uploads[0]['artifact_sha256'] == job['artifact_sha256']
    assert result['state'] == 'INTERRUPTED'
