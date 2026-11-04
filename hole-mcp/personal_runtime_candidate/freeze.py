"""Finalize reviewed local source evidence; never package/deploy/activate."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'oauth_discovery_candidate/payload'))
from hole_mcp.scope_discovery import ReviewedSources, RUNTIME_FILES
from personal_runtime_candidate.verify import frozen


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    result = json.loads((OUT / 'verification-results.json').read_text(encoding='utf-8'))
    if result['failed'] or result['tests_passed'] < 15 or frozen() != result['frozen_dependencies']:
        raise RuntimeError('Successful current verification and unchanged frozen dependencies are required')
    original = json.loads((OUT / 'file-manifest.json').read_text(encoding='utf-8'))
    for name, expected in original.items():
        if sha((OUT / name).read_bytes()) != expected:
            raise RuntimeError('A verified personal candidate source changed')
    for name, expected in json.loads((OUT / 'reviewed-runtime-pins.json').read_text()).items():
        if sha((ROOT / name).read_bytes()) != expected:
            raise RuntimeError('A reviewed runtime source changed')
    temporary = Path(tempfile.mkdtemp(prefix='personal-current-pins-', dir=OUT / '_test_tmp')).resolve(strict=True)
    base = ROOT / 'oauth_discovery_candidate/payload/hole_mcp'
    try:
        for name in RUNTIME_FILES:
            content = (OUT / 'current-main-prepared.py').read_bytes() if name == '__main__.py' else (base / name).read_bytes()
            (temporary / name).write_bytes(content)
        (temporary / 'oauth_discovery_sources.json').write_bytes((OUT / 'current-runtime-pins-prepared.json').read_bytes())
        ReviewedSources(temporary).check()
    finally:
        actual = temporary.resolve(strict=True)
        if actual != temporary or actual.parent != (OUT / '_test_tmp').resolve() or not actual.name.startswith('personal-current-pins-'):
            raise RuntimeError('Unsafe current-source fixture cleanup')
        shutil.rmtree(actual)
    plan = json.loads((OUT / 'source-overlay.json').read_text(encoding='utf-8'))
    plan['runtime_source_closure'] = json.loads((OUT / 'reviewed-runtime-pins.json').read_text(encoding='utf-8'))
    excluded = {'file-manifest.json', 'verification-results.json', 'source-overlay.json'}
    plan['personal_runtime_source_files'] = {p.relative_to(ROOT).as_posix(): sha(p.read_bytes()) for p in OUT.iterdir() if p.is_file() and p.name not in excluded}
    (OUT / 'source-overlay.json').write_text(json.dumps(plan, indent=2) + '\n', encoding='utf-8')
    files = {p.relative_to(OUT).as_posix(): sha(p.read_bytes()) for p in OUT.rglob('*')
        if p.is_file() and '__pycache__' not in p.parts and '_test_tmp' not in p.parts and p.name not in {'file-manifest.json', 'verification-results.json'}}
    (OUT / 'file-manifest.json').write_text(json.dumps(files, indent=2) + '\n', encoding='utf-8')
    result.update(source_frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        prepared_runtime_pins_accepted_by_unchanged_guard=True,
        source_overlay_sha256=sha((OUT / 'source-overlay.json').read_bytes()),
        manifest_sha256=sha((OUT / 'file-manifest.json').read_bytes()))
    (OUT / 'verification-results.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: result[key] for key in ['tests_discovered', 'tests_passed', 'skipped_linux_only', 'failed',
        'source_frozen_at_utc', 'prepared_runtime_pins_accepted_by_unchanged_guard', 'source_overlay_sha256', 'manifest_sha256']}, sort_keys=True))


if __name__ == '__main__':
    main()
