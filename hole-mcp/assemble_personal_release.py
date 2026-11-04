"""Assemble verified source into a NEW release directory; never activates it.

No upload, SSH, service operation, configuration, token, credential, native app,
business state or current symlink is changed. An operator runs this after its
own Linux/source/permission preflight, using the immutable handoff archive hash.
"""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import zipfile

ROOT = Path(__file__).resolve().parent
MAX_TOTAL = 50_000_000
MAX_FILE = 10_000_000
ALLOWED = {'.py', '.mjs', '.js', '.ts', '.tsx', '.json', '.md', '.txt', '.patch'}
BLOCKED_PARTS = {'.git', '.env', 'private', 'config', 'state', 'data', 'secrets', 'node_modules', '__pycache__'}


def sha(raw): return hashlib.sha256(raw).hexdigest()


def relative(name):
    if not isinstance(name, str) or '\\' in name:
        raise ValueError('Unsafe source path')
    path = PurePosixPath(name)
    if (path.is_absolute() or '..' in path.parts or not path.parts or ':' in name
            or any(p in BLOCKED_PARTS or p.startswith('.env') for p in path.parts)
            or path.suffix not in ALLOWED):
        raise ValueError('Unsafe source path')
    return Path(*path.parts)


def safe_file(root, name):
    path = root / relative(name)
    if not path.is_file() or any(p.is_symlink() for p in [path, *path.parents]):
        raise ValueError('A reviewed source file is missing or linked')
    if not path.resolve().is_relative_to(root):
        raise ValueError('A reviewed source path escaped its root')
    return path


def assemble(archive, expected_sha256, baseline, destination, release_root):
    archive = Path(archive).absolute()
    if archive.is_symlink() or not archive.is_file() or archive.stat().st_size > MAX_TOTAL:
        raise ValueError('An existing bounded immutable archive is required')
    if sha(archive.read_bytes()) != expected_sha256:
        raise ValueError('Archive hash differs from the handoff; nothing assembled')
    baseline = Path(baseline).resolve(strict=True)
    allowed = Path(release_root).absolute()
    destination = Path(destination).absolute()
    if (not baseline.is_dir() or allowed != allowed.resolve() or not allowed.is_dir()
            or destination.exists() or destination.is_symlink() or not destination.is_relative_to(allowed)
            or destination == allowed or destination.parent.resolve() != destination.parent
            or not destination.parent.is_dir()):
        raise ValueError('Only a new empty child of the explicit existing release root is allowed')
    staged = {}
    with zipfile.ZipFile(archive) as package:
        names = package.namelist()
        if (len(names) > 1001 or len(names) != len(set(names))
                or any(i.file_size > MAX_FILE for i in package.infolist())
                or sum(i.file_size for i in package.infolist()) > MAX_TOTAL
                or package.testzip() is not None):
            raise ValueError('Archive integrity or duplicate path failure')
        plan = json.loads(package.read('PERSONAL-RELEASE-PLAN.json'))
        if (plan.get('schema') != 'personal-task-minimal-release-overlay.v1'
                or plan.get('company_activation') is not False or plan.get('production_or_chat_activation') is not False
                or plan.get('new_oauth_scopes') != [] or plan.get('activation_performed') is not False
                or plan.get('new_service_account_credential_acl_network_or_registry_write') is not False):
            raise ValueError('This assembler accepts only the reviewed personal-only overlay')
        if baseline.name != plan.get('baseline_release'):
            raise ValueError('The active release identity differs from the reviewed baseline')
        files, previous = plan['files'], plan['baseline_package_files']
        mapping = plan['source_install_mapping']
        if not isinstance(mapping, dict) or len(mapping) != 2 or set(mapping.values()) != {'hole_mcp/__main__.py', 'hole_mcp/oauth_discovery_sources.json'}:
            raise ValueError('Only the reviewed main and paired runtime pins can replace existing code')
        if set(names) != set(files) | {'PERSONAL-RELEASE-PLAN.json'}:
            raise ValueError('Unexpected archive member')
        if not previous or not isinstance(previous, dict) or not isinstance(files, dict) or len(files) > 1000:
            raise ValueError('Exact source manifests required')
        actual = {p.relative_to(baseline).as_posix() for p in baseline.rglob('*') if p.is_file()
                  and p.suffix in ALLOWED and '__pycache__' not in p.parts}
        if actual != set(previous):
            raise ValueError('The current release has an unexpected source file; preserve and review it before assembly')
        # Validate the whole current code basis before creating the new target.
        for name, expected in previous.items():
            path = safe_file(baseline, name); raw = path.read_bytes()
            if len(raw) > MAX_FILE or sha(raw) != expected:
                raise ValueError('Active code differs from reviewed baseline: ' + name)
            staged[name] = raw
        for name, row in files.items():
            relative(name)
            info = package.getinfo(name)
            if info.file_size > MAX_FILE or info.is_dir() or (info.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError('Unsafe source archive entry')
            raw = package.read(name)
            if sha(raw) != row['sha256'] or len(raw) != row['bytes']:
                raise ValueError('Source archive fingerprint mismatch')
            if name in staged and staged[name] != raw and name not in mapping.values():
                raise ValueError('Undeclared current code overlap')
            staged[name] = raw
        for source, target in mapping.items():
            relative(source); relative(target)
            if source not in files or target not in previous:
                raise ValueError('Unreviewed source mapping')
            if target in files and staged[target] != staged[source]:
                raise ValueError('Mapped source disagrees with the pinned actual package')
            staged[target] = staged[source]
    if sum(map(len, staged.values())) > MAX_TOTAL:
        raise ValueError('Source release exceeds its bound')
    destination.mkdir(mode=0o755)
    for name, raw in sorted(staged.items()):
        target = destination / relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream: stream.write(raw)
        if os.name != 'nt': target.chmod(0o644)
        if sha(target.read_bytes()) != sha(raw): raise ValueError('Post-assembly source fingerprint mismatch')
    result = {'schema': 'personal-source-release-assembly.v1', 'baseline_release': plan['baseline_release'],
              'source_archive_sha256': expected_sha256, 'destination': str(destination), 'files': len(staged),
              'assembled_source_sha256': {name: sha(raw) for name, raw in sorted(staged.items())},
              'configuration_credentials_grants_or_business_data_changed': False,
              'native_app_changed': False, 'current_symlink_changed': False, 'service_restarted': False,
              'activation_performed': False, 'linux_source_sandbox_kernel_verification_still_required': True}
    (destination / 'ASSEMBLY-RECEIPT.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--expected-sha256', required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--destination', type=Path, required=True)
    parser.add_argument('--release-root', type=Path, default=Path('/opt/hole-mcp/releases'))
    args = parser.parse_args()
    result = assemble(args.archive, args.expected_sha256, args.baseline, args.destination, args.release_root)
    print(json.dumps({k: result[k] for k in ('destination', 'files', 'activation_performed', 'current_symlink_changed', 'service_restarted')}))


if __name__ == '__main__': main()
