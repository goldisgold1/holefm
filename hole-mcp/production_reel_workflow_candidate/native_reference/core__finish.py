from __future__ import annotations

def validate_seedance_output(video_path: str, expected_duration: float, aspect_ratio: str='9:16', duration_tolerance: float=1.25, ratio_tolerance: float=0.03) -> dict:
    """Fail closed when Seedance silently returns its defaults instead of the requested contract."""
    width, height = video_dimensions(video_path)
    actual_duration = video_duration(video_path)
    want_w, want_h = (int(x) for x in aspect_ratio.split(':', 1))
    want_ratio = want_w / want_h
    actual_ratio = width / height
    if abs(actual_ratio - want_ratio) > ratio_tolerance:
        raise RuntimeError(f'Seedance output contract failed: requested {aspect_ratio}, got {width}x{height} ({actual_ratio:.4f})')
    if expected_duration > 0 and abs(actual_duration - expected_duration) > duration_tolerance:
        raise RuntimeError(f'Seedance output contract failed: requested ~{expected_duration:.2f}s, got {actual_duration:.2f}s')
    return {'width': width, 'height': height, 'duration': round(actual_duration, 3), 'aspect_ratio': aspect_ratio}

def _ass_time(t: float) -> str:
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f'{h:d}:{m:02d}:{s:05.2f}'

def build_ass(chunks: list[dict], out_path: str, w: int=1080, h: int=1920, anchor_frac: float=0.62, font_name: str='TikTok Sans', font_size: int=54):
    """chunks: [{start,end,text}]. Positions captions at chest level (anchor_frac down)."""
    margin_v = int(h * (1 - anchor_frac))
    head = f'[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV\nStyle: Cap,{font_name},{font_size},&H00FFFFFF,&H00000000,&H80000000,1,1,3,1,2,60,60,{margin_v}\n\n[Events]\nFormat: Layer, Start, End, Style, Text\n'
    lines = [f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(c['end'])},Cap,,{str(c['text']).upper().replace(chr(10), ' ')}" for c in chunks]
    Path(out_path).write_text(head + '\n'.join(lines) + '\n', encoding='utf-8')
    return out_path
