import re
from services.api.app import create_app


def test_all_openapi_path_parameters_declared():
    for path, operations in create_app().openapi()['paths'].items():
        expected = set(re.findall(r'\{(\w+)\}', path))
        for operation in operations.values():
            declared = {p['name'] for p in operation.get('parameters', []) if p['in'] == 'path' and p.get('required')}
            assert declared == expected, path
