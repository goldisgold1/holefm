from __future__ import annotations

MODEL = 'kling-video-v3_0'
RESOLUTION = '1080p'
MOTION_DIRECTION = 'motion_direction'

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest().upper()

def _cli_json(command: list[str], run: Callable[..., Any], *, timeout: int=90) -> dict[str, Any]:
    completed = run(command, timeout=timeout)
    if completed.returncode != 0:
        raise RuntimeError(f'Kling CLI command failed ({command[1]}): {str(completed.stderr or completed.stdout).strip()[:500]}')
    try:
        result = json.loads(completed.stdout)
    except (TypeError, json.JSONDecodeError) as exc:
        raise RuntimeError(f'Kling CLI returned non-JSON output ({command[1]})') from exc
    if not isinstance(result, dict) or result.get('ok') is not True:
        raise RuntimeError(f"Kling CLI rejected {command[1]}: {str(result.get('message') if isinstance(result, dict) else result)[:500]}")
    return result

def _body(result: dict[str, Any]) -> dict[str, Any]:
    body = result.get('body')
    if not isinstance(body, dict):
        raise ValueError('Kling CLI response has no body object')
    return body

def preflight(element_id: str, *, element_name: str='scarlett_1', run: Callable[..., Any]=_default_run) -> dict[str, Any]:
    """Read-only live model, Character element, and balance verification."""
    if not str(element_id).isdigit():
        raise ValueError('approved Kling Character element ID must be numeric')
    declaration = _body(_cli_json(['kling', 'who_am_i'], run))
    models = ((declaration.get('availableModels') or {}).get('motion_control') or {}).get('models') or []
    model = next((item for item in models if item.get('model') == MODEL), None)
    if not model:
        raise ValueError(f'live Kling CLI does not declare {MODEL} Motion Control')
    arguments = {item.get('name'): item for item in model.get('arguments') or []}
    for name, value in (('motionDirection', MOTION_DIRECTION), ('resolution', RESOLUTION), ('keepOriginalSound', 'true')):
        if value not in (arguments.get(name) or {}).get('allowedValues', []):
            raise ValueError(f'live Kling {MODEL} does not declare {name}={value}')
    if int((arguments.get('elements') or {}).get('maxItems') or 0) < 1:
        raise ValueError('live Kling 3.0 MC does not permit a saved element')
    inputs = {item.get('name'): item for item in model.get('inputs') or []}
    if 'image' not in inputs or 'video' not in inputs:
        raise ValueError('live Kling MC image/video inputs changed')
    element = _body(_cli_json(['kling', 'element_get', str(element_id)], run))
    if str(element.get('id')) != str(element_id) or element.get('name') != element_name:
        raise ValueError('approved Kling element ID/name binding changed')
    if 'Characters' not in (element.get('tags') or []):
        raise ValueError('approved Kling element is not tagged Characters')
    account = _body(_cli_json(['kling', 'account'], run))
    credits = account.get('availableRemainCredits')
    if not isinstance(credits, (int, float)) or credits < 0:
        raise ValueError('Kling credit balance is unavailable')
    return {'model': MODEL, 'element_id': str(element_id), 'element_name': element_name, 'available_credits': credits}

def build_request(row: dict[str, Any], *, element_id: str, element_name: str='scarlett_1') -> dict[str, Any]:
    """Verify the approved row's bytes and produce exact CLI argv (without executing it)."""
    if row.get('normalized_engine') != 'kling3_mc' or row.get('method') != 'driving_video':
        raise ValueError('approved row is not a Kling 3.0 Motion Control driving-video job')
    fingerprint = str(row.get('request_fingerprint') or '')
    if len(fingerprint) != 64 or any((c not in '0123456789abcdefABCDEF' for c in fingerprint)):
        raise ValueError('approved request fingerprint is missing or malformed')
    if str(row.get('reuse_element') or row.get('element') or '') != element_name:
        raise ValueError('approved job element name differs from the live saved Character')
    if not str(element_id).isdigit():
        raise ValueError('approved Kling Character element ID must be numeric')
    settings = dict(row.get('settings') or {})
    for key, expected in (('resolution', RESOLUTION), ('motionDirection', MOTION_DIRECTION), ('keepOriginalSound', True)):
        if key in settings and str(settings[key]).lower() != str(expected).lower():
            raise ValueError(f'approved Kling setting {key} conflicts with locked C5 contract')
    marker = f'<<<{element_id}>>>'
    prompt = row.get('prompt') or {}
    prompt_text = str(prompt.get('text') or '') if isinstance(prompt, dict) else str(prompt)
    if prompt_text.strip() not in {'', marker}:
        raise ValueError('Kling MC prompt must contain only the locked saved-element marker')
    frame_record = row.get('accepted_first_frame') or {}
    source_record = row.get('source_video') or {}
    resources = []
    for name, record, path_key in (('accepted_first_frame', frame_record, 'path'), ('source_video', source_record, 'local_path')):
        path = Path(str(record.get(path_key) or '')).expanduser().resolve()
        expected = str(record.get('sha256') or '').upper()
        if not path.is_file() or len(expected) != 64 or _sha256(path) != expected:
            raise ValueError(f'{name} bytes differ from approved hash')
        resources.append((path, expected))
    frame, frame_hash = resources[0]
    source, source_hash = resources[1]
    argv = ['kling', 'motion_control', '--model', MODEL, '--image', str(frame), '--video', str(source), '--motionDirection', MOTION_DIRECTION, '--resolution', RESOLUTION, '--keepOriginalSound', 'true', '--elements', json.dumps([{'id': str(element_id), 'bindName': element_name}], separators=(',', ':')), '--poll', '0', marker]
    return {'ec_id': str(row.get('ec_id') or ''), 'request_fingerprint': fingerprint.upper(), 'element_id': str(element_id), 'element_name': element_name, 'model': MODEL, 'frame_sha256': frame_hash, 'source_sha256': source_hash, 'argv': argv}
