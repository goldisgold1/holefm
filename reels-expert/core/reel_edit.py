"""reel-edit-1111 (Vincent 2026-11-11: "add editing to the review sections so Elle can cut off scenes instead of sending to the
agents ... cut like Capcut, and even recrop, zoom in").

Elle (or Vincent) cuts, crops or zooms a finished Reel herself in Review. Nothing is generated: this is ffmpeg on the server,
0 credits. The page previews the edit live in the browser; only Save comes here.

What it owns: state/reel_edits.json (every edit: who, which Reel, the spec, the result) and the files in outputs/reel_edits/.
What it does on Save:
  1. takes the CLEAN file of the Reel (the one that went INTO the media tool, never the media tool's own output, so nothing
     is processed twice), cuts / crops it and scales it back to the same size (the 1080p master rule stays met);
  2. attaches the result to the SAME Reel through reel_workspace.attach_output (the old file stays in its history, so the
     Reel keeps its job, its source-video record and its Analyst read; QA status unchanged);
  3. the media tool then picks it up by itself and the Reel comes back to Review as a new version to approve.
Never touched: the source Reel, posts, jobs, credits. A published Reel cannot be edited (attach_output refuses).

Limits (TARGET): one render at a time, MAX_PER_DAY edits a day, render timeout RENDER_S, kept length >= MIN_KEEP_S,
crop never under MIN_CROP of the frame. The same edit of the same file is done once (the edit id is its key).

    python core/reel_edit.py --run <edit id>     (started by start(); not for hand use)
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = ROOT / "state"
STORE = STATE / "reel_edits.json"
LOCKF = STATE / ".reel_edits.lock"
OUT = ROOT / "outputs" / "reel_edits"
PEOPLE = ("Elle", "Vincent")
BOT_ACTOR = r"bot:[a-z][a-z0-9_.-]{1,40}"   # F14 (v271): a bot edits under its own name (bot:<name>), never a person's
MAX_PER_DAY = 30
MAX_SEGMENTS = 12
MIN_SEG_S = 0.2
MIN_KEEP_S = 3.0
MIN_CROP = 0.3
RENDER_S = 600
STALE_S = RENDER_S + 120
# reel-edit-ai-1111 (Vincent 2026-11-11: "a bot can use and edit it live for us"): the AI editor.
AI_PER_DAY = 40      # asks a day, all people together (each one is a paid Gemini call, about 2 cents: GUESS, not measured)
AI_S = 420           # an ask with no answer after this long is closed, so it never blocks the next one
AI_MAX_CUTS = 6
AI_KEEP = 200        # asks kept in the file
AI_MAX_FRAMES = 120  # still pictures sent per ask
AI_MODEL = "gemini-3.1-pro-preview"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("edits"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"note": "reel-edit-1111: cuts / crops made by a person in Review. core/reel_edit.py", "edits": {}}


def _save(d: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".reel_edits.")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


@contextmanager
def _locked():
    with open(LOCKF, "a") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        try:
            d = _load()
            yield d
            _save(d)
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)


def probe(path) -> dict:
    """{w, h, dur, audio} of a video file ({} when it cannot be read)."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=30)
        j = json.loads(r.stdout or "{}")
        v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), None)
        if not v:
            return {}
        return {"w": int(v["width"]), "h": int(v["height"]), "dur": float((j.get("format") or {}).get("duration") or 0),
                "audio": any(s.get("codec_type") == "audio" for s in j.get("streams") or [])}
    except Exception:  # noqa: BLE001
        return {}


def clean_spec(spec, dur: float) -> dict:
    """The edit as the server accepts it, or ValueError with words a person can read.
    spec = {"keep": [[start, end], ...] seconds of the parts that STAY, "crop": {"x","y","w","h"} as shares of the frame 0..1}.
    Zoom = a crop with the frame's own shape; the page sends it that way. No keep = the whole length; no crop = the whole frame."""
    if not isinstance(spec, dict):
        raise ValueError("The edit is empty.")
    dur = float(dur or 0)
    if dur <= 0:
        raise ValueError("The length of this video could not be read.")
    keep = []
    for seg in (spec.get("keep") or [[0, dur]]):
        try:
            a, b = max(0.0, float(seg[0])), min(dur, float(seg[1]))
        except (TypeError, ValueError, IndexError):
            raise ValueError("A cut has no start or end.") from None
        if b - a >= MIN_SEG_S:
            keep.append([round(a, 3), round(b, 3)])
    keep.sort()
    merged = []
    for a, b in keep:
        if merged and a <= merged[-1][1] + 0.001:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if not merged:
        raise ValueError("Nothing is left of the video after these cuts.")
    if len(merged) > MAX_SEGMENTS:
        raise ValueError(f"Too many cuts ({len(merged)}); {MAX_SEGMENTS} parts at most.")
    total = sum(b - a for a, b in merged)
    if total < min(MIN_KEEP_S, dur):
        raise ValueError(f"Only {total:.1f} s would be left; a Reel keeps at least {MIN_KEEP_S:g} s.")
    c = spec.get("crop") or {}
    try:
        x, y, w, h = (float(c.get(k, d)) for k, d in (("x", 0), ("y", 0), ("w", 1), ("h", 1)))
    except (TypeError, ValueError):
        raise ValueError("The crop is not a number.") from None
    w, h = min(1.0, max(0.0, w)), min(1.0, max(0.0, h))
    if w < MIN_CROP or h < MIN_CROP:
        raise ValueError(f"The crop is too small; it keeps at least {int(MIN_CROP * 100)}% of the frame so the picture stays sharp.")
    x, y = min(max(0.0, x), 1.0 - w), min(max(0.0, y), 1.0 - h)
    crop = None if (w > 0.999 and h > 0.999) else {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}
    whole = len(merged) == 1 and merged[0][0] <= 0.001 and merged[0][1] >= dur - 0.05
    if whole and not crop:
        raise ValueError("Nothing was changed: move a cut or the crop first.")
    return {"keep": merged, "crop": crop, "kept_s": round(total, 3)}


def ffmpeg_cmd(src, dst, spec: dict, meta: dict) -> list[str]:
    """The one ffmpeg call: keep the parts, crop, scale back to the source size."""
    W, H = meta["w"], meta["h"]
    parts, labels = [], ""
    for n, (a, b) in enumerate(spec["keep"]):
        parts.append(f"[0:v]trim=start={a}:end={b},setpts=PTS-STARTPTS[v{n}]")
        if meta.get("audio"):
            parts.append(f"[0:a]atrim=start={a}:end={b},asetpts=PTS-STARTPTS[a{n}]")
        labels += f"[v{n}]" + (f"[a{n}]" if meta.get("audio") else "")
    n = len(spec["keep"])
    parts.append(f"{labels}concat=n={n}:v=1:a={1 if meta.get('audio') else 0}[vc]" + ("[ac]" if meta.get("audio") else ""))
    c = spec.get("crop")
    vf = "[vc]"
    if c:
        vf += f"crop=iw*{c['w']}:ih*{c['h']}:iw*{c['x']}:ih*{c['y']},"
    parts.append(f"{vf}scale={W}:{H}:flags=lanczos,setsar=1,format=yuv420p[vo]")
    cmd = ["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-i", str(src), "-filter_complex", ";".join(parts), "-map", "[vo]"]
    if meta.get("audio"):
        cmd += ["-map", "[ac]", "-c:a", "aac", "-b:a", "192k"]
    return cmd + ["-c:v", "libx264", "-preset", "medium", "-crf", "16", "-movflags", "+faststart", str(dst)]


def edit_id(from_output: str, spec: dict) -> str:
    return "ed-" + hashlib.sha256((from_output + "|" + json.dumps(spec, sort_keys=True)).encode()).hexdigest()[:16]


def _clean_source(rv_id: str, output: str):
    """(file, its output address): the file that went INTO the media tool for this Reel's current file; the current file itself
    when the media tool never touched it."""
    import review_queue as RQ
    try:
        import media_autoclean as MA
        rec = (MA.load().get("rvs") or {}).get(rv_id) or {}
        if rec.get("output") == output and rec.get("from_output"):
            p = RQ._local(rec["from_output"])
            if p is None and rec.get("src_file") and Path(rec["src_file"]).is_file():
                p = Path(rec["src_file"])
            if p is not None:
                return p, rec["from_output"]
    except Exception:  # noqa: BLE001
        pass
    return RQ._local(output), output


def _item(rv_id: str, ec_id: str):
    import review_queue as RQ
    return RQ._find(rv_id, ec_id)


def info(person: str, rv_id: str, ec_id: str = "") -> dict:
    """What the editor needs to open: the length and size of the clean file, and any edit of this Reel still running."""
    it = _item(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in Review any more."}
    src, _ = _clean_source(rv_id, it["output"])
    meta = probe(src) if src else {}
    if not meta:
        return {"ok": False, "error": "The video file of this Reel is not on the server."}
    run = next((e for e in _load()["edits"].values() if e.get("rv_id") == rv_id and e.get("state") in ("queued", "rendering")), None)
    return {"ok": True, "rv_id": rv_id, "dur": round(meta["dur"], 3), "w": meta["w"], "h": meta["h"],
            "running": {"id": run["id"], "state": run["state"]} if run else None,
            "limits": {"min_keep_s": MIN_KEEP_S, "min_crop": MIN_CROP, "max_parts": MAX_SEGMENTS}}


def _may_edit(person: str, bot: bool) -> bool:
    """People edit as themselves; a bot (F14, v271) only as bot:<name>, so a bot edit is never recorded under a person."""
    import re
    return bool(re.fullmatch(BOT_ACTOR, str(person or ""))) if bot else person in PEOPLE


def _refused(bot: bool) -> dict:
    return {"ok": False, "error": ("A bot edits under its own name (bot:<name>), never a person's." if bot
                                   else "Only Elle or Vincent can edit a Reel.")}


def start(person: str, rv_id: str, ec_id: str, spec, spawn=None, bot: bool = False) -> dict:
    if not _may_edit(person, bot):
        return _refused(bot)
    it = _item(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in Review any more (posted, or no longer ready)."}
    src, from_output = _clean_source(rv_id, it["output"])
    meta = probe(src) if src else {}
    if not meta:
        return {"ok": False, "error": "The video file of this Reel is not on the server."}
    try:
        sp = clean_spec(spec, meta["dur"])
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}
    eid = edit_id(from_output, sp)
    now, day = time.time(), _now()[:10]
    with _locked() as d:
        for e in d["edits"].values():   # a render that died without a word is closed, so it never blocks the next one
            if e.get("state") in ("queued", "rendering") and now - float(e.get("t") or 0) > STALE_S:
                e.update(state="failed", error="the render stopped without an answer", ended_at=_now())
        old = d["edits"].get(eid)
        if old and old.get("state") in ("queued", "rendering", "done"):
            return {"ok": True, "id": eid, "state": old["state"], "same": True,
                    "message": "This exact edit is already " + ("saved." if old["state"] == "done" else "being made.")}
        if any(e.get("state") in ("queued", "rendering") for e in d["edits"].values()):
            return {"ok": False, "error": "Another edit is being made right now. Try again in a minute."}
        if sum(1 for e in d["edits"].values() if str(e.get("at"))[:10] == day) >= MAX_PER_DAY:
            return {"ok": False, "error": f"{MAX_PER_DAY} edits were made today, the daily limit."}
        d["edits"][eid] = {"id": eid, "rv_id": rv_id, "ec_id": it["ec_id"], "test_id": it.get("test_id"), "by": person,
                           **({"by_bot": True} if bot else {}), "at": _now(),
                           "t": now, "state": "queued", "spec": sp, "src_file": str(src), "from_output": from_output,
                           "review_output": it["output"], "src_meta": meta}
    (spawn or _spawn)(eid)
    return {"ok": True, "id": eid, "state": "queued", "kept_s": sp["kept_s"],
            "message": "Saving your edit. It takes under a minute, then the new version comes back to Review."}


def _spawn(eid: str) -> None:
    subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--run", eid], cwd=str(ROOT), start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def status(eid: str) -> dict:
    e = _load()["edits"].get(str(eid))
    if not e:
        return {"ok": False, "error": "No such edit."}
    return {"ok": True, "id": e["id"], "state": e["state"], "error": e.get("error"), "rv_id": e["rv_id"],
            "message": {"queued": "Waiting to start.", "rendering": "Making the new version.",
                        "done": "Saved. The new version goes through the media tool and comes back to Review by itself.",
                        "failed": "The edit could not be saved: " + str(e.get("error") or "unknown reason")}.get(e["state"], e["state"])}


def _set(eid: str, **kw) -> dict:
    with _locked() as d:
        d["edits"][eid].update(kw)
        return dict(d["edits"][eid])


def run(eid: str, attach=None) -> dict:
    """Render one queued edit and attach it. attach=None uses reel_workspace (tests pass a stub)."""
    e = _load()["edits"].get(eid)
    if not e or e.get("state") != "queued":
        return {"ok": False, "error": "not queued"}
    e = _set(eid, state="rendering", t=time.time())
    try:
        OUT.mkdir(parents=True, exist_ok=True)
        dst = OUT / f"{e['rv_id']}-{eid}.mp4"
        meta = e["src_meta"]
        r = subprocess.run(ffmpeg_cmd(e["src_file"], dst, e["spec"], meta), capture_output=True, text=True, timeout=RENDER_S)
        if r.returncode != 0:
            raise RuntimeError("ffmpeg: " + (r.stderr or "").strip()[-200:])
        got = probe(dst)
        if not got or (got["w"], got["h"]) != (meta["w"], meta["h"]):
            raise RuntimeError("the new file does not have the size of the old one")
        if abs(got["dur"] - e["spec"]["kept_s"]) > 0.5:
            raise RuntimeError(f"the new file is {got['dur']:.1f} s, {e['spec']['kept_s']:.1f} s expected")
        if attach is None:
            new_output = _attach(e, dst)
        else:
            new_output = attach(e, dst)
        return _set(eid, state="done", ended_at=_now(), output=new_output, file=str(dst), dur=round(got["dur"], 3))
    except Exception as exc:  # noqa: BLE001  the edit fails with its reason; the Reel keeps its old file
        return _set(eid, state="failed", ended_at=_now(), error=f"{type(exc).__name__}: {str(exc)[:240]}")


def _attach(e: dict, dst: Path) -> str:
    import reel_workspace as RW
    url = RW.store_local_media(str(dst))
    for _ in range(3):
        card = RW.get_card(e["ec_id"])
        v = next((x for x in card.get("variants") or [] if x.get("id") == e["rv_id"]), None)
        if not v:
            raise RuntimeError("the Reel is not on its card any more")
        if v.get("output") != e["review_output"]:
            raise RuntimeError("the Reel got a new file while you were editing: open it again")
        try:
            RW.attach_output(e["ec_id"], e["rv_id"], output=url, qa_status=str(v.get("qa_status") or "needs_review"),
                             expected_revision=int((card.get("workspace") or {}).get("revision") or 0),
                             actor=f"review-edit:{e['by']}")
            return url
        except RW.RevisionConflict:
            continue
    raise RuntimeError("the Reel changed while the edit was saved: try again")


def _minus(keep: list, a: float, b: float) -> list:
    out = []
    for s, e in keep:
        if b <= s or a >= e:
            out.append([s, e])
            continue
        if a > s:
            out.append([s, a])
        if b < e:
            out.append([b, e])
    return out


def prompt_spec(text: str, dur: float, spec: dict | None = None) -> dict:
    """The describe-the-edit box: plain words -> the same edit the handles make, at once, with no bot and no credits.
    It reads the words only (it does not watch the video): "cut the last 2 seconds", "cut from 3 to 5.5", "keep 1 to 8",
    "zoom in 20%", "crop the top 10%", "move up", "reset". English, plus the Vietnamese words for cut / start / end / seconds.
    {ok, spec, did: [what it understood]} or {ok: False, error: how to say it}."""
    import re
    t = " " + str(text or "").lower().replace(",", ".") + " "
    sp = spec if isinstance(spec, dict) else {}
    keep = [[float(a), float(b)] for a, b in (sp.get("keep") or [[0, dur]])]
    c = dict(sp.get("crop") or {"x": 0, "y": 0, "w": 1, "h": 1})
    did = []
    num = r"(\d+(?:\.\d+)?)"
    sec = r"\s*(?:s|sec|secs|second|seconds|giây|giay)\b"
    if re.search(r"\b(reset|undo all|start over)\b", t):
        return {"ok": True, "spec": {"keep": [[0, dur]], "crop": None}, "did": ["reset to the whole video"]}
    m = re.search(r"\bkeep\b.*?" + num + r"\s*(?:s|sec|seconds)?\s*(?:to|-|until)\s*" + num, t)
    if m:
        a, b = sorted((float(m.group(1)), float(m.group(2))))
        keep = [[a, min(b, dur)]]
        did.append(f"kept only {a:g} s to {min(b, dur):g} s")
    else:
        for m in re.finditer(r"(?:cut|remove|delete|trim|cắt|cat)\b[^.;]*?(?:from\s*)?" + num + r"\s*(?:s|sec|seconds)?\s*(?:to|-|until)\s*" + num, t):
            a, b = sorted((float(m.group(1)), float(m.group(2))))
            keep = _minus(keep, a, b)
            did.append(f"cut {a:g} s to {b:g} s")
        m = re.search(r"(?:last|end|ending|cuối|cuoi)\D{0,20}?" + num + sec, t) or re.search(num + sec + r"\D{0,25}?(?:end|ending|cuối|cuoi)", t)
        if m and not did:
            n = float(m.group(1))
            keep = _minus(keep, dur - n, dur + 1)
            did.append(f"cut the last {n:g} s")
        m = re.search(r"(?:first|start|beginning|đầu|dau)\D{0,20}?" + num + sec, t) or re.search(num + sec + r"\D{0,25}?(?:start|beginning|đầu|dau)", t)
        if m and not any("to" in d for d in did):
            n = float(m.group(1))
            keep = _minus(keep, -1, n)
            did.append(f"cut the first {n:g} s")
    m = re.search(r"zoom(?:\s*in)?\D{0,12}?" + num + r"\s*(%|x)", t)
    if re.search(r"zoom\s*out|no zoom|reset zoom", t):
        c = {"x": 0, "y": 0, "w": 1, "h": 1}
        did.append("zoom removed")
    elif m or re.search(r"\bzoom\b", t):
        z = (float(m.group(1)) if m.group(2) == "x" else 1 + float(m.group(1)) / 100) if m else 1.15
        z = max(1.0, min(z, 1 / MIN_CROP))
        w = round(1 / z, 4)
        c = {"x": round((1 - w) / 2, 4), "y": round((1 - w) / 2, 4), "w": w, "h": w}
        did.append(f"zoomed in to {round(z * 100)}%")
    m = re.search(r"crop\D{0,14}?(top|bottom|left|right)\D{0,10}?" + num + r"\s*%", t)
    if m:
        n = min(float(m.group(2)) / 100, 1 - MIN_CROP)
        w = round(1 - n, 4)
        c = {"w": w, "h": w, "x": round(n if m.group(1) == "left" else 0 if m.group(1) == "right" else n / 2, 4),
             "y": round(n if m.group(1) == "top" else 0 if m.group(1) == "bottom" else n / 2, 4)}
        did.append(f"cropped {m.group(2)}% off the {m.group(1)}")
    for m in re.finditer(r"move\s*(?:it\s*)?(up|down|left|right)", t):
        k, sgn = ("y", -1) if m.group(1) == "up" else ("y", 1) if m.group(1) == "down" else ("x", -1) if m.group(1) == "left" else ("x", 1)
        c[k] = round(min(max(0.0, c.get(k, 0) + sgn * 0.05), 1 - c.get("w" if k == "x" else "h", 1)), 4)
        did.append(f"moved the picture {m.group(1)}")
    if not did:
        return {"ok": False, "unknown": True, "error": 'I did not get that. Say it like: "cut the last 2 seconds", "cut from 3 to 5.5", "zoom in 20%", '
                                      '"crop the top 10%", "move up", or "reset". For anything else use the handles, or Fix to send it to the Producer.'}
    keep = [[round(max(0.0, a), 3), round(min(dur, b), 3)] for a, b in keep if min(dur, b) - max(0.0, a) >= MIN_SEG_S]
    if not keep:
        return {"ok": False, "error": "That would cut the whole video away."}
    whole = c.get("w", 1) > 0.999 and c.get("h", 1) > 0.999
    return {"ok": True, "spec": {"keep": keep, "crop": None if whole else c}, "did": did}


AI_PROMPT = """You are the eyes and ears of a video editor. One vertical video, {dur:.1f} seconds long. <HOW>
The reviewer wrote what must change: "{text}"

Find exactly where it happens and answer with JSON only, in this shape:
{{"cuts": [[start_seconds, end_seconds]], "crop": null, "did": ["one short plain sentence per change, with the seconds"], "cannot": ""}}

Rules:
- "cuts" = the parts to REMOVE. Tight start and end, to 0.1 s. Cut only what the reviewer asked for, never more. At most {max_cuts} cuts.
- If the problem sits at an edge of the frame in every second (a logo, a watermark, a bad edge), do not cut: use
  "crop": {{"x": 0.0, "y": 0.0, "w": 0.9, "h": 0.9}} (shares of the frame 0..1, w equal to h so the shape stays, never under {min_crop}).
- At least {min_keep:g} seconds must stay.
- Parts already cut before this ask (do not repeat them): {already}.
- If it cannot be fixed by cutting or cropping (it needs redrawing, a new face, a new voice), return no cuts and say why in "cannot" in one plain sentence.
- <SOUND>
- <EDGE>
- If you cannot find what the reviewer describes, return no cuts and say so in "cannot"."""


# edit-sound-1202 (C-RV06): the AI gets the whole video with its sound; the still frames are only the fallback (no sound)
INLINE_MAX = 14 * 1024 * 1024   # one inline call (the label reader's limit, core/reel_labels.INLINE_VIDEO_MAX); never a File API upload
HOW = {"video": "You get the whole video with its sound: watch all of it and listen to it. Times are seconds from the start.",
       "frames": "Below are its frames, in order, one every <STEP> s, each with its time written before it. Look at every frame."}
SOUND = {"video": 'You hear the sound. A voice or music problem that sits in one stretch (a wrong word, a sound glitch, a line cut off)'
                  ' can be cut out like a picture problem; a voice or music that is wrong all the way through cannot: say so in "cannot".',
         "frames": 'You see pictures only, no sound. If the ask is about the voice or the music, return no cuts and say so in "cannot".'}
EDGE = {"video": "Start the cut just before the problem begins and end it just after it ends, to 0.1 s.",
        "frames": "A problem seen in a frame at time T sits between the frame before and the frame after: start the cut one step before"
                  " the first\n  bad frame and end it one step after the last bad frame, unless the neighbour frame is clearly clean."}


def _ask_text(prompt: str, mode: str, step: float | None = None) -> str:
    t = prompt.replace("<HOW>", HOW[mode]).replace("<SOUND>", SOUND[mode]).replace("<EDGE>", EDGE[mode])
    return t.replace("<STEP>", "%g" % step) if step is not None else t


def _small_with_sound(path, tmp: Path) -> bytes:
    """A small copy of the whole video that KEEPS its sound (mono AAC). ffmpeg only, on this server."""
    out = tmp / "small.mp4"
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-i", str(path), "-vf", "scale=-2:480", "-c:v", "libx264",
                    "-preset", "veryfast", "-crf", "30", "-c:a", "aac", "-b:a", "64k", "-ac", "1", str(out)], check=True, timeout=180)
    return out.read_bytes()


def _frames(path, dur: float, tmp: Path) -> tuple[list, float]:
    """Small still pictures of the whole video: ([(time, jpg bytes)], seconds between them). ffmpeg only, nothing leaves the server here."""
    fps = 4 if dur <= 20 else 3 if dur <= 40 else 2
    fps = min(fps, AI_MAX_FRAMES / max(dur, 1.0))
    subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-v", "error", "-i", str(path), "-vf", f"fps={fps:.4f},scale=288:-2", "-q:v", "6",
                    str(tmp / "f_%04d.jpg")], check=True, timeout=180)
    files = sorted(tmp.glob("f_*.jpg"))[:AI_MAX_FRAMES]
    return [(round(n / fps, 2), f.read_bytes()) for n, f in enumerate(files)], round(1 / fps, 3)


def _watch(path, prompt: str) -> str:
    """edit-sound-1202 (C-RV06, "send the whole video so it hears the sound"): ONE Gemini call with the whole video and its sound,
    inline (the File API upload stays off, v201). Only a video still over INLINE_MAX when small goes as still frames (the old way),
    and then the question says it has no sound."""
    import base64
    import shutil
    sys.path.insert(0, str(ROOT / "clients"))
    import config_loader as C
    from gemini_client import GeminiClient
    tmp = Path(tempfile.mkdtemp(prefix="reel-edit-ai-"))
    try:
        vid = _small_with_sound(path, tmp)
        if len(vid) <= INLINE_MAX:
            parts = [{"text": _ask_text(prompt, "video")},
                     {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(vid).decode()}}]
        else:
            frames, step = _frames(path, probe(path).get("dur") or 0, tmp)
            if len(frames) < 4:
                raise RuntimeError("the video gave no frames")
            parts = [{"text": _ask_text(prompt, "frames", step)}]
            for t, jpg in frames:
                parts += [{"text": "t=%.2fs" % t}, {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(jpg).decode()}}]
        g = GeminiClient(model=C.get("gemini.edit_model", AI_MODEL))
        return g.generate(parts, json_out=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ai_parse(raw, dur: float, spec: dict | None = None) -> dict:
    """The AI's answer -> the same edit the handles make. Nothing it says is trusted: every number goes through clean_spec."""
    t = str(raw or "").strip()
    a, b = t.find("{"), t.rfind("}")
    try:
        j = json.loads(t[a:b + 1])
    except ValueError:
        return {"ok": False, "error": "The AI gave no usable answer. Try again, or cut it yourself."}
    if not isinstance(j, dict):
        return {"ok": False, "error": "The AI gave no usable answer. Try again, or cut it yourself."}
    sp = spec if isinstance(spec, dict) else {}
    keep = [[float(x), float(y)] for x, y in (sp.get("keep") or [[0, dur]])]
    cuts = []
    for c in (j.get("cuts") or [])[:AI_MAX_CUTS]:
        try:
            x, y = sorted((float(c[0]), float(c[1])))
        except (TypeError, ValueError, IndexError):
            continue
        x, y = max(0.0, x), min(float(dur), y)
        if y - x >= 0.05:
            cuts.append((round(x, 2), round(y, 2)))
            keep = _minus(keep, x, y)
    crop = j.get("crop") if isinstance(j.get("crop"), dict) else None
    if crop:
        try:
            w = min(1.0, max(MIN_CROP, float(crop.get("w", 1)), float(crop.get("h", 1))))
            crop = {"x": float(crop.get("x", 0)), "y": float(crop.get("y", 0)), "w": w, "h": w}
        except (TypeError, ValueError):
            crop = None
    if not cuts and not crop:
        why = str(j.get("cannot") or "").strip()[:240]
        return {"ok": False, "error": why or "The AI found nothing to change. Say where it is, or cut it yourself."}
    try:
        ok = clean_spec({"keep": keep, "crop": crop or sp.get("crop")}, dur)
    except ValueError as exc:
        return {"ok": False, "error": "The AI's edit was refused: " + str(exc)}
    did = [str(x).strip()[:140] for x in (j.get("did") or []) if str(x).strip()][:8]
    if not did:
        did = ["cut %g s to %g s" % c for c in cuts] + (["cropped the frame"] if crop else [])
    return {"ok": True, "spec": {"keep": ok["keep"], "crop": ok["crop"]}, "did": did, "cuts": [list(c) for c in cuts], "kept_s": ok["kept_s"]}


def ai_start(person: str, rv_id: str, ec_id: str, text: str, spec=None, spawn=None, bot: bool = False) -> dict:
    """A person asked in words the parser cannot read: one AI ask is opened and the page polls edit_status for the answer.
    The AI only PROPOSES the edit in the editor; nothing is saved until the person presses Save (a bot: a second call with its spec)."""
    if not _may_edit(person, bot):
        return _refused(bot)
    text = " ".join(str(text or "").split())[:500]
    if len(text) < 4:
        return {"ok": False, "error": "Say what to change."}
    it = _item(rv_id, ec_id)
    if not it:
        return {"ok": False, "error": "This Reel is not in Review any more."}
    src, from_output = _clean_source(rv_id, it["output"])
    meta = probe(src) if src else {}
    if not meta:
        return {"ok": False, "error": "The video file of this Reel is not on the server."}
    sp = spec if isinstance(spec, dict) else {}
    aid = "ai-" + hashlib.sha256((from_output + "|" + text.lower() + "|" + json.dumps(sp, sort_keys=True)).encode()).hexdigest()[:16]
    now, day = time.time(), _now()[:10]
    with _locked() as d:
        asks = d.setdefault("asks", {})
        for e in asks.values():
            if e.get("state") == "watching" and now - float(e.get("t") or 0) > AI_S:
                e.update(state="failed", error="the AI did not answer in time", ended_at=_now())
        old = asks.get(aid)
        if old and old.get("state") in ("watching", "done"):   # the same ask twice = one paid call
            return {"ok": True, "pending": True, "id": aid, "same": True}
        if any(e.get("state") == "watching" for e in asks.values()):
            return {"ok": False, "error": "The AI is busy with another edit. Try again in a minute."}
        if sum(1 for e in asks.values() if str(e.get("at"))[:10] == day) >= AI_PER_DAY:
            return {"ok": False, "error": f"The AI made {AI_PER_DAY} edits today, the daily limit. Cut it yourself, or try tomorrow."}
        asks[aid] = {"id": aid, "rv_id": rv_id, "ec_id": it["ec_id"], "by": person, **({"by_bot": True} if bot else {}),
                     "at": _now(), "t": now, "state": "watching",
                     "text": text, "spec": sp, "src_file": str(src), "dur": meta["dur"]}
        for k in sorted(asks, key=lambda k: float(asks[k].get("t") or 0))[:-AI_KEEP]:
            del asks[k]
    (spawn or _spawn_ai)(aid)
    return {"ok": True, "pending": True, "id": aid, "message": "The AI is watching the video. About half a minute."}


def _spawn_ai(aid: str) -> None:
    subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--ai", aid], cwd=str(ROOT), start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _ask_set(aid: str, **kw) -> dict:
    with _locked() as d:
        d.setdefault("asks", {})[aid].update(kw)
        return dict(d["asks"][aid])


def ai_run(aid: str, watch=None) -> dict:
    """Answer one open ask. watch=None calls Gemini (tests pass a stub). A failure is written down with its reason, never hidden."""
    e = (_load().get("asks") or {}).get(aid)
    if not e or e.get("state") != "watching" or e.get("claimed"):
        return {"ok": False, "error": "not open"}
    e = _ask_set(aid, claimed=True)
    sp = e.get("spec") or {}
    already = ", ".join("%g-%g s kept" % (a, b) for a, b in (sp.get("keep") or [])) or "none"
    prompt = AI_PROMPT.format(step="<STEP>", dur=e["dur"], text=e["text"].replace('"', "'"), max_cuts=AI_MAX_CUTS, min_crop=MIN_CROP,
                              min_keep=MIN_KEEP_S, already=already)
    try:
        r = ai_parse((watch or _watch)(e["src_file"], prompt), e["dur"], sp)
    except Exception as exc:  # noqa: BLE001
        r = {"ok": False, "error": "The AI could not watch the video (%s). Cut it yourself, or try again." % type(exc).__name__,
             "detail": str(exc)[:200]}
    if r.get("ok"):
        return _ask_set(aid, state="done", result={"spec": r["spec"], "did": r["did"], "kept_s": r["kept_s"]}, ended_at=_now())
    return _ask_set(aid, state="failed", error=r["error"], detail=r.get("detail"), ended_at=_now())


def ai_status(aid: str) -> dict:
    e = (_load().get("asks") or {}).get(str(aid))
    if not e:
        return {"ok": False, "error": "No such ask."}
    if e["state"] == "watching" and time.time() - float(e.get("t") or 0) > AI_S:
        return {"ok": True, "id": aid, "kind": "ai", "state": "failed", "error": "The AI did not answer in time. Cut it yourself, or try again."}
    out = {"ok": True, "id": aid, "kind": "ai", "state": e["state"], "error": e.get("error")}
    if e["state"] == "done":
        out.update(spec=e["result"]["spec"], did=e["result"]["did"])
    return out


BOT_SWITCH = STATE / "reel_edit_bots.json"


def bot_hold() -> str | None:
    """R-LAUNCH-HOLD (Vincent Dec 2: "no bot starts a render, a paid job or a post" until launch): a bot's edit is a render and its
    AI ask a paid read, so the bot path waits for his word: state/reel_edit_bots.json {"on": true}. Absent, unreadable or anything
    else = held (the words why). People's edits in Review are not held."""
    try:
        d = json.loads(BOT_SWITCH.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("on") is True:
            return None
    except (OSError, ValueError):
        pass
    return ("Bot edits are held until launch (R-LAUNCH-HOLD: no bot starts a render before Vincent tops up and lifts the hold);"
            " Elle edits in Review.")


def bot_edit(actor: str, rv_id: str, ec_id: str, spec=None, text: str = "", spawn=None, ai_spawn=None) -> dict:
    """F14 (release round 3, v271; Vincent Nov 11: "make a bot can use and edit it live for us"): a bot cuts, crops or zooms ONE Reel
    that waits in Review the way a person does: the same caps, counted together with the people's edits (one render at a time,
    MAX_PER_DAY edits, AI_PER_DAY asks), the same once-per-file key, the same 'back to Review' path, never a posted Reel.
    spec = the page's {keep, crop}; or text = plain words (prompt_spec, free). Words it cannot read open ONE AI ask that only
    PROPOSES: the bot saves the proposal with a second call carrying its keep / crop. by = the bot (bot:<name>, by_bot true).
    Runs on the dashboard host (core/mcp_jobs.py kind reel_edit), never inside the connector's write worker (it starts no process)."""
    if not _may_edit(actor, True):
        return _refused(True)
    held = bot_hold()
    if held:
        return {"ok": False, "held": True, "error": held}
    if isinstance(spec, dict) and (spec.get("keep") or spec.get("crop")):
        r = start(actor, rv_id, ec_id, spec, spawn=spawn, bot=True)
    elif str(text or "").strip():
        i = info(actor, rv_id, ec_id)
        if not i.get("ok"):
            return i
        ps = prompt_spec(str(text)[:500], i["dur"])
        if ps.get("unknown"):
            return {**ai_start(actor, rv_id, ec_id, str(text), spawn=ai_spawn, bot=True), "dur": i["dur"]}
        if not ps.get("ok"):
            return ps
        r = {**start(actor, rv_id, ec_id, ps["spec"], spawn=spawn, bot=True), "did": ps["did"], "dur": i["dur"]}
    else:
        return {"ok": False, "error": "Give keep / crop, or say the edit in words."}
    if r.get("ok") and r.get("id"):
        st = status(r["id"])
        if st.get("ok"):
            r.update(state=st["state"], error=st.get("error"), message=st["message"])
    return r


def http(method: str, path: str, query: dict, body: dict | None, person: str) -> tuple[dict, int]:
    """Called by core/review_queue.http after it checked the token and the person."""
    b = body or {}
    if method == "POST" and path.endswith("/edit_prompt"):
        i = info(person, str(b.get("rv_id") or ""), str(b.get("ec_id") or ""))
        r = prompt_spec(str(b.get("text") or "")[:500], i["dur"], b.get("spec")) if i.get("ok") else i
        if r.get("unknown"):   # reel-edit-ai-1111: words the parser cannot read -> the AI watches the video
            r = ai_start(person, str(b.get("rv_id") or ""), str(b.get("ec_id") or ""), str(b.get("text") or ""), b.get("spec"))
        return r, (200 if r.get("ok") else 409)
    if method == "GET" and path.endswith("/edit_info"):
        r = info(person, query.get("rv_id", [""])[0], query.get("ec_id", [""])[0])
    elif method == "GET" and path.endswith("/edit_status"):
        eid = query.get("id", [""])[0]
        r = ai_status(eid) if str(eid).startswith("ai-") else status(eid)
    elif method == "POST" and path.endswith("/edit"):
        r = start(person, str(b.get("rv_id") or ""), str(b.get("ec_id") or ""), b.get("spec"))
    else:
        return {"error": "not found"}, 404
    return r, (200 if r.get("ok") else 409)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--run":
        print(json.dumps(run(sys.argv[2]), default=str)[:400])
    elif len(sys.argv) == 3 and sys.argv[1] == "--ai":
        print(json.dumps(ai_run(sys.argv[2]), default=str)[:400])
