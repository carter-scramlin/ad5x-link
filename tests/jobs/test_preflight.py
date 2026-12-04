import pytest
from fastapi import HTTPException
from test_jobs import env, code


def mapped(env):
    jobs = env[0]
    job = jobs.create('slice')
    return jobs.map(job['id'], [{'tool': 7, 'slot': 1}, {'tool': 2, 'slot': 4}], 0)


def test_confirmation_binding_is_unique_to_job_identity(env):
    jobs = env[0]
    first = mapped(env)
    second = mapped(env)
    first = jobs.preflight(first['id'], first['revision'])
    second = jobs.preflight(second['id'], second['revision'])
    assert first['preflight']['binding'] != second['preflight']['binding']


def test_preflight_confirmation_bound_to_revision_hashes_and_live_slots(env):
    jobs, _, _, status = env
    job = mapped(env)
    job = jobs.preflight(job['id'], 1)
    assert job['state'] == 'PREFLIGHTED'
    assert job['preflight']['binding']
    job = jobs.confirm(job['id'], job['revision'], True)
    assert job['state'] == 'CONFIRMED'
    assert job['confirmation']['expires_at'] > jobs.clock()
    assert job['confirmation']['binding'] == job['preflight']['binding']
    status['slots'][0]['present'] = False
    with pytest.raises(HTTPException) as exc:
        jobs.confirm(job['id'], job['revision'], True)
    assert code(exc) == 'preflight_stale'
    assert jobs.get(job['id'])['state'] == 'MAPPED'
    assert 'confirmation' not in jobs.get(job['id'])


def test_preflight_busy_disconnected_confirmation_expiry_and_mapping_invalidation(env):
    jobs, _, _, status = env
    job = mapped(env)
    status['state'] = 'printing'
    with pytest.raises(HTTPException) as exc:
        jobs.preflight(job['id'], 1)
    assert code(exc) == 'printer_not_ready'
    status['state'] = 'standby'
    status['connected'] = False
    with pytest.raises(HTTPException):
        jobs.preflight(job['id'], 1)
    status['connected'] = True
    job = jobs.preflight(job['id'], 1)
    jobs.clock = lambda: job['preflight']['expires_at'] + 1
    with pytest.raises(HTTPException) as exc:
        jobs.confirm(job['id'], job['revision'], True)
    assert code(exc) == 'preflight_stale'
    assert jobs.get(job['id'])['state'] == 'MAPPED'
