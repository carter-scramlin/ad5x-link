from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import HTTPException
from test_jobs import env, code
from test_preflight import mapped


def confirmed(env):
    jobs = env[0]
    job = mapped(env)
    job = jobs.preflight(job['id'], job['revision'])
    return jobs.confirm(job['id'], job['revision'], True)


def test_mock_start_upload_never_autostarts_mapping_checked_once_and_persists(env):
    from services.api.jobs import Jobs, MockAdapter
    jobs, store, slices, status = env
    adapter = MockAdapter()
    jobs.adapter_factory = lambda printer: adapter
    job = confirmed(env)
    result = jobs.start(job['id'], job['revision'], 'desktop-1')
    assert result['state'] == 'STARTED'
    assert result['simulated'] is True
    assert [event['operation'] for event in adapter.events] == ['upload', 'check_mapping', 'start']
    assert adapter.events[0]['manual_start'] is False
    assert adapter.events[1]['mapping'][0]['tool'] == 2
    restarted = Jobs(store, lambda p: status, slices)
    assert restarted.start(job['id'], job['revision'], 'desktop-1') == result
    assert len(adapter.events) == 3
    with pytest.raises(HTTPException) as exc:
        restarted.start(job['id'], job['revision'], 'phone-2')
    assert code(exc) == 'job_locked'


def test_simultaneous_phone_desktop_and_per_printer_atomic_lock(env):
    from services.api.jobs import MockAdapter, Jobs
    jobs, store, slices, status = env
    adapter = MockAdapter()
    jobs.adapter_factory = lambda p: adapter
    phone = Jobs(store, lambda p: status, slices, lambda p: adapter)
    job = confirmed(env)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda service: service.start(job['id'], job['revision'], 'same-key'), [jobs, phone]))
    assert results[0] == results[1]
    assert len(adapter.events) == 3
    second = confirmed(env)
    with pytest.raises(HTTPException) as exc:
        jobs.start(second['id'], second['revision'], 'second')
    assert code(exc) == 'printer_reserved'


def test_lost_start_reply_is_unknown_and_never_retried(env):
    from services.api.jobs import MockAdapter, Jobs
    jobs, store, slices, status = env
    adapter = MockAdapter(fail_at='start')
    jobs.adapter_factory = lambda p: adapter
    job = confirmed(env)
    result = jobs.start(job['id'], job['revision'], 'lost')
    assert result['state'] == 'START_UNKNOWN'
    assert result['error_code'] == 'start_reply_unknown'
    assert jobs.start(job['id'], job['revision'], 'lost') == result
    assert Jobs(store, lambda p: status, slices).get(job['id'])['state'] == 'START_UNKNOWN'
    assert len(adapter.events) == 3


def test_live_start_rejects_unproven_engine_even_with_mock_adapter(env):
    from services.api.jobs import MockAdapter
    jobs, _, _, status = env
    adapter = MockAdapter()
    jobs.adapter_factory = lambda p: adapter
    status['mode'] = 'live'
    job = confirmed(env)
    with pytest.raises(HTTPException) as exc:
        jobs.start(job['id'], job['revision'], 'live')
    assert code(exc) == 'profile_not_physical_eligible'
    assert adapter.events == []


def test_start_invalidates_changed_slots_and_expired_confirmation(env):
    jobs, _, _, status = env
    job = confirmed(env)
    status['slots'][0]['present'] = False
    with pytest.raises(HTTPException) as exc:
        jobs.start(job['id'], job['revision'], 'stale')
    assert code(exc) == 'preflight_stale'
    assert jobs.get(job['id'])['state'] == 'MAPPED'


@pytest.mark.parametrize('phase,expected', [('PREPARING', 'INTERRUPTED'), ('STARTING', 'START_UNKNOWN')])
def test_restart_transitional_state_never_replays(env, phase, expected):
    from services.api.jobs import Jobs
    jobs, store, slices, status = env
    job = confirmed(env)
    with jobs.tx() as db:
        job['state'] = phase
        jobs._save(db, job)
    recovered = Jobs(store, lambda p: status, slices)
    assert recovered.get(job['id'])['state'] == expected
