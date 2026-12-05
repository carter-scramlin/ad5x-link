"""Regression for Docker's dynamically assigned host port after restart."""
import io
import json
from email.message import Message
import unittest
import urllib.error
from unittest.mock import patch
from tests.integration import container_smoke


class ContainerHarnessTests(unittest.TestCase):
    def test_restart_uses_observed_current_port_not_original_dynamic_binding(self):
        restarted = False
        ports_observed = []

        def docker(*args):
            nonlocal restarted
            if args[0] == 'restart':
                restarted = True
                return 'restarted'
            if args[0] == 'inspect':
                if args[2] == '{{.Config.User}}':
                    return '10001:10001'
                port = '42000' if restarted else '41000'
                ports_observed.append(port)
                return json.dumps({'8080/tcp': [{'HostIp': '127.0.0.1', 'HostPort': port}]})
            return 'ci-resource'

        def urlopen(request, timeout):
            wanted = '42000' if restarted else '41000'
            if ':' + wanted + '/' not in request.full_url:
                raise urllib.error.URLError('Old dynamic binding is no longer listening')
            if request.full_url.endswith('/api/v1/projects'):
                if not request.has_header('Authorization'):
                    raise urllib.error.HTTPError(request.full_url, 401, 'Unauthorized', Message(), None)
                return io.BytesIO(b'{"projects":[]}')
            return io.BytesIO(b'<html></html>')

        with patch.object(container_smoke, 'docker', side_effect=docker), \
             patch.object(container_smoke.subprocess, 'check_call'), \
             patch.object(container_smoke.subprocess, 'run'), \
             patch.object(container_smoke.urllib.request, 'urlopen', side_effect=urlopen), \
             patch.object(container_smoke.time, 'sleep'):
            container_smoke.main('local-ci-image')
        self.assertEqual(ports_observed, ['41000', '42000'])
