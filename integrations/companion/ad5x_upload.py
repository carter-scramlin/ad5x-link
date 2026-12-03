"""Explicit-export companion; this module never contacts the printer."""
import ipaddress
from urllib.parse import urlsplit


def validate_server(value: str) -> str:
    url = urlsplit(value)
    if url.scheme not in {'http', 'https'} or not url.hostname:
        raise ValueError('Use an HTTP LAN address or a trusted HTTPS app origin.')
    if url.username or url.password or url.query or url.fragment or url.path not in {'', '/'}:
        raise ValueError('Server must be an origin without credentials, paths or queries.')
    if url.scheme == 'http':
        try:
            address = ipaddress.ip_address(url.hostname)
        except ValueError:
            if url.hostname != 'localhost':
                raise ValueError('HTTP requires an explicit private LAN IP or localhost.') from None
        else:
            if not (address.is_private or address.is_loopback) or address.is_unspecified or address.is_multicast or address.is_link_local:
                raise ValueError('HTTP is limited to private LAN or loopback addresses.')
    _ = url.port
    return value.rstrip('/')


def upload(server, token, artifact, *, client=None):
    """Upload an explicitly exported artifact into the app library only."""
    from pathlib import Path
    import httpx

    server = validate_server(server)
    artifact = Path(artifact)
    if not token or any(c in token for c in '\r\n'):
        raise ValueError('Provide a scoped app token through AD5X_TOKEN.')
    if not artifact.is_file() or not 0 < artifact.stat().st_size <= 100 * 1024 * 1024:
        raise ValueError('Choose a nonempty exported artifact of at most 100 MiB.')
    if client is None:
        with httpx.Client(timeout=120, follow_redirects=False, trust_env=False) as owned:
            return upload(server, token, artifact, client=owned)
    with artifact.open('rb') as stream:
        response = client.post(
            server + '/api/v1/projects',
            headers={'Authorization': 'Bearer ' + token},
            files={'file': (artifact.name, stream, 'application/octet-stream')},
            follow_redirects=False,
        )
    if response.status_code not in {200, 201}:
        raise ValueError(f'App upload failed (HTTP {response.status_code}); no print was requested.')
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get('id'), str):
        raise ValueError('App returned an invalid project response; no print was requested.')
    return payload


def main():
    import argparse
    import os
    import sys
    import httpx

    parser = argparse.ArgumentParser(description='Upload an exported plate to AD5X Link; never starts a print.')
    parser.add_argument('--server', required=True, help='LAN HTTP or trusted private HTTPS app origin')
    parser.add_argument('artifact', help='Explicitly exported STL, project 3MF, sliced 3MF or G-code')
    args = parser.parse_args()
    try:
        result = upload(args.server, os.environ.get('AD5X_TOKEN', ''), args.artifact)
    except (ValueError, OSError, httpx.HTTPError):
        print('Upload failed. Check the app origin, scoped token, file and connectivity. No print was requested.', file=sys.stderr)
        return 1
    print('Stored project ' + result['id'] + '. Open the app Library. No print was requested.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
