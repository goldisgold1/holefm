"""Source pack + render check (Vincent 2026-11-09 "we need a reliable way that Producer can watch the video proeprly", "Yes, build both").

No bot plays a video: it reads stills. So the server builds, once per source, what a worker needs in place of watching:
timeline sheet with timestamps, cut times, camera, exact words from the AUDIO (Whisper; captions are never treated as speech). The cut list finds hard cuts, not fades, so the sheet stays the source of truth.
After a render it builds a side-by-side of source and Reel at the same seconds, with a free face check on each Reel frame.

Parts: this module owns state/source_packs.json and /var/lib/reel-sources/packs. Host only (reels-source-pack.timer, every 5 min).
Fails soft: nothing here spends, posts, blocks or gates. No pack = the row simply has none. Limits: PACK_LIMIT and COMPARE_LIMIT a run, MAX_SHEET frames a sheet.
Whisper shares the worker's one-at-a-time lock: busy = next run, the Reel brief's words stand in, labelled.
    python -m core.source_pack run | pack CODE | compare SOURCE_FILE REEL_FILE OUT.jpg
"""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import calendar
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "source_packs.json"
LOCK = ROOT / "state" / ".source_packs.lock"
PACKS = Path("/var/lib/reel-sources/packs")
SLOT_STATE = ROOT / "state" / "slot_ready_state.json"   # ap1129 FAC: read only (slot_ready owns it)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
PACK_LIMIT, COMPARE_LIMIT, MAX_SHEET, COL, W = 4, 4, 48, 6, 240
# Coder 2026-11-09: TimeoutStartSec is 900. MEASURED today: a pack 1.5-4 min, a compare about 1 min. Start no new pack after PACK_BUDGET_S, no new compare after RUN_BUDGET_S (TARGET); the rest waits for the next run.
PACK_BUDGET_S, RUN_BUDGET_S, FAIL_WAIT_S = 420, 660, 21600   # FAIL_WAIT_S: a source that failed waits 6 h (TARGET) so it cannot take the front of every run
TIMEOUT_WAIT_S = 600   # [coder-1119 tw] first 3 timeouts of a source: retry after 10 min, then FAIL_WAIT_S
PACK_MAX_FAILS = 5     # blocks-1202: a source whose pack failed this many times is given up (no more tries until the file changes);
                       # slot_ready.inputs_check then takes the next source instead of waiting on it forever (TARGET)
PAIRS, FACE_BAR = 8, 0.40   # same mark as usr_frame.face_max_distance; GUESS until real renders run


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("packs", {})
    d.setdefault("compares", {})
    d.setdefault("failures", {})
    d.setdefault("compare_fails", {})   # fixes2-1130: {compare key: {output, cause, count, first_at, last_at, held}}
    return d


def _update(fn) -> None:
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        d = load()
        fn(d)
        fd, tmp = tempfile.mkstemp(dir=str(STORE.parent), prefix=".source_packs_")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STORE)


def _duration(path: str) -> float:
    """Seconds of picture. The container length can run past the last frame when the audio is longer, and a frame asked for there does not exist."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration:format=duration", "-of", "json", path], capture_output=True, text=True, timeout=60).stdout
    info = json.loads(out or "{}")
    for v in [(info.get("streams") or [{}])[0].get("duration"), (info.get("format") or {}).get("duration")]:
        try:
            if float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            pass
    return 0.0


def _frame(path: str, at: float, width: int):
    from PIL import Image
    with tempfile.NamedTemporaryFile(suffix=".jpg") as t:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", path, "-frames:v", "1", "-vf", f"scale={width}:-2", t.name], check=True, timeout=60)
        im = Image.open(t.name).convert("RGB")
        im.load()
    return im


def _frame_or_none(path: str, at: float, width: int):
    """A sample that cannot be read is skipped; one bad frame must not lose the whole pack."""
    from PIL import UnidentifiedImageError
    try:
        return _frame(path, at, width)
    except (UnidentifiedImageError, subprocess.CalledProcessError):
        return None


def _label(im, text: str, colour=(255, 255, 255)):
    from PIL import ImageDraw, ImageFont
    dr = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype(FONT, 18)
    except OSError:
        font = ImageFont.load_default()
    box = dr.textbbox((6, 6), text, font=font)
    dr.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill=(0, 0, 0))
    dr.text((6, 6), text, fill=colour, font=font)
    return im


def sheet_times(dur: float, cuts: list) -> list[float]:
    """2 a second under 15 s, else 1 a second, plus each side of a cut; never more than MAX_SHEET."""
    step = 0.5 if dur <= 15 else 1.0
    times = {round(i * step, 2) for i in range(int(dur / step) + 1) if i * step < max(dur - 0.05, 0.05)}
    for c in cuts:
        at = float(c.get("at_s") or 0)
        times |= {round(max(at - 0.25, 0), 2), round(min(at + 0.25, max(dur - 0.05, 0)), 2)}
    out = sorted(times)
    if len(out) > MAX_SHEET:
        keep = {round(float(c.get("at_s") or 0), 2) for c in cuts}
        stride = len(out) / MAX_SHEET
        out = sorted({out[int(i * stride)] for i in range(MAX_SHEET)} | {t for t in out if any(abs(t - k) <= 0.26 for k in keep)})
    return out


def make_sheet(path: str, times: list[float], out: Path, cuts: list | None = None) -> None:
    from PIL import Image
    near = [float(c.get("at_s") or 0) for c in cuts or []]
    tiles = []
    for t in times:
        im = _frame_or_none(path, t, W)
        if im is None:
            continue
        tiles.append(_label(im, f"{t:g}s" + (" CUT" if any(abs(t - c) <= 0.26 for c in near) else ""), (255, 210, 60) if any(abs(t - c) <= 0.26 for c in near) else (255, 255, 255)))
    if not tiles:
        raise ValueError("no frame could be read")
    h = max(i.height for i in tiles)
    rows = (len(tiles) + COL - 1) // COL
    sheet = Image.new("RGB", (COL * W, rows * h), (20, 20, 20))
    for n, im in enumerate(tiles):
        sheet.paste(im, ((n % COL) * W, (n // COL) * h))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=82)
    os.chmod(out, 0o644)


def _words(path: str, code: str) -> tuple[list, str]:
    """Words from the audio. Busy lock = the Reel brief's words, labelled, and another try next run."""
    import prepub_transcript as PT
    fh = None
    try:
        fh = PT._asr_lock()
        import finish as F
        return F._whisper_chunks(path, words_per_chunk=12), "audio"
    except PT._AsrBusy:
        pass
    except Exception as exc:  # noqa: BLE001
        print(f"whisper failed {code}: {type(exc).__name__}: {str(exc)[:160]}")
    finally:
        if fh:
            fh.close()
    try:
        import reel_factory as RF
        w = (RF.brief(code) or {}).get("transcript") or []
        return w, ("brief" if w else "none")
    except Exception:  # noqa: BLE001
        return [], "none"


def _camera(path: str, code: str) -> str:
    import usr_frame as UF
    known = UF._read(UF.CAMERA, {}) or {}
    if (known.get(code) or {}).get("kind"):
        return known[code]["kind"]
    out = subprocess.run(["/usr/bin/python3", str(ROOT / "core" / "camera_motion.py"), path], capture_output=True, text=True, timeout=90)
    return json.loads(out.stdout).get("kind") or "unknown"


PACK_VERSION = 3   # 3 (Coder 2026-11-10 shotcuts): source cuts with their own pass, white-caption OCR, people per shot with unknown, Image 1's shot
MIN_SHOT = 0.6
# Source-cut pass (Coder 2026-11-10). prepub_stitch.analyze is tuned for stitches in OUR renders (CUT_MIN 14, ratio 6 x rolling median) and misses a cut inside fast handheld motion (Dc7ZhI5pGwC 2.13 s: diff 67, ratio 5.6).
# Here a cut = a one-frame jump of at least SRC_CUT_MIN grey levels AND SRC_CUT_RATIO x the biggest difference among the 4 frames each side (a whip pan or a sustained move is not a one-frame spike). Numbers: coder-changes.log.
SRC_CUT_MIN, SRC_CUT_RATIO, SRC_NEIGHBOURS, SRC_EDGE_S = 30.0, 3.0, 4, 0.25
WORD_CONF = 70
MAX_WINDOWS = 24


def shots_of(dur: float, cuts: list) -> list[dict]:
    """Cut times -> shots. A cut closer than MIN_SHOT to the last one or to the ends is ignored: no real shot lasts that short."""
    points, last = [0.0], 0.0
    for c in sorted(float(x.get("at_s") or 0) for x in cuts):
        if c - last >= MIN_SHOT and dur - c >= MIN_SHOT:
            points.append(round(c, 2))
            last = c
    points.append(round(dur, 2))
    return [{"n": i + 1, "start": points[i], "end": points[i + 1]} for i in range(len(points) - 1)]


def source_cuts(fr, fps: float) -> list[dict]:
    """Hard cuts of a SOURCE video from grey frames (see SRC_CUT_*). Same output shape as prepub_stitch cuts."""
    import numpy as np
    f = fr.astype(np.int16)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    n, edge, out = len(d), int(SRC_EDGE_S * fps), []
    for i in range(edge, n - edge):
        if d[i] < SRC_CUT_MIN:
            continue
        nb = np.concatenate([d[max(0, i - SRC_NEIGHBOURS):i], d[i + 1:i + 1 + SRC_NEIGHBOURS]])
        ratio = float(d[i]) / (float(nb.max()) + 1.0) if nb.size else 0.0
        if ratio >= SRC_CUT_RATIO:
            out.append({"at_s": round((i + 1) / fps, 2), "hard": True, "diff": round(float(d[i]), 1), "ratio": round(ratio, 2)})
    return out


def merge_cuts(*lists) -> list[dict]:
    """One list, sorted, a cut within 0.3 s of an earlier one dropped."""
    out: list[dict] = []
    for c in sorted((c for l in lists for c in l), key=lambda c: float(c.get("at_s") or 0)):
        if not out or float(c["at_s"]) - float(out[-1]["at_s"]) >= 0.3:
            out.append(c)
    return out


def _read_text(im) -> list[dict]:
    """Words tesseract is sure of, with boxes as fractions of the frame. Two passes: the frame as is, and white text only (a burned-in caption is white with an outline: threshold, black on white, 2x)."""
    import numpy as np
    from PIL import Image
    g = np.array(im.convert("L").resize((im.width * 2, im.height * 2)))
    white = Image.fromarray(np.where(g > 225, 0, 255).astype(np.uint8))
    words = _tess(im)
    for w in _tess(white):
        if sum(ch.isalnum() for ch in w["t"]) < 3:   # the white pass is noisy on bright scenery: short bits only count when the plain pass saw them too
            continue
        if not any(o["t"].lower() == w["t"].lower() and abs(o["x"] - w["x"]) < 0.04 and abs(o["y"] - w["y"]) < 0.04 for o in words):
            words.append(w)
    return words


def _tess(im) -> list[dict]:
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        im.save(f.name)
        out = subprocess.run(["tesseract", f.name, "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=60,
                             env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout   # [coder-1128 omp] multi-thread OCR stalls minutes on a busy server; 1 thread = ~1 s
    words = []
    for row in out.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        txt = c[11].strip()
        if conf >= WORD_CONF and sum(ch.isalnum() for ch in txt) >= 2:
            x, y, w, h = int(c[6]), int(c[7]), int(c[8]), int(c[9])
            words.append({"t": txt, "x": x / im.width, "y": y / im.height, "w": w / im.width, "h": h / im.height})
    return words


def _letters(t: str) -> int:
    return sum(ch.isalpha() for ch in t)


def _caption_lines_only(samples: list[dict], printed: set) -> list[dict]:
    """[Coder 20261118 caption-ocr] A caption is a LINE of words: two or more real words (3+ letters) on one row of a frame, row after row at the same height.
    Price signs ($99), numbers and odd bits on the edges are not (Dcrh3CMy2r1: store signs made one band y 0.25-0.70). Words that are not on such a row are dropped, a lone word
    only stays when it sits at the height of the caption rows. A source with no such row at all (captions of one word at a time) is left as it was."""
    good, rows_of = [], []
    for s in samples:
        ws = sorted((w for w in s["words"] if w["t"].lower() not in printed), key=lambda w: w["y"] + w["h"] / 2)
        rows, cur = [], []
        for w in ws:
            y = w["y"] + w["h"] / 2
            if cur and y - cur[-1][0] > 0.025:
                rows.append(cur)
                cur = []
            cur.append((y, w))
        if cur:
            rows.append(cur)
        rows_of.append(rows)
        for r in rows:
            if sum(1 for _, w in r if _letters(w["t"]) >= 3) >= 2:
                good.append(sum(y for y, _ in r) / len(r))
    if not good:
        return samples
    out = []
    for s, rows in zip(samples, rows_of):
        keep = []
        for r in rows:
            line = sum(1 for _, w in r if _letters(w["t"]) >= 3) >= 2
            anchor = any(_letters(w["t"]) >= 3 and any(abs(y - g) <= 0.03 for g in good) for y, w in r)   # a lone word at the caption height; its short mates ('up', 'me') stay with it
            for y, w in r:
                if line or (anchor and _letters(w["t"]) >= 2):
                    keep.append(w)
        ids = {id(w) for w in keep}
        out.append({**s, "words": [w for w in s["words"] if w["t"].lower() in printed or id(w) in ids]})
    return out


def caption_windows(samples: list[dict]) -> list[dict]:
    """samples = [{at, words}]. Captions come and go or change; a word that stays on most frames while moving is printed on something, like a top or a sign, and stays sharp."""
    n = max(len(samples), 1)
    seen: dict = {}
    for s in samples:
        for w in s["words"]:
            seen.setdefault(w["t"].lower(), []).append(w)
    printed = set()
    for t, ws in seen.items():
        xs, ys = [w["x"] + w["w"] / 2 for w in ws], [w["y"] + w["h"] / 2 for w in ws]
        moves = max(max(xs) - min(xs), max(ys) - min(ys)) > 0.03
        if len(ws) >= n * 0.5 and moves:
            printed.add(t)
    samples = _caption_lines_only(samples, printed)
    # Captions sit in one band of the frame and keep changing. A band that only ever shows one word, or bits of it, is printed on something: leave it sharp.
    bands: dict = {}
    for s in samples:
        for w in s["words"]:
            if w["t"].lower() not in printed:
                bands.setdefault(int((w["y"] + w["h"] / 2) / 0.08), []).append(w)
    keep = set()
    for b, ws in bands.items():
        toks = sorted({"".join(ch for ch in w["t"].lower() if ch.isalnum()) for w in ws}, key=len, reverse=True)
        whole = []
        for t in toks:
            if t and not any(t in o for o in whole):
                whole.append(t)
        xs = [w["x"] + w["w"] / 2 for w in ws]
        wide = any(len(r) >= 3 and max(w["x"] + w["w"] for w in r) - min(w["x"] for w in r) >= 0.3 for r in ([w for w in smp["words"] if w["t"].lower() not in printed and int((w["y"] + w["h"] / 2) / 0.08) == b] for smp in samples))   # a sentence across the frame in one sample (burned-in caption; OCR junk can merge words and hide the count above)
        if len(whole) >= 3 or wide or (len(ws) >= 2 and max(xs) - min(xs) <= 0.03 and (b <= 2 or b >= 9)):
            keep.add(b)
    wins: list[dict] = []
    step = samples[1]["at"] - samples[0]["at"] if len(samples) > 1 else 0.5
    for s in samples:
        ws = [w for w in s["words"] if w["t"].lower() not in printed and int((w["y"] + w["h"] / 2) / 0.08) in keep]
        if not ws:
            continue
        x0, y0 = min(w["x"] for w in ws), min(w["y"] for w in ws)
        x1, y1 = max(w["x"] + w["w"] for w in ws), max(w["y"] + w["h"] for w in ws)
        a, b = max(s["at"] - step / 2, 0), s["at"] + step / 2
        if wins and a - wins[-1]["end"] < step and abs(wins[-1]["y0"] - y0) < 0.08:
            o = wins[-1]
            o.update(end=b, x0=min(o["x0"], x0), y0=min(o["y0"], y0), x1=max(o["x1"], x1), y1=max(o["y1"], y1), text=(o["text"] + " " + " ".join(w["t"] for w in ws))[:300])
        else:
            wins.append({"start": a, "end": b, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "text": " ".join(w["t"] for w in ws)[:300]})
    return wins


def _people(im) -> int:
    import numpy as np
    import face_check as FC
    det, _, _ = FC._load()
    return len(det(np.array(im), 1))   # upsampled once: sees the crowd / man on the couch of DfTOIYTtkTC; a profile or kissing face is still missed, so 0 = "no face found", not "nobody"


# ap1129 FAC (Nov 29): ONE tesseract call that stalled past 60 s on the loaded server threw the whole pack away (Nov 28 18:13-22:28:
# 13 runs in a row built 0 packs) and 3 live paid jobs sat at awaiting_source until the Producer blocked them. A stalled sample is
# tried once more; if it stalls again it is unread and borrows the words of the samples next to it (both sides), so a caption is
# over-masked, never under-masked. More than OCR_UNREAD_MAX of the samples unread = the build fails exactly as before.
OCR_UNREAD_MAX = 0.10   # share of samples (at least 1). TARGET: 1 in 10 at 0.5 s steps = one 0.5 s gap inside a caption line


def _read_text_retry(im):
    for i in range(2):
        try:
            return _read_text(im)
        except subprocess.TimeoutExpired:
            if i:
                return None


def _fill_unread(samples: list[dict]) -> None:
    bad = [i for i, x in enumerate(samples) if x["words"] is None]
    if not bad:
        return
    if len(bad) > max(1, int(len(samples) * OCR_UNREAD_MAX)):
        raise subprocess.TimeoutExpired(cmd=["tesseract"], timeout=60, output=f"{len(bad)} of {len(samples)} samples unread (OCR stalled twice)")
    for i in bad:
        near = [samples[j]["words"] for j in (i - 1, i + 1) if 0 <= j < len(samples) and samples[j]["words"] is not None]
        samples[i]["words"] = [dict(w) for ws in near for w in ws]
        samples[i]["unread"] = True


def scan(path: str, dur: float, shots: list[dict]) -> dict:
    """Read each sample once: text for the captions, faces for how many people each shot has."""
    samples, step = [], (0.5 if dur <= 15 else 1.0)
    t = 0.0
    while t < dur - 0.05 and len(samples) < 60:
        im = _frame_or_none(path, t, 720)
        if im is None:
            t += step
            continue
        people = None
        try:
            people = _people(im)
        except Exception:  # noqa: BLE001  an error stays unknown (None), never a silent 1
            pass
        samples.append({"at": round(t, 2), "words": _read_text_retry(im), "people": people})
        t += step
    _fill_unread(samples)   # ap1129 FAC: a stalled OCR sample borrows its neighbours' words; too many unread = TimeoutExpired as before
    for s in shots:
        seen = [x["people"] for x in samples if s["start"] <= x["at"] < s["end"] and x["people"] is not None]
        s["people"] = max(seen) if seen else None   # None = unknown; 0 = no face found (turned away or in profile)
    wins = [w for w in caption_windows(samples) if any(sum(ch.isalnum() for ch in t) >= 3 for t in w["text"].split())]   # 'a7', 'Ne Se' are noise, not a caption
    return {"windows": wins, "shots": shots, "size": _frame(path, 0, 720).size, "ocr_unread": sum(1 for x in samples if x.get("unread"))}


def _words_in(words: list, a: float, b: float) -> str:
    return " ".join(str(w.get("text") or "").strip() for w in words if a - 0.01 <= float(w.get("start") or 0) < b).strip()


def video_prompt(p: dict, frame_t: float | None = None, bc: dict | None = None, director: list | None = None) -> str | None:
    """[models-1111] bc = another model's identity words (core/higgsfield_step.brand_core(model)); none = the first model."""
    import higgsfield_step as _HSM
    return _HSM._renamed(_video_prompt(p, frame_t, director), bc)


def _video_prompt(p: dict, frame_t: float | None = None, director: list | None = None) -> str | None:
    """The whole video prompt, built by the server (Alibaba's Wan 3 guide: name the replacement directly, say what each material does, 'Shot 1 [0-3s]' + 'hard cut' for cuts, 'Generate single shot' for one take, she says: "line", Lip sync, say 'No dialogue' when silent, short exclusions). None = no usable words yet: the worker writes it from the template."""
    if not p or p.get("version", 1) < 2 or p.get("words_from") == "none":
        return None
    import higgsfield_step as HS
    legend = HS.prompt_template().split("\n\n")[0]
    words = p.get("words") or []
    shots = p.get("shots") or [{"n": 1, "start": 0, "end": p.get("duration_s")}]
    def _others(s) -> bool:   # more than one face, or none found / unknown: someone else cannot be ruled out
        n = s.get("people")
        return n is None or int(n) != 1
    anyone = any(_others(s) for s in shots)
    pose = "starting in the exact pose of Image 1"
    at = next((s["n"] for s in shots if frame_t is not None and s["start"] <= float(frame_t) < s["end"]), 1)
    who = f"Replace the woman in Video 1 with {_N1} (Images 1-4). Same movement, gestures, timing, camera and words as Video 1"
    who += ". " if len(shots) > 1 else f", {pose}. "
    who += f"{_N1} is the woman in every shot, including right after every cut; no other woman takes her place at any point."
    who += "" if anyone else " No new people."
    body = []
    if len(shots) == 1:
        body.append("Generate single shot. NO CAPTIONS. " + who + (" Anyone else in Video 1 stays as they are." if anyone else ""))
        said = " ".join(str(w.get("text") or "").strip() for w in words).strip()
        body.append(f'Same spoken words as Video 1, from the same speakers: "{said}" Lip sync.' if said else "No dialogue.")
    else:
        body.append(f"Generate {len(shots)} shots, cut exactly where Video 1 cuts. NO CAPTIONS. " + who)
        for i, s in enumerate(shots):
            said = _words_in(words, s["start"], s["end"])
            line = f"Shot {s['n']} [{s['start']:g}-{s['end']:g}s]: {_N1}, as Video 1 at this moment" + (f", {pose}" if s["n"] == at else "") + ". NO CAPTIONS."
            line += " Anyone else in Video 1 stays as they are in this shot." if _others(s) else ""
            line += (f' Spoken here, same speakers as Video 1: "{said}" Lip sync.' if said else " No dialogue in this shot.")
            body.append(line + (" Hard cut." if i < len(shots) - 1 else ""))
    body.append(f"Her face and {HS.brand_core()['hair']} stay exactly as in Images 2, 3 and 4 in every frame, also when she turns her head, with no orange, copper or ginger tones.")
    if p.get("captions"):
        body.append("Video 1 has captions burned into the picture. Do not copy them: they are not part of the video. NO CAPTIONS.")
    if director:   # director-1130 (Vincent: "The prompt should be simple", "what oufit she will be wearing", the extra element named): the
        # director's plain lines (core/reel_director: it watched Video 1 and looked at Image 1) go right after the first line, and
        # the repeated NO CAPTIONS go: the legend and the last line still say it
        body = [b.replace(" NO CAPTIONS.", "") for b in body]
        body[1:1] = [str(x).strip() for x in director if str(x).strip()]
    body.append(HS.NO_TEXT_LINE + " NO CAPTIONS. No face distortion.")
    return legend + "\n\n" + "\n".join(body)


def build(code: str, path: str) -> dict:
    import prepub_stitch as PS
    fr, fps = PS.frames(Path(path))
    res = PS.analyze(fr, fps)
    cuts = merge_cuts([{"at_s": c.get("at_s"), "hard": bool(c.get("hard"))} for c in res.get("cuts") or []], source_cuts(fr, fps))
    dur = _duration(path)
    sheet = PACKS / code / "timeline.jpg"
    make_sheet(path, sheet_times(dur, cuts), sheet, cuts)
    old = load()["packs"].get(code) or {}
    if old.get("words_from") == "audio" and old.get("words") is not None and old.get("source_mtime") == int(Path(path).stat().st_mtime):
        words, source = old["words"], "audio"   # same file, words already from the audio: no second Whisper run (a rebuild of all packs stays short)
    else:
        words, source = _words(path, code)
    shots = shots_of(dur, cuts)
    seen = scan(path, dur, shots)
    caps = seen["windows"]
    extra = {}
    if old.get("corrected"):   # a hand-corrected pack (DfTOIYTtkTC): the new build may only add, never lose what a person fixed
        extra["corrected"] = old["corrected"]
        if len(old.get("shots") or []) == len(shots):
            for a, b in zip(shots, old["shots"]):
                if b.get("people") is not None and (a.get("people") is None or int(b["people"]) > int(a["people"])):
                    a["people"] = b["people"]
        if len(old.get("captions") or []) > len(caps):
            caps = old["captions"]
    return {**extra, "code": code, "version": PACK_VERSION, "built_at": _now(), "duration_s": round(dur, 2), "sheet": str(sheet), "takes": "one_take" if len(shots) == 1 else "has_cuts", "cuts": cuts, "shots": shots,
            "captions": caps, "ocr_unread": int(seen.get("ocr_unread") or 0),
            "reset": bool(res.get("reset")), "camera": _camera(path, code), "words": words, "words_from": source, "source_mtime": int(Path(path).stat().st_mtime)}


def prompt_for(code: str | None, frame_t: float | None = None, bc: dict | None = None, director: list | None = None) -> str | None:
    """frame_t = the second of the source Image 1 was taken from (USR audit source_frame_t); None = shot 1."""
    try:
        return video_prompt(load()["packs"].get(code or ""), frame_t, bc, director)
    except Exception:  # noqa: BLE001
        return None


def row(code: str | None, ttl: int = 21600) -> dict | None:
    """What goes on a job row. Never raises: a missing pack costs nothing."""
    try:
        p = load()["packs"].get(code or "")
        if not p or not Path(p["sheet"]).is_file():
            return None
        import higgsfield_step as HS
        takes = "one continuous take" if p["takes"] == "one_take" else "cuts at " + ", ".join(f"{s['start']:g}s" for s in (p.get("shots") or [])[1:13]) if p.get("shots") else "cuts at " + ", ".join(f"{c['at_s']}s" for c in p["cuts"][:12])
        return {"timeline_sheet": HS.media_link(p["sheet"], ttl)["url"], "duration_s": p["duration_s"], "takes": takes, "camera": p["camera"], "spoken_words": " ".join(str(w.get("text") or "").strip() for w in p["words"]).strip(),
                "words_timed": p["words"][:60], "words_from": p["words_from"], "shots": p.get("shots"), "captions_on_source": [c.get("text") for c in (p.get("captions") or [])][:12],
                "prompt_ready": video_prompt(p),
                "how_to_use": "This is how you watch the source: read timeline_sheet in time order (each still shows its second, CUT marks a cut). Text burned into the picture is a caption, never speech: the words are spoken_words, taken from the audio. Put spoken_words in the prompt's quotes exactly."
                              + ({"audio": "", "none": " No spoken words known yet: a newer pack adds them. Check the source audio before writing that nobody speaks."}.get(p["words_from"], " These words are from the Reel brief, not the audio, because Whisper was busy; a newer pack replaces them."))}
    except Exception:  # noqa: BLE001
        return None


def compare(source: str, reel: str, out: Path) -> dict:
    """Source on top, Reel below, at the same seconds, plus the free face check on each Reel frame."""
    from PIL import Image
    ds, dr = _duration(source), _duration(reel)
    dur = min(ds, dr)
    times = [round(dur * (i + 0.5) / PAIRS, 2) for i in range(PAIRS)]
    width = 200
    top, bottom, faces = [], [], []
    try:
        import face_check as FC
    except Exception:  # noqa: BLE001
        FC = None
    for t in times:
        top.append(_label(_frame(source, t, width), f"source {t:g}s"))
        im = _frame(reel, t, width * 2)
        dist = None
        if FC:
            try:
                with tempfile.NamedTemporaryFile(suffix=".jpg") as f:
                    im.save(f.name, quality=90)
                    dist = FC.distance(f.name)
            except Exception:  # noqa: BLE001
                dist = None
        faces.append({"at_s": t, "distance": dist})
        small = im.resize((width, int(im.height * width / im.width)))
        bad = dist is not None and dist > FACE_BAR
        bottom.append(_label(small, f"ours {t:g}s" + (" FACE?" if bad else ""), (255, 90, 90) if bad else (255, 255, 255)))
    h1, h2 = max(i.height for i in top), max(i.height for i in bottom)
    sheet = Image.new("RGB", (PAIRS * width, h1 + h2 + 6), (20, 20, 20))
    for n in range(PAIRS):
        sheet.paste(top[n], (n * width, 0))
        sheet.paste(bottom[n], (n * width, h1 + 6))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=84)
    os.chmod(out, 0o644)
    seen = [f["distance"] for f in faces if f["distance"] is not None]
    return {"sheet": str(out), "at": _now(), "faces": faces, "worst_face": max(seen) if seen else None, "face_flag": bool(seen and max(seen) > FACE_BAR),
            "no_face_frames": sum(f["distance"] is None for f in faces), "source_s": round(ds, 2), "reel_s": round(dr, 2)}


def reel_model(c: dict) -> str | None:
    """ap1129 D4 (model isolation): the model a finished Reel is for, from its Test (stamped at the Test's start) or its account
    (prepub_transcript.candidates carries both). One model on the server = her. None = cannot be known."""
    try:
        import models as _MD
        return _MD.for_audit({"test_id": c.get("test_id")}, {"profile_id": c.get("profile_id")})
    except Exception:  # noqa: BLE001
        return None


def compare_for_model(c: dict, source: str, reel: str, out: Path) -> dict:
    """compare() with the face marks measured against HER pictures (models.working_for). It used to run with no model set, which
    logs "face check with no model" and would raise in enforce mode. No model known = today's call (logged, refused in enforce)."""
    mid = reel_model(c)
    import models as _MD   # lights2-1202 C-LH41: no model with two models = NoModel (a counted compare failure), never unscoped
    with _MD.working_for(mid):
        return compare(source, reel, out)


def compare_key(ec_id: str, rv_id: str) -> str:
    """Draft cards all use RV id NEW-RV1, so an RV id alone is not unique."""
    return f"{ec_id}|{rv_id}"


def compare_for(rv_id: str, ec_id: str = "") -> dict | None:
    """For a Review card. Never raises."""
    try:
        c = load()["compares"].get(compare_key(ec_id, rv_id))
        return c if c and Path(c["sheet"]).is_file() else None
    except Exception:  # noqa: BLE001
        return None


def _wanted_codes() -> list[str]:
    """Sources in live work first, then people's picks. Downloaded ones only."""
    import source_supply as SS
    import usr_frame as UF
    audits = sorted(UF.load()["audits"].values(), key=lambda a: str(a.get("created_at")), reverse=True)
    out = []
    for a in audits[:60]:
        if a.get("status") in ("skipped",):
            continue
        try:
            c = UF._code(UF._card(a["ec_id"]).get("source_url") or "")
        except Exception:  # noqa: BLE001
            c = None
        if c and c not in out:
            out.append(c)
    try:   # ap1129 FAC: the next jobs' sources (ready slot cards) before people's picks, so the pack exists BEFORE the paid first frame
        for sl in (json.loads(SLOT_STATE.read_text(encoding="utf-8")).get("slots") or {}).values():
            c = sl.get("source") if isinstance(sl, dict) and sl.get("ready") and not sl.get("hold") else None
            if c and c not in out:
                out.append(str(c))
    except (OSError, ValueError, AttributeError):
        pass   # an unreadable slot file never stops a run: audits + picks as before
    try:   # blocks-1202: sources a card or slot WAITS on (inputs gate: slot_ready.inputs_check), before people's picks. A slot held
        # for its pack was never wanted here (only ready slots were), so with require_pack on it would wait forever.
        import slot_ready as _SR
        for c in list(_SR.wanted_inputs()) + list(_SR.wanted()):
            if c and c not in out:
                out.append(str(c))
    except Exception:  # noqa: BLE001  an unreadable want list never stops a run
        pass
    out += [c for c in SS.person_picks() if c not in out]
    return out


def gave_up(fl: dict | None, mtime: int | None = None) -> bool:
    """blocks-1202: True when this source's pack failed PACK_MAX_FAILS times on the same file (a new download starts again)."""
    fl = fl or {}
    if int(fl.get("count") or 0) < PACK_MAX_FAILS:
        return False
    return mtime is None or fl.get("source_mtime") in (None, mtime)


# ---- fixes2-1130 item 3: a compare that fails the same way again and again stops and is held with its reason -------------------
# MEASURED Nov 27-30 (journal reels-source-pack): the same 3 cards failed the compare 47 times each ("moov atom not found") and the
# unit exited 0. Root cause: their card output is the bridge job PAGE, not a video (the pre-Nov 28 attach bug, core/video_link), the
# compare downloaded the page and ffmpeg refused it; compares kept no failure memory (packs do: failures / FAIL_WAIT_S), so every
# 5-min run retried them and they took 3 of the 4 compare slots. Now: a non-video output is never downloaded, and the same card + same
# output + same cause `repeat_fail_n` times in a row (core/factory_settings, default 3) = held: no more tries until the output changes.
_TMP_PATH = re.compile(r"/\S*?tmp[\w-]+(\.\w+)?")


def fail_cause(exc_or_text) -> str:
    """A failure's cause with the run-specific parts (temp file names) taken out, so the same fault reads the same every run."""
    t = exc_or_text if isinstance(exc_or_text, str) else f"{type(exc_or_text).__name__}: {exc_or_text}"
    return re.sub(r"0x[0-9a-fA-F]+", "0x", _TMP_PATH.sub("<tmp>", str(t)))[:200]


def repeat_n() -> int:
    try:
        import factory_settings as _FS
        return int(_FS.get("repeat_fail_n"))
    except Exception:  # noqa: BLE001
        return 3


def note_compare_fail(s: dict, key: str, output: str, cause: str, n: int, now: str | None = None) -> dict:
    """Count one failed compare in store `s` (pure on the dict). A new output or a new cause starts the count again."""
    prev = s.setdefault("compare_fails", {}).get(key) or {}
    same = prev.get("output") == output and prev.get("cause") == cause
    count = int(prev.get("count") or 0) + 1 if same else 1
    row = {"output": output, "cause": cause, "count": count, "first_at": prev.get("first_at") if same else (now or _now()),
           "last_at": now or _now(), "held": count >= n}
    s["compare_fails"][key] = row
    return row


def compare_held(d: dict, key: str, output: str) -> dict | None:
    """The held row when this card's compare is held for THIS output (a new output is tried again), else None."""
    row = (d.get("compare_fails") or {}).get(key) or {}
    return row if row.get("held") and row.get("output") == output else None


def run(log=print, clock=time.monotonic) -> dict:
    import higgsfield_step as HS
    res = {"packs": 0, "compares": 0, "errors": 0, "held": 0}
    d = load()
    n_rep = repeat_n()
    started = clock()
    for code in sorted(_wanted_codes(), key=lambda c: c in d["packs"]):   # sources with no pack before retries
        if res["packs"] >= PACK_LIMIT:
            break
        if clock() - started >= PACK_BUDGET_S:
            log("pack budget used; the rest waits for the next run")
            break
        old = d["packs"].get(code)
        if old and old.get("words_from") == "audio" and old.get("version", 1) >= PACK_VERSION:
            continue
        _fl = d["failures"].get(code) or {}
        _wait = FAIL_WAIT_S
        if "TimeoutExpired" in str(_fl.get("error") or "") and int(_fl.get("count") or 0) <= 3:
            _wait = TIMEOUT_WAIT_S   # [coder-1119 tw] an OCR/ffmpeg timeout on a busy server is not a bad source: retry soon (EC37, EC21 waited 6 h)
        if time.time() - float(_fl.get("ts") or 0) < _wait:
            continue
        f = None
        try:
            f = HS._ro().find_media("ig:" + code)
            if not f:
                continue
            try:
                _mt = int(Path(str(f)).stat().st_mtime)
            except OSError:
                _mt = None
            if gave_up(_fl, _mt):   # blocks-1202: capped; the inputs gate moves the slot to the next source
                continue
            if old and old.get("version", 1) >= PACK_VERSION and old.get("words_from") != "audio" and time.time() - calendar.timegm(time.strptime(old["built_at"], "%Y-%m-%dT%H:%M:%SZ")) < 900:
                continue
            p = build(code, str(f))
            def _saved(s):
                s["packs"][code] = p
                s["failures"].pop(code, None)
            _update(_saved)
            res["packs"] += 1
            log(f"pack {code}: {p['takes']}, {p['camera']}, words from {p['words_from']}")
        except Exception as exc:  # noqa: BLE001
            res["errors"] += 1
            log(f"pack failed {code}: {type(exc).__name__}: {str(exc)[:200]}")
            try:
                _fmt = int(Path(str(f)).stat().st_mtime)
            except (OSError, TypeError):
                _fmt = None
            def _failed(s, err=f"{type(exc).__name__}: {str(exc)[:200]}", mt=_fmt):
                prev = s["failures"].get(code) or {}
                n = int(prev.get("count") or 0) + 1 if prev.get("source_mtime") in (None, mt) else 1   # a new file starts again
                s["failures"][code] = {"ts": int(time.time()), "at": _now(), "error": err, "count": n, "source_mtime": mt}
            _update(_failed)
    import prepub_transcript as PT
    import reel_post as RP
    for c in PT.candidates():
        if res["compares"] >= COMPARE_LIMIT:
            break
        if clock() - started >= RUN_BUDGET_S:
            log("run budget used; the rest waits for the next run")
            break
        rv = compare_key(c.get("ec_id") or "", c["rv_id"])
        if (d["compares"].get(rv) or {}).get("output") == c["output"]:
            continue
        if compare_held(d, rv, c["output"]):   # fixes2-1130: held after n_rep identical failures; shown by the doctor (repeat_fail)
            res["held"] += 1
            continue
        src = PT.source_file(c.get("source_id"))
        if not src:
            continue
        try:
            import video_link as _VL
            _bad = _VL.problem(c["output"])
        except Exception:  # noqa: BLE001  the link rule cannot be read: the compare runs as before
            _bad = None
        if _bad:   # fixes2-1130: never download a page as a video
            res["errors"] += 1
            row = {}
            try:
                _update(lambda s, o=c["output"], why="not a video file: " + _bad: row.update(note_compare_fail(s, rv, o, why, n_rep)))
                d["compare_fails"][rv] = row
            except Exception as exc:  # noqa: BLE001  the count is lost for this run, the run goes on
                log(f"compare fail count not saved {rv}: {type(exc).__name__}: {str(exc)[:120]}")
            log(f"compare skipped {rv}: the card output is not a video file ({row.get('count')} of {n_rep})"
                + (": held until the output changes" if row.get("held") else ""))
            continue
        tmp = False
        try:
            path, tmp = RP._local_file(c["output"])
            r = compare_for_model(c, str(src), str(path), PACKS / "compare" / (rv.replace("|", "__") + ".jpg"))
            r["output"] = c["output"]
            _update(lambda s: (s["compares"].__setitem__(rv, r), s.setdefault("compare_fails", {}).pop(rv, None)))
            res["compares"] += 1
            log(f"compare {rv}: worst face {r['worst_face']}")
        except Exception as exc:  # noqa: BLE001
            res["errors"] += 1
            log(f"compare failed {rv}: {type(exc).__name__}: {str(exc)[:200]}")
            row = {}
            try:
                _update(lambda s, o=c["output"], why=fail_cause(exc): row.update(note_compare_fail(s, rv, o, why, n_rep)))
                d.setdefault("compare_fails", {})[rv] = row
            except Exception as exc2:  # noqa: BLE001  the count is lost for this run, the run goes on
                log(f"compare fail count not saved {rv}: {type(exc2).__name__}: {str(exc2)[:120]}")
            if row.get("held"):
                log(f"compare held {rv}: the same failure {row.get('count')} times in a row; no more tries until the output changes")
        finally:
            if tmp:
                Path(path).unlink(missing_ok=True)
    return res


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)   # a run killed part way still shows what it did
    a = sys.argv[1:]
    if a[:1] == ["run"]:
        print(json.dumps(run()))
    elif a[:1] == ["pack"]:
        import higgsfield_step as HS
        p = build(a[1], str(HS._ro().find_media("ig:" + a[1])))
        _update(lambda s: s["packs"].__setitem__(a[1], p))
        print(json.dumps({k: v for k, v in p.items() if k != "words"}), len(p["words"]))
    elif a[:1] == ["compare"]:   # compare SRC REEL OUT [MODEL] (lights2-1202 C-LH41: run for one model, never unscoped)
        import models as _MD
        with _MD.working_for(a[4] if len(a) > 4 else None):
            print(json.dumps(compare(a[1], a[2], Path(a[3]))))
