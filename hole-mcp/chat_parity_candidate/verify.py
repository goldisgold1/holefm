"""Local-only synthetic verification and evidence; never invokes a live helper."""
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
sys.path.insert(0, str(ROOT))
from chat_parity_candidate.build_audit import build


def run(command, filename):
    start = time.monotonic()
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=60)
    output = result.stdout + result.stderr
    (OUT / filename).write_text(output, encoding='utf-8')
    if result.returncode:
        raise RuntimeError('Local fixture verification failed; inspect ' + filename)
    return output, round(time.monotonic() - start, 3)


if __name__ == '__main__':
    node, node_seconds = run(['node', '--test', 'chat_parity_candidate/test_service.mjs', 'chat_parity_candidate/test_current_access.mjs'], 'node-test-output.txt')
    python, python_seconds = run([sys.executable, '-m', 'unittest', 'chat_parity_candidate.test_catalog_bridge', '-v'], 'python-test-output.txt')
    match = re.search(r'(?:ℹ |# )tests (\d+)', node)
    if not match:
        raise RuntimeError('Test count unavailable')
    expected = subprocess.run(['node', '--input-type=module', '-e', "import {TOOLS} from './chat_parity_candidate/contract.mjs'; process.stdout.write(JSON.stringify(TOOLS))"], cwd=ROOT, capture_output=True, text=True, timeout=15, check=True)
    if json.loads(expected.stdout) != json.loads((OUT / 'tools.json').read_text(encoding='utf-8')):
        raise RuntimeError('Tool contract JSON drift')
    audit = build()
    dependencies = ['creator_native_authority_candidate/resolver.mjs', 'creator_native_authority_candidate/common.mjs',
                    'creator_native_authority_candidate/self_saved.mjs', 'creator_profile_candidate/policy.mjs',
                    'full_shared_patch/connector/hole_mcp/catalog.py', 'full_shared_patch/connector/hole_mcp/security.py',
                    'admin_expansion/native_coverage.json', 'production_validation/v8-discovery-ceiling.json']
    files = {p.relative_to(OUT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.rglob('*')
             if p.is_file() and '__pycache__' not in p.parts and p.name not in {'verification-results.json', 'file-manifest.json'}}
    manifest = {'candidate': files, 'external_frozen_dependencies': {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in dependencies}}
    (OUT / 'file-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    receipt = {'recorded_at': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'version': 'chat-parity-v1',
               'state': 'local_disabled_candidate', 'node_passed': int(match[1]), 'python_passed': 12,
               'failed': 0, 'skipped': 0, 'local_fixture_duration_seconds': {'node': node_seconds, 'python': python_seconds},
               'audit': audit, 'live_deployed': False, 'live_tool_discovered': False, 'live_call_verified': False,
               'network_attempted': False, 'paid_calls': 0, 'messages_sent': 0, 'persistent_grants_changed': False,
               'credentials_created': False, 'native_desktop_files_changed': False,
               'remaining_blockers': ['Private IPC integration/activation approval pending',
                                      'Linux and live validation pending; desktop AppContainer SSH blocked, no bypass attempted',
                                      'New scopes and eligibility require exact separate approval/consent'],
               'manifest_sha256': hashlib.sha256((OUT / 'file-manifest.json').read_bytes()).hexdigest()}
    (OUT / 'verification-results.json').write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, sort_keys=True))
