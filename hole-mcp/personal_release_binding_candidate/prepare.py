"""Prepare exact local source overlays and actual release-path review pins."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = ROOT / 'personal_runtime_candidate'
DISCOVERY = ROOT / 'oauth_discovery_candidate/payload/hole_mcp'
MAIN_SHA = '17c0cb750a022eaa4d34c41316c20fee3ce6e9288046d2e5e3035dffc83e4dee'
PINS_SHA = '866a7fb6e6efe9d7a93e51a0d0e88585a3a930824d1fa6f94f4f1789554d5e57'


def sha(raw): return hashlib.sha256(raw).hexdigest()
def dump(value): return (json.dumps(value, indent=2) + '\n').encode('utf-8')


def main():
    raw = (BASE / 'current-main-prepared.py').read_bytes()
    pins = (BASE / 'current-runtime-pins-prepared.json').read_bytes()
    if sha(raw) != MAIN_SHA or sha(pins) != PINS_SHA:
        raise ValueError('The frozen current personal baseline changed')
    old_import = 'from personal_runtime_candidate.runtime import gateway as compose_personal_gateway\n'
    if raw.decode().count(old_import) != 1:
        raise ValueError('The current personal startup shape changed')
    text = ('from personal_release_binding_candidate.binding import check_native_package\n'
            'check_native_package(__file__)\n\n' + raw.decode().replace(old_import,
            'from personal_release_binding_candidate.runtime import gateway as compose_personal_gateway\n'))
    compile(text, 'actual-bound-personal-main', 'exec')
    output = text.encode('utf-8')
    manifest = json.loads(pins); manifest['files']['__main__.py'] = sha(output)
    outpins = dump(manifest)
    (HERE / 'current-main-prepared.py').write_bytes(output)
    (HERE / 'current-runtime-pins-prepared.json').write_bytes(outpins)
    native = {p.name: sha(p.read_bytes()) for p in DISCOVERY.iterdir()
              if p.is_file() and p.suffix == '.py'}
    # This exact source closure includes every native private worker helper.
    native.update({'__main__.py': sha(output), 'v8_discovery_ceiling.json': sha((DISCOVERY / 'v8_discovery_ceiling.json').read_bytes()),
                   'oauth_discovery_sources.json': sha(outpins)})
    (HERE / 'native-package-pins.json').write_bytes(dump({'schema': 'actual-personal-mcp-package-pins.v1', 'files': native}))
    old = json.loads((BASE / 'reviewed-runtime-pins.json').read_bytes())
    prefix = 'oauth_discovery_candidate/payload/hole_mcp/'
    runtime = {name: value for name, value in old.items() if not name.startswith(prefix)}
    runtime.update({'hole_mcp/' + name: value for name, value in native.items()})
    own = ['__init__.py', 'binding.py', 'policy.py', 'runtime.py', 'worker.py', 'native-package-pins.json', 'required-runtime-files.json']
    required = sorted(set(runtime) | {'personal_release_binding_candidate/' + name for name in own})
    (HERE / 'required-runtime-files.json').write_bytes(dump(required))
    runtime.update({'personal_release_binding_candidate/' + name: sha((HERE / name).read_bytes()) for name in own})
    (HERE / 'reviewed-runtime-pins.json').write_bytes(dump(runtime))
    print(json.dumps({'prepared_main_sha256': sha(output), 'prepared_runtime_pins_sha256': sha(outpins),
                      'actual_native_files': len(native), 'reviewed_runtime_files': len(runtime)}))


if __name__ == '__main__': main()
