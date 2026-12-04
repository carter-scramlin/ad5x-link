import copy
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import pytest
from fastapi import HTTPException
from test_jobs import env, code
from test_start import confirmed


@pytest.mark.parametrize('failure,events', [('upload', 1), ('check_mapping', 2)])
def test_preparation_network_loss_is_interrupted_never_starts_or_retries(env, failure, events):
    from services.api.jobs import MockAdapter
    jobs = env[0]
    adapter = MockAdapter(fail_at=failure)
    jobs.adapter_factory = lambda p: adapter
    job = confirmed(env)
    result = jobs.start(job['id'], job['revision'], 'failure')
    assert result['state'] == 'INTERRUPTED'
    assert len(adapter.events) == events
    assert jobs.start(job['id'], job['revision'], 'failure') == result
    assert len(adapter.events) == events


def test_busy_after_upload_blocks_explicit_start(env):
    from services.api.jobs import MockAdapter
    jobs, _, _, status = env
    class Busy(MockAdapter):
        def check_mapping(self, mapping):
            result = super().check_mapping(mapping)
            status['state'] = 'printing'
            return result
    adapter = Busy()
    jobs.adapter_factory = lambda p: adapter
    job = confirmed(env)
    assert jobs.start(job['id'], job['revision'], 'busy')['state'] == 'INTERRUPTED'
    assert [e['operation'] for e in adapter.events] == ['upload', 'check_mapping']


def test_new_manager_during_active_preparation_does_not_recover_live_owner(env):
    from services.api.jobs import Jobs, MockAdapter
    jobs, store, slices, status = env
    entered, release = Event(), Event()
    class Slow(MockAdapter):
        def upload(self, artifact, *, manual_start):
            entered.set()
            assert release.wait(5)
            return super().upload(artifact, manual_start=manual_start)
    adapter = Slow()
    jobs.adapter_factory = lambda p: adapter
    job = confirmed(env)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(jobs.start, job['id'], job['revision'], 'slow')
        assert entered.wait(5)
        other = Jobs(store, lambda p: copy.deepcopy(status), slices)
        assert other.get(job['id'])['state'] == 'PREPARING'
        release.set()
        assert future.result()['state'] == 'STARTED'


def test_idempotency_key_cannot_change_job_or_revision(env):
    jobs = env[0]
    job = confirmed(env)
    jobs.start(job['id'], job['revision'], 'unique')
    with pytest.raises(HTTPException) as exc:
        jobs.start(job['id'], job['revision'] + 1, 'unique')
    assert code(exc) == 'idempotency_conflict'
    second = confirmed(env)
    with pytest.raises(HTTPException) as exc:
        jobs.start(second['id'], second['revision'], 'unique')
    assert code(exc) == 'idempotency_conflict'


def test_unproven_or_approved_live_state_never_invokes_factory(env):
    jobs, _, slices, status = env
    slices.state['physical_printer_eligible'] = True
    status['mode'] = 'live'
    job = confirmed(env)
    jobs.adapter_factory = lambda p: pytest.fail('real adapter must not be constructed')
    with pytest.raises(HTTPException) as exc:
        jobs.start(job['id'], job['revision'], 'real-disabled')
    assert code(exc) == 'real_adapter_disabled'


def test_changed_artifact_and_expired_confirmation_never_start(env):
    jobs, _, slices, _ = env
    job = confirmed(env)
    jobs.clock = lambda: job['confirmation']['expires_at'] + 1
    with pytest.raises(HTTPException) as exc:
        jobs.start(job['id'], job['revision'], 'expired')
    assert code(exc) in ('confirmation_required', 'preflight_stale')
    assert jobs.get(job['id'])['state'] != 'STARTED'


def test_sparse_physical_ids_outside_hardware_namespace_rejected(env):
    jobs, _, _, status = env
    status['slots'][0].update(slot=9, lane_id='lane9')
    job = jobs.create('slice')
    with pytest.raises(HTTPException) as exc:
        jobs.map(job['id'], [{'tool': 2, 'slot': 9}, {'tool': 7, 'slot': 1}], 0)
    assert code(exc) == 'slot_unavailable'
