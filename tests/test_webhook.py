"""Flask webhook tests. No live secrets, diagnostics or database writes."""
import importlib
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'webhook-receiver'))

# Fail visibly if Flask is missing, rather than silently skipping this suite.
import flask

FAKE_TOKEN = b'LAB_FAKE_WEBHOOK_TOKEN'
# app reads its credential at import. Replace that read only for the import.
with patch.object(Path, 'read_bytes', return_value=FAKE_TOKEN):
    app = importlib.import_module('app')


def alert():
    return {'status': 'firing', 'labels': {'alertname': 'NodeExporterDown',
            'severity': 'critical', 'instance': '172.17.0.1:9100'},
            'annotations': {'summary': 'TEST - Webhook validation'}}


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        self.headers = {'Authorization': 'Bearer ' + FAKE_TOKEN.decode()}
        # Also override the module token if the app was imported previously.
        token = patch.object(app, 'WEBHOOK_TOKEN', FAKE_TOKEN)
        token.start()
        self.addCleanup(token.stop)
        for name in ('save_incident', 'diagnose_node_exporter', 'diagnose_cpu',
                     'diagnose_memory', 'diagnose_disk'):
            patcher = patch.object(app, name, return_value={'health': 'down'})
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def reject(self, payload, expected=400, headers=None, raw=False):
        auth = self.headers if headers is None else headers
        kwargs = {'data': payload, 'content_type': 'application/json'} if raw else {'json': payload}
        response = self.client.post('/webhook', headers=auth, **kwargs)
        self.assertEqual(response.status_code, expected)
        for name in ('save_incident', 'diagnose_node_exporter', 'diagnose_cpu',
                     'diagnose_memory', 'diagnose_disk'):
            getattr(self, name).assert_not_called()

    def test_missing_auth(self): self.reject({'alerts': [alert()]}, 401, {})
    def test_invalid_auth(self): self.reject({'alerts': [alert()]}, 401, {'Authorization': 'Bearer invalid'})
    def test_invalid_list(self): self.reject({'alerts': 'invalid'})
    def test_empty_batch(self): self.reject({'alerts': []})
    def test_excessive_count(self): self.reject({'alerts': [alert()] * 21})
    def test_unknown_alert(self):
        a = alert(); a['labels']['alertname'] = 'UnknownAlert'; self.reject({'alerts': [a]})
    def test_invalid_severity(self):
        a = alert(); a['labels']['severity'] = 'warning'; self.reject({'alerts': [a]})
    def test_unauthorized_instance(self):
        a = alert(); a['labels']['instance'] = '10.0.0.99:9100'; self.reject({'alerts': [a]})
    def test_invalid_status(self):
        a = alert(); a['status'] = 'invalid'; self.reject({'alerts': [a]})
    def test_oversized_summary(self):
        a = alert(); a['annotations']['summary'] = 'A' * 513; self.reject({'alerts': [a]})
    def test_mixed_batch(self): self.reject({'alerts': [alert(), 'invalid']})
    def test_oversized_request(self): self.reject(b'A' * 70000, 413, raw=True)
    def test_legitimate_alert(self):
        response = self.client.post('/webhook', headers=self.headers, json={'alerts': [alert()]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['alerts_processed'], 1)
        self.save_incident.assert_called_once()
        self.diagnose_node_exporter.assert_called_once_with('172.17.0.1:9100')


if __name__ == '__main__':
    unittest.main()
