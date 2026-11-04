from __future__ import annotations

KIE_MAX_REFERENCE_VIDEO = Decimal('15')
KIE_MAX_INPUT_PLUS_OUTPUT = Decimal('30')

def decimal(value: Any) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f'invalid duration: {value!r}') from exc
    if not number.is_finite():
        raise ValueError(f'invalid duration: {value!r}')
    return number

def validate_reference_request(*, video_durations: list[Any], output_seconds: Any, image_count: int, first_frame_url: str | None=None, last_frame_url: str | None=None) -> list[str]:
    """Enforce Kie's live 2026-09-23 reference caps missing in KieClient.

    Source: https://kie.ai/wan3.0-video (1-15s/clip, <=15s total, input+output <=30s).
    """
    errors: list[str] = []
    try:
        durations = [decimal(item) for item in video_durations]
        output = decimal(output_seconds)
    except ValueError as exc:
        return [str(exc)]
    if not 1 <= len(durations) <= 5:
        errors.append('reference request requires 1-5 videos')
    if any((item < 1 or item > KIE_MAX_REFERENCE_VIDEO for item in durations)):
        errors.append('each reference video must be 1-15 seconds')
    total = sum(durations, Decimal(0))
    if total > KIE_MAX_REFERENCE_VIDEO:
        errors.append('combined reference-video input exceeds 15 seconds')
    if output != int(output) or not 2 <= output <= 30:
        errors.append('WAN output duration must be an integer 2-30 seconds')
    if total + output > KIE_MAX_INPUT_PLUS_OUTPUT:
        errors.append('input-video duration plus output exceeds 30 seconds')
    if not 1 <= image_count <= 10:
        errors.append('reference image count must be 1-10')
    if first_frame_url or last_frame_url:
        errors.append('first/last-frame mode cannot be combined with reference arrays')
    return errors
