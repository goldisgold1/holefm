"""Pre-post shape check (ap1129 BACKLOG 4, owner Nov 29): no hook-against-hook A/B tests; the SHAPE is a check before posting.

Structural only, local, no paid model, no network:
  hook     - something in the first 3 s says what this is: words on screen, her speech, or (movement-led formats only) movement
  tension  - something still happening after the first 3 s (words, her speech, movement)
  payoff   - something happening in the last 3 s
  text     - words on screen do not sit on her face (her largest face box)
Notes only, never a hold reason (Nov 29 fixes after the 30/30 shadow): a viewer question / payoff missing from the story record,
and the text reader's score (no readability bar).
Result: "pass" or "hold" (a person looks) with plain reasons. It never fails, rejects, approves or posts a Reel; a video it cannot
read is a hold. Audience numbers from the notes are not rules of record and are not read here.

OFF: nothing calls this module. Single registration point for the machine reviewer (core/qa_eyes.review, its UNSURE = a person):
    shape_into(res, video_path)      # adds res["readings"]["shape"]; a hold adds its reasons to the reviewer's UNSURE list

    check_video(path, dna=None, src=None, transcript=None) -> {"result", "reasons", "parts", "seconds", "cost_usd"}
    python -m core.prepost_shape shadow --last 30 [--out FILE]      # read-only shadow run over the last posted Reels
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
FFMPEG = os.environ.get("SHAPE_FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("SHAPE_FFPROBE", "ffprobe")
TESSERACT = os.environ.get("SHAPE_TESSERACT", "tesseract")

# Every number is a GUESS (first cut, Nov 29) except where marked. None of them is an audience bar.
CFG = {
    "hook_s": 3.0,            # owner's words: the hook sits in the first 3 seconds
    "end_s": 3.0,             # the payoff window: the last 3 seconds
    "fps": 2,                 # frames read per second (OCR + face + movement)
    "width": 540,
    "min_words": 2,           # words in one frame that count as text on screen
    "word_conf": 70,          # tesseract confidence for a word to count
    "speech_words": 3,        # transcript words for speech to count
    "move_diff": 1.5,         # mean grey change between two read frames (48x85 thumb, 0-255) that counts as movement
    "cover_frames": 2,        # text over her face in this many read frames = a hold
    "face_word_letters": 3,   # shape-noise-1202: a word over her face counts from 3 letters (MEASURED: 2-letter reads there were noise)
    "silence_db": -35, "silence_min_s": 0.4,
}
MOVEMENT_LED = ("dance_trend", "mirror", "dance", "car")     # the reader's formats where the body or the look carries the Reel
SPEECH_SOUNDS = ("talking", "voice_over")


# ------------------------------------------------------------------------------------------------------------- the decision
def _in(t, a, b):
    return a <= t < b


def _text_frames(rd, a, b):
    return [f for f in rd.get("text") or [] if _in(f["t"], a, b)
            and sum(1 for w in f.get("words") or [] if w.get("conf", 0) >= CFG["word_conf"]) >= CFG["min_words"]]


def _loud(rd, a, b):
    return any(x0 < b and x1 > a for x0, x1 in rd.get("loud") or [])


def _moves(rd, a, b):
    return any(_in(m["t"], a, b) and m.get("diff", 0) >= CFG["move_diff"] for m in rd.get("motion") or []) or \
        any(_in(c, a, b) for c in rd.get("cuts") or [])


def _overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _speaks(src, transcript):
    n = len(re.findall(r"[A-Za-z']+", str(transcript or "")))
    return str((src or {}).get("sound_type") or "") in SPEECH_SOUNDS and n >= CFG["speech_words"]


def decide(rd: dict | None, dna: dict | None, src: dict | None, transcript: str | None) -> dict:
    """Pure: readings + the story on record -> pass / hold with plain reasons."""
    dna, src = dna or {}, src or {}
    if not rd or not rd.get("duration"):
        return {"result": "hold", "reasons": ["the shape check could not read this Reel: a person looks"], "notes": [], "parts": {}}
    dur, H, E = float(rd["duration"]), CFG["hook_s"], CFG["end_s"]
    np_ = src.get("new_pattern") or {}
    speech = _speaks(src, transcript)
    movement_led = str(src.get("format") or "") in MOVEMENT_LED or src.get("hook") == "visual_only"
    parts, reasons = {}, []

    sig = []
    if _text_frames(rd, 0, H):
        sig.append("words on screen")
    if speech and _loud(rd, 0, H):
        sig.append("her speech")
    if movement_led and _moves(rd, 0, H):
        sig.append("movement-led opening")
    parts["hook"] = {"ok": bool(sig), "seen": sig}
    if not sig:
        reasons.append("nothing in the first 3 seconds says what this is (no words on screen, no speech"
                       + (", no movement" if movement_led else "") + ")")

    # fix 1 (Nov 29, after the 30/30 shadow): a missing story record is a NOTE, never a hold reason; the video is judged
    notes = []
    q = dna.get("viewer_question") or np_.get("viewer_question")
    mid = bool(_text_frames(rd, H, max(H, dur - E))) or (speech and _loud(rd, H, max(H, dur - E))) or _moves(rd, H, max(H, dur - E))
    parts["tension"] = {"ok": mid, "question_on_record": bool(q), "something_happens": mid}
    if not q:
        notes.append("no viewer question on record")
    if not mid:
        reasons.append("nothing changes after the first 3 seconds")

    p = dna.get("payoff") or np_.get("payoff")
    end = bool(_text_frames(rd, max(0, dur - E), dur + 1)) or (speech and _loud(rd, max(0, dur - E), dur + 1)) \
        or _moves(rd, max(0, dur - E), dur + 1)
    parts["payoff"] = {"ok": end, "payoff_on_record": bool(p), "something_at_the_end": end}
    if not p:
        notes.append("no payoff on record")
    if not end:
        reasons.append("nothing happens in the last 3 seconds: a person checks the payoff")

    tf = [f for f in rd.get("text") or [] if any(w.get("conf", 0) >= 0 for w in f.get("words") or [])]
    confs = sorted(w.get("conf", 0) for f in tf for w in f.get("words") or [])
    faces = {round(f["t"], 2): f["box"] for f in rd.get("faces") or [] if f.get("box")}
    # fix 3 (shape-noise-1202, C-RV03): only REAL words on screen count over her face: a frame that is text by the hook's own bar
    # (min_words at word_conf) and a confident word of 3+ letters that overlaps her face box. MEASURED Dec 1 on the 30 newest posted
    # Reels: the words over her face were the reader seeing letters in her face ("ad", "ye", "lb", "hod", "iM" under conf 70;
    # "ay", "AQ", "XY" as 2-letter reads at 70-82); text holds 17 -> 1 (held 18 -> 6, the rest are hook holds), the one left real
    # captions ("You know", conf 79-97).
    covered = sorted({f["t"] for f in _text_frames(rd, 0, float("inf")) if faces.get(round(f["t"], 2))
                      and any(_overlap(w["box"], faces[round(f["t"], 2)]) for w in f["words"]
                              if w.get("box") and w.get("conf", 0) >= CFG["word_conf"]
                              and len(re.findall(r"[A-Za-z]", str(w.get("text") or ""))) >= CFG["face_word_letters"])})
    # fix 2: the text reader's confidence is not a readability bar (styled captions read ~71): a note with the score only
    med = confs[len(confs) // 2] if confs else None
    parts["text"] = {"ok": len(covered) < CFG["cover_frames"], "frames_with_text": len(tf), "median_conf": med,
                     "over_face_at": covered[:6]}
    if med is not None:
        notes.append(f"text reader score {med} (a note, not a bar)")
    if len(covered) >= CFG["cover_frames"]:
        reasons.append(f"words on screen sit on her face around {covered[0]} s")
    return {"result": "hold" if reasons else "pass", "reasons": reasons, "notes": notes, "parts": parts}


# ------------------------------------------------------------------------------------------------------------- the reader
def _probe_duration(path):
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    return float(out)


def _loud_spans(path, dur):
    err = subprocess.run([FFMPEG, "-hide_banner", "-nostats", "-i", path, "-af",
                          f"silencedetect=noise={CFG['silence_db']}dB:d={CFG['silence_min_s']}", "-f", "null", "-"],
                         capture_output=True, text=True, timeout=300).stderr
    quiet, start = [], None
    for line in err.splitlines():
        m = re.search(r"silence_start: (-?[\d.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and start is not None:
            quiet.append((start, float(m.group(1))))
            start = None
    if start is not None:
        quiet.append((start, dur))
    loud, t = [], 0.0
    for a, b in sorted(quiet):
        if a > t:
            loud.append((t, a))
        t = max(t, b)
    if t < dur:
        loud.append((t, dur))
    if "Stream #0" in err and "Audio:" not in err:
        return []
    return loud


def _ocr(png, W, H):
    out = subprocess.run([TESSERACT, png, "stdout", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=120,
                         env=dict(os.environ, OMP_THREAD_LIMIT="1")).stdout
    ws = []
    for row in out.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not re.search(r"[A-Za-z]{2,}", c[11]):
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < 50:
            continue
        x, y, w, h = int(c[6]), int(c[7]), int(c[8]), int(c[9])
        ws.append({"text": c[11].strip(), "conf": round(conf), "box": (x / W, y / H, (x + w) / W, (y + h) / H)})
    return ws


def read_video(path: str) -> dict:
    """Local readings: duration, words on screen (2 frames/s), her largest face box, loud spans, movement between frames."""
    import numpy as np
    from PIL import Image
    dur = _probe_duration(path)
    d = tempfile.mkdtemp(prefix="shape_")
    try:
        subprocess.run([FFMPEG, "-loglevel", "error", "-threads", "1", "-i", path, "-vf", f"fps={CFG['fps']},scale={CFG['width']}:-2",
                        d + "/f%04d.png"], timeout=600, check=True)
        try:
            import dlib
            det = dlib.get_frontal_face_detector()
        except Exception:  # noqa: BLE001  no face reader: the cover check sees no face (text check still runs)
            det = None
        text, faces, motion, prev = [], [], [], None
        for i, name in enumerate(sorted(os.listdir(d))):
            t = round(i / CFG["fps"], 2)
            p = os.path.join(d, name)
            im = Image.open(p).convert("RGB")
            W, H = im.size
            ws = _ocr(p, W, H)
            if ws:
                text.append({"t": t, "words": ws})
            if det is not None:
                rects = det(np.asarray(im), 0)
                if rects:
                    r = max(rects, key=lambda r: r.width() * r.height())
                    faces.append({"t": t, "box": (max(0, r.left()) / W, max(0, r.top()) / H, r.right() / W, r.bottom() / H)})
            th = np.asarray(im.convert("L").resize((48, 85)), np.float32)
            if prev is not None:
                motion.append({"t": t, "diff": round(float(np.abs(th - prev).mean()), 2)})
            prev = th
    finally:
        for n in os.listdir(d):
            os.remove(os.path.join(d, n))
        os.rmdir(d)
    return {"duration": dur, "text": text, "faces": faces, "loud": _loud_spans(path, dur), "motion": motion, "cuts": []}


def check_video(path: str, dna: dict | None = None, src: dict | None = None, transcript: str | None = None) -> dict:
    ot = os.times(); c0 = ot.user + ot.system + ot.children_user + ot.children_system; w0 = time.time()
    try:
        if dna is None and src is None and transcript is None:
            dna, src, transcript = story_for(path)
        rd = read_video(path) if os.path.exists(path) else None
        out = decide(rd, dna, src, transcript)
    except Exception as e:  # noqa: BLE001  cannot read = a person looks, never a fail
        out = {"result": "hold", "reasons": [f"the shape check could not read this Reel ({type(e).__name__})"], "notes": [], "parts": {}}
    ot = os.times()
    out.update(seconds=round(ot.user + ot.system + ot.children_user + ot.children_system - c0, 1),
               wall_seconds=round(time.time() - w0, 1), cost_usd=0.0)
    return out


def shape_into(res: dict, video_path: str) -> dict:
    """The ONE registration point for the machine reviewer: res is qa_eyes.review's result. A hold goes to a person (UNSURE);
    a pass changes nothing. Never makes a Reel BROKEN."""
    sh = check_video(video_path)
    res.setdefault("readings", {})["shape"] = sh
    if sh["result"] == "hold":
        res["reasons"] = list(res.get("reasons") or []) + ["shape: " + r for r in sh["reasons"]]
        if res.get("band") == "CLEAN":
            res["band"] = "UNSURE"
    return res


# ------------------------------------------------------------------------------------------------------------- stored story
def _posted(last: int) -> list:
    import reel_workspace as RW
    rows = [(str(v.get("published_at") or ""), c, v) for c in RW._read()["cards"] for v in c.get("variants") or []
            if v.get("published_url")]
    return sorted(rows, key=lambda x: x[0], reverse=True)[:last]


def _src_label(card: dict) -> dict:
    try:
        import reel_labels as RL
        labs = RL.load().get("labels") or {}
    except Exception:  # noqa: BLE001
        return {}
    for ref in [card.get("source_url")] + [r.get("url") for r in card.get("source_references") or [] if isinstance(r, dict)]:
        m = re.search(r"/(?:reel|p)/([A-Za-z0-9_-]+)", str(ref or ""))
        if m and isinstance(labs.get(m.group(1)), dict):
            return labs[m.group(1)]
    return {}


def _transcript(rv_id: str) -> str:
    try:
        d = json.loads((ROOT / "state" / "prepub_transcript.json").read_text(encoding="utf-8"))
        return str(((d.get("rvs") or {}).get(rv_id) or {}).get("rv_text") or "")
    except (OSError, ValueError):
        return ""


def story_for(path: str):
    """The card's DNA, the source Reel's label and the stored transcript for a finished Reel file (stored readings, no new read)."""
    import reel_workspace as RW
    name = os.path.basename(path)
    for c in RW._read()["cards"]:
        for v in c.get("variants") or []:
            if str(v.get("output") or "").rsplit("/", 1)[-1] == name:
                return c.get("dna") or {}, _src_label(c), _transcript(v.get("id"))
    return {}, {}, ""


def shadow(last: int = 30) -> dict:
    import reel_workspace as RW
    rows, held, parts = [], 0, {"hook": 0, "tension": 0, "payoff": 0, "text": 0}
    for at, c, v in _posted(last):
        p = RW.media_path(str(v.get("output") or "").rsplit("/", 1)[-1]) if v.get("output") else None
        r = check_video(str(p or ""), c.get("dna") or {}, _src_label(c), _transcript(v.get("id")))
        held += r["result"] == "hold"
        for k in parts:
            parts[k] += not (r.get("parts") or {}).get(k, {}).get("ok", False)
        rows.append({"rv": v.get("id"), "url": v.get("published_url"), "profile_id": c.get("profile_id"), "published_at": at,
                     "result": r["result"], "reasons": r["reasons"], "notes": r.get("notes"),
                     "seconds": r["seconds"], "wall_seconds": r["wall_seconds"], "parts": r.get("parts")})
    secs = [x["seconds"] for x in rows]
    return {"reels": len(rows), "held": held, "passed": len(rows) - held, "not_ok_by_part": parts, "cost_usd_total": 0.0,
            "cpu_seconds_median": sorted(secs)[len(secs) // 2] if secs else None, "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("shadow", "one"))
    ap.add_argument("--last", type=int, default=30)
    ap.add_argument("--path")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    out = shadow(min(a.last, 60)) if a.cmd == "shadow" else check_video(a.path)
    txt = json.dumps(out, indent=1, default=str)
    if a.out:
        Path(a.out).write_text(txt, encoding="utf-8")
    print(txt if a.cmd == "one" else json.dumps({k: v for k, v in out.items() if k != "rows"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
