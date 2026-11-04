"""Verify the actual personal ZIP in disposable source-only release directories.

Does not use SSH, native business state, configuration or credentials. This
tests the deployable archive, not only the individual candidate source trees.
"""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time

from assemble_personal_release import assemble

ROOT = Path(__file__).resolve().parent


def verify(receipt_path):
    receipt = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    archive = ROOT / receipt['archive']
    if not archive.resolve().is_relative_to(ROOT / 'output'):
        raise ValueError('Expected the local immutable source archive')
    start = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='personal-release-proof-', dir=ROOT / 'output') as directory:
        temporary = Path(directory)
        releases = temporary / 'releases'
        releases.mkdir()
        baseline = releases / '20261017-v8-oauth-discovery-r1'
        shutil.copytree(ROOT / 'oauth_discovery_candidate/payload', baseline,
                        ignore=shutil.ignore_patterns('__pycache__'))
        target = releases / 'new-personal-inactive'
        result = assemble(archive, receipt['sha256'], baseline, target, releases)
        program = ('import json; from pathlib import Path; '
                   'from personal_release_binding_candidate.binding import check_native_package; '
                   'check_native_package(); '
                   'from task_bridge_transport_candidate.clients import ReviewedSources; '
                   'pins=json.loads(Path("personal_release_binding_candidate/reviewed-runtime-pins.json").read_text()); '
                   'ReviewedSources(Path.cwd(),pins,required=set(pins))(); '
                   'from personal_release_binding_candidate.runtime import BoundCatalog, build_worker; '
                   'print("actual imported gateway/worker and exact58-file runtime guards passed")')
        run = subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', program],
                             cwd=target, capture_output=True, text=True, timeout=30)
        if run.returncode:
            raise RuntimeError('Assembled package guard/import failed: ' + run.stderr[-4000:])
        record = {'schema': 'personal-real-archive-assembly-proof.v1',
                  'archive_sha256': receipt['sha256'], 'assembled_files': result['files'],
                  'temporary_assembled_actual_package_import_and_guard_passed': True,
                  'exact_58_file_runtime_guard_passed': True,
                  'stdout': run.stdout.strip(), 'elapsed_seconds': round(time.perf_counter() - start, 3),
                  'verification_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'linux_verified': False, 'activated': False, 'network_attempted': False,
                  'baseline_modified': False}
    (ROOT / 'production_validation/personal-archive-assembly-proof.json').write_text(
        json.dumps(record, indent=2) + '\n', encoding='utf-8')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', type=Path,
                        default=ROOT / 'output/mcp-personal-release-20261017/latest.json')
    print(json.dumps(verify(parser.parse_args().receipt)))
