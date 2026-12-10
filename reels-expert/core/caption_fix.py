"""cap1128: a Reel whose burned-in captions are garbled gets them wiped off and is kept (Vincent 2026-11-28).

Vincent: "it need to look at the reels and see if the caption is usable, if its good we keep it if its caption are errors and shit
u have [clean] it"; his choice: "Good: keep. Bad: clean it".
  read  the render's burned-in words inside the source pack's caption bands vs her spoken words -> none | clean | garbled
        (autopost.caption_verdict: 60%+ of them her words = clean)
  fix   none / clean: keep the Reel as it is. garbled: wipe the bands with /usr/local/bin/caption-inpaint (OpenCV, free) through
        higgsfield_step._clean_clip (the same passes the Wan Video 1 gets), then read again: none / clean = keep the cleaned
        file; the wipe failed or it still reads garbled = hold (the Reel goes to the normal redo path).
A wipe is refused when the caption boxes cover more than MAX_BAND_SHARE of the frame height (a doorbell-cam timestamp read as a
caption makes a 0-100 % band; inpainting that smears the whole picture).
Used by autopost.caption (posting) and handoff_rescue.captions (bridge jobs blocked on captions). One home for the decision.
"""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

MAX_BAND_SHARE = 0.35   # TARGET: real caption lines are 3-8 % of the height each; more than a third is not captions
WORDS = ('Vincent 2026-11-28: "if its good we keep it if its caption are errors and shit u have [clean] it"; '
         'choice "Good: keep. Bad: clean it"')


def _caps(card: dict) -> list:
    import higgsfield_step as HS
    return HS._pack_captions(HS._code((card or {}).get("source_url") or ""))


def read(src, card: dict, spoken: list) -> tuple:
    """(verdict, words) for the burned-in text inside the SOURCE's caption bands on `src`. No captions in the pack, or a read that
    fails, = 'none' (QA that cannot read the render never blocks)."""
    try:
        import autopost as AP
        import higgsfield_step as HS
        import source_pack as SP
        caps = _caps(card)
        bands = HS._caption_bands(caps)
        if not bands:
            return "none", []
        words = []
        for cp in caps[:8]:
            t = (float(cp.get("start") or 0) + float(cp.get("end") or 0)) / 2
            im = SP._frame_or_none(str(src), t, 720)
            if im is None:
                continue
            for w in SP._read_text(im):
                y = w["y"] + w["h"] / 2
                if any(a <= y <= b for a, b in bands):
                    words.append(w["t"])
        v, _ = AP.caption_verdict(words, spoken)
        return v, words[:30]
    except Exception:  # noqa: BLE001
        return "none", []


def wipe(src, card: dict, key: str) -> tuple:
    """(cleaned file, '') or (None, why). Free: caption-inpaint over the pack's caption bands, the Wan Video 1 passes."""
    import higgsfield_step as HS
    try:
        caps = _caps(card)
        bands = HS._caption_bands(caps)
    except Exception as exc:  # noqa: BLE001
        return None, f"caption boxes not readable: {str(exc)[:120]}"
    if not bands:
        return None, "the source pack has no caption boxes to wipe"
    share = sum(b - a for a, b in bands)
    if share > MAX_BAND_SHARE:
        return None, f"the caption boxes cover {share:.0%} of the frame height; a wipe would smear the picture"
    try:
        import inspect
        _params = inspect.signature(HS._clean_clip).parameters
        if "max_width" in _params or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in _params.values()):
            out = HS._clean_clip(Path(src), key, caps, max_width=0)
        else:
            out = HS._clean_clip(Path(src), key, caps)
    except Exception as exc:  # noqa: BLE001  HS.Refused (inpaint failed) or a broken file
        return None, str(exc)[:200]
    if not out or Path(out) == Path(src) or not Path(out).is_file():
        return None, "caption inpaint gave no cleaned file"
    return Path(out), ""


def after_garbled(src, card: dict, key: str, reread) -> dict:
    """The garbled half of the rule: wipe, read again with `reread(path) -> (verdict, words)`, keep or hold."""
    out, why = wipe(src, card, key)
    if out is None:
        return {"action": "hold", "why": "caption wipe failed: " + why}
    v2, w2 = reread(out)
    if v2 == "garbled":
        return {"action": "hold", "why": "captions still garbled after the wipe (" + " ".join(map(str, w2[:8])) + ")",
                "path": out, "after": v2, "after_words": w2[:20]}
    return {"action": "cleaned", "path": out, "after": v2, "after_words": w2[:20]}


def fix(src, card: dict, spoken: list, key: str, wipe: bool = True) -> dict:   # noqa: F811  (`wipe` flag: dry runs only read)
    """{action: keep | cleaned | hold | would_wipe, verdict, words, path?, after?, why?}."""
    v, words = read(src, card, spoken)
    if v != "garbled":
        return {"action": "keep", "verdict": v, "words": words, "path": Path(src)}
    if not wipe:
        return {"action": "would_wipe", "verdict": v, "words": words}
    return {"verdict": v, "words": words, **after_garbled(src, card, key, lambda p: read(p, card, spoken))}
