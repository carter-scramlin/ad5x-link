"""GET-only Moonraker adapter based on observed AD5X/ZMod responses."""
import hashlib
import copy
import json
import re
from urllib.parse import urlsplit
import httpx
from services.api.models import PrinterStatus


def live_status(url, capabilities, transport=None):
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('', '/'):
        raise ValueError('AD5X_PRINTER_URL must be a credential-free HTTP origin')
    empty = {'mode': 'live', 'connected': False, 'state': 'offline',
             'temperatures': {k: {'actual': None, 'target': None} for k in ['extruder', 'bed']},
             'progress': None, 'current_layer': None, 'filename': None,
             'slots': [{'slot': i, 'lane_id': None, 'material': None, 'color': None, 'present': None, 'active': None} for i in range(1, 5)],
             'capabilities': capabilities}
    offline = copy.deepcopy(empty)
    try:
        with httpx.Client(base_url=url, timeout=4, follow_redirects=False, transport=transport, trust_env=False) as client:
            def get(path):
                with client.stream('GET', path) as response:
                    response.raise_for_status()
                    body = bytearray()
                    for chunk in response.iter_bytes(chunk_size=16384):
                        if len(body) + len(chunk) > 1024 * 1024:
                            raise ValueError('response too large')
                        body.extend(chunk)
                    return json.loads(body)['result']
            info = get('/printer/info')
            raw = get('/printer/objects/query?print_stats&virtual_sdcard&extruder&heater_bed&zmod_color')['status']
            try:
                lanes = get('/server/database/item?namespace=lane_data').get('value', {})
            except (httpx.HTTPError, ValueError, KeyError):
                lanes = {}
        stats = raw.get('print_stats', {})
        empty['state'] = stats.get('state', info.get('state', 'unknown'))
        empty['filename'] = stats.get('filename') or None
        empty['current_layer'] = stats.get('info', {}).get('current_layer')
        empty['progress'] = raw.get('virtual_sdcard', {}).get('progress')
        for key, source in [('extruder', 'extruder'), ('bed', 'heater_bed')]:
            empty['temperatures'][key] = {'actual': raw.get(source, {}).get('temperature'), 'target': raw.get(source, {}).get('target')}
        for source in raw.get('zmod_color', {}).get('slots', []):
            identifier = str(source.get('ID'))
            if identifier not in ('1', '2', '3', '4'):
                continue
            target = empty['slots'][int(identifier) - 1]
            color = source.get('HEX', '')
            target.update(material=source.get('Material') or None,
                          color='#' + color if re.fullmatch(r'[0-9a-fA-F]{6}', color) else None,
                          present=source.get('hasFilament') if isinstance(source.get('hasFilament'), bool) else None)
            # Observed lane1.lane='0' ↔ physical ID='1'; require both identifiers, never position.
            lane_id = 'lane' + identifier
            if isinstance(lanes.get(lane_id), dict) and str(lanes[lane_id].get('lane')) == str(int(identifier) - 1):
                target['lane_id'] = lane_id
        empty['connected'] = True
        empty['revision'] = ''
        PrinterStatus.model_validate(empty)
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        empty = offline
    empty['revision'] = hashlib.sha256(json.dumps(empty['slots'], sort_keys=True).encode()).hexdigest()[:16]
    return empty
