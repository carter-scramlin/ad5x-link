import copy
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from test_jobs import env


def test_authenticated_http_job_transaction_and_fail_closed_capabilities(env):
    from services.api.jobs import install_jobs
    jobs, store, slices, status = env
    app = FastAPI()
    calls = []
    def authorize(token, scope=None):
        if token != 'Bearer test':
            raise HTTPException(401, detail={'code': 'authentication_required'})
        calls.append(scope)
    installed = install_jobs(app, store, authorize, lambda p: copy.deepcopy(status), slices)
    assert app.state.jobs is installed
    client = TestClient(app)
    assert client.post('/api/v1/jobs', json={'slice_id': 'slice'}).status_code == 401
    headers = {'Authorization': 'Bearer test'}
    response = client.post('/api/v1/jobs', headers=headers, json={'slice_id': 'slice', 'physical_printer_eligible': True})
    assert response.status_code == 422
    response = client.post('/api/v1/jobs', headers=headers, json={'slice_id': 'slice'})
    assert response.status_code == 201, response.text
    job = response.json()
    url = '/api/v1/jobs/' + job['id']
    assert client.get(url, headers=headers).json() == job
    assert client.get('/api/v1/jobs', headers=headers).json()['jobs'] == [job]
    job = client.put(url + '/mapping', headers=headers, json={'expected_revision': 0, 'mapping': [{'tool': 2, 'slot': 4}, {'tool': 7, 'slot': 1}]}).json()
    job = client.post(url + '/preflight', headers=headers, json={'expected_revision': job['revision']}).json()
    job = client.post(url + '/confirm', headers=headers, json={'expected_revision': job['revision'], 'acknowledged': True}).json()
    response = client.post(url + '/start', headers={**headers, 'Idempotency-Key': 'http-start'}, json={'expected_revision': job['revision']})
    assert response.status_code == 200, response.text
    assert response.json()['state'] == 'STARTED'
    assert response.json()['simulated'] is True
    caps = client.get('/api/v1/jobs/capabilities', headers=headers).json()
    assert caps['real_start'] is False
    assert caps['mock_start'] is True
    assert client.post(url + '/pause', headers=headers).json()['detail']['code'] == 'job_control_unsupported'
    assert set(calls) == {'projects:read', 'projects:write'}
