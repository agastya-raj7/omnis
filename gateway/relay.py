"""Fixed-destination Matrix relay. No queues, credentials on disk, or local ACKs."""
import argparse
import asyncio
import base64
import binascii
from dataclasses import dataclass
import http.client
import ipaddress
import json
import logging
from pathlib import Path
import re
import socket
import ssl

from fastapi import FastAPI, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

ACTIONS = frozenset(('login', 'poll', 'getconfig', 'updateconfig', 'getcmd', 'updatecmd', 'setevent'))
MAX_BODY = 8 * 1024 * 1024
MAX_REPLY = 1024 * 1024
LOG = logging.getLogger('omnis.gateway')


def private_ipv4(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')):
        raise ValueError('Use an RFC1918 private IPv4 address')
    return str(address)


def terminal_link_ipv4(value):
    """Allow private LAN or usable IPv4 link-local addresses on the terminal link."""
    address = ipaddress.IPv4Address(value)
    if ipaddress.IPv4Address('169.254.1.0') <= address <= ipaddress.IPv4Address('169.254.254.255'):
        return str(address)
    return private_ipv4(value)


@dataclass(frozen=True)
class Config:
    listen_ip: str
    device_ip: str
    server_ip: str = '192.168.0.195'
    server_name: str = 'omnis.parason.com'
    listen_port: int = 8090

    def __post_init__(self):
        for name in ('listen_ip', 'device_ip'):
            terminal_link_ipv4(getattr(self, name))
        # Link-local addresses must never be used as the remote VPN destination.
        private_ipv4(self.server_ip)
        if ipaddress.IPv4Address(self.listen_ip).is_link_local != ipaddress.IPv4Address(self.device_ip).is_link_local:
            raise ValueError('For APIPA, both laptop and terminal need link-local addresses on the same link')
        if not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?', self.server_name):
            raise ValueError('Invalid server certificate hostname')
        if type(self.listen_port) is not int or not 1024 <= self.listen_port <= 65535:
            raise ValueError('Listener port must be 1024–65535')
        if len({self.listen_ip, self.device_ip, self.server_ip}) != 3:
            raise ValueError('Laptop, terminal and Omnis must have distinct addresses')

    @classmethod
    def read(cls, path):
        return cls(**json.loads(Path(path).read_text(encoding='utf-8-sig')))


class PrivateHTTPS(http.client.HTTPSConnection):
    """Dial only the configured private IP; validate TLS for the configured name."""
    def __init__(self, config):
        super().__init__(config.server_name, port=443, timeout=10, context=ssl.create_default_context())
        self._create_connection = lambda address, timeout, source_address=None: socket.create_connection(
            (config.server_ip, 443), timeout, source_address)


class Upstream:
    def __init__(self, config):
        self.config = config

    def request(self, method, path, headers, body):
        connection = PrivateHTTPS(self.config)
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            if 300 <= response.status < 400:
                raise OSError('Upstream redirect rejected')
            length = response.getheader('Content-Length')
            if length is not None and (not length.isdigit() or int(length) > MAX_REPLY):
                raise OSError('Invalid upstream length')
            payload = response.read(MAX_REPLY + 1)
            if len(payload) > MAX_REPLY or (length is not None and len(payload) != int(length)):
                raise OSError('Incomplete or oversized upstream response')
            headers = {key: value for key, value in response.getheaders()
                       if key.lower() in ('content-type', 'www-authenticate', 'retry-after')}
            return response.status, headers, payload
        finally:
            connection.close()


def create_app(config, upstream=None):
    transport = upstream or Upstream(config)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    slots = asyncio.Semaphore(4)

    @app.api_route('/matrix/push/{action}', methods=['GET', 'POST'])
    async def relay(action: str, request: Request):
        # Trust the TCP peer only: uvicorn proxy headers are disabled at startup.
        if request.client.host != config.device_ip:
            return Response('Terminal address not allowed', status_code=403)
        if action not in ACTIONS or request.url.path != '/matrix/push/' + action:
            return Response(status_code=404)
        auth = request.headers.get('authorization', '')
        try:
            if not auth.startswith('Basic ') or len(auth) > 1024 or len(request.headers.getlist('authorization')) != 1:
                raise ValueError()
            user, password = base64.b64decode(auth[6:], validate=True).decode('utf-8').split(':', 1)
            if not user or not password:
                raise ValueError()
        except (ValueError, UnicodeError, binascii.Error):
            return Response(status_code=401, headers={'WWW-Authenticate': 'Basic realm="Omnis Matrix"'})
        query = request.scope.get('query_string', b'')
        if len(query) > 16384 or any(ch < 32 or ch > 126 for ch in query):
            return Response(status_code=413)
        length = request.headers.get('content-length')
        if length is not None and (not length.isdigit() or int(length) > MAX_BODY):
            return Response(status_code=413)
        if slots.locked():
            return Response(status_code=503, headers={'Retry-After': '5'})
        async with slots:
            body = bytearray()
            try:
                async with asyncio.timeout(15):
                    async for chunk in request.stream():
                        body.extend(chunk)
                        if len(body) > MAX_BODY:
                            return Response(status_code=413)
                if length is not None and len(body) != int(length):
                    return Response(status_code=400)
                path = '/matrix/push/' + action + ('?' + query.decode('ascii') if query else '')
                # Fixed header allowlist: never trust forwarded source/protocol or Host.
                headers = {'Authorization': auth, 'Content-Type': request.headers.get('content-type', 'application/octet-stream'),
                           'Host': config.server_name, 'Connection': 'close', 'Accept-Encoding': 'identity'}
                status, reply_headers, reply = await run_in_threadpool(transport.request, request.method, path, headers, bytes(body))
                LOG.info('action=%s upstream_status=%s', action, status)
                return Response(reply, status_code=status, headers=reply_headers)
            except (OSError, http.client.HTTPException, TimeoutError):
                # Do not retry commands or claim a commit after losing the response.
                LOG.warning('action=%s upstream_unavailable', action)
                return Response('Omnis unavailable; not acknowledged', status_code=503, headers={'Retry-After': '10'})

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default='gateway.json')
    parser.add_argument('--check', action='store_true', help='Check verified HTTPS to private Omnis; no device changes')
    args = parser.parse_args()
    try:
        config = Config.read(args.config)
    except (ValueError, TypeError, OSError):
        raise SystemExit('Invalid gateway.json: check private IP addresses and field names.') from None
    if args.check:
        try:
            status, _, raw = Upstream(config).request('GET', '/healthz', {'Host': config.server_name}, b'')
            if status != 200 or json.loads(raw).get('status') != 'ok':
                raise ValueError()
        except (OSError, ValueError, http.client.HTTPException):
            raise SystemExit('Omnis check failed. Connect Sophos VPN and verify access to the configured private IP on TCP 443.') from None
        print('Private Omnis HTTPS reachable; certificate verified. Device authentication remains to be tested.')
        return
    import uvicorn
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(message)s')
    print(f'Omnis gateway: {config.listen_ip}:{config.listen_port}; accepts terminal {config.device_ip}.')
    print('Keep this window open, the laptop awake and Sophos VPN connected. Ctrl+C stops the gateway.')
    uvicorn.run(create_app(config), host=config.listen_ip, port=config.listen_port, proxy_headers=False,
                access_log=False, server_header=False, limit_concurrency=16, timeout_keep_alive=5)


if __name__ == '__main__':
    main()
