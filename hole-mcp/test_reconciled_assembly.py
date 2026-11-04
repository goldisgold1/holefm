"""Actual immutable archive/source assembly and startup guards, fully offline."""
from pathlib import Path
import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from assemble_reconciled_personal_release import assemble_reconciled

ROOT = Path(__file__).resolve().parent
CANDIDATE = ROOT / 'marketing_reconciled_release_candidate'
BASE = ROOT / 'output/mcp-personal-release-20261017/personal-task-overlay-041215.zip'


def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(value): return (json.dumps(value, indent=2) + '\n').encode()


class ReconciledAssembly(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory(prefix='rebase-assembly-', dir=ROOT)
        self.addCleanup(holder.cleanup); self.root = Path(holder.name)
        self.releases = self.root / 'releases'; self.releases.mkdir()
        self.native = self.root / 'native'; self.native.mkdir()
        self.dest = self.releases / 'new-reconciled'
        with zipfile.ZipFile(BASE) as package:
            self.plan = json.loads(package.read('PERSONAL-RELEASE-PLAN.json'))
            self.members = {name: package.read(name) for name in self.plan['files']}
        self.baseline = self.releases / self.plan['baseline_release']; self.baseline.mkdir()
        for name, expected in self.plan['baseline_package_files'].items():
            raw = (ROOT / 'oauth_discovery_candidate/payload' / name).read_bytes()
            self.assertEqual(sha(raw), expected)
            path = self.baseline / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
        self.review = json.loads((CANDIDATE / 'review.json').read_bytes())
        desired = json.loads((CANDIDATE / 'reviewed-marketing-pins.json').read_bytes())
        before = dict(desired)
        for name in self.review['files']: before['core/' + name] = self.review['files'][name]['server_sha256']
        for name, expected in before.items():
            source = (ROOT / 'server-snapshot-20261017T051259Z/server/home/admin/reels-expert' / name
                      if name[5:] in self.review['files'] else CANDIDATE / 'native' / name)
            raw = source.read_bytes(); self.assertEqual(sha(raw), expected)
            path = self.native / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
        self.extras = {
            'reconciliation/review.json': dump(self.review),
            'reconciliation/reviewed-marketing-pins.json': dump(desired),
            'reconciliation/native-source-preconditions.json': dump({'schema': 'native-marketing-reconciliation-preconditions.v1',
                'server_root': '/home/admin/reels-expert', 'files': before}),
            'reconciliation/verification.json': dump({'synthetic_assembler_fixture_only': True}),
            'reconciliation/README.md': b'Synthetic source-assembly fixture; no activation.\n',
            **{'reconciliation/payload/core/' + name: (CANDIDATE / 'payload/marketing/core' / name).read_bytes()
               for name in self.review['files']}}
        self.members.update(self.extras)
        self.plan.update(schema='personal-task-reconciled-release-overlay.v2',
            reconciliation_files=sorted(self.extras), native_source_write_performed=False,
            native_source_preconditions_file='reconciliation/native-source-preconditions.json',
            marketing_pinfile='reconciliation/reviewed-marketing-pins.json')

    def package(self, *, plan=None, members=None):
        rows = members or self.members; plan = copy.deepcopy(plan or self.plan)
        plan['files'] = {name: {'sha256': sha(raw), 'bytes': len(raw)} for name, raw in rows.items()}
        path = self.root / ('fixture-' + str(len(list(self.root.glob('fixture-*.zip')))) + '.zip')
        with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED) as package:
            for name, raw in rows.items(): package.writestr(name, raw)
            package.writestr('PERSONAL-RELEASE-PLAN.json', dump(plan))
        return path, sha(path.read_bytes())

    def call(self, **options):
        path, fingerprint = self.package(**options)
        return assemble_reconciled(path, fingerprint, self.baseline, self.dest, self.releases, self.native)

    def test_actual_source_assembly_21_loaded_package_58_runtime_pins_and_no_native_write(self):
        before = {p.relative_to(self.native).as_posix(): sha(p.read_bytes()) for p in self.native.rglob('*.py')}
        result = self.call()
        self.assertEqual(result['native_preconditions_checked'], 107)
        self.assertFalse(result['native_source_write_performed'])
        self.assertEqual(before, {p.relative_to(self.native).as_posix(): sha(p.read_bytes()) for p in self.native.rglob('*.py')})
        pins = json.loads((self.dest / 'personal_release_binding_candidate/reviewed-runtime-pins.json').read_bytes())
        self.assertEqual(len(pins), 58)
        for name, expected in pins.items(): self.assertEqual(sha((self.dest / name).read_bytes()), expected, name)
        native = json.loads((self.dest / 'personal_release_binding_candidate/native-package-pins.json').read_bytes())['files']
        self.assertEqual(len(native), 21)
        for name, expected in native.items(): self.assertEqual(sha((self.dest / 'hole_mcp' / name).read_bytes()), expected, name)
        environment = {key: value for key, value in os.environ.items() if key.upper() in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LANG'}}
        for mode in ('clean', 'tamper_startup'):
            completed = subprocess.run([sys.executable, '-B', '-X', 'utf8',
                str(ROOT / 'personal_release_binding_candidate/fixture_runner.py'), str(self.dest), str(ROOT), mode],
                cwd=self.dest, env=environment, capture_output=True, text=True, timeout=45)
            self.assertEqual(completed.returncode, 0, completed.stderr[-4000:])
            self.assertTrue(json.loads(completed.stdout)['success'])

    def test_native_drift_stops_before_creating_release(self):
        path = self.native / 'core/business_view.py'; path.write_bytes(path.read_bytes() + b'\n# current human edit\n')
        with self.assertRaisesRegex(ValueError, 'native source drift'): self.call()
        self.assertFalse(self.dest.exists())

    def test_existing_connector_drift_stops_without_overwrite(self):
        path = self.baseline / 'hole_mcp/oauth.py'; path.write_bytes(path.read_bytes() + b'\n# preserve current edit\n')
        with self.assertRaisesRegex(ValueError, 'differs'): self.call()
        self.assertFalse(self.dest.exists())

    def test_new_grants_company_or_native_payload_tamper_are_denied(self):
        changed = copy.deepcopy(self.plan); changed['new_oauth_scopes'] = ['unreviewed.scope']
        with self.assertRaisesRegex(ValueError, 'personal-only'): self.call(plan=changed)
        rows = dict(self.members); rows['reconciliation/payload/core/goals.py'] += b'\n# unreviewed change\n'
        with self.assertRaisesRegex(ValueError, 'semantic review'): self.call(members=rows)
        self.assertFalse(self.dest.exists())

    def test_bad_outer_fingerprint_and_extra_reconciliation_member_denied(self):
        path, _ = self.package()
        with self.assertRaisesRegex(ValueError, 'archive hash'):
            assemble_reconciled(path, '0' * 64, self.baseline, self.dest, self.releases, self.native)
        changed = copy.deepcopy(self.plan); changed['reconciliation_files'].append('reconciliation/other.py')
        with self.assertRaisesRegex(ValueError, 'Closed reviewed'): self.call(plan=changed)
        self.assertFalse(self.dest.exists())


if __name__ == '__main__': unittest.main(verbosity=2)
