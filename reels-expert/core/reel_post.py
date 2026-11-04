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
from datetime import datetime, timezone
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


def _read() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("posts", [])
    return d


def _write(d: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE.parent, prefix=".reel_posts.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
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
POST_GATE_MODE = "warn"


US_FIT_BAR = 75   # Vincent's bar (source rubric gate 75); read only here, not a setting
SOURCE_LABEL = "source rating, not Reel score"


_AUF: dict = {}


def analyst_us_fit(rv_id: str, ec_id: str = "") -> dict | None:
    """v244 (task_v244): the newest Grok Analyst pre-publish US-fit score of this produced Reel (reel_observations.json
    records with prepub_us_fit, saved by marketing_reel_analysis_save kind observation / ec_source with us_rubric)."""
    p = ROOT / "state" / "reel_observations.json"
    try:
        m = p.stat().st_mtime_ns
        if _AUF.get("m") != m:
            recs = json.loads(p.read_text(encoding="utf-8")).get("records") or {}
            idx: dict = {}
            for r in (recs.values() if isinstance(recs, dict) else recs):
                if not isinstance(r, dict) or not isinstance(r.get("prepub_us_fit"), dict):
                    continue
                u, ctx = r["prepub_us_fit"], r.get("context") or {}
                if not isinstance(u.get("score"), (int, float)):
                    continue
                row = {"score": int(u["score"]), "request_id": u.get("request_id") or (r.get("analyzed_by") or {}).get("request_id"),
                       "at": str(u.get("at") or r.get("analyzed_at") or ""), "record_id": r.get("id"), "basis": u.get("basis"),
                       "ec_id": ctx.get("ec_id")}
                for key in {ctx.get("rv_id"), *(r.get("posts") or [])} - {None, ""}:
                    if key not in idx or row["at"] > idx[key]["at"]:
                        idx[key] = row
            _AUF.clear()
            _AUF.update(m=m, idx=idx)
    except (OSError, ValueError):
        return None
    row = (_AUF.get("idx") or {}).get(rv_id)
    if not row or (ec_id and row.get("ec_id") not in (None, "", ec_id)):
        return None
    return {k: v for k, v in row.items() if k != "ec_id"}


_TXC: dict = {}
TX_FLAGS = ("drift", "speech_missing", "not_checked")


def transcript_check(rv_id: str, output: str = "") -> dict:
    """v246 (task_v246 item 6): the root transcript-vs-source check of this RV's CURRENT output (core/prepub_transcript, every 10 min;
    state/prepub_transcript.json). No record for this output = not_checked (a flag, never a silent pass)."""
    p = ROOT / "state" / "prepub_transcript.json"
    try:
        m = p.stat().st_mtime_ns
        if _TXC.get("m") != m:
            _TXC.clear()
            _TXC.update(m=m, rvs=json.loads(p.read_text(encoding="utf-8")).get("rvs") or {})
    except (OSError, ValueError):
        _TXC.clear()
    r = (_TXC.get("rvs") or {}).get(rv_id)
    if not r or (output and r.get("output") != output):
        return {"verdict": "not_checked", "summary": "transcript vs source not checked yet for this output (runs every 10 min)",
                "flag": True}
    out = {k: r.get(k) for k in ("verdict", "similarity", "summary", "at", "basis", "source_id")}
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
            _STC.update(m=m, rvs=json.loads(p.read_text(encoding="utf-8")).get("rvs") or {})
    except (OSError, ValueError):
        _STC.clear()
    r = (_STC.get("rvs") or {}).get(rv_id)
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
    an = analyst_us_fit(str(rv.get("id") or ""), str(card.get("id") or ""))
    if an:
        us, src, rid, kind = an["score"], "Grok Analyst pre-publish score of this Reel", an["request_id"], "reel"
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
    missing = [x for x, ok in (("audit", audit), ("US fit score", us is not None)) if not ok]
    tx = transcript_check(str(rv.get("id") or ""), str(rv.get("output") or ""))   # v246 item 6: spoken lines vs the source
    stc = stitch_check(str(rv.get("id") or ""), str(rv.get("output") or ""))      # v247 item 6: one continuous take
    return {"mode": POST_GATE_MODE, "ok": not missing, "audit": audit, "us_fit": us, "us_fit_source": src,
            "us_fit_kind": kind, "us_fit_request_id": rid, "us_fit_bar": US_FIT_BAR,
            "us_fit_below_bar": us is not None and us < US_FIT_BAR, "missing": missing,
            "transcript": tx, "transcript_flag": bool(tx.get("flag")),
            "stitch": stc, "stitch_flag": bool(stc.get("flag")), "stitch_fail": bool(stc.get("fail"))}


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


RESEND_WORD = "resend-approved"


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
    if not out:
        blockers.append("no finished video attached to this RV (marketing_reel_attach_output first)")
    elif rv.get("qa_status") != "passed":
        blockers.append(f"QA is {rv.get('qa_status') or 'not recorded'}, not passed")
    if rv.get("published_url") or any(r.get("rv_id") == rv_id for r in RW._publication_index().get(ec_id, [])):
        blockers.append("this RV is already published")
    mine = [p for p in _read()["posts"] if p.get("ec_id") == ec_id and p.get("rv_id") == rv_id and p.get("kind") != "bonus"]
    prior = [p for p in mine if p.get("status") not in ("failed", "cancelled")]
    cancelled = [p for p in mine if p.get("status") == "cancelled"]
    if cancelled and not prior and RESEND_WORD not in str(reason or "").lower():
        blockers.append(f"this RV's post was cancelled (request {cancelled[-1].get('request_id')}): it is not queued again under a new"
                        f" request_id unless the reason contains \"{RESEND_WORD}\" (the owner's resend OK)")
    if prior:
        blockers.append(f"already sent to Zernio ({prior[-1].get('status')}, request {prior[-1].get('request_id')}); never post twice")
    tas = [t for t in work.get("test_assignments") or [] if isinstance(t, dict)]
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
    media = None
    warnings = []
    link = bridge_link(out) if out else None
    if out.startswith("/api/reel-workspace/media/"):
        media = RW.media_path(out.split("/api/reel-workspace/media/", 1)[1])
        if media is None:
            blockers.append("the attached video file is missing on the server")
        elif media.stat().st_size > MAX_BYTES:
            blockers.append("the video is over Zernio's 300 MB Reel limit")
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
    gate = _post_gate(card, rv)   # v227 post gate (warn / block)
    if not gate["ok"]:
        msg = "post gate: no " + " and no ".join(gate["missing"]) + " for this Reel (chart: nothing posts without audit + US fit)"
        (blockers if gate["mode"] == "block" else warnings).append(msg)
    if gate.get("transcript_flag"):   # v246 item 6: flagged, never a silent pass (a blocker only in block mode)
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
    if gate.get("us_fit_below_bar"):   # v244: shown, not blocked (POST_GATE_MODE / the 75 bar are Vincent's)
        warnings.append(f"US fit {gate.get('us_fit')} is below {gate.get('us_fit_bar', US_FIT_BAR)} ({gate.get('us_fit_source')}"
                        + (f", request {gate['us_fit_request_id']}" if gate.get("us_fit_request_id") else "") + "): Publisher skips it")
    return {"ok": not blockers, "blockers": blockers, "warnings": warnings, **({"notes": notes} if notes else {}),
            "post_gate": gate, "ec_id": ec_id, "rv_id": rv_id,
            "test_id": (ta or {}).get("test_id"), "profile_id": (ta or {}).get("profile_id"),
            "handle": (acct or {}).get("ig_handle"), "zernio_account_id": zid or None, "output": out or None,
            "workspace_revision": int(work.get("revision") or 0),
            **({"video": {k: link[k] for k in ("link", "known", "expired", "expires_at", "source", "name")}} if link else {}),
            # v243: a failed send is final for its request_id only; the same Reel can be queued again with a NEW request_id
            **({"resend": "the last send failed (" + str(mine[-1].get("error") or "")[:160] + "): once ok is true, queue it again"
                          " with a new request_id"} if mine and not prior and mine[-1].get("status") == "failed" else {})}


def _local_file(out: str) -> tuple[Path, bool]:
    """(path, is_temporary) for the RV's video: the workspace file, the bridge's local copy of a hosted link (v243), or a
    download of an HTTPS output."""
    RW = _rw()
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
            test_id: str = "", share_to_feed: bool | None = None, actor: str = "dot", reason: str | None = None) -> dict:
    """Queue a post (no network: the connector's write worker may not call providers). The reels-reel-post timer sends
    queued posts within a minute (run_queue). Same checks as post()."""
    if reason is None:
        reason = _caller_reason(request_id)
    rec = _validate(ec_id, rv_id, caption=caption, request_id=request_id, scheduled_for=scheduled_for, test_id=test_id,
                    reason=reason)
    if rec.get("replayed"):
        return rec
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


def run_queue(limit: int = 5) -> list[dict]:
    """Send queued posts (oldest first). Called by the reels-reel-post timer on the dashboard host."""
    done = []
    try:
        refresh_bridge_index()   # v243: lets check() in the connector worker see expired bridge links
    except Exception:
        pass
    try:
        link_zernio_snapchat()
    except Exception:
        pass
    for rec in [p for p in _read()["posts"] if p.get("status") == "queued" and p.get("route") != "adspower"][:limit]:
        done.append(_send_bonus(rec["request_id"]) if rec.get("kind") == "bonus" else _send(rec["request_id"]))
    try:
        done += confirm_published()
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
        elif _due(rec.get("scheduled_for") or rec.get("sent_at") or "") > CONFIRM_GIVE_UP_H * 3600:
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
        row.update(kw)
        _write(dd)
        return row

    c = check(rec["ec_id"], rec["rv_id"], rec.get("requested_test_id") or "")
    blockers = [b for b in c["blockers"] if not b.startswith("already sent to Zernio")]   # its own queued record
    if blockers:
        return {**save(status="failed", error="not posted: " + "; ".join(blockers)), "replayed": False}
    save(status="uploading")
    path, temp = None, False
    try:
        path, temp = _local_file(c["output"])
        url = _upload(path)
    except Exception as exc:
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
    if rec.get("scheduled_for"):
        body["scheduledFor"] = datetime.fromisoformat(rec["scheduled_for"].replace("Z", "+00:00")).isoformat()
    else:
        body["publishNow"] = True
    st, res = _call("POST", "/posts", body, idem=request_id)
    post_obj = res.get("post") or res
    if st not in (200, 201, 202, 207):
        # Unclear outcome is never retried automatically (a retry could double-post).
        return {**save(status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                       error=str(res.get("error") or res)[:300]), "replayed": False}
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == "instagram"), {})
    live = plat.get("platformPostUrl") or ""
    row = save(status="published" if live else ("scheduled" if rec.get("scheduled_for") else "sent"), http=st,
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
           "actor": str(actor)[:60], "status": "queued"}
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
        row.update(kw)
        _write(dd)
        return row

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
    if rec.get("scheduled_for"):
        body["scheduledFor"] = datetime.fromisoformat(rec["scheduled_for"].replace("Z", "+00:00")).isoformat()
    else:
        body["publishNow"] = True
    st, res = _call("POST", "/posts", body, idem=request_id)
    post_obj = res.get("post") or res
    if st not in (200, 201, 202, 207):
        return {**save(status="failed" if st in (400, 401, 403, 409, 422) else "unknown", http=st,
                       error=str(res.get("error") or res.get("code") or res)[:300]), "replayed": False}
    plat = next((p for p in post_obj.get("platforms") or [] if p.get("platform") == (rec.get("platform") or "snapchat")), {})
    live = plat.get("platformPostUrl") or ""
    row = save(status="published" if live else ("scheduled" if rec.get("scheduled_for") else "sent"), http=st,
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


def recent(limit: int = 20) -> list[dict]:
    return _read()["posts"][-limit:]


if __name__ == "__main__":
    import sys
    print(json.dumps(check(sys.argv[1], sys.argv[2]) if len(sys.argv) > 2 else recent(), indent=1))
