"""Bind reviewed bytes to the actual imported release package, never snapshots."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent.parent
NATIVE_FILES = frozenset({
    '__init__.py', '__main__.py', 'acl_repair.py', 'atomic_metadata.py',
    'backend.py', 'catalog.py', 'extended.py', 'extended_backend.py',
    'grant_reader.py', 'http_server.py', 'mutation_result.py', 'oauth.py',
    'scope_discovery.py', 'security.py', 'task_origin.py', 'test_origin.py',
    'write_guard.py', 'write_transport.py', 'write_worker.py', 'marketing_combined.py',
    'v8_discovery_ceiling.json', 'oauth_discovery_sources.json',
})


class PackageBindingError(RuntimeError):
    def __init__(self, code='actual_mcp_package_changed'):
        self.code = code
        super().__init__(code)


def _safe_bytes(path):
    if any(p.is_symlink() for p in [path, *path.parents]) or not path.is_file():
        raise ValueError()
    before = path.stat()
    if before.st_size > 4000000:
        raise ValueError()
    raw = path.read_bytes()
    after = path.stat()
    if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns):
        raise ValueError()
    return raw


def check_native_package(entrypoint=None):
    """Check before native imports, again at build and every private callback.

    The release root is fixed by this package's location. The operator cannot
    select a package directory, alternate import root, file or module list.
    """
    try:
        native = ROOT / 'hole_mcp'
        if native != native.resolve(strict=True) or not native.is_dir():
            raise ValueError()
        if entrypoint is not None and Path(entrypoint).absolute() != native / '__main__.py':
            raise ValueError()
        manifest = json.loads(_safe_bytes(Path(__file__).with_name('native-package-pins.json')))
        pins = manifest['files']
        if (manifest.get('schema') != 'actual-personal-mcp-package-pins.v1' or set(pins) != NATIVE_FILES
                or any(not isinstance(h, str) or not re.fullmatch('[a-f0-9]{64}', h) for h in pins.values())):
            raise ValueError()
        for name, expected in pins.items():
            if hashlib.sha256(_safe_bytes(native / name)).hexdigest() != expected:
                raise ValueError()
        spec = importlib.util.find_spec('hole_mcp')
        if spec is None or Path(spec.origin).absolute() != native / '__init__.py':
            raise ValueError()
        for name, module in tuple(sys.modules.items()):
            if name != 'hole_mcp' and not name.startswith('hole_mcp.'):
                continue
            leaf = '__init__.py' if name == 'hole_mcp' else name[len('hole_mcp.'):] + '.py'
            if leaf not in NATIVE_FILES or Path(module.__file__).absolute() != native / leaf:
                raise ValueError()
            origin = getattr(getattr(module, '__spec__', None), 'origin', None)
            if origin is not None and Path(origin).absolute() != native / leaf:
                raise ValueError()
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise PackageBindingError() from None
    return native
