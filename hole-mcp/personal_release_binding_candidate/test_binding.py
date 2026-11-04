"""Actual imported release fixtures in separate Python processes, no sockets."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / 'oauth_discovery_candidate/payload/hole_mcp'


class BindingTests(unittest.TestCase):
    def release(self):
        holder = tempfile.TemporaryDirectory(prefix='actual-package-', dir=HERE)
        self.addCleanup(holder.cleanup)
        release = Path(holder.name).resolve()
        pins = json.loads((HERE / 'reviewed-runtime-pins.json').read_bytes())
        for name, expected in pins.items():
            target = release / name; target.parent.mkdir(parents=True, exist_ok=True)
            if name.startswith('hole_mcp/'):
                leaf = name.split('/')[-1]
                source = (HERE / 'current-main-prepared.py' if leaf == '__main__.py' else
                          HERE / 'current-runtime-pins-prepared.json' if leaf == 'oauth_discovery_sources.json' else BASE / leaf)
            else: source = ROOT / name
            raw = source.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected, name)
            target.write_bytes(raw)
        # Config carries the exact pins, independently of this release copy.
        shutil.copyfile(HERE / 'reviewed-runtime-pins.json', release / 'personal_release_binding_candidate/reviewed-runtime-pins.json')
        ref = release / 'oauth_discovery_candidate/payload/hole_mcp'
        ref.mkdir(parents=True)
        for path in BASE.glob('*.py'):
            shutil.copyfile(path, ref / path.name)
        return release

    def run_mode(self, mode):
        release = self.release()
        reference = release / 'oauth_discovery_candidate/payload/hole_mcp/write_worker.py'
        before = hashlib.sha256(reference.read_bytes()).hexdigest()
        env = {k: v for k, v in os.environ.items() if k.upper() in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'LANG'}}
        result = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(HERE / 'fixture_runner.py'), str(release), str(ROOT), mode],
                                cwd=release, env=env, capture_output=True, text=True, timeout=45)
        self.assertEqual(result.returncode, 0, result.stderr[-7000:])
        self.assertTrue(json.loads(result.stdout)['success'])
        if mode != 'reference_drift': self.assertEqual(hashlib.sha256(reference.read_bytes()).hexdigest(), before)

    def test_actual_package_clean_and_real_worker_import(self): self.run_mode('clean')
    def test_reference_copy_is_not_the_checked_package(self): self.run_mode('reference_drift')
    def test_changed_actual_worker_rejected_with_untouched_reference(self): self.run_mode('tamper_startup')
    def test_changed_actual_manifest_rejected(self): self.run_mode('tamper_manifest')
    def test_changed_actual_main_rejected(self): self.run_mode('tamper_main')
    def test_imported_module_from_reference_rejected_with_clean_actual_files(self): self.run_mode('wrong_loaded_module')
    def test_changed_helper_rejected_before_existing_build(self): self.run_mode('tamper_before_build')
    def test_changed_actual_worker_rejected_before_legacy_bearer(self): self.run_mode('tamper_legacy_dispatch')
    def test_changed_actual_worker_rejected_before_bridge_bearer(self): self.run_mode('tamper_bridge_dispatch')
    def test_changed_additive_runtime_rejected_before_bearer(self): self.run_mode('tamper_addition_dispatch')
    def test_actual_current_main_preserves_personal_tools_and_old_grant_challenge(self): self.run_mode('main')
    def test_changed_actual_gateway_helper_rejected_before_bearer_forwarding(self): self.run_mode('main_tamper')
    def test_bound_launcher_retains_actual_composed_authorizer_on_inherited_fd(self): self.run_mode('launcher_component')

    def test_mapping_pins_actual_package_and_all_worker_helpers(self):
        pins = json.loads((HERE / 'reviewed-runtime-pins.json').read_bytes())
        self.assertFalse(any(name.startswith('oauth_discovery_candidate/') for name in pins))
        required = json.loads((HERE / 'required-runtime-files.json').read_bytes())
        self.assertEqual(set(required), set(pins))
        for leaf in ['write_worker.py', 'write_guard.py', 'task_origin.py', 'test_origin.py', 'atomic_metadata.py', 'acl_repair.py']:
            self.assertIn('hole_mcp/' + leaf, pins)
        manifest = json.loads((HERE / 'current-runtime-pins-prepared.json').read_bytes())
        from personal_release_binding_candidate.prepare import sha
        self.assertEqual(manifest['files']['__main__.py'], sha((HERE / 'current-main-prepared.py').read_bytes()))


if __name__ == '__main__': unittest.main()
