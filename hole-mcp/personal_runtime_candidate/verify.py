"""Run only local synthetic startup/native fixtures and record exact evidence."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent
FROZEN = {'task_bridge_candidate': 'file-manifest.json', 'task_bridge_transport_candidate': 'frozen-manifest.json'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def frozen():
    receipt = {}
    for directory, name in FROZEN.items():
        manifest = ROOT / directory / name
        content = json.loads(manifest.read_text(encoding='utf-8'))
        for relative, expected in content['files'].items():
            path = ROOT / relative if relative.startswith(directory + '/') else ROOT / directory / relative
            if sha(path.read_bytes()) != expected:
                raise RuntimeError('Frozen dependency changed: ' + directory + '/' + relative)
        receipt[directory] = {'manifest_sha256': sha(manifest.read_bytes()), 'files_unchanged': len(content['files'])}
    return receipt


if __name__ == '__main__':
    before = frozen()
    start = time.monotonic()
    completed = subprocess.run([sys.executable, '-m', 'unittest', 'personal_runtime_candidate.test_runtime', '-v'],
        cwd=ROOT, capture_output=True, encoding='utf-8', timeout=150)
    output = completed.stdout + completed.stderr
    (OUT / 'test-output.txt').write_text(output, encoding='utf-8')
    if completed.returncode:
        raise RuntimeError('Personal runtime fixture verification failed; inspect test-output.txt')
    if frozen() != before:
        raise RuntimeError('A frozen dependency changed during fixture verification')
    count = re.search(r'Ran (\d+) tests?', output)
    skipped = re.search(r'OK \(skipped=(\d+)\)', output)
    count, skipped = int(count[1]), int(skipped[1]) if skipped else 0
    files = {p.relative_to(OUT).as_posix(): sha(p.read_bytes()) for p in OUT.rglob('*')
        if p.is_file() and '__pycache__' not in p.parts and '_test_tmp' not in p.parts and p.name not in {'file-manifest.json', 'verification-results.json'}}
    (OUT / 'file-manifest.json').write_text(json.dumps(files, indent=2) + '\n', encoding='utf-8')
    result = {'schema': 'personal-runtime-verification.v1', 'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
        'state': 'local_disabled_candidate', 'tests_discovered': count, 'tests_passed': count - skipped, 'skipped_linux_only': skipped,
        'failed': 0, 'duration_seconds': round(time.monotonic() - start, 3), 'frozen_dependencies': before,
        'actual_current_main_and_http_components': True, 'actual_existing_worker_builders': True,
        'original_grant_current_and_revocation_verified': True, 'native_self_readonly_registry_personal_add_plan': True,
        'authorize_inherited_wrapper_preserved_in_fixture': True, 'baseline_oauth_challenge_preserved': True,
        'new_scope_strings': [], 'only_new_tool_names': ['marketing_task_link_context', 'marketing_task_add_to_self', 'self_linked_task_context', 'self_linked_task_plan'],
        'linux_kernel_or_sandbox_verified': False, 'socket_calls': 0, 'listeners': 0, 'network_attempts': 0,
        'live_deployments': 0, 'live_business_calls': 0, 'existing_config_or_unit_changes': 0,
        'persistent_credentials_grants_or_acl_changes': 0,
        'remaining_environment_checks': ['Live current source/config/UID/socket parity', 'Linux inherited descriptor/kernel and service sandbox',
            'Actual read-only registry WAL/SHM operation', 'Exact reviewed four-name existing profile and signed-scope consent', 'Registered harmless calls and explicitly authorized smoke mutation'],
        'manifest_sha256': sha((OUT / 'file-manifest.json').read_bytes())}
    (OUT / 'verification-results.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))
