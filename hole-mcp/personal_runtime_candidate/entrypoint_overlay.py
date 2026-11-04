"""Source-only personal overlay against current OAuth discovery repair."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / 'oauth_discovery_candidate/payload/hole_mcp'
MAIN_SHA = '6c9d71f90c6463ba9ae7a992182565830ab90921273c4f89b1aad0cdee126f05'
PINS_SHA = '2a26b671f713aaf726377b321076867a4d39a98da8c9776766204292e8ec086a'
SERVER = '    server = MCPHTTPServer(("127.0.0.1", args.port), catalog,\n'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def compose(main, pins):
    if sha(main) != MAIN_SHA or sha(pins) != PINS_SHA:
        raise ValueError('The current repaired OAuth baseline changed')
    source = main.decode('utf-8')
    if source.count(SERVER) != 1 or source.count('from .catalog import Catalog\n') != 1:
        raise ValueError('The current repaired entrypoint shape changed')
    source = source.replace('from .catalog import Catalog\n',
        'from .catalog import Catalog\nfrom personal_runtime_candidate.runtime import gateway as compose_personal_gateway\n', 1)
    source = source.replace(SERVER,
        '    catalog = compose_personal_gateway(catalog, backend, authenticator, broker, cfg)\n' + SERVER, 1)
    compile(source, 'personal-current-main', 'exec')
    output = source.encode('utf-8')
    manifest = json.loads(pins)
    manifest['files']['__main__.py'] = sha(output)
    return output, (json.dumps(manifest, indent=2) + '\n').encode('utf-8')


def prepare():
    pins = (BASE / 'oauth_discovery_sources.json').read_bytes()
    output = compose((BASE / '__main__.py').read_bytes(), pins)
    for name, expected in json.loads(pins)['files'].items():
        if Path(name).name != name or sha((BASE / name).read_bytes()) != expected:
            raise ValueError('A current discovery runtime source changed')
    return output


if __name__ == '__main__':
    main, pins = prepare()
    (HERE / 'current-main-prepared.py').write_bytes(main)
    (HERE / 'current-runtime-pins-prepared.json').write_bytes(pins)
