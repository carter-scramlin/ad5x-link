"""Store and read back an intent for the last HTTP slice; NEVER confirms or starts."""
import json
from pathlib import Path
import httpx

root = Path(__file__).resolve().parents[2]
settings = dict(line.split('=', 1) for line in (root / 'runtime/dev.env').read_text().splitlines())
evidence = json.loads((root / 'runtime/main-app-slice-evidence.json').read_text())
with httpx.Client(base_url='http://127.0.0.1:18393', headers={'Authorization': 'Bearer ' + settings['AD5X_ADMIN_TOKEN']}, trust_env=False, timeout=15) as client:
    response = client.get('/api/v1/jobs/capabilities')
    response.raise_for_status()
    assert response.json()['real_start'] is False and response.json()['real_upload'] is False
    preview = client.get('/api/v1/slices/' + evidence['slice_id'] + '/preview')
    preview.raise_for_status()
    tools = sorted({segment['tool'] for segment in preview.json()['segments']})
    response = client.post('/api/v1/jobs', json={'slice_id': evidence['slice_id'], 'requested_tools': tools})
    response.raise_for_status()
    job = response.json()
    assert job['state'] == 'DRAFT' and job['physical_printer_eligible'] is False
    saved = client.get('/api/v1/jobs/' + job['id'])
    saved.raise_for_status()
    assert saved.json() == job
    result = {'job_id': job['id'], 'state': job['state'], 'tools_source': job['tools_source'], 'physical_printer_eligible': False, 'confirm_requests': 0, 'start_requests': 0}
    (root / 'runtime/main-app-job-evidence.json').write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))
