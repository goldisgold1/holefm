from __future__ import annotations

SEEDANCE_MODEL = 'bytedance/seedance-2'
WAN3_MODEL = 'wan/3-0-video'
GPT_IMAGE_EDIT_MODEL = 'gpt-image-2-5-sunburst-image-to-image'
GPT_IMAGE_TEXT_MODEL = 'gpt-image-2-5-sunburst-text-to-image'
MODEL = SEEDANCE_MODEL
STATES = {'waiting', 'queuing', 'generating', 'success', 'fail'}
SEEDANCE_ASPECT_RATIOS = {'adaptive', '16:9', '9:16', '1:1', '4:3', '3:4', '21:9'}
SEEDANCE_RESOLUTIONS = {'480p', '720p', '1080p', '4k'}
SEEDANCE_INPUT_FIELDS = {'prompt', 'first_frame_url', 'last_frame_url', 'reference_image_urls', 'reference_video_urls', 'reference_audio_urls', 'return_last_frame', 'generate_audio', 'resolution', 'aspect_ratio', 'duration', 'web_search', 'nsfw_checker'}
WAN_ASPECT_RATIOS = {'adaptive', '16:9', '9:16', '1:1', '4:3', '3:4'}
WAN_RESOLUTIONS = {'480P', '720P', '1080P'}
WAN_INPUT_FIELDS = {'prompt', 'first_frame_url', 'last_frame_url', 'reference_image_urls', 'reference_video_urls', 'reference_audio_urls', 'reference_file_urls', 'reference_link_urls', 'resolution', 'aspect_ratio', 'duration', 'audio', 'seed', 'nsfw_checker'}
GPT_IMAGE_MODELS = {GPT_IMAGE_EDIT_MODEL, GPT_IMAGE_TEXT_MODEL}
GPT_IMAGE_INPUT_FIELDS = {'prompt', 'input_urls', 'aspect_ratio', 'resolution', 'background'}
GPT_IMAGE_ASPECT_RATIOS = {'auto', '1:1', '2:3', '3:2', '3:4', '4:3', '4:5', '5:4', '9:16', '16:9'}
GPT_IMAGE_RESOLUTIONS = {'1K', '2K', '4K'}
GPT_IMAGE_BACKGROUNDS = {'transparent', 'opaque', 'auto'}
SUPPORTED_MODELS = {SEEDANCE_MODEL, WAN3_MODEL, *GPT_IMAGE_MODELS}

def _bool(value: Any, name: str) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ('1', 'true', 'yes', 'on'):
            return True
        if v in ('0', 'false', 'no', 'off', ''):
            return False
    raise ValueError(f'{name} must be a boolean.')

def _urls(value: Any, name: str, *, maximum: int, allow_asset: bool=False) -> list[str]:
    if value is None:
        rows: list[str] = []
    elif isinstance(value, str):
        rows = [value.strip()] if value.strip() else []
    elif isinstance(value, list) and all((isinstance(v, str) and v.strip() for v in value)):
        rows = [v.strip() for v in value]
    else:
        raise ValueError(f'{name} must be an array of non-empty URL strings.')
    if len(rows) > maximum:
        raise ValueError(f'{name} accepts at most {maximum} item(s).')
    for url in rows:
        if not (url.startswith('https://') or url.startswith('http://') or (allow_asset and url.startswith('asset://'))):
            scheme = 'HTTP(S) or asset://' if allow_asset else 'HTTP(S)'
            raise ValueError(f'{name} entries must use a provider-readable {scheme} URL.')
    return rows

def _url(value: Any, name: str, *, allow_asset: bool=False) -> str | None:
    if value in (None, ''):
        return None
    return _urls(str(value), name, maximum=1, allow_asset=allow_asset)[0]

class KieClient:

    @staticmethod
    def validate_input(inp: dict[str, Any], model: str=SEEDANCE_MODEL) -> dict[str, Any]:
        """Validate and normalize one documented Kie video-model input shape."""
        model = str(model or SEEDANCE_MODEL).strip()
        if model not in SUPPORTED_MODELS:
            raise ValueError(f'Unsupported Kie model {model!r}.')
        if model in GPT_IMAGE_MODELS:
            return KieClient._validate_gpt_image(inp, model=model)
        return KieClient._validate_wan3(inp) if model == WAN3_MODEL else KieClient._validate_seedance(inp)

    @staticmethod
    def _validate_gpt_image(inp: dict[str, Any], *, model: str) -> dict[str, Any]:
        data = {k: v for k, v in dict(inp or {}).items() if k in GPT_IMAGE_INPUT_FIELDS}
        prompt = str(data.get('prompt', '')).strip()
        if not prompt:
            raise ValueError('Kie GPT Image input requires a non-empty prompt.')
        if len(prompt) > 20000:
            raise ValueError('Kie GPT Image prompt must be at most 20,000 characters.')
        data['prompt'] = prompt
        ar = str(data.get('aspect_ratio', 'auto'))
        if ar not in GPT_IMAGE_ASPECT_RATIOS:
            raise ValueError(f'Unsupported aspect_ratio {ar!r}; use one of {sorted(GPT_IMAGE_ASPECT_RATIOS)}')
        resolution = str(data.get('resolution', '2K')).upper()
        if resolution not in GPT_IMAGE_RESOLUTIONS:
            raise ValueError(f'Unsupported resolution {resolution!r}; use one of {sorted(GPT_IMAGE_RESOLUTIONS)}')
        background = str(data.get('background', 'opaque')).lower()
        if background not in GPT_IMAGE_BACKGROUNDS:
            raise ValueError(f'Unsupported background {background!r}; use one of {sorted(GPT_IMAGE_BACKGROUNDS)}')
        data['aspect_ratio'], data['resolution'], data['background'] = (ar, resolution, background)
        urls = _urls(data.get('input_urls'), 'input_urls', maximum=16)
        if model == GPT_IMAGE_EDIT_MODEL:
            if not urls:
                raise ValueError('Kie GPT Image image-to-image requires at least one input_urls entry.')
            data['input_urls'] = urls
        elif urls:
            raise ValueError('Kie GPT Image text-to-image does not accept input_urls.')
        else:
            data.pop('input_urls', None)
        return data

    @staticmethod
    def _validate_seedance(inp: dict[str, Any]) -> dict[str, Any]:
        data = {k: v for k, v in dict(inp or {}).items() if k in SEEDANCE_INPUT_FIELDS}
        if not str(data.get('prompt', '')).strip():
            raise ValueError('Kie Seedance input requires a non-empty prompt.')
        data['prompt'] = str(data['prompt']).strip()
        ar = str(data.get('aspect_ratio', '9:16'))
        if ar not in SEEDANCE_ASPECT_RATIOS:
            raise ValueError(f'Unsupported aspect_ratio {ar!r}; use one of {sorted(SEEDANCE_ASPECT_RATIOS)}')
        res = str(data.get('resolution', '720p')).lower()
        if res not in SEEDANCE_RESOLUTIONS:
            raise ValueError(f'Unsupported resolution {res!r}; use one of {sorted(SEEDANCE_RESOLUTIONS)}')
        duration = int(data.get('duration', 5))
        if duration != -1 and (not 4 <= duration <= 15):
            raise ValueError('duration must be -1 or between 4 and 15 seconds for Seedance 2.')
        data['aspect_ratio'], data['resolution'], data['duration'] = (ar, res, duration)
        data['reference_image_urls'] = _urls(data.get('reference_image_urls'), 'reference_image_urls', maximum=9, allow_asset=True)
        data['reference_video_urls'] = _urls(data.get('reference_video_urls'), 'reference_video_urls', maximum=3, allow_asset=True)
        data['reference_audio_urls'] = _urls(data.get('reference_audio_urls'), 'reference_audio_urls', maximum=3, allow_asset=True)
        for key in ('first_frame_url', 'last_frame_url'):
            value = _url(data.get(key), key, allow_asset=True)
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        strict_frames = bool(data.get('first_frame_url') or data.get('last_frame_url'))
        reference_mode = any((data[key] for key in ('reference_image_urls', 'reference_video_urls', 'reference_audio_urls')))
        if strict_frames and reference_mode:
            raise ValueError('Seedance first/last-frame mode cannot be combined with multimodal references.')
        data['return_last_frame'] = _bool(data.get('return_last_frame', False), 'return_last_frame')
        data['generate_audio'] = _bool(data.get('generate_audio', True), 'generate_audio')
        data['web_search'] = _bool(data.get('web_search', False), 'web_search')
        nsfw = data.get('nsfw_checker', _cfg('kie.nsfw_checker_default', False))
        data['nsfw_checker'] = _bool(nsfw, 'nsfw_checker')
        return data

    @staticmethod
    def _validate_wan3(inp: dict[str, Any]) -> dict[str, Any]:
        data = {k: v for k, v in dict(inp or {}).items() if k in WAN_INPUT_FIELDS}
        if not str(data.get('prompt', '')).strip():
            raise ValueError('Kie WAN 3.0 input requires a non-empty prompt.')
        data['prompt'] = str(data['prompt']).strip()
        if len(data['prompt']) > 20000:
            raise ValueError('WAN 3.0 prompt must be at most 20,000 characters.')
        ar = str(data.get('aspect_ratio', '9:16'))
        if ar not in WAN_ASPECT_RATIOS:
            raise ValueError(f'Unsupported aspect_ratio {ar!r}; use one of {sorted(WAN_ASPECT_RATIOS)}')
        res = str(data.get('resolution', '720P')).upper()
        if res not in WAN_RESOLUTIONS:
            raise ValueError(f'Unsupported resolution {res!r}; use one of {sorted(WAN_RESOLUTIONS)}')
        duration = int(data.get('duration', 5))
        if duration != -1 and (not 2 <= duration <= 30):
            raise ValueError('duration must be -1 or between 2 and 30 seconds for WAN 3.0.')
        data['aspect_ratio'], data['resolution'], data['duration'] = (ar, res, duration)
        limits = {'reference_image_urls': 10, 'reference_video_urls': 5, 'reference_audio_urls': 5, 'reference_file_urls': 1, 'reference_link_urls': 1}
        for key, maximum in limits.items():
            data[key] = _urls(data.get(key), key, maximum=maximum)
        for key in ('first_frame_url', 'last_frame_url'):
            value = _url(data.get(key), key)
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        strict_frames = bool(data.get('first_frame_url') or data.get('last_frame_url'))
        reference_mode = any((data[key] for key in limits))
        if strict_frames and reference_mode:
            raise ValueError('WAN first/last-frame mode cannot be combined with reference inputs.')
        if data['reference_file_urls'] and data['reference_link_urls']:
            raise ValueError('WAN reference_file_urls and reference_link_urls are mutually exclusive.')
        data['audio'] = _bool(data.get('audio', True), 'audio')
        if 'seed' in data and data['seed'] not in (None, ''):
            seed = int(data['seed'])
            if not 0 <= seed <= 2147483647:
                raise ValueError('seed must be between 0 and 2147483647.')
            data['seed'] = seed
        else:
            data.pop('seed', None)
        nsfw = data.get('nsfw_checker', _cfg('kie.nsfw_checker_default', False))
        data['nsfw_checker'] = _bool(nsfw, 'nsfw_checker')
        return data

    def create_task(self, input_payload: dict[str, Any], callback_url: str | None=None, dry_run: bool=False, model: str | None=None) -> dict:
        selected_model = str(model or self.model or SEEDANCE_MODEL).strip()
        payload = {'model': selected_model, 'input': self.validate_input(input_payload, model=selected_model)}
        if callback_url:
            payload['callBackUrl'] = callback_url
        if dry_run:
            out = {'dry_run': True, 'endpoint': f'{self.base}/jobs/createTask', 'payload': payload}
            if 'nsfw_checker' in payload['input']:
                out['nsfw_checker'] = payload['input']['nsfw_checker']
            return out
        body = self._request('POST', '/jobs/createTask', json=payload)
        task_id = (body.get('data') or {}).get('taskId') if isinstance(body, dict) else None
        if not task_id:
            raise RuntimeError('Kie createTask returned no taskId.')
        out = {'task_id': task_id, 'status': 'submitted', 'model': selected_model, 'raw': body}
        if 'nsfw_checker' in payload['input']:
            out['nsfw_checker'] = payload['input']['nsfw_checker']
        return out

    def get_task(self, task_id: str) -> dict:
        if not task_id or any((ch not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for ch in task_id)):
            raise ValueError('Invalid Kie task id.')
        body = self._request('GET', '/jobs/recordInfo', params={'taskId': task_id})
        data = body.get('data') if isinstance(body, dict) else None
        if not isinstance(data, dict):
            raise RuntimeError('Kie recordInfo returned no task data.')
        state = str(data.get('state', '')).lower()
        if state and state not in STATES:
            raise RuntimeError(f'Unknown Kie task state: {state}')
        return data
