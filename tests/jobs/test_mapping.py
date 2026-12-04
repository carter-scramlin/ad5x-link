import pytest
from fastapi import HTTPException
from test_jobs import env, code


def test_sparse_reordered_tools_map_by_identity_and_revision(env):
    jobs, _, _, _ = env
    job = jobs.create('slice')
    mapping = [{'tool': 7, 'slot': 1}, {'tool': 2, 'slot': 4}]
    job = jobs.map(job['id'], mapping, 0)
    assert job['revision'] == 1
    assert job['mapping'] == [{'tool': 2, 'slot': 4, 'lane_id': 'lane4'},
                              {'tool': 7, 'slot': 1, 'lane_id': 'lane1'}]
    with pytest.raises(HTTPException) as exc:
        jobs.map(job['id'], mapping, 0)
    assert code(exc) == 'revision_conflict'


def test_mapping_rejects_partial_duplicate_unknown_or_ambiguous_slots(env):
    jobs, _, _, status = env
    identifier = jobs.create('slice')['id']
    for mapping in ([{'tool': 2, 'slot': 4}], [{'tool': 2, 'slot': 4}, {'tool': 7, 'slot': 4}],
                    [{'tool': 2, 'slot': 9}, {'tool': 7, 'slot': 1}]):
        with pytest.raises(HTTPException):
            jobs.map(identifier, mapping, 0)
    status['slots'][0]['lane_id'] = None
    with pytest.raises(HTTPException):
        jobs.map(identifier, [{'tool': 2, 'slot': 4}, {'tool': 7, 'slot': 1}], 0)
