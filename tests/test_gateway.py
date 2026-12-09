import base64
import http.client
import importlib.util
import unittest
from unittest.mock import patch, MagicMock

available = all(importlib.util.find_spec(m) for m in ('fastapi', 'httpx'))


@unittest.skipUnless(available, 'Gateway HTTP tests require FastAPI/httpx')
class GatewayTests(unittest.TestCase):
    def setUp(self):
        from gateway.relay import Config, create_app
        from fastapi.testclient import TestClient
        self.config = Config('192.168.50.1', '192.168.50.2')
        self.transport = MagicMock()
        self.transport.request.return_value = (200, {'content-type': 'application/xml'}, b'<status>1</status>')
        self.app = create_app(self.config, self.transport)
        self.client = TestClient(self.app, client=(self.config.device_ip, 1234))
        self.auth = {'Authorization': 'Basic ' + base64.b64encode(b'terminal:example-test-password').decode()}

    def test_preserves_exact_payload_query_and_server_reply(self):
        for method in ('get', 'post'):
            response = self.client.request(method, '/matrix/push/setevent?seq-no=7&field-5=A%2BB', headers=self.auth,
                                           content=b'device-type=8&serial-no=AABBCCDDEEFF')
            self.assertEqual(response.content, b'<status>1</status>')
            args = self.transport.request.call_args.args
            self.assertEqual(args[0], method.upper())
            self.assertEqual(args[1], '/matrix/push/setevent?seq-no=7&field-5=A%2BB')
            self.assertEqual(args[3], b'device-type=8&serial-no=AABBCCDDEEFF')
        self.assertEqual(self.transport.request.call_count, 2)
        self.transport.request.return_value = (200, {'content-type':'application/xml'}, b'<status>0</status>')
        self.assertEqual(self.client.post('/matrix/push/setevent',headers=self.auth).content, b'<status>0</status>')

    def test_no_local_success_or_automatic_retry_on_upstream_failure(self):
        for error in (OSError(), TimeoutError(), http.client.IncompleteRead(b'partial')):
            self.transport.request.reset_mock()
            self.transport.request.side_effect = error
            response = self.client.post('/matrix/push/updatecmd', headers=self.auth, content=b'<api/>')
            self.assertEqual(response.status_code, 503)
            self.assertNotIn(b'<status>1', response.content)
            self.assertEqual(self.transport.request.call_count, 1)

    def test_preserves_auth_challenge_and_offline_response(self):
        for status, headers in ((401, {'www-authenticate':'Basic realm="Omnis Matrix"'}), (503, {'retry-after':'30'})):
            self.transport.request.return_value = (status, headers, b'upstream reply')
            response = self.client.get('/matrix/push/login', headers=self.auth)
            self.assertEqual(response.status_code, status)
            for key, value in headers.items(): self.assertEqual(response.headers[key], value)

    def test_rejects_other_peers_even_with_spoofed_forwarding_headers(self):
        from fastapi.testclient import TestClient
        other = TestClient(self.app, client=('192.168.50.99', 1234))
        self.assertEqual(other.get('/matrix/push/poll', headers={**self.auth, 'X-Forwarded-For':self.config.device_ip}).status_code, 403)
        self.transport.request.assert_not_called()

    def test_rejects_admin_paths_and_invalid_auth(self):
        for path in ('/api/employees','/matrix/push/unknown','/healthz','/docs'):
            self.assertEqual(self.client.get(path,headers=self.auth).status_code,404)
        for auth in ('', 'Bearer admin-secret', 'Basic !invalid!', 'Basic dGVzdA=='):
            self.assertEqual(self.client.get('/matrix/push/login',headers={'Authorization':auth}).status_code,401)
        self.transport.request.assert_not_called()

    def test_strips_incoming_host_and_proxy_headers(self):
        self.client.get('/matrix/push/poll',headers={**self.auth,'Host':'attacker.test','X-Forwarded-For':'1.2.3.4','X-Forwarded-Proto':'https','Cookie':'secret','Proxy-Authorization':'secret'})
        headers=self.transport.request.call_args.args[2]
        self.assertEqual(headers['Host'],'omnis.parason.com')
        self.assertEqual(set(headers),{'Authorization','Content-Type','Host','Connection','Accept-Encoding'})

    def test_rejects_oversized_payload_and_query(self):
        self.assertEqual(self.client.post('/matrix/push/setevent',headers={**self.auth,'Content-Length':str(9*1024*1024)}).status_code,413)
        self.assertEqual(self.client.get('/matrix/push/poll?'+'a'*16385,headers=self.auth).status_code,413)
        self.transport.request.assert_not_called()

    def test_private_destination_and_tls_name_are_independent(self):
        from gateway.relay import PrivateHTTPS
        with patch('gateway.relay.socket.create_connection') as dial, patch('gateway.relay.ssl.create_default_context') as context:
            connection = PrivateHTTPS(self.config)
            connection.connect()
            self.assertEqual(dial.call_args.args[0],('192.168.0.195',443))
            self.assertEqual(context.return_value.wrap_socket.call_args.kwargs['server_hostname'],'omnis.parason.com')
            connection.close()

    def test_rejects_redirect_and_incomplete_upstream_reply(self):
        from gateway.relay import Upstream
        with patch('gateway.relay.PrivateHTTPS') as connection:
            response=connection.return_value.getresponse.return_value
            response.status=302
            with self.assertRaises(OSError):Upstream(self.config).request('GET','/matrix/push/login',{},b'')
            response.status=200;response.getheader.return_value='20';response.read.return_value=b'partial'
            with self.assertRaises(OSError):Upstream(self.config).request('GET','/matrix/push/login',{},b'')
            self.assertEqual(connection.return_value.close.call_count,2)

    def test_config_rejects_public_wildcard_and_overlapping_endpoints(self):
        from gateway.relay import Config
        for bad in ('0.0.0.0','127.0.0.1','8.8.8.8','169.254.1.2','::1'):
            with self.assertRaises(ValueError):Config(bad,'192.168.50.2')
            with self.assertRaises(ValueError):Config('192.168.50.1','192.168.50.2',server_ip=bad)
        with self.assertRaises(ValueError):Config('192.168.50.1','192.168.50.1')

    def test_apipa_terminal_link_keeps_upstream_private_and_peer_restricted(self):
        from fastapi.testclient import TestClient
        from gateway.relay import Config, create_app
        config=Config('169.254.25.10','169.254.25.20')
        app=create_app(config,self.transport)
        with TestClient(app,client=(config.device_ip,1234)) as terminal:
            response=terminal.post('/matrix/push/poll',headers=self.auth,content=b'device-type=8')
            self.assertEqual(response.status_code,200)
        self.assertEqual(self.transport.request.call_args.args[2]['Host'],'omnis.parason.com')
        with TestClient(app,client=('169.254.25.99',1234)) as other:
            self.assertEqual(other.get('/matrix/push/poll',headers=self.auth).status_code,403)
        self.assertEqual(self.transport.request.call_count,1)
        with self.assertRaises(ValueError):Config(config.listen_ip,config.device_ip,server_ip='169.254.25.30')

    def test_apipa_reserved_ranges_mixed_link_and_duplicate_addresses_rejected(self):
        from gateway.relay import Config
        for bad in ('169.254.0.5','169.254.255.5'):
            with self.assertRaises(ValueError):Config(bad,'169.254.25.20')
            with self.assertRaises(ValueError):Config('169.254.25.10',bad)
        with self.assertRaises(ValueError):Config('169.254.25.10','192.168.5.80')
        with self.assertRaises(ValueError):Config('192.168.50.1','169.254.25.20')
        with self.assertRaises(ValueError):Config('169.254.25.10','169.254.25.10')
        Config('169.254.1.0','169.254.254.255')
