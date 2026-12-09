"""Distribution and launcher checks; these do not replace native macOS tests."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile
from gateway.build_package import build


class GatewayPackageTests(unittest.TestCase):
    def test_archive_integrity_permissions_manifest_and_repeatability(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=build(Path(tmp)/'gateway.zip')
            original=path.read_bytes()
            self.assertEqual(original,build(path).read_bytes())
            with zipfile.ZipFile(path) as archive:
                self.assertIsNone(archive.testzip())
                names=archive.namelist()
                self.assertEqual(len(names),20)
                self.assertNotIn('OmnisGateway/gateway.json',names)
                self.assertFalse(any('.venv' in n or '.env' in n or '..' in n for n in names))
                for launcher in ('Install.command','Check.command','Start.command','macos-launch.sh'):
                    self.assertTrue((archive.getinfo('OmnisGateway/'+launcher).external_attr >> 16) & 0o111)
                    self.assertNotIn(b'\r',archive.read('OmnisGateway/'+launcher))
                for launcher in ('Install.cmd','Check.cmd','Start.cmd'):
                    self.assertIn(b'\r\n',archive.read('OmnisGateway/'+launcher))
                for line in archive.read('OmnisGateway/SHA256SUMS.txt').decode().splitlines():
                    digest,name=line.split('  ',1)
                    self.assertEqual(digest,hashlib.sha256(archive.read('OmnisGateway/'+name)).hexdigest())
                self.assertEqual(json.loads(archive.read('OmnisGateway/gateway.example.json'))['server_name'],'omnis.parason.com')

    @unittest.skipUnless(shutil.which('bash'), 'Launcher contract checks require bash')
    def test_mac_launchers_in_space_path_preserve_config_and_propagate_errors(self):
        with tempfile.TemporaryDirectory(prefix='omnis package ') as tmp:
            root=Path(tmp)
            with zipfile.ZipFile(build(root/'test.zip')) as archive:archive.extractall(root)
            home=root/'OmnisGateway'
            fake=root/'mock tools';fake.mkdir()
            python=fake/'python3.14'
            python.write_text('''#!/bin/sh
if [ "$1" = "-c" ]; then exit 0; fi
if [ "$1" = "-m" ] && [ "$2" = "venv" ]; then
 mkdir -p .venv/bin
 cat > .venv/bin/python <<'END'
#!/bin/sh
printf '%s\\n' "$*" >> "$OMNIS_TEST_CALLS"
exit "${OMNIS_TEST_EXIT:-0}"
END
 chmod +x .venv/bin/python
 exit 0
fi
exit 9
''')
            python.chmod(0o755)
            calls=root/'calls.txt'
            env={**os.environ,'PATH':str(fake)+os.pathsep+os.environ['PATH'],'OMNIS_TEST_CALLS':str(calls)}
            def run(name, extra=None):
                return subprocess.run(['bash',str(home/name)],cwd=root,env={**env,**(extra or {})},capture_output=True,text=True,timeout=10)
            self.assertEqual(run('Check.command').returncode,1)
            self.assertEqual(run('Install.command',{'OMNIS_TEST_EXIT':'7'}).returncode,7)
            self.assertFalse((home/'gateway.json').exists())
            self.assertEqual(run('Install.command').returncode,0)
            self.assertTrue((home/'gateway.json').exists())
            config='{"existing_config":true}\n';(home/'gateway.json').write_text(config)
            self.assertEqual(run('Install.command').returncode,0)
            self.assertEqual((home/'gateway.json').read_text(),config)
            self.assertEqual(run('Check.command').returncode,0)
            self.assertEqual(run('Start.command').returncode,0)
            self.assertIn('-m gateway.relay --config gateway.json --check',calls.read_text())
            self.assertIn('-m gateway.relay --config gateway.json\n',calls.read_text())
            self.assertEqual(run('Check.command',{'OMNIS_TEST_EXIT':'8'}).returncode,8)
