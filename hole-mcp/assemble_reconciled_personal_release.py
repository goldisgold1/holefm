"""Assemble the reviewed source reconciliation into a NEW inactive release.

This never writes native Marketing source, config, grants, units or symlinks.
The separate native payload is staged for an authorized deployment operator.
"""
from pathlib import Path
import argparse
import hashlib
import json
import tempfile
import zipfile

from assemble_personal_release import assemble, relative, safe_file, MAX_FILE, MAX_TOTAL

NATIVE_NAMES = ('business_view.py', 'goals.py', 'operating_state.py', 'work_planning.py')
EXTRA = frozenset({'reconciliation/review.json', 'reconciliation/reviewed-marketing-pins.json',
    'reconciliation/native-source-preconditions.json', 'reconciliation/verification.json',
    'reconciliation/README.md', *{'reconciliation/payload/core/' + name for name in NATIVE_NAMES}})


def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(value): return (json.dumps(value, indent=2) + '\n').encode()


def assemble_reconciled(archive, expected_sha256, baseline, destination, release_root, native_root):
    archive = Path(archive).absolute()
    if (not archive.is_file() or archive.is_symlink() or archive.stat().st_size > MAX_TOTAL
            or sha(archive.read_bytes()) != expected_sha256):
        raise ValueError('Exact reviewed reconciliation archive hash required')
    native_root = Path(native_root).absolute()
    if native_root != native_root.resolve(strict=True) or not native_root.is_dir():
        raise ValueError('Physical current native Marketing source root required')
    staged = {}
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        if (len(names) != len(set(names)) or len(names) > 1001 or package.testzip() is not None
                or any(info.file_size > MAX_FILE for info in package.infolist())
                or sum(info.file_size for info in package.infolist()) > MAX_TOTAL):
            raise ValueError('Bounded unique archive source required')
        plan = json.loads(package.read('PERSONAL-RELEASE-PLAN.json'))
        if (plan.get('schema') != 'personal-task-reconciled-release-overlay.v2'
                or set(plan.get('reconciliation_files', [])) != EXTRA
                or plan.get('native_source_write_performed') is not False
                or plan.get('native_source_preconditions_file') != 'reconciliation/native-source-preconditions.json'
                or plan.get('marketing_pinfile') != 'reconciliation/reviewed-marketing-pins.json'):
            raise ValueError('Closed reviewed reconciliation plan required')
        files = plan['files']
        if set(names) != set(files) | {'PERSONAL-RELEASE-PLAN.json'} or not EXTRA <= set(files):
            raise ValueError('Unexpected reconciliation archive member')
        for name, row in files.items():
            relative(name)
            info = package.getinfo(name)
            if info.is_dir() or (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Physical source archive members required')
            raw = package.read(name)
            if sha(raw) != row['sha256'] or len(raw) != row['bytes']:
                raise ValueError('Reconciliation source fingerprint mismatch')
            staged[name] = raw
        conditions = json.loads(staged['reconciliation/native-source-preconditions.json'])
        desired = json.loads(staged['reconciliation/reviewed-marketing-pins.json'])
        review = json.loads(staged['reconciliation/review.json'])
        if (conditions.get('schema') != 'native-marketing-reconciliation-preconditions.v1'
                or conditions.get('server_root') != '/home/admin/reels-expert'
                or set(conditions.get('files', {})) != set(desired)
                or len(desired) != 107 or set(review.get('files', {})) != set(NATIVE_NAMES)):
            raise ValueError('Complete reviewed native source preconditions required')
        # All 107 files are checked before the destination is created. Four
        # preconditions come from exact server bytes; the other 103 are still
        # operator preflight conditions, not a claim that this executor read them.
        for name, expected in conditions['files'].items():
            if not name.startswith('core/') or sha(safe_file(native_root, name).read_bytes()) != expected:
                raise ValueError('Current native source drift; preserve and review: ' + name)
        for leaf in NATIVE_NAMES:
            name = 'core/' + leaf
            if (desired[name] != review['files'][leaf]['merged_sha256']
                    or conditions['files'][name] != review['files'][leaf]['server_sha256']
                    or sha(staged['reconciliation/payload/' + name]) != desired[name]):
                raise ValueError('Native payload differs from semantic review')
        if any(conditions['files'][name] != digest for name, digest in desired.items()
               if name not in {'core/' + leaf for leaf in NATIVE_NAMES}):
            raise ValueError('Unreviewed native source expansion')
        inner = dict(plan)
        inner['schema'] = 'personal-task-minimal-release-overlay.v1'
        inner['files'] = {name: row for name, row in files.items() if name not in EXTRA}
        for field in ('reconciliation_files', 'native_source_write_performed', 'native_source_preconditions_file', 'marketing_pinfile'):
            inner.pop(field, None)
    # The unchanged old assembler retains all baseline, actual loaded-package,
    # overlap and activation-scope restrictions. This wrapper does not weaken it.
    with tempfile.TemporaryDirectory(prefix='reconciled-source-', dir=Path(release_root)) as folder:
        inner_path = Path(folder) / 'personal-base.zip'
        with zipfile.ZipFile(inner_path, 'x', zipfile.ZIP_DEFLATED) as package:
            for name in sorted(inner['files']): package.writestr(name, staged[name])
            package.writestr('PERSONAL-RELEASE-PLAN.json', dump(inner))
        result = assemble(inner_path, sha(inner_path.read_bytes()), baseline, destination, release_root)
    destination = Path(destination).absolute()
    for name in sorted(EXTRA):
        path = destination / relative(name)
        if path.exists(): raise ValueError('Reconciliation collides with existing release code')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream: stream.write(staged[name])
        if sha(path.read_bytes()) != sha(staged[name]): raise ValueError('Staged reconciliation fingerprint mismatch')
    result.update(schema='personal-reconciled-source-assembly.v2', source_archive_sha256=expected_sha256,
        native_preconditions_checked=107, exact_server_snapshot_files=4,
        marketing_pinfile='reconciliation/reviewed-marketing-pins.json',
        native_payload_staged=4, native_source_write_performed=False,
        source_reconciliation_fingerprint=sha(staged['reconciliation/review.json']))
    (destination / 'RECONCILIATION-ASSEMBLY-RECEIPT.json').write_bytes(dump(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--release-root', type=Path, default=Path('/opt/hole-mcp/releases'))
    parser.add_argument('--native-root', type=Path, default=Path('/home/admin/reels-expert'))
    args = parser.parse_args()
    result = assemble_reconciled(args.archive, args.expected_sha256, args.baseline, args.destination, args.release_root, args.native_root)
    print(json.dumps({name: result[name] for name in ('destination', 'native_preconditions_checked',
        'native_payload_staged', 'native_source_write_performed', 'activation_performed')}))


if __name__ == '__main__': main()
