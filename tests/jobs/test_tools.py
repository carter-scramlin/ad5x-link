import pytest
from fastapi import HTTPException
from test_jobs import env, code
from test_preflight import mapped


def test_explicit_tool_fallback_is_validated_but_never_start_qualified(env):
    import hashlib
    jobs, _, slices, _ = env
    slices.path.write_text('; no parser-exposed tool commands\nG1 X1\n')
    slices.state['artifact_sha256'] = hashlib.sha256(slices.path.read_bytes()).hexdigest()
    for tools in (None, [], [True], [2, 2], [-1], [256], ['2']):
        with pytest.raises(HTTPException):
            jobs.create('slice', requested_tools=tools)
    job = jobs.create('slice', requested_tools=[7, 2])
    assert job['requested_tools'] == [2, 7]
    assert job['tools_source'] == 'explicit_unverified'
    job = jobs.map(job['id'], [{'tool': 7, 'slot': 1}, {'tool': 2, 'slot': 4}], 0)
    with pytest.raises(HTTPException) as exc:
        jobs.preflight(job['id'], job['revision'])
    assert code(exc) == 'tool_metadata_unverified'


def test_explicit_tools_cannot_override_server_parser(env):
    jobs = env[0]
    with pytest.raises(HTTPException) as exc:
        jobs.create('slice', requested_tools=[0])
    assert code(exc) == 'requested_tools_mismatch'


def test_preflight_failure_invalidates_previous_confirmation(env):
    from test_start import confirmed
    jobs, _, _, status = env
    job = confirmed(env)
    status['connected'] = False
    with pytest.raises(HTTPException):
        jobs.preflight(job['id'], job['revision'])
    assert jobs.get(job['id'])['state'] == 'MAPPED'
    assert 'confirmation' not in jobs.get(job['id'])
