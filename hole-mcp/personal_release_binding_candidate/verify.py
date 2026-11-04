"""Verify assembled synthetic releases and freeze source-only evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(value): return (json.dumps(value, indent=2) + '\n').encode('utf-8')


def frozen():
    result = {}
    for directory, manifest in [('task_bridge_candidate', 'file-manifest.json'),
                                ('task_bridge_transport_candidate', 'frozen-manifest.json'),
                                ('personal_runtime_candidate', 'file-manifest.json')]:
        raw = (ROOT / directory / manifest).read_bytes()
        content = json.loads(raw)
        pins = content['files'] if 'files' in content else content
        for name, expected in pins.items():
            path = ROOT / name if name.startswith(directory + '/') else ROOT / directory / name
            if sha(path.read_bytes()) != expected:
                raise RuntimeError('A frozen dependency changed: ' + directory + '/' + name)
        result[directory] = {'manifest_sha256': sha(raw), 'files': len(pins)}
    return result


def main():
    before = frozen(); started = time.monotonic()
    with (HERE / 'test-output.txt').open('w', encoding='utf-8') as output:
        suite = unittest.defaultTestLoader.loadTestsFromName('personal_release_binding_candidate.test_binding')
        result = unittest.TextTestRunner(stream=output, verbosity=2).run(suite)
    if frozen() != before:
        raise RuntimeError('A frozen dependency changed during verification')
    overlay = {'schema': 'personal-actual-package-source-overlay.v1', 'activation': False,
        'baseline_main_sha256': '17c0cb750a022eaa4d34c41316c20fee3ce6e9288046d2e5e3035dffc83e4dee',
        'prepared_main_sha256': sha((HERE / 'current-main-prepared.py').read_bytes()),
        'prepared_runtime_manifest_sha256': sha((HERE / 'current-runtime-pins-prepared.json').read_bytes()),
        'actual_package_pins_sha256': sha((HERE / 'native-package-pins.json').read_bytes()),
        'actual_runtime_pins_sha256': sha((HERE / 'reviewed-runtime-pins.json').read_bytes()),
        'source_install_mapping': {
            'personal_release_binding_candidate/current-main-prepared.py': 'hole_mcp/__main__.py',
            'personal_release_binding_candidate/current-runtime-pins-prepared.json': 'hole_mcp/oauth_discovery_sources.json'},
        'actual_package_files': 21, 'runtime_files': 58,
        'reference_package_paths_authorize_loaded_code': False,
        'frozen_dependencies': before, 'new_tools_or_scopes': [],
        'new_credentials_acls_network_or_live_config_changes': False,
        'current_host_verified': False, 'recipe': 'personal_release_binding_candidate/ASSEMBLY.md'}
    (HERE / 'source-overlay.json').write_bytes(dump(overlay))
    excluded = {'file-manifest.json', 'verification-result.json'}
    files = {p.name: sha(p.read_bytes()) for p in HERE.iterdir() if p.is_file() and p.name not in excluded}
    (HERE / 'file-manifest.json').write_bytes(dump(files))
    receipt = {'schema': 'personal-actual-package-verification.v1', 'at': datetime.now(timezone.utc).isoformat(),
        'platform': sys.platform, 'tests_run': result.testsRun,
        'passed': result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped),
        'failures': len(result.failures), 'errors': len(result.errors), 'skipped': [why for _, why in result.skipped],
        'success': result.wasSuccessful(), 'elapsed_seconds': round(time.monotonic() - started, 3),
        'evidence': ['actual assembled imported-package/module-path binding', 'tamper blocks before bearer use/forwarding',
            'actual prepared current main and native broker', 'personal four-tool visibility and old-grant challenge',
            'composed authorizer retained at mocked inherited-FD boundary'],
        'linux_kernel_sandbox_verified': False, 'listener_or_network_attempted': False, 'provider_calls': 0,
        'live_files_or_security_settings_changed': False, 'frozen_dependencies': before,
        'source_overlay_sha256': sha((HERE / 'source-overlay.json').read_bytes()),
        'file_manifest_sha256': sha((HERE / 'file-manifest.json').read_bytes()), 'deployed': False}
    (HERE / 'verification-result.json').write_bytes(dump(receipt))
    print(json.dumps(receipt))
    raise SystemExit(0 if result.wasSuccessful() else 1)


if __name__ == '__main__': main()
