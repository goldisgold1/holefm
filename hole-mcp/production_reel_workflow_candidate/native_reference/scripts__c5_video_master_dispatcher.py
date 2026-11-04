from __future__ import annotations

def _kie_payload(row: dict[str, Any], asset_url: Callable[[str], str]) -> dict[str, Any]:
    """Build the exact provider input; frame and reference modes never mix."""
    settings = dict(row.get('settings') or {})
    duration = int(settings.get('duration_seconds', settings.get('duration')))
    prompt = str((row.get('prompt') or {}).get('text') or '').strip()
    engine = row['normalized_engine']
    payload: dict[str, Any] = {'prompt': prompt, 'resolution': str(settings.get('resolution') or ('720P' if engine == 'wan3' else '720p')), 'aspect_ratio': str(settings.get('aspect_ratio') or '9:16'), 'duration': duration, 'nsfw_checker': bool(settings.get('nsfw_checker', False))}
    if engine == 'wan3':
        payload['resolution'] = payload['resolution'].upper()
        payload['audio'] = bool(settings.get('audio', True))
    else:
        payload['resolution'] = payload['resolution'].lower()
        payload['generate_audio'] = bool(settings.get('generate_audio', True))
    if row.get('method') == 'multimodal_reference':
        references = row.get('reference_assets') or {}
        for kind, field in (('images', 'reference_image_urls'), ('videos', 'reference_video_urls'), ('audios', 'reference_audio_urls')):
            payload[field] = [str(record['url']) if record.get('selector') == 'accepted_storyboard' else asset_url(str(record['path'])) for record in references.get(kind) or []]
    else:
        frame_path = Path(row['accepted_first_frame']['path'])
        payload['first_frame_url'] = asset_url(str(frame_path))
    return payload
