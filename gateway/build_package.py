"""Build the secret-free Windows/macOS ZIP from an explicit file allowlist."""
import hashlib
from pathlib import Path
import stat
import zipfile

ROOT = Path(__file__).resolve().parent.parent
WINDOWS = ('Install.cmd', 'Check.cmd', 'Start.cmd', 'Install.ps1', 'Check.ps1', 'Start.ps1',
           'Allow-Terminal.ps1', 'Stop-Access.ps1', 'requirements.txt', 'gateway.example.json')
MACOS = ('Install.command', 'Check.command', 'Start.command', 'macos-launch.sh')


def build(target=None):
    target = Path(target) if target is not None else ROOT / 'static/downloads/omnis-gateway.zip'
    target.parent.mkdir(parents=True, exist_ok=True)
    files = {name: ROOT / 'gateway/windows' / name for name in WINDOWS}
    files.update({name: ROOT / 'gateway/macos' / name for name in MACOS})
    files.update({'README.md': ROOT / 'gateway/README.md',
                  'Windows-Guide.md': ROOT / 'gateway/windows/README.md',
                  'macOS-Guide.md': ROOT / 'gateway/macos/README.md',
                  'gateway/__init__.py': ROOT / 'gateway/__init__.py',
                  'gateway/relay.py': ROOT / 'gateway/relay.py'})
    data = {name: path.read_bytes() for name, path in files.items()}
    for name in data:
        if name.endswith(('.cmd', '.ps1')):
            data[name] = data[name].replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
    data['SHA256SUMS.txt'] = ''.join(hashlib.sha256(payload).hexdigest() + '  ' + name + '\n'
                                   for name, payload in sorted(data.items())).encode()
    with zipfile.ZipFile(target, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in sorted(data.items()):
            info = zipfile.ZipInfo('OmnisGateway/' + name, date_time=(2026, 10, 28, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | (0o755 if name in MACOS else 0o644)) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, payload)
    return target


if __name__ == '__main__':
    path = build()
    print(f'Built {path.name}: {path.stat().st_size} bytes; SHA256 {hashlib.sha256(path.read_bytes()).hexdigest()}')
