"""Network trust policy for the Matrix device listener.

- OMNIS_LAN_NETWORKS: private CIDRs from which LAN-mode terminals are accepted
  (any address inside them, so DHCP changes do not lock terminals out).
- OMNIS_TRUSTED_PROXIES: the only peers whose X-Forwarded-For/Proto are honoured
  (the host nginx, which the container sees as the pinned compose bridge gateway).
- AuthThrottle: bounded in-process failed-authentication lockout (single uvicorn process).
"""
import ipaddress
import logging
import math
import threading
import time
from collections import OrderedDict

DEFAULT_LAN_NETWORKS = '192.168.0.0/21'
PRIVATE_BLOCKS = tuple(ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', 'fc00::/7'))
MAX_NETWORKS = 32
log = logging.getLogger('uvicorn.error')


def _entries(value, name):
    entries = [item.strip() for item in (value or '').split(',') if item.strip()]
    if len(entries) > MAX_NETWORKS:
        raise RuntimeError(f'{name}: at most {MAX_NETWORKS} entries are allowed')
    return entries


def parse_lan_networks(value=None):
    """Parse comma-separated CIDRs; each must lie inside an RFC 1918 / ULA private block."""
    value = DEFAULT_LAN_NETWORKS if value is None else value
    networks = []
    for entry in _entries(value, 'OMNIS_LAN_NETWORKS'):
        try:
            network = ipaddress.ip_network(entry, strict=True)
        except ValueError:
            raise RuntimeError(f'OMNIS_LAN_NETWORKS: {entry!r} is not a valid network address such as 192.168.0.0/21 '
                               '(host bits must be zero)') from None
        if not any(network.version == block.version and network.subnet_of(block) for block in PRIVATE_BLOCKS):
            raise RuntimeError(f'OMNIS_LAN_NETWORKS: {entry} is not inside a private range '
                               '(10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16 or fc00::/7)')
        networks.append(network)
    if not networks:
        raise RuntimeError('OMNIS_LAN_NETWORKS must list at least one private network')
    return tuple(networks)


def parse_trusted_proxies(value, lan_networks=()):
    """Specific private/loopback proxy addresses; must not overlap the terminal LAN networks."""
    proxies = []
    for entry in _entries(value, 'OMNIS_TRUSTED_PROXIES'):
        try:
            network = ipaddress.ip_network(entry, strict=True)
        except ValueError:
            raise RuntimeError(f'OMNIS_TRUSTED_PROXIES: {entry!r} is not a valid address or network') from None
        if network.prefixlen < (24 if network.version == 4 else 120):
            raise RuntimeError(f'OMNIS_TRUSTED_PROXIES: {entry} is too broad; list the proxy address itself')
        loopback = network.is_loopback
        if not (loopback or any(network.version == b.version and network.subnet_of(b) for b in PRIVATE_BLOCKS)):
            raise RuntimeError(f'OMNIS_TRUSTED_PROXIES: {entry} must be a private or loopback address')
        overlap = [lan for lan in lan_networks if lan.version == network.version and lan.overlaps(network)]
        if overlap:
            # Otherwise a terminal on the LAN could claim any client IP/scheme.
            raise RuntimeError(f'OMNIS_TRUSTED_PROXIES: {entry} overlaps terminal network {overlap[0]}')
        proxies.append(network)
    return tuple(proxies)


def load_policy(environ):
    lan = parse_lan_networks(environ.get('OMNIS_LAN_NETWORKS'))
    return lan, parse_trusted_proxies(environ.get('OMNIS_TRUSTED_PROXIES', ''), lan)


def in_networks(address, networks):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip.version == network.version and ip in network for network in networks)


class ProxyHeaders:
    """ASGI middleware: honour X-Forwarded-For/Proto only from trusted proxy peers.

    Untrusted peers (e.g. a terminal connecting directly to port 8090) keep their
    real socket address and scheme, and their X-Forwarded-* headers are removed.
    """

    def __init__(self, app, trusted):
        self.app = app
        self.trusted = trusted

    async def __call__(self, scope, receive, send):
        if scope['type'] in ('http', 'websocket'):
            client = scope.get('client')
            headers = [(k, v) for k, v in scope['headers'] if k not in (b'x-forwarded-for', b'x-forwarded-proto')]
            forwarded = {k: v for k, v in scope['headers'] if k in (b'x-forwarded-for', b'x-forwarded-proto')}
            scope = dict(scope)
            if client and self.trusted and in_networks(client[0], self.trusted):
                # nginx sets X-Forwarded-For to $remote_addr; take the right-most (proxy-appended) entry.
                candidate = forwarded.get(b'x-forwarded-for', b'').decode('latin-1').split(',')[-1].strip()
                try:
                    scope['client'] = (str(ipaddress.ip_address(candidate)), 0)
                except ValueError:
                    pass  # Missing/invalid: remain the proxy address, which is never inside a LAN network.
                proto = forwarded.get(b'x-forwarded-proto', b'').decode('latin-1').strip().lower()
                if proto in ('http', 'https'):
                    scope['scheme'] = proto if scope['type'] == 'http' else ('wss' if proto == 'https' else 'ws')
            scope['headers'] = headers
        await self.app(scope, receive, send)


REASONS = ('bad_credentials', 'wrong_network', 'not_https', 'identity_mismatch')


class AuthThrottle:
    """Bounded failed-authentication counters keyed by source IP and claimed identity.

    Each key holds (failures, window_start, locked_until). Memory is capped by
    `max_entries`; expired entries are purged first, then the least recently
    updated are evicted, so many distinct source IPs cannot exhaust memory.
    """

    def __init__(self, max_failures=10, ip_max_failures=30, window=600, cooldown=900,
                 max_entries=4096, audit_interval=300, clock=time.monotonic):
        self.max_failures, self.ip_max_failures = max_failures, ip_max_failures
        self.window, self.cooldown, self.max_entries = window, cooldown, max_entries
        self.audit_interval, self.clock = audit_interval, clock
        self.entries = OrderedDict()
        self.lock = threading.Lock()  # Called from the event loop and from threadpool workers.
        # device/serial -> source IP of the last successful authentication (bounded by real terminals).
        # A remote attacker hammering a known terminal ID must not lock that terminal out at its usual address.
        self.known_good = {}
        self.audits = {}  # device_id or '' (unknown) -> [last_audit, pending_attempts]; bounded by real devices + 1.

    @staticmethod
    def keys(ip='', device='', serial=''):
        keys = []
        if ip:
            # One IPv6 customer owns a whole /64, so rotating addresses inside it must not reset the count.
            try:
                parsed = ipaddress.ip_address(ip)
                if parsed.version == 6 and not parsed.ipv4_mapped:
                    ip = str(ipaddress.ip_network(f'{parsed}/64', strict=False).network_address) + '/64'
            except ValueError:
                pass
            keys.append(('ip', ip))
        if device:
            keys.append(('device', device[:128]))
        if serial:
            keys.append(('serial', serial[:32].upper()))
        return keys

    def retry_after(self, keys, source=''):
        """Seconds until all of `keys` are unlocked, or 0 if none is locked.

        Identity (device/serial) locks do not apply to the source address that
        last authenticated successfully as that identity; the per-IP lock always applies.
        """
        with self.lock:
            moment, wait = self.clock(), 0
            for key in keys:
                if key[0] != 'ip' and source and self.known_good.get(key) == source:
                    continue
                entry = self.entries.get(key)
                if entry and entry[2] > moment:
                    wait = max(wait, entry[2] - moment)
            return max(1, math.ceil(wait)) if wait else 0

    def _purge(self, moment):
        for key in [k for k, (_, start, locked) in self.entries.items() if locked <= moment and moment - start > self.window]:
            del self.entries[key]
        # Evict the least recently updated entries, but never one that is currently locked:
        # a flood of new addresses must not be able to flush active locks.
        for key in list(self.entries):
            if len(self.entries) < self.max_entries:
                break
            if self.entries[key][2] <= moment:
                del self.entries[key]
        while len(self.entries) >= self.max_entries:  # every entry locked: bounded memory still wins
            self.entries.popitem(last=False)

    def failure(self, keys):
        with self.lock:
            self._failure(keys)

    def _failure(self, keys):
        moment = self.clock()
        for key in keys:
            entry = self.entries.pop(key, None)
            if entry is None or (entry[2] <= moment and moment - entry[1] > self.window):
                entry = [0, moment, 0]
            entry[0] += 1
            limit = self.ip_max_failures if key[0] == 'ip' else self.max_failures
            if entry[0] >= limit and entry[2] <= moment:
                entry[2] = moment + self.cooldown
                log.warning('Matrix auth lockout key_type=%s failures=%s cooldown=%ss', key[0], entry[0], self.cooldown)
            if key not in self.entries and len(self.entries) >= self.max_entries:
                self._purge(moment)
            self.entries[key] = entry

    def success(self, device='', serial='', source=''):
        with self.lock:
            for key in self.keys(device=device, serial=serial):
                self.entries.pop(key, None)
                if source:
                    self.known_good[key] = source

    def audit_due(self, device_key):
        """Count an attempt; return the attempts to record if an audit row is due now, else 0."""
        with self.lock:
            moment = self.clock()
            state = self.audits.setdefault(device_key, [None, 0])
            state[1] += 1
            if state[0] is None or moment - state[0] >= self.audit_interval:
                attempts, state[0], state[1] = state[1], moment, 0
                return attempts
            return 0
