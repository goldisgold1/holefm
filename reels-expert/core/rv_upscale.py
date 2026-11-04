"""Automatic 1080p upscale of finished Reels (task_v246 item 2, COS 22:48 ICT Oct 29: "Sanctioned 1080p upscale tool (WaveSpeed) for the
Producer. Vincent's standing rule: auto-upscale finished Reels to 1080p without asking. Reels currently wait at 720p 'needs 1080p
upscale' until this exists.")

- Root timer (reels-rv-upscale.timer, every 5 min). Every finished, unpublished RV (reel_workspace cards; output attached in the last
  RECENT_DAYS days; QA not 'failed') whose video is under 1080 px on its short side is upscaled ONCE per output with the existing
  WaveSpeed path: wavespeed().upload_file -> core/finish.upscale (bytedance/video-upscaler, 1080p; ~US$0.0072 a clip, measured) ->
  download. The RV's own audio is muxed back unchanged (the upscaler never touches the spoken lines), the result is checked
  (short side >= 1080, same duration +-0.5 s, 9:16 kept), stored in the workspace media store and re-attached to the SAME RV with the
  SAME QA status (core/reel_workspace.attach_output; the 720p output stays in output_history). Nothing posts; QA is not changed.
- No Producer tool and no question: Vincent's standing rule. The Producer sees the new output and the note in the post check.
- Guards: enabled switch + daily_max in the store (defaults ON / 20), the signed daily $ cap (core/spend_caps), one RV at a time,
  failures recorded and retried at most MAX_TRIES times per output. Spend is recorded per RV in the store (estimate from core/cost).
- Store: state/rv_upscale.json (0644; read by core/reel_post for the post check note).

    python -m core.rv_upscale run [--rv RV_ID] [--dry]
    python -m core.rv_upscale show
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("RU_STATE_DIR") or ROOT / "state")
STORE = STATE / "rv_upscale.json"
LOCK = STATE / ".rv_upscale.lock"
WORK = Path(os.environ.get("RU_WORK_DIR") or ROOT / "outputs" / "rv_upscale")
SCHEMA = "rv-upscale.v246"
MODEL = "bytedance/video-upscaler"
TARGET = "1080p"
SHORT_MIN = 1080
RECENT_DAYS = 7
MAX_TRIES = 2
DEFAULTS = {"enabled": True, "daily_max": 20}
OWNER_WORDS = ('Vincent\'s standing rule (COS task_v246 22:48 ICT Oct 29): "auto-upscale finished Reels to 1080p without asking"')
UPSCALE_HOOK = None        # tests: fn(local_path) -> path of the upscaled file (no WaveSpeed)
PROBE_HOOK = None          # tests: fn(path) -> {"width","height","duration","audio"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).isoformat(timespec="seconds")


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("schema", SCHEMA)
    d.setdefault("config", dict(DEFAULTS))
    d.setdefault("rvs", {})
    d.setdefault("log", [])
    return d


def _write(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    d["log"] = d["log"][-200:]
    fd, name = tempfile.mkstemp(prefix=".rv_upscale-", suffix=".tmp", dir=STATE)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


def probe(path) -> dict:
    if PROBE_HOOK:
        return PROBE_HOOK(path)
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json",
                        str(path)], capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), {})
    return {"width": int(v.get("width") or 0), "height": int(v.get("height") or 0),
            "duration": float((j.get("format") or {}).get("duration") or 0),
            "audio": any(s.get("codec_type") == "audio" for s in j.get("streams") or [])}


def candidates(now: datetime | None = None) -> list[dict]:
    import reel_workspace as RW
    now = now or _now()
    pub = RW._publication_index()
    out = []
    for c in RW._read().get("cards") or []:
        for v in c.get("variants") or []:
            o = str(v.get("output") or "")
            if not o or v.get("published_url") or v.get("qa_status") == "failed" \
                    or any(p.get("rv_id") == v.get("id") for p in pub.get(c.get("id"), [])):
                continue
            try:
                at = datetime.fromisoformat(str(v.get("completed_at") or "").replace("Z", "+00:00"))
                at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
            except ValueError:
                continue
            if now - at <= timedelta(days=RECENT_DAYS):
                out.append({"ec_id": c.get("id"), "rv_id": v.get("id"), "output": o, "qa_status": v.get("qa_status") or "needs_review"})
    return out


def _spend_ok() -> str | None:
    """None = OK; else why not (the signed daily $ cap, Vincent's values; upscale ~US$0.0072)."""
    try:
        import cost as COST
        import spend_caps as SC
        st = SC.status()
        cap = float((st.get("caps") or {}).get("daily_usd") or 0)
        est = float(COST.estimate_model(MODEL) or 0.02)
        if cap and float(st.get("today_usd") or 0) + est > cap:
            return f"daily $ cap {cap} reached (today {st.get('today_usd')})"
    except Exception as exc:  # noqa: BLE001  the cap read failing never blocks a cents-level step silently: say so
        return f"spend cap unreadable ({type(exc).__name__}); waiting"
    return None


def _upscale_file(src: Path, dest: Path) -> tuple[Path, float]:
    if UPSCALE_HOOK:
        return Path(UPSCALE_HOOK(src)), 0.0
    import cost as COST
    import finish as F                      # pinned: called, never edited
    import gen_cli as G                     # pinned: called, never edited
    url = G.wavespeed().upload_file(str(src))
    up = F.upscale(url, target_resolution=TARGET)
    raw = dest.with_name(dest.stem + ".raw.mp4")
    F.download(up, str(raw))
    return raw, float(COST.estimate_model(MODEL) or 0)


def _mux(video: Path, audio_src: Path, dest: Path, has_audio: bool) -> None:
    if not has_audio:
        os.replace(video, dest)
        return
    cmd = ["ffmpeg", "-y", "-nostdin", "-v", "error", "-i", str(video), "-i", str(audio_src), "-map", "0:v:0", "-map", "1:a:0",
           "-c:v", "copy", "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0 or not dest.exists():
        raise RuntimeError("audio mux failed: " + (r.stderr or "")[:200])


def upscale_one(c: dict, log=print) -> dict:
    import reel_post as RP
    import reel_workspace as RW
    rec = {"ec_id": c["ec_id"], "from_output": c["output"], "at": _iso()}
    path, tmp = RP._local_file(c["output"])
    try:
        pi = probe(path)
        rec["from"] = f"{pi['width']}x{pi['height']}"
        if min(pi["width"], pi["height"]) >= SHORT_MIN:
            return {**rec, "status": "already_1080p"}
        WORK.mkdir(parents=True, exist_ok=True)
        dest = WORK / f"{c['rv_id']}-1080.mp4"
        raw, cost = _upscale_file(Path(path), dest)
        po = probe(raw)
        if min(po["width"], po["height"]) < SHORT_MIN or abs(po["duration"] - pi["duration"]) > 0.5 \
                or (po["width"] < po["height"]) != (pi["width"] < pi["height"]):
            raise RuntimeError(f"upscaled file failed the check: {po['width']}x{po['height']} {po['duration']:.2f}s vs "
                               f"{pi['width']}x{pi['height']} {pi['duration']:.2f}s")
        _mux(raw, Path(path), dest, pi["audio"])
        Path(raw).unlink(missing_ok=True)
        media = RW.store_local_media(str(dest))
        for _ in range(3):
            card = RW.get_card(c["ec_id"])
            v = next((x for x in card.get("variants") or [] if x.get("id") == c["rv_id"]), {})
            if v.get("output") != c["output"]:
                return {**rec, "status": "superseded", "note": "the RV got a new output while upscaling; the new one is checked next run",
                        "cost_usd_est": cost}
            try:
                RW.attach_output(c["ec_id"], c["rv_id"], output=media, qa_status=v.get("qa_status") or c["qa_status"],
                                 expected_revision=int((card.get("workspace") or {}).get("revision") or 0),
                                 actor="auto-upscale v246 (Vincent's standing 1080p rule)")
                break
            except RW.RevisionConflict:
                continue
        else:
            raise RuntimeError("EC kept changing while re-attaching (3 tries)")
        pf = probe(dest)
        return {**rec, "status": "upscaled", "to_output": media, "to": f"{pf['width']}x{pf['height']}", "file": str(dest),
                "audio": "the RV's own audio, unchanged" if pi["audio"] else "none in the RV", "cost_usd_est": cost,
                "model": MODEL, "qa_status_kept": v.get("qa_status") or c["qa_status"]}
    finally:
        if tmp:
            Path(path).unlink(missing_ok=True)


def run(only_rv: str | None = None, dry: bool = False, log=print, now: datetime | None = None) -> dict:
    out = {"done": [], "waiting": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        try:
            fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another run"}
        d = load()
        cfg = {**DEFAULTS, **(d.get("config") or {})}
        if not cfg["enabled"]:
            return {"disabled": True}
        today = (now or _now()).date().isoformat()
        used = sum(1 for r in d["rvs"].values() if r.get("status") == "upscaled" and str(r.get("at", ""))[:10] == today)
        todo = []
        for c in candidates(now):
            if only_rv and c["rv_id"] != only_rv:
                continue
            prev = d["rvs"].get(c["rv_id"]) or {}
            if prev.get("to_output") == c["output"] or (prev.get("from_output") == c["output"] and prev.get("status") in ("already_1080p", "upscaled")):
                continue
            if prev.get("from_output") == c["output"] and prev.get("status") == "error" and int(prev.get("tries") or 0) >= MAX_TRIES and not only_rv:
                continue
            todo.append(c)
        out["todo"] = [c["rv_id"] for c in todo]
        if dry or not todo:
            return out
        for c in todo:
            prev = d["rvs"].get(c["rv_id"]) or {}
            try:
                path, tmp = __import__("reel_post")._local_file(c["output"])
                small = min(probe(path)["width"], probe(path)["height"]) < SHORT_MIN
                if tmp:
                    Path(path).unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001
                d["rvs"][c["rv_id"]] = {"ec_id": c["ec_id"], "from_output": c["output"], "at": _iso(), "status": "error",
                                        "error": f"video not readable: {str(exc)[:200]}",
                                        "tries": (int(prev.get("tries") or 0) + 1) if prev.get("from_output") == c["output"] else 1}
                _write(d)
                continue
            if not small:
                d["rvs"][c["rv_id"]] = {"ec_id": c["ec_id"], "from_output": c["output"], "at": _iso(), "status": "already_1080p"}
                _write(d)
                continue
            if used >= int(cfg["daily_max"]):
                out["waiting"] = f"daily_max {cfg['daily_max']} reached"
                break
            why = _spend_ok() if not UPSCALE_HOOK else None
            if why:
                out["waiting"] = why
                break
            try:
                r = upscale_one(c, log)
            except Exception as exc:  # noqa: BLE001
                r = {"ec_id": c["ec_id"], "from_output": c["output"], "at": _iso(), "status": "error", "error": f"{type(exc).__name__}: {str(exc)[:240]}",
                     "tries": (int(prev.get("tries") or 0) + 1) if prev.get("from_output") == c["output"] else 1}
            d["rvs"][c["rv_id"]] = r
            d["log"].append({"at": _iso(), "rv_id": c["rv_id"], "status": r["status"], "error": r.get("error"), "cost_usd_est": r.get("cost_usd_est")})
            used += r["status"] == "upscaled"
            out["done"].append({"rv_id": c["rv_id"], "status": r["status"], **({"error": r["error"]} if r.get("error") else {})})
            log(f"{c['rv_id']}: {r['status']} {r.get('from', '')} -> {r.get('to', '')} {r.get('error', '')}")
            _write(d)
            break                                        # one paid upscale per run (5-min timer)
    return out


def note(rv_id: str, output: str) -> str | None:
    """For core/reel_post's check: what happened to this RV's resolution (None = nothing recorded)."""
    r = (load().get("rvs") or {}).get(rv_id)
    if not r:
        return None
    if r.get("to_output") == output:
        return f"auto-upscaled to 1080p ({r.get('from')} -> {r.get('to')}, WaveSpeed, {str(r.get('at'))[:16]}Z; QA status kept)"
    if r.get("from_output") == output and r.get("status") == "error":
        return f"1080p auto-upscale failed ({r.get('tries')} tries): {str(r.get('error'))[:140]}"
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--rv")
    r.add_argument("--dry", action="store_true")
    sub.add_parser("show")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(a.rv, a.dry), indent=1, default=str))
    else:
        print(json.dumps(load(), indent=1, ensure_ascii=False)[:20000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
