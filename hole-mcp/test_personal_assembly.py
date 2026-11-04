"""Only temporary new directories, source files and archives; no activation."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from assemble_personal_release import assemble

ROOT = Path(__file__).resolve().parent
sha = lambda raw: hashlib.sha256(raw).hexdigest()


class AssemblyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='personal-assembly-', dir=ROOT); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.baseline = self.root / 'existing-reviewed-release'; self.baseline.mkdir()
        self.releases = self.root / 'releases'; self.releases.mkdir(); self.target = self.releases / 'new'
        self.base = {'hole_mcp/__main__.py': b'# existing main\n', 'hole_mcp/oauth_discovery_sources.json': b'{"old":true}\n',
                     'hole_mcp/oauth.py': b'# existing unchanged OAuth\n', 'node_reader.mjs': b'// current reader\n'}
        for name, raw in self.base.items():
            path = self.baseline / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(raw)
        self.files = {'personal_runtime_candidate/current-main-prepared.py': b'# reviewed prepared main\n',
                      'personal_runtime_candidate/current-runtime-pins-prepared.json': b'{"prepared":true}\n',
                      'personal_runtime_candidate/runtime.py': b'# additive personal runtime\n'}
        self.plan = {'schema': 'personal-task-minimal-release-overlay.v1', 'baseline_release': 'existing-reviewed-release',
                     'company_activation': False, 'production_or_chat_activation': False, 'new_oauth_scopes': [],
                     'activation_performed': False, 'new_service_account_credential_acl_network_or_registry_write': False,
                     'baseline_package_files': {name: sha(raw) for name, raw in self.base.items()},
                     'files': {name: {'sha256': sha(raw), 'bytes': len(raw)} for name, raw in self.files.items()},
                     'source_install_mapping': {'personal_runtime_candidate/current-main-prepared.py': 'hole_mcp/__main__.py',
                                                'personal_runtime_candidate/current-runtime-pins-prepared.json': 'hole_mcp/oauth_discovery_sources.json'}}

    def package(self, plan=None, extra=None):
        path = self.root / 'review.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            for name, raw in {**self.files, **(extra or {})}.items(): archive.writestr(name, raw)
            archive.writestr('PERSONAL-RELEASE-PLAN.json', json.dumps(plan or self.plan))
        return path, sha(path.read_bytes())

    def call(self, plan=None, **changes):
        path, fingerprint = self.package(plan)
        return assemble(path, fingerprint, self.baseline, changes.get('target', self.target), self.releases)

    def test_new_source_release_assembles_all_hashes_without_touching_current(self):
        result = self.call()
        self.assertFalse(result['activation_performed']); self.assertFalse(result['current_symlink_changed'])
        self.assertFalse(result['service_restarted']); self.assertFalse(result['configuration_credentials_grants_or_business_data_changed'])
        for name, raw in self.base.items(): self.assertEqual((self.baseline / name).read_bytes(), raw)
        self.assertEqual((self.target / 'hole_mcp/__main__.py').read_bytes(), self.files['personal_runtime_candidate/current-main-prepared.py'])
        self.assertEqual((self.target / 'node_reader.mjs').read_bytes(), self.base['node_reader.mjs'])
        self.assertTrue((self.target / 'ASSEMBLY-RECEIPT.json').is_file())

    def test_drift_and_unexpected_existing_edit_stop_before_target_creation(self):
        (self.baseline / 'hole_mcp/oauth.py').write_bytes(b'# existing user edit\n')
        with self.assertRaisesRegex(ValueError, 'differs'): self.call()
        self.assertFalse(self.target.exists())
        (self.baseline / 'hole_mcp/oauth.py').write_bytes(self.base['hole_mcp/oauth.py'])
        (self.baseline / 'user_addition.py').write_bytes(b'# preserve unknown user code\n')
        with self.assertRaisesRegex(ValueError, 'unexpected source'): self.call()
        self.assertFalse(self.target.exists())

    def test_wrong_archive_hash_or_private_extra_denied(self):
        path, fingerprint = self.package()
        with self.assertRaisesRegex(ValueError, 'Archive hash'): assemble(path, '0' * 64, self.baseline, self.target, self.releases)
        path, fingerprint = self.package(extra={'private/secret.key': b'fixture-only-do-not-copy'})
        with self.assertRaisesRegex(ValueError, 'Unexpected archive'): assemble(path, fingerprint, self.baseline, self.target, self.releases)
        self.assertFalse(self.target.exists())

    def test_existing_target_or_path_escape_denied(self):
        self.target.mkdir()
        with self.assertRaises(ValueError): self.call()
        with self.assertRaises(ValueError): self.call(target=self.root / 'escape')

    def test_activation_scope_expansion_or_native_mapping_denied(self):
        for field, value in [('company_activation', True), ('new_oauth_scopes', ['new.scope']), ('activation_performed', True)]:
            plan = deepcopy(self.plan); plan[field] = value
            with self.assertRaisesRegex(ValueError, 'personal-only'): self.call(plan)
        plan = deepcopy(self.plan)
        plan['source_install_mapping']['personal_runtime_candidate/runtime.py'] = '../native-app/overwrite.py'
        with self.assertRaisesRegex(ValueError, 'Only the reviewed main'): self.call(plan)
        self.assertFalse(self.target.exists())


if __name__ == '__main__': unittest.main()
