"""Post an approved Reel to Instagram through Zernio, from the server (owner 2026-10-20: "we could use our server and Dot
just calls the Zernio API from there"; Dot owns posting).

check(ec_id, rv_id) lists every blocker without posting. enqueue(...) (Dot, through the connector: no network there) records a
queued post after the same checks; run_queue() (the reels-reel-post timer, every minute) sends it:
  1. uploads the finished video to Zernio (POST /v1/media/presign, then PUT the file),
  2. creates the Instagram post (POST /v1/posts, Idempotency-Key = request_id): a Reel (single video), optional trial Reel
     (trialParams), now or at a scheduled time,
  3. records the attempt in state/reel_posts.json (one post per RV; a retried request_id replays its saved result),
  4. when Zernio returns the live URL, links it to the Reel and its Test (reel_workspace.mark_published).
A Reel can be posted only when: its RV has a finished video with QA passed, it is not published yet, its EC is assigned to a
Test whose account is active and connected to Zernio. The caption is the poster's (Dot's) and is required."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "reel_posts.json"
API = "https://zernio.com/api/v1"
ZID = re.compile(r"^[a-f0-9]{24}$")
MAX_BYTES = 300 * 1024 * 1024  # Zernio's Instagram Reel limit

# ---- v243 (task_v243, COS under Vincent 2026-10-29 15:50 ICT): dot-bridge hosted links (/bridge/files/<key>/<file>) are public
# for 48 h only (bridge/server.py UPLOAD_TTL_S); the 6 C5 Reels of camp_0016 failed at send with a bare "HTTP Error 404" from
# the expired link. The bridge keeps the file (hosted/<key>/) and the job's copy (artifacts/<job>/<same name>) on this host, so a
# post uses the local file; a link with no local file is a blocker. The connector worker (hole-mcp) cannot read the bridge store:
# it reads BRIDGE_INDEX, which the root reel-post timer refreshes every minute (refresh_bridge_index).
BRIDGE_STATE = Path("/var/lib/dot-bridge")
BRIDGE_INDEX = ROOT / "state" / "bridge_links.json"
LINK_WARN_H = 8   # links last 48 h: an output attached for posting more than ~40 h ago is flagged on the wake
EXPIRED_MSG = "video link expired (hosted links last 48 h): re-attach a fresh output"


def _cfg():
    try:
        from . import config_loader as C
    except ImportError:
        import config_loader as C
    return C


def _rw():
    try:
        from . import reel_workspace as RW
    except ImportError:
        import reel_workspace as RW
    return RW


def _token() -> str:
    t = _cfg().key("ZERNIO_API_KEY").strip().strip('"').strip("'")
    if not t:
        raise ValueError("the Zernio API key is not configured on this host")
    return t


def _call(method: str, path: str, body: dict | None = None, idem: str = "") -> tuple[int, dict]:
    headers = {"Authorization": "Bearer " + _token(), "Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    if idem:
        headers["Idempotency-Key"] = idem
    req = urllib.request.Request(API + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            data = json.loads(exc.read() or b"{}")
        except ValueError:
            data = {}
        return exc.code, data


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sg():   # content-1123: R-HOLD-TILL-TIME, core/send_gate.py
    try:
        from . import send_gate as SG
    except ImportError:
        import send_gate as SG
    return SG


def _ps():   # postswitch-1123: the one posting switch (pause / Stop all), core/post_switch.py
    try:
        from . import post_switch as PS
    except ImportError:
        import post_switch as PS
    return PS


class PostsUnreadable(RuntimeError):
    pass


# launch1202 posting PAY (Vincent Dec 2 2026, delegated: "never send while Zernio refuses"). Zernio answers 402 "Account paused:
# payment required" for every call while the bill is unpaid. That is the bill, not the post: nothing went out, so the post STAYS
# QUEUED (never failed or "unknown", its one automatic retry is not spent) and nothing is sent while Zernio refuses.
#  - The one home of the fact: state/zernio_reads_run.json "payment" (the hourly Zernio read, core/zernio_reads_ingest). A flag
#    younger than PAY_FRESH_H holds every Zernio send; an older one is ignored (a dead read timer never holds posting for good).
#  - A 402 met at send (upload or post call) puts the row back to queued with pay_held_at; it is tried again after PAY_RETRY_MIN.
#  - When Vincent pays, the next hourly read clears the flag and the posts go at their slots (spaced as always).
ZERNIO_RUN = ROOT / "state" / "zernio_reads_run.json"
PAY_FRESH_H = 3        # TARGET: three hourly reads
PAY_RETRY_MIN = 30     # TARGET: one try per row per half hour while Zernio refuses
_PAY_RX = re.compile(r"\b402\b|payment required|account paused", re.I)   # same words as core/zernio_reads_ingest.PAYMENT


def pay_refusal(text) -> bool:
    return bool(_PAY_RX.search(str(text or "")))


def cap_wait(rec: dict, now: datetime | None = None) -> dict | None:
    """launch1202 CAP-SEND: None = under R-POST-CAP today, send. Else the row moved to the next day's first free slot (or left where
    it is when none is free), never sent and never dropped. The cap and slot times are autopost's (one home); an unreadable cap =
    no cap, as autopost does."""
    now = now or datetime.now(timezone.utc)
    try:
        import autopost as _AP
        cap, slots = _AP.post_cap(), list(_AP.cfg().get("slots_et") or [])
    except Exception:  # noqa: BLE001
        return None
    if rec.get("trial"):   # trials-1202 TR-1: a Trial Reel waits on its own daily number (steer.LIMITS) and its own spaced times
        try:
            try:
                from . import trial_reels as _TR
            except ImportError:
                import trial_reels as _TR
            cap, slots = _TR.per_day(), _TR.slot_hm()
        except Exception:  # noqa: BLE001
            return None
    go, why, nxt = _sg().cap_check(rec, _read()["posts"], now, cap, slots)
    if go == "send":
        return None
    if nxt:
        row = _set_post(rec["request_id"], scheduled_for=nxt, rescheduled_from=rec.get("scheduled_for"), reschedule_why=why[:300])
        return {**row, "held": f"{why}: it waits for {nxt}", "replayed": False}
    return {**rec, "held": f"{why}: no free slot in the next {_sg().CAP_DAYS} days, it stays queued", "replayed": False}


def zernio_refuses(rec: dict | None = None, now: datetime | None = None) -> str:
    """'' when Zernio may be called for this row; else the plain reason it waits. Never raises (an unreadable file = no hold)."""
    now = now or datetime.now(timezone.utc)
    try:
        d = json.loads(ZERNIO_RUN.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        d = {}
    at = _ts_utc(d.get("at"))
    if d.get("payment") and at and timedelta(0) <= now - at < timedelta(hours=PAY_FRESH_H):
        return (f"Zernio refuses: {str(d.get('why') or 'payment required')[:80]} (Zernio read {d.get('at')}): the post waits on"
                " our server, nothing is sent until Zernio is paid")
    last = _ts_utc((rec or {}).get("pay_held_at"))
    if last and timedelta(0) <= now - last < timedelta(minutes=PAY_RETRY_MIN):
        return (f"Zernio refused this post for payment at {(rec or {}).get('pay_held_at')}: it waits, tried again"
                f" {PAY_RETRY_MIN} min later")
    return ""


def _read() -> dict:
    """ap1129 FX2: a MISSING file = no posts yet. An unreadable or half-written file raises (it used to read as "no posts", so the
    never-post-twice and one-file-once checks passed and the next write replaced every row with one): nothing is posted or
    written until it is readable again."""
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError) as exc:
        raise PostsUnreadable(f"state/{STATE.name} is unreadable or half-written ({type(exc).__name__}): nothing is posted or"
                              " written until it is fixed (fails closed)") from None
    if not isinstance(d, dict) or not isinstance(d.get("posts", []), list):
        raise PostsUnreadable(f"state/{STATE.name} has the wrong shape: nothing is posted or written until it is fixed")
    d.setdefault("posts", [])
    return d


def _write(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE.parent, prefix=".reel_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
        fh.flush()
        os.fsync(fh.fileno())   # ap1129 FX2: the rename never publishes a half-written file
    os.replace(tmp, STATE)


def _accounts() -> dict:
    try:
        rows = json.loads((ROOT / "state" / "accounts.json").read_text(encoding="utf-8")).get("profiles") or []
    except (OSError, ValueError):
        rows = []
    return {r.get("id"): r for r in rows if isinstance(r, dict)}


# ---- v227 post gate (task_v227; Vincent 2026-10-28 23:04 ICT: the approved flowchart says "Audit + US fit score: nothing posts
# without it"). WARN = every post check shows the gate and a warning, the post still goes; "block" = a blocker. Switching to block
# is Vincent's call (System map decision card); no bot changes it.
# launch1202 A08 (Vincent decided "enforce once the code US read runs"; core/usfit_read ran 20 real reads Dec 1; dry run Dec 2 on the
# 8 Reels in the pipe: no Reel newly held except a stitch check that could not run): every gate reason is now a blocker.
POST_GATE_MODE = "block"


US_FIT_BAR = 70   # Vincent Nov 6 2026 (PC Claude chat): 70 for finished Reels (first frames stay 75); read only here, not a setting
SOURCE_LABEL = "source rating, not Reel score"

# R-POST-GATE enforcement (Vincent 2026-11-07 ~19:50 ICT "Yes, fix all"; PC Claude factory/posting leaks fix). Whatever
# POST_GATE_MODE says (warn still covers the other flags), a Reel posts only with:
#   - the Analyst's own pre-publish read of THIS finished Reel at US fit 70+ (a source rating never counts), and
#     (usfit-first-1201, Vincent Dec 1 2026) the code read of this exact file (core/usfit_read) is that read: us_fit_read;
#     the Analyst's own read counts only when the file has no code read, and a code read under the bar wakes no re-read,
#   - no prepub transcript drift / speech_missing (similarity under prepub_transcript MATCH_MIN 0.90), unless the Analyst saved a
#     newer pre-publish read of the Reel AFTER that flag whose note STARTS with "transcript-ok" ("... no transcript-ok" never clears).
# These are blockers in check(); core/autopost holds queued / scheduled posts that fail them (post_gate_sweep) and wakes the
# Analyst (state/wake_oneoff.json). A held post goes out again only with "resend-approved" (the owner's word).
POST_GATE_RULE = "R-POST-GATE"
TX_BLOCK = ("drift", "speech_missing")
TX_OK_WORD = "transcript-ok"
TX_BAR = 0.90   # core/prepub_transcript.MATCH_MIN (not imported: that module loads the pinned finish module lazily only)

# R-SOURCE-VIDEO (Vincent 2026-11-07 ~22:55 ICT: "it need to include the source video" / "Why doesnt some video it send to
# higgsfield doesnt include the source video"; PC Claude). A Reel posts only when the bridge job that made its file sent the
# source Reel video to Higgsfield as the motion / reference video. Per job in state/source_video.json {"jobs": {job_id:
# {"source_video": bool, "evidence", "model", "by", "at"}}} (audit + the root sync from the Higgsfield ledger). No record =
# blocked. autopost's sweep holds posts that fail it (held_rule R-SOURCE-VIDEO); a remake from a NEW job re-queues.
SOURCE_VIDEO_RULE = "R-SOURCE-VIDEO"
SOURCE_VIDEO_FILE = ROOT / "state" / "source_video.json"
SOURCE_VIDEO_WORDS = 'Vincent 2026-11-07: "it need to include the source video"'
_JOB_RE = re.compile(r"job-\d{8}-[A-Za-z0-9-]+")


def _bridge_links() -> dict:
    try:
        return json.loads(BRIDGE_INDEX.read_text(encoding="utf-8")).get("links") or {}
    except (OSError, ValueError):
        return {}


def lineage_job(rv: dict):
    """The bridge job that made this RV's current file: the last job id in its output history (file names or hosted links)."""
    outs = [h.get("output") for h in rv.get("output_history") or [] if isinstance(h, dict)] + [rv.get("output")]
    links, last = None, None
    for o in outs:
        if not isinstance(o, str) or not o:
            continue
        m = _JOB_RE.search(o.rsplit("/", 1)[-1])
        if m:
            last = m.group(0).rstrip("-")
            continue
        if "/bridge/files/" in o:
            links = _bridge_links() if links is None else links
            jid = (links.get(o.split("/bridge/files/", 1)[1].split("?", 1)[0]) or {}).get("job_id")
            if jid:
                last = jid
    return last


def _sv_file() -> dict:
    try:
        d = json.loads(SOURCE_VIDEO_FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def sync_source_video() -> int:
    """Root (reels-reel-post timer): add R-SOURCE-VIDEO records from the Higgsfield ledger to state/source_video.json:
    attached step=video rows that declared source_video (hub gate, 2026-11-07) and variant rows. Rows without the
    declaration add nothing (unknown stays blocked). Never overwrites a record. -1 = the ledger is not readable here."""
    led = BRIDGE_STATE / "higgsfield_ledger.jsonl"
    if not os.access(led, os.R_OK):
        return -1
    found = {}
    with open(led, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("kind") != "attached" or (r.get("step") or "video") not in ("video", "variant") or not r.get("job_id"):
                continue
            if (r.get("step") or "video") == "video" and str(r.get("model") or "").startswith(("nano_", "seedream", "gpt_image")):
                continue
            if r.get("source_video") is not True:
                continue   # older rows never declared it: no record (blocked as unknown), never guessed either way
            found[r["job_id"]] = {"source_video": True, "model": r.get("model"), "at": r.get("at"), "by": "higgsfield ledger",
                                  "evidence": f"source_video={r.get('source_video_media_id') or 'winning Reel video (variant)'}"
                                              f" (Higgsfield {r.get('higgsfield_job_id')}, {r.get('step') or 'video'})"}
    d = _sv_file()
    jobs = d.setdefault("jobs", {})
    new = {j: v for j, v in found.items() if j not in jobs}
    if not new:
        return 0
    jobs.update(new)
    fd, tmp = tempfile.mkstemp(dir=SOURCE_VIDEO_FILE.parent, prefix=".source_video.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, SOURCE_VIDEO_FILE)
    return len(new)


def source_video_status(rv: dict) -> dict:
    """{job_id, source_video: True / False / None, evidence, model} for this RV's current file (R-SOURCE-VIDEO)."""
    jid = lineage_job(rv)
    jobs = _sv_file().get("jobs") or {}
    rec = ((jobs.get(jid) or {}) if jid else {}) or (_sv_file().get("rvs") or {}).get(rv.get("id")) or {}
    return {"job_id": jid, "source_video": rec.get("source_video"), "evidence": rec.get("evidence"), "model": rec.get("model")}


def source_video_msg(s: dict):
    if s.get("source_video") is True:
        return None
    if s.get("source_video") is False:
        return (f"{SOURCE_VIDEO_RULE}: job {s.get('job_id')} rendered this Reel WITHOUT the source video as reference"
                f" ({SOURCE_VIDEO_WORDS}): remake it with the source video driving the motion")
    return (f"{SOURCE_VIDEO_RULE}: no record that job {s.get('job_id') or '(none)'} sent the source Reel video to Higgsfield"
            f" ({SOURCE_VIDEO_WORDS}): remake it with the source video")


MASTER_SHORT_MIN = 1064       # 1080p master (media_autoclean.SHORT_MIN); when rv_upscale is enabled
MASTER_SHORT_MIN_720 = 704    # 720p-direct master (rv_upscale disabled, Vincent Dec 9 2026); media tool crop leaves ~712-720 px


def _upscale_enabled() -> bool:
    try:
        import rv_upscale as RU
        return bool(RU.is_enabled())
    except Exception:  # noqa: BLE001
        return True


def master_short_min() -> int:
    return MASTER_SHORT_MIN if _upscale_enabled() else MASTER_SHORT_MIN_720
_DIM_CACHE: dict = {}


def _mp4_dims(path: Path) -> tuple[int, int] | None:
    """Read coded video (width, height) from an ISO BMFF (MP4/MOV) moov/trak/stsd atom without spawning ffprobe
    (safe inside MCP read_guard / write_guard where subprocess.Popen is blocked)."""
    import struct
    try:
        size = path.stat().st_size
    except OSError:
        return None

    def iter_boxes(f, start: int, end: int):
        pos = start
        while pos + 8 <= end:
            f.seek(pos)
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            bsize, btype = struct.unpack(">I4s", hdr)
            hsize = 8
            if bsize == 1:
                ext = f.read(8)
                if len(ext) < 8:
                    break
                bsize = struct.unpack(">Q", ext)[0]
                hsize = 16
            elif bsize == 0:
                bsize = end - pos
            if bsize < hsize or pos + bsize > end:
                break
            yield btype, pos + hsize, pos + bsize
            pos += bsize

    try:
        with open(path, "rb") as f:
            moov = None
            for btype, dstart, dend in iter_boxes(f, 0, size):
                if btype == b"moov":
                    moov = (dstart, dend)
                    break
            if not moov:
                return None
            for ttype, tdstart, tdend in iter_boxes(f, *moov):
                if ttype != b"trak":
                    continue
                is_video = False
                dims = None
                for mtype, mdstart, mdend in iter_boxes(f, tdstart, tdend):
                    if mtype != b"mdia":
                        continue
                    for stype, sdstart, sdend in iter_boxes(f, mdstart, mdend):
                        if stype == b"hdlr" and sdend - sdstart >= 12:
                            f.seek(sdstart + 8)
                            if f.read(4) == b"vide":
                                is_video = True
                        elif stype == b"minf":
                            for xtype, xdstart, xdend in iter_boxes(f, sdstart, sdend):
                                if xtype == b"stbl":
                                    for ytype, ydstart, ydend in iter_boxes(f, xdstart, xdend):
                                        if ytype == b"stsd" and ydend - ydstart >= 48:
                                            f.seek(ydstart + 8)
                                            entry_hdr = f.read(8)
                                            if len(entry_hdr) == 8:
                                                esize, _fmt = struct.unpack(">I4s", entry_hdr)
                                                if esize >= 40 and ydstart + 16 + 32 <= ydend:
                                                    f.seek(ydstart + 16 + 24)
                                                    w, h = struct.unpack(">HH", f.read(4))
                                                    if w > 0 and h > 0:
                                                        dims = (w, h)
                if is_video and dims:
                    return dims
    except OSError:
        return None
    return None


def master_dims(path):
    """(width, height) of a local video file, cached by path + mtime + size; None when unreadable."""
    p = Path(path)
    try:
        st = p.stat()
    except OSError:
        return None
    k = (str(p), st.st_mtime_ns, st.st_size)
    if k not in _DIM_CACHE:
        dims = _mp4_dims(p)
        if dims is not None:
            _DIM_CACHE[k] = dims
        else:
            import subprocess
            try:
                out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                                      "-of", "csv=p=0:s=x", str(p)], capture_output=True, text=True, timeout=20).stdout.strip()
                w, h = (int(x) for x in out.splitlines()[0].split("x")[:2])
                _DIM_CACHE[k] = (w, h)
            except Exception:  # noqa: BLE001
                return None
    return _DIM_CACHE[k]


def publish_as_is(rv_id: str, output: str):
    """R-REMAKE-OK "Approve for publish" (Vincent 2026-11-08 ~14:05 ICT: "sometimes remake get flag positive so add a "Approve for
    publish: so it send to the queue cause sometimes the reels is fire but it flag anyway"): the per-RV owner override recorded in
    state/remake_ok.json (core/remake_ok.publish_override), for this exact file only. It lifts the R-SOURCE-VIDEO post-time blocker
    and the flagged first-frame audit for that file; everything else still applies. The generation guard never reads it."""
    if not rv_id or not output:
        return None
    try:
        import remake_ok as _RO
        _r = _RO.publish_override(str(rv_id), str(output))
        if not _r:   # asisfix-1110: the override follows the file through autopost's subtitle step, and only that file
            _src = _captioned_from(str(rv_id), str(output))
            _r = _RO.publish_override(str(rv_id), _src) if _src else None
        return _r
    except Exception:  # noqa: BLE001  (no override = the normal blockers)
        return None


def review_ok(rv_id: str, output: str):
    """approvefix-1110: a person's Approve in Review for this exact file (core/review_queue.person_approved), or None."""
    if not rv_id or not output:
        return None
    try:
        try:
            from . import review_queue as _RQ
        except ImportError:
            import review_queue as _RQ
        return _RQ.person_approved(str(rv_id), str(output))
    except Exception:  # noqa: BLE001  (no approval = the normal blockers)
        return None


def look_ok(rv_id: str, output: str):
    """REVIEWER Nov 29: the look that QA "needs_review" asks for = a person's Approve of this file (review_ok), else, only with the
    Reel switch "machine_qa" on, the machine reviewer's pass of THIS file (core/machine_review). Anything unreadable = no look."""
    ok = review_ok(rv_id, output)
    if ok:
        return ok
    try:   # v1-reviewer-qa 1207: honor HoleBot Reel Inspector PASS when state/upstream.json switches.inspector_live is True
        try:
            from . import reel_inspector as _RI
        except ImportError:
            import reel_inspector as _RI
        if _RI.inspector_live():
            return _RI.inspector_ok(str(rv_id))
    except Exception:  # noqa: BLE001
        return None
    try:
        try:
            from . import machine_review as _MR
        except ImportError:
            import machine_review as _MR
        return _MR.machine_ok("reel", str(rv_id), str(output))
    except Exception:  # noqa: BLE001
        return None


def source_video_block(rv: dict):
    if not rv.get("output") or publish_as_is(str(rv.get("id") or ""), str(rv.get("output"))):
        return None
    return source_video_msg(source_video_status(rv))


def _ts_utc(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


US_FIT_GATE = False   # Vincent Dec 3 2026: "thats dumb, we only use the reel reviewer inspector": no US-fit read gates posting; the words check stays


def post_gate_block(gate: dict) -> list[str]:
    """R-POST-GATE blockers for one Reel, from _post_gate()'s result ([] = the rule is met)."""
    out = []
    us, kind = gate.get("us_fit"), gate.get("us_fit_kind")
    if gate.get("us_fit_waived") or not US_FIT_GATE:   # Vincent 2026-11-09: a person's pick whose frame carries US cues skips the US-fit bar; the words check below still applies
        pass
    elif kind != "reel":
        out.append(f"{POST_GATE_RULE}: no Analyst pre-publish read of this finished Reel"
                   + (f" (only {gate.get('us_fit_source')} = {us}, which does not count)" if us is not None else "")
                   + ": the Analyst watches the finished Reel and saves a US-fit read first")
    elif not isinstance(us, (int, float)) or us < US_FIT_BAR:
        if gate.get("us_fit_by") == "code":   # usfit-first-1201: the code read's verdict for this file; no Analyst re-read
            out.append(f"{POST_GATE_RULE}: pre-publish US fit {us} from the code read of this file is under {US_FIT_BAR}")
        else:
            out.append(f"{POST_GATE_RULE}: Analyst pre-publish US fit {us} is under {US_FIT_BAR}")
    tx = gate.get("transcript") or {}
    if tx.get("verdict") in TX_BLOCK and not gate.get("transcript_cleared"):
        out.append(f"{POST_GATE_RULE}: transcript match {tx.get('similarity')} is under the {TX_BAR} FLAG bar"
                   f" ({str(tx.get('summary') or '')[:140]}): it posts only after a newer Analyst pre-publish read whose"
                   f" note starts with \"{TX_OK_WORD}\"")
    return out


_AUF: dict = {}
_TX_OK_RX = re.compile(r"\s*transcript-ok\b(?!\s*(?:not|n't|no)\b)", re.I)


def tx_ok_of(rec: dict) -> dict:
    """A4 1128 (EC15: held at 10:21 although the Analyst's 08:43 read began "transcript-ok: ..."): the Analyst's save tool takes
    the words claim as the start of the us_rubric note OR of the read's hook text (observed.hook.value), where the bot writes it.
    {"tx_ok": bool, "tx_ok_at": when that claim was saved}: the note counts from the score's time, the hook from the read's own
    save time (a re-save without us_rubric keeps the old score but writes a new hook). "transcript-ok NOT ..." never counts."""
    u = rec.get("prepub_us_fit") if isinstance(rec.get("prepub_us_fit"), dict) else {}
    if _TX_OK_RX.match(str(u.get("note") or "")):
        return {"tx_ok": True, "tx_ok_at": str(u.get("at") or rec.get("analyzed_at") or "")}
    obs = rec.get("observed") if isinstance(rec.get("observed"), dict) else {}
    hook = obs.get("hook")
    text = hook.get("value") if isinstance(hook, dict) else hook
    if isinstance(text, str) and _TX_OK_RX.match(text):
        return {"tx_ok": True, "tx_ok_at": str(rec.get("analyzed_at") or u.get("at") or "")}
    return {"tx_ok": False, "tx_ok_at": None}


def analyst_us_fit(rv_id: str, ec_id: str = "", bot_only: bool = False) -> dict | None:
    """v244 (task_v244): the newest Grok Analyst pre-publish US-fit score of this produced Reel (reel_observations.json
    records with prepub_us_fit, saved by marketing_reel_analysis_save kind observation / ec_source with us_rubric).
    usfit-first-1201: bot_only = the Analyst's own reads only (code reads saved in the same store left out). The post gate's read
    is us_fit_read (the code read of the exact file first)."""
    p = ROOT / "state" / "reel_observations.json"
    try:
        m = p.stat().st_mtime_ns
        if _AUF.get("m") != m:
            recs = json.loads(p.read_text(encoding="utf-8")).get("records") or {}
            idx: dict = {}
            bot: dict = {}
            for r in (recs.values() if isinstance(recs, dict) else recs):
                if not isinstance(r, dict) or not isinstance(r.get("prepub_us_fit"), dict):
                    continue
                u, ctx = r["prepub_us_fit"], r.get("context") or {}
                if not isinstance(u.get("score"), (int, float)):
                    continue
                row = {"score": int(u["score"]), "request_id": u.get("request_id") or (r.get("analyzed_by") or {}).get("request_id"),
                       "at": str(u.get("at") or r.get("analyzed_at") or ""), "record_id": r.get("id"), "basis": u.get("basis"),
                       "ec_id": ctx.get("ec_id"), "note": str(u.get("note") or "")[:400], **tx_ok_of(r),
                       "by": u.get("by") or "analyst"}
                for key in {ctx.get("rv_id"), *(r.get("posts") or [])} - {None, ""}:
                    if key not in idx or row["at"] > idx[key]["at"]:
                        idx[key] = row
                    if row["by"] != "code" and (key not in bot or row["at"] > bot[key]["at"]):
                        bot[key] = row
            _AUF.clear()
            _AUF.update(m=m, idx=idx, bot=bot)
    except (OSError, ValueError):
        return None
    row = (_AUF.get("bot" if bot_only else "idx") or {}).get(rv_id)
    # ap1128 M: a read saved under the EC its RV is named after ("C5-PROD-...-EC01" for "C5-PROD-...-EC01-RV1") is this Reel's
    # read even on a card with another id (EC-DRAFT-...). Generic RV ids ("RV1") still need the same card.
    _own = bool(row and row.get("ec_id") and str(rv_id).startswith(str(row.get("ec_id")) + "-"))
    if not row or (ec_id and row.get("ec_id") not in (None, "", ec_id) and not _own):
        return None
    return {k: v for k, v in row.items() if k != "ec_id"}


def us_fit_read(rv_id: str, ec_id: str = "", output: str = "") -> dict | None:
    """usfit-first-1201 (Vincent Dec 1 2026, "ok fix that"; R-POST-GATE): the pre-publish US-fit read the post gate (and the Review
    card) use for this Reel FILE. The code read of this exact file (core/usfit_read.code_read, by its output link, or of the file
    autopost subtitled it from) is the reader; the Analyst's own newest read counts only when the file has no code read. The words
    claim (transcript-ok) is always the Analyst's: tx_ok / tx_ok_at come from the Analyst's newest read. Read only."""
    bot = analyst_us_fit(rv_id, ec_id, bot_only=True)
    code = None
    if output:
        try:
            import usfit_read as _UR
            if not _UR.is_on():   # the code reader switched off: the Analyst's read is the read again
                return bot
            code = _UR.code_read(ec_id, rv_id, output)
            orig = None if code else _captioned_from(rv_id, output)
            if orig:
                code = _UR.code_read(ec_id, rv_id, orig)
        except Exception:  # noqa: BLE001  an unreadable code-read log = no code read: the Analyst's read is the fallback
            code = None
    if not code:
        return bot
    return {**code, "tx_ok": bool((bot or {}).get("tx_ok")), "tx_ok_at": (bot or {}).get("tx_ok_at")}


_TXC: dict = {}
TX_FLAGS = ("drift", "speech_missing", "not_checked")
_APC: dict = {}


def _captioned_from(rv_id: str, output: str) -> str | None:
    """The file autopost subtitled into `output` (state/autopost.json rvs[rv].captioned_from), or None."""
    p = ROOT / "state" / "autopost.json"
    try:
        m = p.stat().st_mtime_ns
        if _APC.get("m") != m:
            _APC.clear()
            _APC.update(m=m, rvs=json.loads(p.read_text(encoding="utf-8")).get("rvs") or {})
    except (OSError, ValueError):
        return None
    rec = (_APC.get("rvs") or {}).get(rv_id) or {}
    return rec.get("captioned_from") if rec.get("captioned_output") == output else None


def transcript_check(rv_id: str, output: str = "") -> dict:
    """v246 (task_v246 item 6): the root transcript-vs-source check of this RV's CURRENT output (core/prepub_transcript, every 10 min;
    state/prepub_transcript.json). No record for this output = not_checked (a flag, never a silent pass)."""
    p = ROOT / "state" / "prepub_transcript.json"
    try:
        m = p.stat().st_mtime_ns
        if _TXC.get("m") != m:
            _TXC.clear()
            _j = json.loads(p.read_text(encoding="utf-8"))
            _TXC.update(m=m, rvs=_j.get("rvs") or {}, bo=_j.get("by_output") or {})   # outkey-1113
    except (OSError, ValueError):
        _TXC.clear()
    r = (_TXC.get("rvs") or {}).get(rv_id)
    _bo = _TXC.get("bo") or {}   # outkey-1113: this exact file first (generic RV ids like RV1 / NEW-RV1 collide across ECs)
    if output and _bo.get(output):
        r = _bo[output]
    elif output and _bo:
        _src = _captioned_from(rv_id, output)
        if _src and _bo.get(_src):
            r = _bo[_src]
    via = False
    if r and output and r.get("output") != output:   # R-POST-GATE fix 2026-11-07: a subtitled copy keeps its source file's check
        via = _captioned_from(rv_id, output) == r.get("output")
        if not via:
            r = None
    if not r:
        return {"verdict": "not_checked", "summary": "transcript vs source not checked yet for this output (runs every 10 min)",
                "flag": True}
    out = {k: r.get(k) for k in ("verdict", "similarity", "summary", "at", "basis", "source_id", "clear_since")}
    if via:
        out["summary"] = str(out.get("summary") or "") + " (checked on the file before autopost burned in subtitles)"
    out["changes"] = (r.get("changes") or [])[:4]
    out["flag"] = r.get("verdict") in TX_FLAGS
    return out


_STC: dict = {}
ST_FLAGS = ("stitch", "suspect", "not_checked")


def stitch_check(rv_id: str, output: str = "") -> dict:
    """v247 (task_v247 item 6): the root stitch / join check of this RV's CURRENT output (core/prepub_stitch, every 10 min;
    state/prepub_stitch.json). stitch = a hard cut (two clips joined) = FAIL; suspect / not checked = a flag."""
    p = ROOT / "state" / "prepub_stitch.json"
    try:
        m = p.stat().st_mtime_ns
        if _STC.get("m") != m:
            _STC.clear()
            _j = json.loads(p.read_text(encoding="utf-8"))
            _STC.update(m=m, rvs=_j.get("rvs") or {}, bo=_j.get("by_output") or {})   # outkey-1113
    except (OSError, ValueError):
        _STC.clear()
    r = (_STC.get("rvs") or {}).get(rv_id)
    if output and (_STC.get("bo") or {}).get(output):   # outkey-1113: this exact file first
        r = _STC["bo"][output]
    if not r or (output and r.get("output") != output):
        return {"verdict": "not_checked", "summary": "stitch/join not checked yet for this output (runs every 10 min)", "flag": True}
    out = {k: r.get(k) for k in ("verdict", "summary", "at", "seconds")}
    out["cuts"] = (r.get("cuts") or [])[:3]
    out["reset"] = r.get("reset")
    out["flag"] = r.get("verdict") in ST_FLAGS
    out["fail"] = r.get("verdict") == "stitch"
    return out


def _post_gate(card: dict, rv: dict) -> dict:
    """Audit (QA passed or a first-frame audit) + a US-fit score for this Reel. v244: the Analyst's pre-publish score of the
    produced RV first; the EC's source ratings (card us_fit / source_selection.us_fit, first-frame audit, the Analyst's
    source read) are only a fallback, labelled "source rating, not Reel score". Read only. The 75 bar only sets
    us_fit_below_bar (the Publisher skips); POST_GATE_MODE stays Vincent's call."""
    def _j(name):
        try:
            return json.loads((ROOT / "state" / name).read_text(encoding="utf-8"))
        except Exception:
            return {}
    us, src, rid, kind = None, None, None, None
    an = us_fit_read(str(rv.get("id") or ""), str(card.get("id") or ""), str(rv.get("output") or ""))   # usfit-first-1201
    if an:
        us, src, rid, kind = (an["score"], ("code US-fit read of this Reel file (core/usfit_read)" if an.get("by") == "code"
                                            else "Grok Analyst pre-publish score of this Reel"), an["request_id"], "reel")
    au = _j("usr_frame.json").get("audits") or {}
    audits = [a for a in (au.values() if isinstance(au, dict) else au) if isinstance(a, dict) and a.get("ec_id") == card.get("id")]
    if us is None:
        ss = card.get("source_selection") if isinstance(card.get("source_selection"), dict) else {}
        for val, name in ((card.get("us_fit"), "EC us_fit"), (ss.get("us_fit"), "EC source_selection.us_fit")):
            if us is None and isinstance(val, (int, float)) and not isinstance(val, bool):
                us, src = val, name
    for a in reversed(audits):
        for t in reversed(a.get("attempts") or []):
            if us is None and isinstance(t, dict) and isinstance(t.get("score"), (int, float)):
                us, src = t["score"], "first-frame audit " + str(a.get("audit_id"))
    if us is None:
        ids = {r.get("source_reel_id") for r in card.get("source_references") or [] if isinstance(r, dict)}
        recs = _j("source_video_fit.json").get("records") or []
        recs = list(recs.values()) if isinstance(recs, dict) else recs
        for r in recs:
            if isinstance(r, dict) and r.get("content_id") in ids and isinstance((r.get("us") or {}).get("score"), (int, float)):
                us, src = r["us"]["score"], "Grok Analyst source read " + str(r.get("analysis_id"))
    if us is not None and kind is None:
        kind, src = "source", f"{src} ({SOURCE_LABEL})"
    audit = rv.get("qa_status") == "passed" or any(a.get("status") == "pass" for a in audits)
    waived = any(a.get("status") == "pass" and a.get("person_pick") and any(c.get("family") == "us_cue" for c in (a.get("audit") or {}).get("changes") or []) for a in audits)
    missing = [x for x, ok in (("audit", audit), ("US fit score", us is not None or waived)) if not ok]
    tx = transcript_check(str(rv.get("id") or ""), str(rv.get("output") or ""))   # v246 item 6: spoken lines vs the source
    stc = stitch_check(str(rv.get("id") or ""), str(rv.get("output") or ""))      # v247 item 6: one continuous take
    t_an, t_tx = _ts_utc((an or {}).get("at")), _ts_utc(tx.get("clear_since") or tx.get("at"))   # clear_since: same result, derived file
    t_ok = _ts_utc((an or {}).get("tx_ok_at")) if (an or {}).get("tx_ok") else None   # A4 1128: note or hook text, its own save time
    cleared = bool(an and t_ok and t_tx and t_ok > t_tx)
    g = {"mode": POST_GATE_MODE, "ok": not missing, "audit": audit, "us_fit": us, "us_fit_source": src,
         "us_fit_kind": kind, "us_fit_by": ((an or {}).get("by") or "analyst") if kind == "reel" else None,
         "us_fit_request_id": rid, "us_fit_bar": US_FIT_BAR,
         "us_fit_below_bar": us is not None and us < US_FIT_BAR and not waived, "us_fit_waived": waived, "missing": missing,
         "transcript": tx, "transcript_flag": bool(tx.get("flag")),
         "stitch": stc, "stitch_flag": bool(stc.get("flag")), "stitch_fail": bool(stc.get("fail")),
         "transcript_cleared": cleared}
    g["rule_blockers"] = post_gate_block(g)   # R-POST-GATE (2026-11-07): blockers whatever the mode
    return g


# ---- v243 bridge links
def _bridge_parts(out: str) -> tuple[str, str] | None:
    if not out.startswith("https://") or "/bridge/files/" not in out:
        return None
    key, _, name = out.split("/bridge/files/", 1)[1].split("?", 1)[0].split("#", 1)[0].partition("/")
    if not re.fullmatch(r"[A-Za-z0-9_\-]{8,80}", key) or not name or "/" in name or name.startswith("."):
        return None
    return key, name


def _short(out: str) -> str:
    """host/path of a link without the bridge's secret key (for errors and logs)."""
    m = re.match(r"[a-z]+://([^/?#]+)([^?#]*)", out)
    if not m:
        return "(not a link)"
    path = m.group(2) or "/"
    if "/bridge/files/" in path:
        path = "/bridge/files/.../" + path.rsplit("/", 1)[-1]
    return m.group(1) + path


def _bridge_meta(key: str) -> dict | None:
    """The bridge's record of a hosted link {expires, job_id, sha256}; None = no such link. PermissionError where the bridge
    store is not readable (the connector worker)."""
    try:
        return json.loads((BRIDGE_STATE / "hosted" / key / ".meta.json").read_text())
    except PermissionError:
        raise
    except (OSError, ValueError):
        return None


def _artifact(job_id, name: str) -> Path | None:
    job = str(job_id or "")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,160}", job) or ".." in job:
        return None
    return BRIDGE_STATE / "artifacts" / job / name


def _index() -> dict:
    try:
        return json.loads(BRIDGE_INDEX.read_text(encoding="utf-8")).get("links") or {}
    except (OSError, ValueError):
        return {}


def refresh_bridge_index() -> int:
    """Root only (reels-reel-post timer): one row per hosted link, read by check() in the connector worker. Rewritten only when
    it changed; the hole-mcp read ACL is set again after each atomic rewrite. -1 = the bridge store is not readable here."""
    hosted = BRIDGE_STATE / "hosted"
    if not os.access(hosted, os.R_OK | os.X_OK):
        return -1
    links = {}
    for folder in hosted.iterdir():
        meta = _bridge_meta(folder.name) if folder.is_dir() else None
        if not meta:
            continue
        for f in folder.iterdir():
            if f.name.startswith(".") or not f.is_file():
                continue
            art = _artifact(meta.get("job_id"), f.name)
            links[f"{folder.name}/{f.name}"] = {"expires": meta.get("expires"), "job_id": meta.get("job_id"),
                                                "artifact": bool(art and art.is_file())}
    try:
        if json.loads(BRIDGE_INDEX.read_text(encoding="utf-8")).get("links") == links:
            return len(links)
    except (OSError, ValueError):
        pass
    fd, tmp = tempfile.mkstemp(dir=BRIDGE_INDEX.parent, prefix=".bridge_links.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"at": _now(), "links": links}, fh)
    os.replace(tmp, BRIDGE_INDEX)
    try:
        import subprocess
        subprocess.run(["/usr/bin/setfacl", "-m", "u:hole-mcp:r--", str(BRIDGE_INDEX)], check=False, timeout=10,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError):
        pass
    return len(links)


def bridge_link(out: str, now: float | None = None) -> dict | None:
    """Where a dot-bridge hosted link's video is on this host; None = not a bridge link. Read only. known False = no record of
    the link here (probe it). local = the file to post: the hosted file while the link is live, else the job's artifact (same
    file name), else the hosted file the bridge kept on disk (sha256-checked before use)."""
    parts = _bridge_parts(out)
    if not parts:
        return None
    key, name = parts
    now = time.time() if now is None else now
    info = {"name": name, "link": _short(out), "known": False, "expired": None, "expires": None, "expires_at": None,
            "job_id": None, "local": None, "source": None, "sha256": None}
    try:
        meta = _bridge_meta(key)
        row = None
    except PermissionError:   # connector worker: the root timer's index (paths named, never opened here)
        meta, row = None, _index().get(f"{key}/{name}")
    if row is not None:
        meta, hosted_ok, art_ok = row, True, bool(row.get("artifact"))
    elif meta is not None:
        hosted_ok = (BRIDGE_STATE / "hosted" / key / name).is_file()
        art = _artifact(meta.get("job_id"), name)
        art_ok = bool(art and art.is_file())
    else:
        return info
    exp = float(meta.get("expires") or 0)
    info.update(known=True, expired=now > exp, expires=exp, job_id=meta.get("job_id"), sha256=meta.get("sha256"),
                expires_at=datetime.fromtimestamp(exp, timezone.utc).isoformat(timespec="seconds"))
    for src, ok, p in (("hosted", hosted_ok and not info["expired"], BRIDGE_STATE / "hosted" / key / name),
                       ("artifact", art_ok, _artifact(meta.get("job_id"), name)),
                       ("hosted_kept", hosted_ok, BRIDGE_STATE / "hosted" / key / name)):
        if ok and p is not None:
            info.update(local=str(p), source=src)
            break
    return info


def link_note(out: str, now: float | None = None) -> str:
    """Wake flag for a Reel's output link: '' unless it is a bridge link with LINK_WARN_H or less left (attached > ~40 h ago)."""
    link = bridge_link(str(out or ""), now)
    if not link or not link["known"]:
        return ""
    now = time.time() if now is None else now
    if link["expires"] - now > LINK_WARN_H * 3600:
        return ""
    from zoneinfo import ZoneInfo
    t = datetime.fromtimestamp(link["expires"], ZoneInfo("Asia/Bangkok")).strftime("%a %d %b %H:%M ICT")
    if not link["expired"]:
        return f"output link expires {t}"
    if link["local"]:
        return f"output link expired {t}; the post uses the job's saved file ({link['source']})"
    return f"output link expired {t} and no saved file: re-attach a fresh output before posting"


def _probe(url: str) -> int | None:
    """HTTP status of a GET for the first byte; None = no answer from here (the connector worker has no network)."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


# ---- ap1129 FX2 (simulator I06): one video file posts once. The once-only check used to be keyed on the Reel (ec_id, rv_id) only,
# so two Reels pointing at one rendered file (or a copy of it under another name) were both posted. A file is now known by its
# path key (bridge file / workspace media name, own-site spellings folded) AND by a content signature (size + first and last MiB,
# sha256: cheap, and a renamed copy has the same one). Both are written on the post row when it is queued (this module is the
# only writer of reel_posts.json); the full sha256 of the uploaded file is added at send time. Old rows without them are matched
# by their Reel's file history from the card store. R-WINNER-RECYCLE: a recycled winner is REGENERATED, never the identical
# file, so refusing an identical file is consistent with it. Bonus reposts (kind bonus) are the same video on purpose: not counted.
SIG_CHUNK = 1 << 20
_SIG_MEMO: dict = {}
SAME_FILE_MSG = ("one video file posts once: this file is the same video as {rv}'s post (request {rid}, {st}), so this Reel is held."
                 " A recycled Reel is regenerated, never the identical file (R-WINNER-RECYCLE)")   # no 'already sent': autopost skips those


def _file_key(o) -> str | None:
    o = str(o or "").strip()
    if not o:
        return None
    try:
        import media_gate as _MG
        o = _MG._own_path(o)
    except Exception:  # noqa: BLE001
        pass
    o = o.split("?", 1)[0]
    if "/bridge/files/" in o:
        return "bridge:" + o.split("/bridge/files/", 1)[1]
    if "/api/reel-workspace/media/" in o:
        return "media:" + o.split("/api/reel-workspace/media/", 1)[1]
    return o


def _sig_path(o) -> Path | None:
    """The local file behind an output, only when it is on this server already (never a download)."""
    try:
        o = str(o or "")
        try:
            import media_gate as _MG
            o = _MG._own_path(o)
        except Exception:  # noqa: BLE001
            pass
        if o.startswith("https://ai.holeacquisition.com/api/reel-workspace/media/"):
            o = o[len("https://ai.holeacquisition.com"):]
        if o.startswith("/api/reel-workspace/media/"):
            return _rw().media_path(o.split("/api/reel-workspace/media/", 1)[1])
        link = bridge_link(o) if "/bridge/files/" in o else None
        if link and link.get("local"):
            return Path(link["local"])
        if o.startswith("/") and Path(o).is_file():
            return Path(o)
    except Exception:  # noqa: BLE001
        return None
    return None


def file_sig(p) -> str | None:
    """Content signature: sha256 of the size, the first and the last MiB. None when the file cannot be read."""
    try:
        p = Path(p)
        st = p.stat()
        k = (str(p), st.st_size, st.st_mtime_ns)
        if k in _SIG_MEMO:
            return _SIG_MEMO[k]
        h = hashlib.sha256(str(st.st_size).encode())
        with open(p, "rb") as fh:
            h.update(fh.read(SIG_CHUNK))
            if st.st_size > SIG_CHUNK:
                fh.seek(max(SIG_CHUNK, st.st_size - SIG_CHUNK))
                h.update(fh.read(SIG_CHUNK))
        _SIG_MEMO[k] = "q" + h.hexdigest()[:40]
        return _SIG_MEMO[k]
    except (OSError, TypeError, ValueError):
        return None


def _lineage(rv: dict) -> list:
    return [h.get("output") for h in rv.get("output_history") or [] if isinstance(h, dict)] + [rv.get("output")]


def file_ids(outputs) -> tuple[list, list]:
    """(path keys, content signatures) for a list of outputs."""
    keys, sigs = [], []
    for o in outputs:
        k = _file_key(o)
        if k and k not in keys:
            keys.append(k)
        p = _sig_path(o) if o else None
        s = file_sig(p) if p else None
        if s and s not in sigs:
            sigs.append(s)
    return keys, sigs


def same_file_post(rv_id: str, keys, sigs, cards=None, posts=None, before: str | None = None) -> dict | None:
    """The earlier live post row (another Reel) that sent or queued the same video file, else None. before = this Reel's own
    queued time: a row of another Reel queued AFTER it does not count (the first one queued is the one that posts)."""
    keys, sigs = set(keys or ()), set(sigs or ())
    if not keys and not sigs:
        return None
    rows = [p for p in (posts if posts is not None else _read()["posts"])
            if p.get("rv_id") != rv_id and p.get("kind") != "bonus" and p.get("status") not in ("failed", "cancelled")
            and not (before and p.get("status") == "queued" and str(p.get("at") or "") > str(before))]
    by_rv = None
    for p in rows:
        pk, ps = set(p.get("file_keys") or ()), set(p.get("file_sigs") or ())
        if p.get("posted_sig"):
            ps.add(p["posted_sig"])
        if not pk and not ps:   # a row from before ap1129: its Reel's file history in the card store
            if by_rv is None:
                by_rv = {}
                for c in (cards if cards is not None else _rw()._read()["cards"]):
                    for v in c.get("variants") or []:
                        if v.get("id"):
                            by_rv[v["id"]] = {_file_key(o) for o in _lineage(v) if o} - {None}
            pk = by_rv.get(p.get("rv_id")) or set()
        if (keys & pk) or (sigs & ps):
            return p
    return None


def post_model(row: dict) -> str | None:
    """The model of a post row: its own field (rows from ap1129 on), else the account's model today (older rows)."""
    if row.get("model"):
        return row["model"]
    try:
        import model_guard as _G
        return _G.model_of(row.get("profile_id"))
    except Exception:  # noqa: BLE001
        return None


def _model_now(profile_id) -> str | None:
    try:
        import model_guard as _G
        return _G.model_of(profile_id)
    except Exception:  # noqa: BLE001
        return None


RESEND_WORD = "resend-approved"


HAND_WORD = "hand-file-approved"

# ap1128 Task 0.3 (autopilot wiring plan 2026-11-28): the two override words lift a blocker only when the words that FOLLOW them
# name Vincent (the owner) or Elle (the COO): "resend-approved (Vincent ...)", "resend-approved: Elle ...", "... in Review by Elle",
# "COO review release by Elle". A bot's bare word, or a name earlier in the reason (autopost's own WORDS quote Vincent), lifts nothing.
OVERRIDE_PEOPLE = re.compile(r"\b(vincent|owner|elle|eleanor|coo)\b", re.I)
OVERRIDE_SPAN = 300
WHO_MAY = "Vincent or Elle"


def override_ok(reason, word: str) -> bool:
    """True when `word` is in the reason and the text right after it names Vincent / the owner or Elle / the COO."""
    r = str(reason or "")
    i = r.lower().find(word)
    if i < 0:
        return False
    return bool(OVERRIDE_PEOPLE.search(r[i + len(word): i + len(word) + OVERRIDE_SPAN]))


MEDIA_GATE_MISSING = ("media gate: state/media_gate.json is missing or unreadable, so the media tool check cannot run: nothing "
                      "posts until the switch file is back (fails closed; {\"on\": false} is the owner's off switch)")


def media_gate_unset(MG) -> bool:
    """ap1128 Task 0.3: True when the media gate switch file is missing or half-written (the gate then fails CLOSED here).
    An explicit {"on": false} is the owner's off switch and stays open; MEDIA_GATE_OFF=1 is for unit tests only."""
    import os
    if os.environ.get("MEDIA_GATE_OFF") == "1":
        return False
    try:
        return not isinstance(json.loads(Path(MG.SW).read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return True


def _self():
    import sys
    return sys.modules[__name__]


def _qual_flow_ok(out: str, work: dict) -> bool:
    """R-QUAL-FLOW (PC Claude 2026-11-08; Vincent ~12:55 + 14:15 ICT): the RV's file is THIS account's own media tool BOTH copy of a
    recycled Qualification Databank Reel (recorded by core/qual_flow.py): its lineage is the bank record (L39), and it is not a new
    render (R-SOURCE-VIDEO). The media gate and R-POST-GATE still apply. Switch: state/qual_flow.json config.bank_lineage."""
    try:
        import qual_flow as QF
        return QF.lineage_ok_work(out, work)
    except Exception:  # noqa: BLE001
        return False


def bank_reel(rv_id: str, out: str, work: dict) -> bool:
    """bankqual-1110 (Vincent 2026-11-10: "Qualifcations reel arent need for analyst , they come from the reel we posted so we
    dont need to check it just need to go through the both folder with media tool"). True when this RV's file is THIS account's
    own media tool BOTH copy of a Qualification Databank Reel (core/qual_flow record, status both_ready), or the poster's
    subtitle copy of exactly that file. Such a Reel was already posted and proven, so it needs no QA look and no Analyst
    pre-publish read. Everything else still applies (media gate, one file per account, link checks, never twice).
    Any other Reel: False. Off switch: state/qual_flow.json config.bank_no_analyst = false."""
    try:
        import qual_flow as QF
        if ((QF._load(QF.STORE, {}) or {}).get("config") or {}).get("bank_no_analyst") is False:
            return False
        out = str(out or "")
        if not out:
            return False
        if QF.lineage_ok_work(out, work):
            return True
        rec = ((json.loads((STATE / "autopost.json").read_text(encoding="utf-8")).get("rvs") or {}).get(str(rv_id)) or {})
        src = rec.get("captioned_from")
        return bool(src) and out in (rec.get("captioned_output"), rec.get("no_speech_output")) and QF.lineage_ok_work(str(src), work)
    except Exception:  # noqa: BLE001  (unreadable = the normal checks apply)
        return False


def _job_lineage(rv: dict) -> bool:
    """L39: True when this RV's file (or an earlier version of it) is a bridge job output."""
    outs = [rv.get("output")] + [h.get("output") for h in rv.get("output_history") or [] if isinstance(h, dict)]
    return any(isinstance(o, str) and "/bridge/files/" in o for o in outs)


def check(ec_id: str, rv_id: str, test_id: str = "", reason: str = "") -> dict:
    """Everything needed to post this Reel, and every blocker. Never posts. v244: a cancelled post row blocks re-queueing the
    RV under a new request_id unless reason contains "resend-approved"."""
    RW = _rw()
    blockers: list[str] = []
    cards = RW._read()["cards"]
    card = next((c for c in cards if c.get("id") == ec_id), None)
    if not card:
        return {"ok": False, "blockers": ["EC not found"], "ec_id": ec_id, "rv_id": rv_id}
    rv = next((v for v in card.get("variants") or [] if v.get("id") == rv_id), None)
    if not rv:
        return {"ok": False, "blockers": ["RV does not belong to this EC"], "ec_id": ec_id, "rv_id": rv_id}
    work = card.get("workspace") or {}
    out = str(rv.get("output") or "")
    _qa_ok = None
    if not out:
        blockers.append("no finished video attached to this RV (marketing_reel_attach_output first)")
    elif rv.get("qa_status") != "passed" and not bank_reel(rv_id, out, work):   # bankqual-1110: a proven bank Reel needs no QA look
        _qa_ok = look_ok(rv_id, out) if rv.get("qa_status") == "needs_review" else None   # approvefix-1110; REVIEWER Nov 29 look_ok
        if not _qa_ok:
            blockers.append(f"QA is {rv.get('qa_status') or 'not recorded'}, not passed")
    _bank = bool(out) and bank_reel(rv_id, out, work)   # bankqual-1110
    if out and not _bank:   # v1-reviewer-qa + insfix-1209: honor Reel Inspector even when qa_status == "passed"
        try:
            try:
                from . import reel_inspector as _RI
            except ImportError:
                import reel_inspector as _RI
            if _RI.inspector_live():
                if not (review_ok(rv_id, out) or publish_as_is(rv_id, out) or _RI.inspector_ok(rv_id)):
                    blockers.append(_RI.inspector_held_reason(rv_id))
        except Exception:  # noqa: BLE001  fail closed when inspector cannot be read (matches autopost.machine_gate)
            blockers.append("Reel Inspector could not be read: this Reel does not post")
    _qf = bool(out) and (_qual_flow_ok(out, work) or _bank)   # R-QUAL-FLOW: this account's own BOTH copy of a Databank Reel (or its subtitle copy)
    if out and not _job_lineage(rv) and not _qf and not override_ok(reason, HAND_WORD):   # L39 (2026-11-06); ap1128: named person only
        blockers.append("no server job made this file (no bridge job output in its history): a file placed by hand is not posted. "
                        f"Run it through a bridge job, or {WHO_MAY} approves with \"{HAND_WORD}\" followed by their name in the reason")
    if out:   # media gate (Vincent 2026-11-07): only files from media-folders/output post; off switch state/media_gate.json
        import media_gate as MG
        _mg = MG.check_output(out, RW, _self())
        if not _mg and media_gate_unset(MG):   # ap1128 Task 0.3: a missing switch file fails closed, never open
            _mg = MEDIA_GATE_MISSING
        if _mg:
            blockers.append(_mg)
    _svs = source_video_status(rv) if out and not _qf else None   # R-SOURCE-VIDEO (Vincent 2026-11-07 ~22:55 ICT); not for R-QUAL-FLOW
    _pai = publish_as_is(rv_id, out) if out else None   # R-REMAKE-OK Approve for publish (2026-11-08): this RV + this file only
    _ovr_notes: list[str] = []
    if _qa_ok:
        _ovr_notes.append(f"QA needs_review: looked at and approved in Review by {_qa_ok.get('by')} ({str(_qa_ok.get('at') or '')[:16]})")
    if _svs and source_video_msg(_svs):
        if _pai:
            _ovr_notes.append(f"{SOURCE_VIDEO_RULE}: lifted for this file only by the Approve for publish of {_pai.get('by')} in Review"
                              f" ({str(_pai.get('at') or '')[:16]}, R-REMAKE-OK owner override)")
        else:
            blockers.append(source_video_msg(_svs))
    if rv.get("published_url") or any(r.get("rv_id") == rv_id for r in RW._publication_index().get(ec_id, [])):
        blockers.append("this RV is already published")
    mine = [p for p in _read()["posts"] if p.get("ec_id") == ec_id and p.get("rv_id") == rv_id and p.get("kind") != "bonus"]
    prior = [p for p in mine if p.get("status") not in ("failed", "cancelled")]
    cancelled = [p for p in mine if p.get("status") == "cancelled"]
    _last_c = cancelled[-1] if cancelled else {}
    _sv_remade = (_last_c.get("held_rule") == SOURCE_VIDEO_RULE and bool(_svs) and _svs.get("source_video") is True
                  and bool(_last_c.get("held_job")) and _last_c.get("held_job") != _svs.get("job_id"))   # remade from a new job
    if cancelled and not prior and not _sv_remade and not override_ok(reason, RESEND_WORD):   # ap1128: named person only
        blockers.append(f"this RV's post was cancelled (request {cancelled[-1].get('request_id')}): it is not queued again under a new"
                        f" request_id unless the reason contains \"{RESEND_WORD}\" followed by who said so ({WHO_MAY})")
    if prior:
        blockers.append(f"already sent to Zernio ({prior[-1].get('status')}, request {prior[-1].get('request_id')}); never post twice")
    _fkeys, _fsigs = ([], [])
    if out:   # ap1129 FX2: one video file posts once (by path key and by content), whichever Reel carries it
        _fkeys, _fsigs = file_ids([o for o in ([out] if (_qf or _bank) else _lineage(rv)) if o])
        _same = same_file_post(rv_id, _fkeys, _fsigs, cards=cards, before=min((str(p.get("at") or "") for p in prior), default=None))
        if _same:
            blockers.append(SAME_FILE_MSG.format(rv=_same.get("rv_id"), rid=_same.get("request_id"), st=_same.get("status")))
    tas =[t for t in work.get("test_assignments") or [] if isinstance(t, dict)]
    if test_id:
        tas = [t for t in tas if t.get("test_id") == test_id]
    ta = tas[-1] if len(tas) >= 1 else None
    if not tas:
        blockers.append("the EC is not assigned to a Test" + (f" ({test_id})" if test_id else ""))
    elif len({t.get("test_id") for t in tas}) > 1:
        blockers.append("the EC is on several Tests: pass test_id")
    acct = _accounts().get((ta or {}).get("profile_id")) if ta else None
    zid = str((acct or {}).get("zernio_account_id") or "")
    if ta and not acct:
        blockers.append("the Test's account is not in the account registry")
    elif acct and acct.get("archived"):
        blockers.append("the Test's account is archived")
    elif acct and not ZID.match(zid):
        blockers.append(f"the account has no valid Zernio account id ({zid or 'empty'}): fix it on the Accounts page")
    if ta:   # model-iso-1117: a model's Reel only goes to her own accounts (log or enforce: state/model_iso.json)
        try:
            import model_iso as _MI
            _pb = _MI.post_problem(ta.get("profile_id"), ta.get("test_id"), lineage_job(rv))
            if _pb and not _MI.flag("reel_post", _pb, ec_id=ec_id, rv_id=rv_id, account=ta.get("profile_id")):
                blockers.append("model check: " + _pb)
        except Exception as exc:  # noqa: BLE001  AUDIT_ENG fixes3 #1 (Nov 30): an error HOLDS the post with the reason, never skips the check
            blockers.append(f"model check could not run ({type(exc).__name__}: {str(exc)[:120]}): not posted until it runs")
    media = None
    warnings = []
    link = bridge_link(out) if out else None
    if out.startswith("/api/reel-workspace/media/"):
        media = RW.media_path(out.split("/api/reel-workspace/media/", 1)[1])
        if media is None:
            blockers.append("the attached video file is missing on the server")
        elif media.stat().st_size > MAX_BYTES:
            blockers.append("the video is over Zernio's 300 MB Reel limit")
        else:   # master resolution gate (1080p when rv_upscale is enabled; 720p+ when disabled per Vincent Dec 9 2026)
            _dims = master_dims(media)
            _up_on = _upscale_enabled()
            _min_short = MASTER_SHORT_MIN if _up_on else MASTER_SHORT_MIN_720
            if _dims is None:
                warnings.append(f"could not read the video's resolution (ffprobe); the {'1080p' if _up_on else '720p'} check was skipped")
            elif min(_dims) < _min_short:
                if _up_on:
                    blockers.append(f"1080p master: this file is {_dims[0]}x{_dims[1]}; a Reel posts only as a 1080p master (the"
                                    " upscale step and the media tool first)")
                else:
                    blockers.append(f"720p master: this file is {_dims[0]}x{_dims[1]}; a Reel posts only at 720p or above (after the media tool)")
    elif link is not None:   # v243: a dot-bridge hosted link (public for 48 h)
        if link["local"]:
            if link["expired"]:
                warnings.append(f"video link expired {link['expires_at']}; the post uses the job's saved file ({link['source']})")
        elif link["known"]:
            blockers.append(EXPIRED_MSG if link["expired"] else "the hosted video file is missing on the bridge: re-attach a fresh output")
        else:
            code = _probe(out)
            if code is None:
                warnings.append("could not check the video link from here (no network); the sender checks it again before posting")
            elif code not in (200, 206):
                blockers.append(f"{EXPIRED_MSG} (the link answers HTTP {code})")
    notes: list[str] = []
    try:   # launch1202 C-RR03: the US check of THIS file (core/us_check.own, shadow): a note, never a blocker
        import us_check as _UC
        _usr = _UC.own_get(out) if out else None
        if _usr:
            notes.append(_UC.own_line(_usr))
    except Exception:  # noqa: BLE001  a note never stops the check
        pass
    gate = _post_gate(card, rv)   # v227 post gate (warn / block)
    notes.extend(_ovr_notes)
    if _bank:   # bankqual-1110: no Analyst pre-publish read for an already-posted bank Reel (the words / cut checks stay)
        _drop = [b for b in gate.get("rule_blockers") or [] if "Analyst pre-publish" in b]
        if _drop:
            gate["rule_blockers"] = [b for b in gate["rule_blockers"] if b not in _drop]
            gate["bank_reel"] = True
        notes.append("Qualification bank Reel (already posted, this account's own media tool copy): no QA look and no Analyst read needed (Vincent 2026-11-10)")
    if _pai and "audit" in (gate.get("missing") or []):   # the flagged first-frame audit: named by the Approve for publish override
        gate["missing"] = [m for m in gate["missing"] if m != "audit"]
        gate["ok"] = not gate["missing"]
        notes.append(f"first-frame audit: lifted for this file only by the Approve for publish of {_pai.get('by')} (R-REMAKE-OK)")
    blockers.extend(gate.get("rule_blockers") or [])   # R-POST-GATE (Vincent 2026-11-07 "Yes, fix all"): always a blocker
    if not gate["ok"]:
        msg = "post gate: no " + " and no ".join(gate["missing"]) + " for this Reel (chart: nothing posts without audit + US fit)"
        (blockers if gate["mode"] == "block" else warnings).append(msg)
    if gate.get("transcript_flag") and not gate.get("transcript_cleared") and not any("transcript match" in b for b in gate.get("rule_blockers") or []):   # v246 item 6
        (blockers if gate["mode"] == "block" else warnings).append("transcript: " + str((gate.get("transcript") or {}).get("summary") or ""))
    if gate.get("stitch_flag"):       # v247 item 6: a hard cut is a FAIL reason (a blocker in block mode, like every gate reason)
        (blockers if gate["mode"] == "block" else warnings).append(("FAIL " if gate.get("stitch_fail") else "")
                                                                  + str((gate.get("stitch") or {}).get("summary") or ""))
    try:                               # v246 item 2: the automatic 1080p upscale (core/rv_upscale, root timer)
        import rv_upscale as RU
        un = RU.note(rv_id, out)
        if un:
            (warnings if "failed" in un else notes).append(un)
    except Exception:  # noqa: BLE001
        pass
    if gate.get("us_fit_below_bar") and not gate.get("rule_blockers"):   # v244 note; R-POST-GATE blocks it above (2026-11-07)
        warnings.append(f"US fit {gate.get('us_fit')} is below {gate.get('us_fit_bar', US_FIT_BAR)} ({gate.get('us_fit_source')}"
                        + (f", request {gate['us_fit_request_id']}" if gate.get("us_fit_request_id") else "") + "): Publisher skips it")
    return {"ok": not blockers, "blockers": blockers, "warnings": warnings, **({"notes": notes} if notes else {}),
            "post_gate": gate, "ec_id": ec_id, "rv_id": rv_id,
            "test_id": (ta or {}).get("test_id"), "profile_id": (ta or {}).get("profile_id"),
            "handle": (acct or {}).get("ig_handle"), "zernio_account_id": zid or None, "output": out or None,
            "workspace_revision": int(work.get("revision") or 0), "source_video": _svs, "file_keys": _fkeys, "file_sigs": _fsigs,
            **({"video": {k: link[k] for k in ("link", "known", "expired", "expires_at", "source", "name")}} if link else {}),
            # v243: a failed send is final for its request_id only; the same Reel can be queued again with a NEW request_id
            **({"resend": "the last send failed (" + str(mine[-1].get("error") or "")[:160] + "): once ok is true, queue it again"
                          " with a new request_id"} if mine and not prior and mine[-1].get("status") == "failed" else {})}


def _local_file(out: str) -> tuple[Path, bool]:
    """(path, is_temporary) for the RV's video: the workspace file, the bridge's local copy of a hosted link (v243), or a
    download of an HTTPS output."""
    RW = _rw()
    if out.startswith("https://ai.holeacquisition.com/api/reel-workspace/media/"):   # qualurl-1110: our own file, same as the bare path
        out = out[len("https://ai.holeacquisition.com"):]
    try:   # ownurl-1110: the same workspace file written with our dashboard. or bot. site name (12 qualification posts failed with
        import media_gate as _MG   # HTTP 404 on Nov 10: the Producer attached bot.holeacquisition.com links). One list: media_gate._own_path
        out = _MG._own_path(out)
    except Exception:  # noqa: BLE001
        pass
    if out.startswith("/api/reel-workspace/media/"):
        return RW.media_path(out.split("/api/reel-workspace/media/", 1)[1]), False
    link = bridge_link(out)
    if link is not None and link["local"]:
        p = Path(link["local"])
        if link["source"] == "hosted_kept" and link.get("sha256") and _sha256(p) != link["sha256"]:
            raise ValueError(f"the bridge's kept copy of {link['link']} does not match the attached file: re-attach a fresh output")
        if p.stat().st_size > MAX_BYTES:
            raise ValueError("the video is over Zernio's 300 MB Reel limit")
        return p, False
    if link is not None and link["known"]:
        raise ValueError(f"not posted: {EXPIRED_MSG} ({link['link']})")
    fd, tmp = tempfile.mkstemp(suffix=".mp4")
    n = 0
    try:
        with os.fdopen(fd, "wb") as fh, \
                urllib.request.urlopen(urllib.request.Request(out, headers={"User-Agent": "Mozilla/5.0"}), timeout=300) as r:
            while chunk := r.read(1 << 20):
                n += len(chunk)
                if n > MAX_BYTES:
                    raise ValueError("the video is over Zernio's 300 MB Reel limit")
                fh.write(chunk)
    except urllib.error.HTTPError as exc:
        Path(tmp).unlink(missing_ok=True)
        raise ValueError(f"video download failed (HTTP {exc.code}) from {_short(out)}"
                         + (f": {EXPIRED_MSG}" if exc.code in (403, 404, 410) and link is not None else "")) from None
    except urllib.error.URLError as exc:
        Path(tmp).unlink(missing_ok=True)
        raise ValueError(f"video download failed ({str(exc.reason)[:80]}) from {_short(out)}") from None
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return Path(tmp), True


def _upload(path: Path) -> str:
    ctype = mimetypes.guess_type(path.name)[0] or "video/mp4"
    st, pre = _call("POST", "/media/presign", {"filename": path.name, "contentType": ctype, "size": path.stat().st_size})
    if st != 200 or not pre.get("uploadUrl") or not pre.get("publicUrl"):
        raise ValueError(f"Zernio upload could not start (HTTP {st}): {str(pre.get('error') or pre)[:200]}")
    with open(path, "rb") as fh:
        req = urllib.request.Request(pre["uploadUrl"], data=fh.read(), method="PUT", headers={"Content-Type": ctype})
    try:
        urllib.request.urlopen(req, timeout=600).read()
    except urllib.error.HTTPError as exc:
        raise ValueError(f"Zernio upload failed (HTTP {exc.code})") from None
    return pre["publicUrl"]


def _caller_reason(request_id: str) -> str:
    """v244: the connector's marketing_reel_post (release orch-v236, pinned) does not pass its required reason to enqueue().
    Until a re-pin passes reason=, read it from the calling tool's arguments, matched on the same request_id."""
    import inspect
    f = inspect.currentframe()
    try:
        for _ in range(8):
            f = f.f_back if f else None
            if f is None:
                break
            a = f.f_locals.get("a")
            if isinstance(a, dict) and a.get("request_id") == request_id and isinstance(a.get("reason"), str):
                return a["reason"]
    except Exception:  # noqa: BLE001
        pass
    finally:
        del f
    return ""


def enqueue(ec_id: str, rv_id: str, *, caption: str, request_id: str, trial: bool = False, scheduled_for: str = "",
            test_id: str = "", share_to_feed: bool | None = None, actor: str = "dot", reason: str | None = None,
            retry_of: str = "") -> dict:
    """Queue a post (no network: the connector's write worker may not call providers). The reels-reel-post timer sends
    queued posts within a minute (run_queue). Same checks as post(). fix1201: retry_of (autopost's one automatic retry of a failed
    send) is written on the new row in the same write; a replayed request_id returns the old row unchanged, as before."""
    if reason is None:
        reason = _caller_reason(request_id)
    rec = _validate(ec_id, rv_id, caption=caption, request_id=request_id, scheduled_for=scheduled_for, test_id=test_id,
                    reason=reason)
    if rec.get("replayed"):
        return rec
    if retry_of:
        rec["retry_of"] = str(retry_of)[:120]
    if share_to_feed is None:   # v196 feed hygiene: IG Reels go to the Reels tab only unless asked (state/feed_hygiene.json)
        try:
            from . import reel_archive as _RA
        except ImportError:
            import reel_archive as _RA
        share_to_feed, src = _RA.reel_share_to_feed_default(), "feed_hygiene default"
    else:
        src = "caller"
    rec.update(trial=bool(trial), share_to_feed=bool(share_to_feed), share_to_feed_source=src, actor=str(actor)[:60],
               status="queued")
    d = _read()
    d["posts"].append(rec)
    _write(d)
    return {**rec, "replayed": False}


# ---- launch1202 ZH (C-PO02): Stop all also stops posts Zernio holds with a future time (docs.zernio.com: GET /v1/posts status
# filter, DELETE /v1/posts/{id} works on any status except published; a scheduled post cannot be turned back into a draft).
ZH_EVERY_S = 600    # TARGET: one Zernio listing per 10 minutes while stopped
ZH_MAX = 20         # TARGET: posts pulled per run
ZH_NEAR_S = 600     # a post due within 10 minutes may already be publishing: kept and reported, never deleted


def _aid(v) -> str:
    return str(v.get("_id") or "") if isinstance(v, dict) else str(v or "")


def _ours() -> dict:
    """{zernio account id: our profile id} for every account with a valid Zernio id."""
    return {str(a.get("zernio_account_id")): pid for pid, a in _accounts().items()
            if isinstance(a, dict) and ZID.match(str(a.get("zernio_account_id") or ""))}


def stop_all_zernio_sweep(now: datetime | None = None, dry: bool = False) -> dict:
    now = now or datetime.now(timezone.utc)
    PS = _ps()
    d = PS.load()
    if not d.get("stopped"):
        return {"skipped": "posting is not stopped"}
    stamp = now.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    last = _ts_utc((d.get("zernio_hold") or {}).get("checked_at"))
    if last and timedelta(0) <= now - last < timedelta(seconds=ZH_EVERY_S):
        return {"skipped": f"checked at {d['zernio_hold']['checked_at']}"}
    pay = zernio_refuses(now=now)
    if pay:   # Zernio publishes nothing for an unpaid account either
        if not dry:
            PS.zernio_hold_note([], stamp, pay)
        return {"skipped": pay}
    ours = _ours()
    st, res = _call("GET", "/posts?status=scheduled&limit=100")
    if st != 200:
        if not dry:
            PS.zernio_hold_note([], stamp, f"Zernio listing answered HTTP {st}")
        return {"error": f"Zernio listing answered HTTP {st}: {str(res)[:160]}"}
    pulled, kept = [], []
    for p in (res or {}).get("posts") or []:
        accts = sorted({ours[_aid(x.get("accountId"))] for x in p.get("platforms") or [] if _aid(x.get("accountId")) in ours})
        if not accts or str(p.get("status") or "scheduled") != "scheduled":
            continue
        at = _ts_utc(p.get("scheduledFor"))
        row = {"zernio_post_id": p.get("_id"), "scheduled_for": p.get("scheduledFor"), "accounts": accts,
               "content": str(p.get("content") or "")[:2200],
               "media": [str(m.get("url")) for m in p.get("mediaItems") or [] if isinstance(m, dict) and m.get("url")][:10],
               "platforms": [{"platform": x.get("platform"), "accountId": _aid(x.get("accountId"))} for x in p.get("platforms") or []]}
        if not at or (at - now).total_seconds() < ZH_NEAR_S:
            kept.append({**row, "why": "due within 10 minutes (Zernio may already be sending it): not touched"})
            continue
        if len(pulled) >= ZH_MAX:
            kept.append({**row, "why": f"over {ZH_MAX} this run: next run"})
            continue
        if dry:
            pulled.append({**row, "dry": True})
            continue
        code, r = _call("DELETE", f"/posts/{p.get('_id')}")
        if code in (200, 202, 204, 404):
            pulled.append({**row, "pulled_at": stamp})
        else:
            kept.append({**row, "why": f"Zernio did not delete it (HTTP {code}): {str(r)[:120]}"})
    if not dry:
        PS.zernio_hold_note(pulled, stamp, "", kept)
    return {"pulled": pulled, "kept": kept}


# ---- launch1202 TRIP (C-PO03): Zernio's account health feeds the Stop-all trip (docs.zernio.com GET /v1/accounts/health:
# needsReconnect = token expired or revoked; status "error" = restricted or banned by the platform; publishingRestriction = the
# last 3 publishes failed with one account-level error). Our own unpaid bill (402) is never an account problem.
def zernio_health_trip(now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    pay = zernio_refuses(now=now)
    if pay:
        return {"skipped": pay, "noted": []}
    st, res = _call("GET", "/accounts/health")
    if st != 200:
        return {"error": f"Zernio health answered HTTP {st}", "noted": []}
    ours, noted = _ours(), []
    for a in (res or {}).get("accounts") or []:
        pid = ours.get(_aid(a.get("accountId")))
        if not pid:
            continue
        why = ("needs reconnect" if a.get("needsReconnect") else
               "account error: " + "; ".join(str(x) for x in a.get("issues") or [])[:80] if a.get("status") == "error" else
               "publishing restriction" if a.get("publishingRestriction") else "")
        if why:
            _ps().note_checkpoint(pid, "Zernio account health: " + why, now=now)
            noted.append(pid)
    return {"noted": noted}


def run_queue(limit: int = 5) -> list[dict]:
    """Send queued posts (oldest first). Called by the reels-reel-post timer on the dashboard host."""
    done = []
    try:   # launch1202 ZH: while Stop all is on, posts Zernio holds for later are pulled (at most every 10 minutes)
        stop_all_zernio_sweep()
    except Exception:  # noqa: BLE001  never stops the queue
        pass
    try:
        refresh_bridge_index()   # v243: lets check() in the connector worker see expired bridge links
    except Exception:
        pass
    try:
        sync_source_video()      # R-SOURCE-VIDEO (2026-11-07): ledger -> state/source_video.json
    except Exception:
        pass
    try:
        link_zernio_snapchat()
    except Exception:
        pass
    now, n = datetime.now(timezone.utc), 0   # content-1123 R-HOLD-TILL-TIME: only due posts go, spaced per account
    for rec in [p for p in _read()["posts"] if p.get("status") == "queued" and p.get("route") != "adspower"]:
        if n >= limit:
            break
        go, why = _sg().due(rec, _read()["posts"], now)
        if go == "wait":
            continue
        if go == "reschedule":
            nxt = _sg().next_story_slot(rec, _read()["posts"], now)
            if nxt:
                _set_post(rec["request_id"], scheduled_for=nxt, rescheduled_from=rec.get("scheduled_for"), reschedule_why=why)
            continue
        done.append(_send_bonus(rec["request_id"]) if rec.get("kind") == "bonus" else _send(rec["request_id"]))
        n += 1
    try:
        done += confirm_published()
    except Exception:
        pass
    try:   # bonus-confirm-v1: Zernio Stories / Snapchat posts are read back too
        done += confirm_bonus_published()
    except Exception:
        pass
    return done


CONFIRM_EVERY_S = 600      # read a pending post back from Zernio at most every 10 minutes
CONFIRM_GIVE_UP_H = 72     # after this long past its time a post that never went live is marked failed


def _due(at: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(str(at).replace("Z", "+00:00"))).total_seconds()
    except (TypeError, ValueError):
        return 0.0


def confirm_bonus_published(limit: int = 10) -> list[dict]:
    """bonus-confirm-v1 (PC Claude 2026-11-07, leak audit, Vincent "Yes, fix all"): confirm_published() skips bonus posts, so Zernio
    Stories (and Snapchat posts) stayed "scheduled / pending" after going live, and core/story_taps.py (which counts a Zernio Story
    only once state/repost_pipeline.json says published) never counted them. Same read-back as confirm_published: once its time has
    passed, GET the post from Zernio at most every CONFIRM_EVERY_S; live -> published (+ post_url, published_at); failed on the
    platform -> failed; past CONFIRM_GIVE_UP_H -> failed. Never posts or retries. A v188 Story's pipeline row gets the same status."""
    out = []
    pending = [p for p in _read()["posts"] if p.get("kind") == "bonus" and p.get("zernio_post_id")
               and p.get("status") in ("scheduled", "sent", "unknown")]
    for rec in pending:
        if len(out) >= limit:
            break
        if _due(rec.get("scheduled_for") or rec.get("sent_at") or "") < 0:
            continue                                     # not its time yet
        if _due(rec.get("confirm_checked_at") or "1970-01-01T00:00:00+00:00") < CONFIRM_EVERY_S:
            continue
        st, res = _call("GET", "/posts/" + rec["zernio_post_id"])
        dd = _read()
        row = next(p for p in dd["posts"] if p.get("request_id") == rec["request_id"])
        row["confirm_checked_at"] = _now()
        post_obj = (res.get("post") or res) if isinstance(res, dict) else {}
        want = str(row.get("platform") or "instagram").lower()
        plat = next((x for x in post_obj.get("platforms") or [] if str(x.get("platform") or "").lower() == want), {}) if st == 200 else {}
        live = plat.get("platformPostUrl") or ""
        if live or plat.get("status") == "published":
            row.update(status="published", post_url=live or row.get("post_url"), platform_status=plat.get("status"),
                       published_at=plat.get("publishedAt") or post_obj.get("publishedAt") or row.get("scheduled_for") or _now())
        elif st == 200 and (plat.get("status") == "failed" or post_obj.get("status") == "failed"):
            row.update(status="failed", platform_status="failed", error=str(plat.get("errorMessage") or "Zernio: failed")[:300])
        elif min(_due(rec.get("scheduled_for") or ""), _due(rec.get("sent_at") or rec.get("scheduled_for") or "")) > CONFIRM_GIVE_UP_H * 3600:   # coder 1204: a late send is timed from when it was sent
            row.update(status="failed", error=f"not live {CONFIRM_GIVE_UP_H} h after its time (Zernio {st} {plat.get('status')})")
        _write(dd)
        if row.get("status") in ("published", "failed"):
            _sync_pipeline_story(row)
        out.append({"request_id": row["request_id"], "kind": "bonus", "status": row.get("status")})
    return out


def _sync_pipeline_story(row: dict) -> None:
    """bonus-confirm-v1: copy a v188 Story's final status into state/repost_pipeline.json (only when it changed)."""
    if not str(row.get("request_id") or "").startswith("v188-story-"):
        return
    p = ROOT / "state" / "repost_pipeline.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    hit = False
    for r in (d.get("stories") or {}).values():
        if isinstance(r, dict) and r.get("request_id") == row["request_id"] and r.get("status") != row["status"]:
            r.update(status=row["status"], updated_at=_now(), post_url=row.get("post_url") or r.get("post_url"),
                     posted_at=row.get("published_at") if row["status"] == "published" else r.get("posted_at"),
                     error=row.get("error") if row["status"] == "failed" else r.get("error"))
            hit = True
    if hit:
        tmp = p.with_suffix(".tmp-bonus")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)


def confirm_published(limit: int = 10) -> list[dict]:
    """Owner 2026-10-25 (autopilot): read each scheduled / sent post back from Zernio once its time has passed. Live on
    Instagram -> status published + post_url, and the Reel is linked to its Test (reel_workspace.mark_published), so the
    sample counts it. Failed on the platform -> failed with Zernio's message. Never posts or retries a post."""
    out = []
    pending = [p for p in _read()["posts"] if p.get("kind") != "bonus" and p.get("zernio_post_id")
               and (p.get("status") in ("scheduled", "sent", "unknown") or (p.get("status") == "published" and p.get("linked") is False))]
    for rec in pending:
        if len(out) >= limit:
            break
        if rec.get("status") != "published":
            if _due(rec.get("scheduled_for") or rec.get("sent_at") or "") < 0:
                continue                                     # not its time yet
            if _due(rec.get("confirm_checked_at") or "1970-01-01T00:00:00+00:00") < CONFIRM_EVERY_S:
                continue
        st, res = _call("GET", "/posts/" + rec["zernio_post_id"])
        dd = _read(); row = next(p for p in dd["posts"] if p.get("request_id") == rec["request_id"])
        row["confirm_checked_at"] = _now()
        post_obj = res.get("post") or res if isinstance(res, dict) else {}
        plat = next((x for x in post_obj.get("platforms") or [] if x.get("platform") == "instagram"), {}) if st == 200 else {}
        live = plat.get("platformPostUrl") or ""
        if live:
            row.update(status="published", post_url=live, platform_status=plat.get("status"),
                       published_at=plat.get("publishedAt") or post_obj.get("publishedAt") or row.get("scheduled_for") or _now())
        elif st == 200 and (plat.get("status") == "failed" or post_obj.get("status") == "failed"):
            row.update(status="failed", platform_status="failed", error=str(plat.get("errorMessage") or "Zernio: failed")[:300])
        elif min(_due(rec.get("scheduled_for") or ""), _due(rec.get("sent_at") or rec.get("scheduled_for") or "")) > CONFIRM_GIVE_UP_H * 3600:   # coder 1204: a late send is timed from when it was sent
            row.update(status="failed", error=f"not live on Instagram {CONFIRM_GIVE_UP_H} h after its time (Zernio {st} {plat.get('status')})")
        _write(dd)
        if row.get("status") == "published" and row.get("linked") is not True and row.get("test_id"):
            c = check(row["ec_id"], row["rv_id"], row.get("requested_test_id") or row.get("test_id") or "")
            try:
                _rw().mark_published(row["ec_id"], row["rv_id"], url=row["post_url"], expected_revision=c["workspace_revision"],
                                     test_id=c.get("test_id") or row["test_id"], published_at=row["published_at"], actor="autopilot")
                linked, err = True, None
            except Exception as exc:
                linked, err = ("already" in str(exc).lower() and "publish" in str(exc).lower()), str(exc)[:300]
            dd = _read(); row = next(p for p in dd["posts"] if p.get("request_id") == rec["request_id"])
            row["linked"] = linked
            if err:
                row["link_error"] = err
            _write(dd)
        out.append({k: row.get(k) for k in ("request_id", "status", "post_url", "linked", "error")})
    return out


def _validate(ec_id, rv_id, *, caption, request_id, scheduled_for, test_id, reason="") -> dict:
    caption = str(caption or "").strip()
    if not caption:
        raise ValueError("caption is required")
    if len(caption) > 2200:
        raise ValueError("caption is over Instagram's 2,200 characters")
    if not re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", str(request_id or "")):
        raise ValueError("request_id must be 6-120 letters, digits or : _ . -")
    done = next((p for p in _read()["posts"] if p.get("request_id") == request_id), None)
    if done:
        if (done.get("ec_id"), done.get("rv_id")) != (ec_id, rv_id):
            raise ValueError("this request_id was already used for a different Reel")
        return {**done, "replayed": True}
    c = check(ec_id, rv_id, test_id, reason=reason)
    if not c["ok"]:
        raise ValueError("not posted: " + "; ".join(c["blockers"]))
    if scheduled_for:
        when = datetime.fromisoformat(scheduled_for.replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError("scheduled_for needs a timezone (e.g. 2026-10-21T14:00:00-04:00)")
    return {"request_id": request_id, "ec_id": ec_id, "rv_id": rv_id, "test_id": c["test_id"], "profile_id": c["profile_id"],
            "zernio_account_id": c["zernio_account_id"], "scheduled_for": scheduled_for or None, "caption": caption,
            "at": _now(), "requested_test_id": test_id or None,
            "model": _model_now(c["profile_id"]),   # ap1129 FX2: new rows carry the model (old rows: post_model() derives it)
            "file_keys": c.get("file_keys") or [], "file_sigs": c.get("file_sigs") or [],
            **({"resend_reason": str(reason)[:300]} if RESEND_WORD in str(reason or "").lower() else {})}


def post(ec_id: str, rv_id: str, *, caption: str, request_id: str, trial: bool = False, scheduled_for: str = "",
         test_id: str = "", share_to_feed: bool | None = None, actor: str = "dot", reason: str | None = None) -> dict:
    """Queue and send at once (dashboard host only: needs network)."""
    r = enqueue(ec_id, rv_id, caption=caption, request_id=request_id, trial=trial, scheduled_for=scheduled_for,
                test_id=test_id, share_to_feed=share_to_feed, actor=actor, reason=reason)
    return r if r.get("replayed") else _send(request_id)


def _send(request_id: str) -> dict:
    """Upload + create the Zernio post for one queued record (needs network: dashboard host only)."""
    rec = next(p for p in _read()["posts"] if p.get("request_id") == request_id)
    if rec.get("status") != "queued":
        return {**rec, "replayed": True}

    def save(**kw):
        dd = _read()
        row = next(p for p in dd["posts"] if p.get("request_id") == request_id)
        if "held" not in kw:
            row.pop("held", None)
            row.pop("held_at", None)
        row.update(kw)
        _write(dd)
        return row

    def record_hold(res: dict) -> dict:
        why = str(res.get("held") or "")[:300]
        if why and (rec.get("held") != why or not rec.get("held_at")):
            row = save(held=why, held_at=_now())
            return {**row, "held": why, "replayed": False}
        return res

    h = _ps().held(rec, rec.get("profile_id"))   # postswitch-1123: paused / Stop all -> stays queued, nothing sent
    if h:
        return record_hold(h)
    pay = zernio_refuses(rec)   # launch1202 PAY: Zernio refuses for payment -> stays queued, nothing sent
    if pay:
        return record_hold({**rec, "held": pay, "replayed": False})
    capw = cap_wait(rec)   # launch1202 CAP-SEND: today's Reels on this account counted before every send
    if capw:
        return record_hold(capw)

    def pay_back(err) -> dict:   # launch1202 PAY: a 402 is the bill, not the post: back to queued, retry kept
        why = "Zernio refused for payment: the post waits on our server"
        return {**save(status="queued", pay_held_at=_now(), pay_error=str(err)[:300], held=why, held_at=_now()),
                "replayed": False}

    c = check(rec["ec_id"], rec["rv_id"], rec.get("requested_test_id") or "")
    blockers = [b for b in c["blockers"] if not b.startswith("already sent to Zernio")]   # its own queued record
    if blockers:
        return {**save(status="failed", error="not posted: " + "; ".join(blockers)), "replayed": False}
    save(status="uploading")
    path, temp = None, False
    try:
        path, temp = _local_file(c["output"])
        _psig = file_sig(path)   # ap1129 FX2: the file actually sent, by content, checked against every other live row first
        _same = same_file_post(rec["rv_id"], [], [_psig] if _psig else [], before=rec.get("at"))
        if _same:
            return {**save(status="failed", posted_sig=_psig, error="not posted: " + SAME_FILE_MSG.format(
                rv=_same.get("rv_id"), rid=_same.get("request_id"), st=_same.get("status"))), "replayed": False}
        if _psig:
            save(posted_sig=_psig, posted_sha256=_sha256(path))
        url = _upload(path)
    except Exception as exc:
        if pay_refusal(exc):
            return pay_back(exc)
        return {**save(status="failed", error=str(exc)[:300]), "replayed": False}
    finally:
        if temp and path:
            path.unlink(missing_ok=True)
    psd: dict = {"shareToFeed": bool(rec.get("share_to_feed", True))}
    if rec.get("trial"):
        psd["trialParams"] = {"graduationStrategy": "MANUAL"}
    body = {"content": rec["caption"], "mediaItems": [{"type": "video", "url": url}],
            "platforms": [{"platform": "instagram", "accountId": c["zernio_account_id"], "platformSpecificData": psd}],
            "metadata": {"ec_id": rec["ec_id"], "rv_id": rec["rv_id"], "test_id": c["test_id"] or ""}}
    body["publishNow"] = True   # content-1123 R-HOLD-TILL-TIME: the post waited on our server; it is due now
    try:
        st, res = _call("POST", "/posts", body, idem=request_id)
    except Exception as exc:  # noqa: BLE001  no reply: it may have gone live, so never retry (audit Nov 9)
        return {**save(status="unknown", error=f"No reply from Zernio ({type(exc).__name__}): it may be live. Check Instagram; this is never resent automatically."), "replayed": False}
    post_obj = res.get("post") or res
    if st == 402 or (st not in (200, 201, 202, 207) and pay_refusal(res.get("error") or res.get("message"))):
        return pay_back(f"HTTP {st}: {str(res.get('error') or res.get('message') or res)[:200]}")   # launch1202 PAY: refused, not sent
    if st not in (200, 201, 202, 207):
        # Unclear outcome is never retried automatically (a retry could double-post).
        return {**save(status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                       error=str(res.get("error") or res)[:300]), "replayed": False}
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == "instagram"), {})
    live = plat.get("platformPostUrl") or ""
    row = save(status="published" if live else "sent", http=st,
               zernio_post_id=post_obj.get("_id") or res.get("postId"), platform_status=plat.get("status"), post_url=live or None,
               sent_at=_now())
    if live and c["test_id"]:
        try:
            _rw().mark_published(rec["ec_id"], rec["rv_id"], url=live, expected_revision=c["workspace_revision"],
                                 test_id=c["test_id"], published_at=_now(), actor="dot")
            row = save(linked=True)
        except Exception as exc:  # the post is live; link it later with marketing_reel_mark_published
            row = save(linked=False, link_error=str(exc)[:300])
    return {**row, "replayed": False}

# ---------------- Bonus channels on Snapchat through Zernio (owner 2026-10-21) ----------------
# A Snapchat bonus channel reposts IG Reels as Spotlight (content_type spotlight) and posts the shared Stories (story).
# Zernio: POST /v1/posts with platforms [{platform: "snapchat", accountId, options: {contentType}}]; one video or image,
# Spotlight description <= 160 characters, video 5-60 s MP4. Zernio marks Snapchat as beta, so a refusal is saved verbatim.
SNAP_TYPES = ("spotlight", "story", "saved_story")
SNAP_CAPTION = 160


def _adspower_profile(profile_id: str) -> str | None:
    try:
        import adspower_poster as AP
        return AP.profile_for(profile_id)
    except Exception:
        return None


def _route(profile_id: str) -> str:
    """zernio, or adspower for a Facebook account Zernio can't post to (owner 2026-10-25)."""
    acct = _accounts().get(profile_id) or {}
    if acct.get("platform") == "facebook" and not ZID.match(str(acct.get("zernio_account_id") or "")):
        return "adspower"
    return "zernio"


def _set_post(request_id: str, **kw) -> dict:
    d = _read()
    row = next(p for p in d["posts"] if p.get("request_id") == request_id)
    row.update({k: v for k, v in kw.items() if v is not None})
    _write(d)
    return row


# Owner 2026-10-25: which content types each platform takes through Zernio (spotlight = repost the Reel's video)
CHANNEL_TYPES = {"snapchat": SNAP_TYPES, "instagram": ("story",), "facebook": ("story", "spotlight")}


def _snap_account(profile_id: str) -> tuple[dict | None, list[str]]:
    acct = _accounts().get(profile_id)
    if not acct:
        return None, ["account not found"]
    out = []
    plat = acct.get("platform")
    if plat not in CHANNEL_TYPES:
        out.append(f"{plat or 'this'} accounts are not posted through Zernio")
    elif plat == "snapchat" and not acct.get("bonus_of"):
        out.append("this is not a Snapchat bonus channel")
    if acct.get("archived"):
        out.append("the account is archived")
    if not ZID.match(str(acct.get("zernio_account_id") or "")) and not (plat == "facebook" and _adspower_profile(profile_id)):
        out.append({"snapchat": "this Snapchat account is not connected in Zernio yet (connect its Public Profile in Zernio; it links itself by handle)",
                    "facebook": "this Facebook account is not connected in Zernio: connect it as a Facebook Page in Zernio and paste its id on the "
                                "Accounts page (personal profiles can't be posted by Zernio; they go through the AdsPower poster)",
                    "instagram": "this Instagram account has no Zernio id: connect it in Zernio and paste its id on the Accounts page"}
                   .get(plat, "no Zernio account id"))
    return acct, out


def bonus_check(profile_id: str, *, content_type: str = "spotlight", ec_id: str = "", rv_id: str = "", media: str = "") -> dict:
    """Blockers for posting to one Snapchat bonus channel. A Spotlight repost uses an EC/RV's finished video (normally a Reel
    already live on IG); a Story uses `media` (a workspace media path or an https URL). Never posts."""
    acct, blockers = _snap_account(profile_id)
    allowed = CHANNEL_TYPES.get((acct or {}).get("platform"), SNAP_TYPES)
    if content_type not in allowed:
        blockers.append(f"content_type on {(acct or {}).get('platform') or 'this account'} is one of {', '.join(allowed)}")
    out = ""
    if ec_id:
        card = next((c for c in _rw()._read()["cards"] if c.get("id") == ec_id), None)
        rv = next((v for v in (card or {}).get("variants") or [] if v.get("id") == rv_id), None) if card else None
        if not card or not rv:
            blockers.append("EC / RV not found")
        else:
            out = str(rv.get("output") or "")
            if not out:
                blockers.append("no finished video on this RV")
            elif rv.get("qa_status") != "passed":
                blockers.append(f"QA is {rv.get('qa_status') or 'not recorded'}, not passed")
    elif media:
        out = str(media)
        if not (out.startswith("/api/reel-workspace/media/") or out.startswith("https://")):
            blockers.append("media must be a workspace media path or an https URL")
    else:
        blockers.append("give ec_id + rv_id (a Reel to repost) or media (a Story file)")
    if out.startswith("/api/reel-workspace/media/") and _rw().media_path(out.split("/api/reel-workspace/media/", 1)[1]) is None:
        blockers.append("the media file is missing on the server")
    if out:   # media gate (Vincent 2026-11-07)
        import media_gate as MG
        _mg = MG.check_output(out, _rw(), _self())
        if _mg:
            blockers.append(_mg)
    if out and content_type == "story" and not ec_id:   # R-COO-CONTENT-OK (Vincent 2026-11-08 ~11:30 ICT): a Story file posts
        try:                                            # only as a copy of a BOTH image the COO approved in HoleBot Review
            import content_ok as _CO
            _co = _CO.story_file_block(out, _rw(), _self())
        except Exception as exc:  # noqa: BLE001  (never pass silently)
            _co = f"the Story approval could not be checked ({type(exc).__name__}): not posted (R-COO-CONTENT-OK)"
        if _co:
            blockers.append(_co)
    if ec_id and content_type != "story":   # [coohud-1122 T7] R-BONUS-REVIEW: a Reel posts on a bonus account only when Elle
        try:                                 # approved it for bonus, ticked THIS account, and it is the same BOTH file
            import bonus_review as _BR
            if _BR.live():
                _ok, _why = _BR.may_post(ec_id, rv_id, profile_id, out)
                if not _ok:
                    blockers.append(f"{_why} (R-BONUS-REVIEW)")
        except Exception as exc:  # noqa: BLE001  (never pass silently)
            blockers.append(f"the bonus approval could not be checked ({type(exc).__name__}): not posted (R-BONUS-REVIEW)")
    return {"ok": not blockers, "blockers": blockers, "profile_id": profile_id, "content_type": content_type,
            "zernio_account_id": (acct or {}).get("zernio_account_id"), "output": out or None, "ec_id": ec_id or None, "rv_id": rv_id or None}


def bonus_enqueue(profile_id: str, *, content_type: str, caption: str, request_id: str, ec_id: str = "", rv_id: str = "",
                  media: str = "", scheduled_for: str = "", actor: str = "dot") -> dict:
    """Queue one Snapchat post (no network; the reels-reel-post timer sends it within a minute). Idempotent by request_id."""
    if not re.fullmatch(r"[A-Za-z0-9:_.\-]{6,120}", str(request_id or "")):
        raise ValueError("request_id must be 6-120 letters, digits or : _ . -")
    d = _read()
    done = next((p for p in d["posts"] if p.get("request_id") == request_id), None)
    if done:
        if done.get("profile_id") != profile_id or done.get("kind") != "bonus":
            raise ValueError("this request_id was already used for a different post")
        return {**done, "replayed": True}
    c = bonus_check(profile_id, content_type=content_type, ec_id=ec_id, rv_id=rv_id, media=media)
    if not c["ok"]:
        raise ValueError("not posted: " + "; ".join(c["blockers"]))
    route = _route(profile_id)
    if route == "adspower":
        import adspower_poster as AP
        why = AP.route_ok(profile_id, content_type)
        if why:
            raise ValueError("not posted: " + "; ".join(why))
    if scheduled_for:
        when = datetime.fromisoformat(scheduled_for.replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError("scheduled_for needs a timezone (e.g. 2026-10-21T14:00:00-04:00)")
    plat = (_accounts().get(profile_id) or {}).get("platform") or "snapchat"
    rec = {"request_id": request_id, "kind": "bonus", "route": route, "platform": plat, "profile_id": profile_id, "content_type": content_type,
           "ec_id": ec_id or None, "rv_id": rv_id or None, "media": c["output"],
           "caption": str(caption or "").strip()[:SNAP_CAPTION if plat == "snapchat" else 2200],
           "scheduled_for": scheduled_for or None, "zernio_account_id": c["zernio_account_id"], "at": _now(),
           "actor": str(actor)[:60], "status": "queued", "model": _model_now(profile_id)}   # ap1129 FX2: new rows carry the model
    d["posts"].append(rec)
    _write(d)
    return {**rec, "replayed": False}


def _send_bonus(request_id: str) -> dict:
    rec = next(p for p in _read()["posts"] if p.get("request_id") == request_id)
    if rec.get("status") != "queued":
        return {**rec, "replayed": True}

    def save(**kw):
        dd = _read()
        row = next(p for p in dd["posts"] if p.get("request_id") == request_id)
        if "held" not in kw:
            row.pop("held", None)
            row.pop("held_at", None)
        row.update(kw)
        _write(dd)
        return row

    def record_hold(res: dict) -> dict:
        why = str(res.get("held") or "")[:300]
        if why and (rec.get("held") != why or not rec.get("held_at")):
            row = save(held=why, held_at=_now())
            return {**row, "held": why, "replayed": False}
        return res

    h = _ps().held(rec, rec.get("profile_id"))   # postswitch-1123: paused / Stop all -> stays queued, nothing sent
    if h:
        return record_hold(h)
    pay = zernio_refuses(rec)   # launch1202 PAY: Zernio refuses for payment -> stays queued, nothing sent
    if pay:
        return record_hold({**rec, "held": pay, "replayed": False})

    def pay_back(err) -> dict:   # launch1202 PAY: a 402 is the bill, not the post: back to queued
        why = "Zernio refused for payment: the post waits on our server"
        return {**save(status="queued", pay_held_at=_now(), pay_error=str(err)[:300], held=why, held_at=_now()),
                "replayed": False}

    c = bonus_check(rec["profile_id"], content_type=rec["content_type"], ec_id=rec.get("ec_id") or "", rv_id=rec.get("rv_id") or "",
                    media="" if rec.get("ec_id") else (rec.get("media") or ""))
    if not c["ok"]:
        return {**save(status="failed", error="not posted: " + "; ".join(c["blockers"])), "replayed": False}
    save(status="uploading")
    path, temp = None, False
    try:
        path, temp = _local_file(c["output"])
        url = _upload(path)
    except Exception as exc:
        if pay_refusal(exc):
            return pay_back(exc)
        return {**save(status="failed", error=str(exc)[:300]), "replayed": False}
    finally:
        if temp and path:
            path.unlink(missing_ok=True)
    mtype = "image" if re.search(r"\.(png|jpe?g|webp)$", str(c["output"]), re.I) else "video"
    plat_name = rec.get("platform") or "snapchat"
    if plat_name == "snapchat":
        target = {"platform": "snapchat", "accountId": c["zernio_account_id"], "options": {"contentType": rec["content_type"]},
                  "platformSpecificData": {"contentType": rec["content_type"]}}
    else:  # Instagram / Facebook Page: a story, or (Facebook) the Reel's video as a Page post
        target = {"platform": plat_name, "accountId": c["zernio_account_id"],
                  "platformSpecificData": {"contentType": "story"} if rec["content_type"] == "story" else {}}
    body = {"content": "" if rec["content_type"] == "story" else rec.get("caption") or "", "mediaItems": [{"type": mtype, "url": url}],
            "platforms": [target],
            "metadata": {"bonus_profile_id": rec["profile_id"], "ec_id": rec.get("ec_id") or "", "rv_id": rec.get("rv_id") or ""}}
    body["publishNow"] = True   # content-1123 R-HOLD-TILL-TIME: the post waited on our server; it is due now
    try:
        st, res = _call("POST", "/posts", body, idem=request_id)
    except Exception as exc:  # noqa: BLE001  no reply: it may have gone live, so never retry (audit Nov 9)
        return {**save(status="unknown", error=f"No reply from Zernio ({type(exc).__name__}): it may be live. Check Instagram; this is never resent automatically."), "replayed": False}
    post_obj = res.get("post") or res
    if st == 402 or (st not in (200, 201, 202, 207) and pay_refusal(res.get("error") or res.get("message"))):
        return pay_back(f"HTTP {st}: {str(res.get('error') or res.get('message') or res)[:200]}")   # launch1202 PAY
    if st not in (200, 201, 202, 207):
        return {**save(status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                       error=str(res.get("error") or res.get("code") or res)[:300]), "replayed": False}
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == (rec.get("platform") or "snapchat")), {})
    live = plat.get("platformPostUrl") or ""
    row = save(status="published" if live else "sent", http=st,
               zernio_post_id=post_obj.get("_id") or res.get("postId"), platform_status=plat.get("status"), post_url=live or None,
               sent_at=_now())
    return {**row, "replayed": False}


def link_zernio_snapchat() -> list[dict]:
    """Fill zernio_account_id on Snapchat bonus channels that have none, from Zernio's connected Snapchat accounts, matching
    the channel's handle (or label) to the Zernio username. Runs with the posting timer; never overwrites a set id."""
    accts = [a for a in _accounts().values() if a.get("bonus_of") and a.get("platform") == "snapchat" and not a.get("archived")
             and not ZID.match(str(a.get("zernio_account_id") or ""))]
    if not accts:
        return []
    st, d = _call("GET", "/accounts")
    rows = (d.get("accounts") if isinstance(d, dict) else d) or []
    snaps = {str(r.get("username") or r.get("name") or "").lstrip("@").lower(): str(r.get("_id") or "") for r in rows
             if r.get("platform") == "snapchat" and r.get("isActive", True)}
    linked = []
    if not snaps:
        return linked
    try:
        from . import funnels as F
    except ImportError:
        import funnels as F
    for a in accts:
        keys = {str(a.get("handle") or "").lstrip("@").lower(), str(a.get("label") or "").lstrip("@").lower()} - {""}
        zid = next((snaps[k] for k in keys if k in snaps and ZID.match(snaps[k])), None)
        if zid:
            F.update_profile(a["id"], {"zernio_account_id": zid})
            linked.append({"profile_id": a["id"], "zernio_account_id": zid})
    return linked


def _ny_day(stamp) -> str:
    """Owner 2026-10-25: count posts on the New York day they go out (stamps are UTC or carry their own offset)."""
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo
    try:
        d = _dt.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if d.tzinfo is None:
            return str(stamp)[:10]
        return d.astimezone(ZoneInfo("America/New_York")).date().isoformat()
    except (TypeError, ValueError):
        return str(stamp or "")[:10]


def bonus_posts_by_day(profile_id: str) -> dict:
    """{day: {"reels": n, "stories": n}} of Snapchat posts sent or scheduled through Zernio (failed ones excluded)."""
    out: dict = {}
    for p in _read()["posts"]:
        if p.get("kind") != "bonus" or p.get("profile_id") != profile_id or p.get("status") in ("failed",):
            continue
        day = _ny_day(p.get("scheduled_for") or p.get("sent_at") or p.get("at"))
        k = "stories" if p.get("content_type") in ("story", "saved_story") else "reels"
        out.setdefault(day, {"reels": 0, "stories": 0})[k] += 1
    return out


# ---- R-POST-GATE hold of posts already queued / scheduled (Vincent 2026-11-07 ~19:50 ICT "Yes, fix all"; PC Claude). Same cancel
# path as the COO review send-back (core/review_queue._cancel_post): Zernio DELETE of the scheduled post, then the row is cancelled
# with the reason; a later re-send needs "resend-approved" (check()). core/autopost calls post_gate_sweep() every run.
HOLD_MAX_PER_RUN = 10


def _auf_ok() -> bool:
    """True only when the Analyst reads index loaded from the current state/reel_observations.json (never hold on a bad read)."""
    analyst_us_fit("__probe__")
    try:
        return _AUF.get("m") == (ROOT / "state" / "reel_observations.json").stat().st_mtime_ns and bool(_AUF.get("idx"))
    except OSError:
        return False


def post_gate_hold(request_id: str, why: str, dry: bool = False, rule: str = POST_GATE_RULE, extra=None) -> dict:
    row = next((p for p in _read()["posts"] if p.get("request_id") == request_id), None)
    if not row:
        return {"ok": False, "error": "no such post"}
    status = row.get("status")
    if status not in ("queued", "scheduled"):
        return {"ok": False, "error": f"status {status}: only queued / scheduled posts can be held"}
    if status == "scheduled":
        at = _ts_utc(row.get("scheduled_for"))
        if at and (at - datetime.now(timezone.utc)).total_seconds() < 600:
            return {"ok": False, "error": "it posts in under 10 minutes and Zernio may already be sending it"}
        zid = str(row.get("zernio_post_id") or "")
        if not zid:
            return {"ok": False, "error": "the scheduled post has no Zernio id: the Publisher removes it by hand"}
        if dry:
            return {"ok": True, "dry": True, "was": status, "zernio_post_id": zid}
        try:
            code, res = _call("DELETE", f"/posts/{zid}")
        except Exception as exc:  # noqa: BLE001  network
            return {"ok": False, "error": f"Zernio is not answering ({type(exc).__name__}); nothing changed"}
        if code not in (200, 202, 204, 404):
            return {"ok": False, "error": f"Zernio did not delete the scheduled post (HTTP {code}): {str(res)[:160]}"}
    elif dry:
        return {"ok": True, "dry": True, "was": status}
    dd = _read()
    r = next((p for p in dd["posts"] if p.get("request_id") == request_id), None)
    if r is None or r.get("status") != status:
        return {"ok": False, "error": f"the post changed meanwhile (now {(r or {}).get('status')})"
                + ("; the Zernio post WAS deleted" if status == "scheduled" else "")}
    r.update(status="cancelled", cancelled_at=_now(), cancel_reason=f"{rule} hold: {why}"[:400],
             cancelled_by="post_gate", held_rule=rule, **(extra or {}))
    _write(dd)
    return {"ok": True, "was": status, "zernio_post_id": row.get("zernio_post_id")}


def post_gate_sweep(dry: bool = False) -> dict:
    """Hold every queued / scheduled Reel post that fails R-POST-GATE now. Returns {held, kept, failed, skipped}."""
    out = {"held": [], "kept": [], "failed": [], "skipped": None}
    if not _auf_ok():
        out["skipped"] = "the Analyst reads file is not readable right now: nothing held this run"
        return out
    for p in [p for p in _read()["posts"] if p.get("status") in ("queued", "scheduled") and p.get("kind") != "bonus"]:
        try:
            c = check(p["ec_id"], p["rv_id"], p.get("requested_test_id") or "")
        except Exception as exc:  # noqa: BLE001
            out["failed"].append({"request_id": p.get("request_id"), "rv_id": p.get("rv_id"), "error": f"check: {str(exc)[:160]}"})
            continue
        rule = [b for b in c.get("blockers") or [] if b.startswith((POST_GATE_RULE, SOURCE_VIDEO_RULE))]
        if not rule:
            out["kept"].append(p.get("rv_id"))
            continue
        row = {"request_id": p.get("request_id"), "ec_id": p.get("ec_id"), "rv_id": p.get("rv_id"),
               "scheduled_for": p.get("scheduled_for"), "why": "; ".join(rule)[:400],
               "tx": (c.get("post_gate") or {}).get("transcript", {}).get("similarity"),
               "read": (c.get("post_gate") or {}).get("us_fit_kind") == "reel"}
        if len(out["held"]) >= HOLD_MAX_PER_RUN:
            out["failed"].append({**row, "error": f"over {HOLD_MAX_PER_RUN} holds this run: next run"})
            continue
        sv = any(b.startswith(SOURCE_VIDEO_RULE) for b in rule)   # R-SOURCE-VIDEO: remake, not an Analyst read
        r = post_gate_hold(p["request_id"], row["why"], dry=dry, rule=SOURCE_VIDEO_RULE if sv else POST_GATE_RULE,
                           extra={"held_job": (c.get("source_video") or {}).get("job_id")} if sv else None)
        (out["held"] if r.get("ok") else out["failed"]).append({**row, **r})
    return out


def recent(limit: int = 20) -> list[dict]:
    return _read()["posts"][-limit:]


if __name__ == "__main__":
    import sys
    print(json.dumps(check(sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else recent(), indent=1))
