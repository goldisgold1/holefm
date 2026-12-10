"""Media autoclean, hole.fm side (Coder job-20261107-autoclean; Vincent 15:42 + 15:57 ICT Nov 7: every Reel goes through the media
folders, only the 1080p upscale goes in, the 720p is scraps).

After core/rv_upscale made a 1080p file and re-attached it to an RV, agent-vps (media-autoclean.timer, 5 min) asks this module
over a forced-command ssh key (/usr/local/sbin/media-autoclean-serve) for the RVs whose 1080p file waits to go through the media
tool, fetches the file into media-folders/inbox/both as <rv_id>_1080.mp4, and when the media tool's <rv_id>_1080_001.mp4 appears
in output/both it sends it back; this module checks it and re-attaches it to the SAME RV (QA status unchanged, actor
"media-autoclean"). Nothing posts, nothing is queued, no Test is assigned.

Switch: state/media_autoclean.json {"on": true}. Missing file or on=false = do nothing (list returns nothing, put refuses).
Commands (SSH_ORIGINAL_COMMAND): list | get RV | sent RV | put RV [--dry] (the mp4 on stdin) | status
    python -m core.media_autoclean status

Images (R-MEDIA-BOTH, PC Claude 2026-11-08; Vincent ~11:30 ICT: "all content need to be an ouput of the BOTH folder on the vps
( media tool)"): every Story master (not held) and every slide of a completed carousel job goes through the media tool the same
way. list also returns "images": [{id: im-<source sha[:24]>, sha, size, ext, kind, ref}]; agent-vps drops each into
media-folders/inbox/both/<id><ext>, and when output/both/<id>_001.jpg appears (after the registry push) it sends it back:
    iget ID | isent ID | iput ID [--dry] (the jpg on stdin) | ifail ID (the error text on stdin)
iput keeps it only if its sha is a both/<id>... file in state/media_tool_outputs.json and its shape matches the source; it is
stored as outputs/media_both/<id>_001.jpg and listed in state/media_both_images.json (source sha -> both file), which
media_gate.both_image() reads (Stories: repost_pipeline / pixel_stories; carousels: carousel_post; HoleBot Review shows it).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state" / "media_autoclean.json"
OUTDIR = ROOT / "outputs" / "media_autoclean"
SHORT_MIN = 1064           # 1080p mode: the media tool crop leaves ~1078 px; never a 720p
SHORT_MIN_720 = 704        # 720p-direct mode (rv_upscale disabled, Dec 9 2026): media tool crop leaves ~712-720 px; still blocks 480p
RV_RE = re.compile(r"^[A-Za-z0-9_-]{3,80}$")
ACTOR = "media-autoclean"
IMG_STATE = ROOT / "state" / "media_both_images.json"
IMG_LOCK = ROOT / "state" / ".media_both_images.lock"
IMG_OUT = ROOT / "outputs" / "media_both"
IMG_RE = re.compile(r"^im-[0-9a-f]{24}$")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
IMG_PER_RUN = 20           # images handed to agent-vps per 5-min run
IMG_RETRY_S = 1800         # a failed image is offered again after 30 min, 3 tries in all
IMG_TRIES = 3
IMG_MAX_BYTES = 30 * 1024 * 1024


def _review_regardless(v: dict) -> bool:
    try:
        import review_queue as RQ
        return RQ.review_regardless(v)
    except Exception:  # noqa: BLE001  old behaviour if the check cannot load
        return False


def _upscale_enabled() -> bool:
    """True when paid 1080p auto-upscale is ON (state/rv_upscale.json config.enabled; defaults True if absent)."""
    try:
        d = json.loads((ROOT / "state" / "rv_upscale.json").read_text(encoding="utf-8"))
        cfg = d.get("config") or {}
        if "enabled" in cfg:
            return bool(cfg["enabled"])
    except (OSError, ValueError):
        pass
    return True


def _short_min() -> int:
    return SHORT_MIN if _upscale_enabled() else SHORT_MIN_720


def _person_rejected(rv_id: str, output: str) -> bool:
    try:
        import machine_review as MR
        pd = MR.person_decision("reel", rv_id, output)
        return bool(pd) and pd.get("decision") == "rejected" and bool(pd.get("same_file"))
    except Exception:  # noqa: BLE001
        return False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load() -> dict:
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("on", False)
    d.setdefault("rvs", {})
    d.setdefault("log", [])
    return d


def save(d: dict) -> None:
    d["log"] = d["log"][-200:]
    d["updated"] = _now()
    fd, name = tempfile.mkstemp(prefix=".media_autoclean-", dir=STATE.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, STATE)


def probe(p) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json",
                        str(p)], capture_output=True, text=True, timeout=60)
    j = json.loads(r.stdout or "{}")
    v = next((s for s in j.get("streams") or [] if s.get("codec_type") == "video"), {})
    return {"width": int(v.get("width") or 0), "height": int(v.get("height") or 0),
            "duration": float((j.get("format") or {}).get("duration") or 0)}


def sha(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        while c := fh.read(1 << 20):
            h.update(c)
    return h.hexdigest()


def _variant(ec_id: str, rv_id: str):
    import reel_workspace as RW
    card = RW.get_card(ec_id) or {}
    v = next((x for x in card.get("variants") or [] if x.get("id") == rv_id), None)
    return RW, card, v


def _media_file(out):
    """ap1128 H: the content-named stored copy behind a workspace media link (reel_workspace.media_path); None otherwise."""
    o = str(out or "")
    if not o.startswith("/api/reel-workspace/media/"):
        return None
    import reel_workspace as RW
    return RW.media_path(o.split("/api/reel-workspace/media/", 1)[1])


def _sent_mismatch(rec: dict):
    """ap1128 H: why the file sent to the media tool was not this Reel's file, or None. A workspace media name is the first hex of
    its sha256, so a sent sha that does not start with the name of the output it was sent for is another file."""
    o = str((rec or {}).get("from_output") or "")
    if not o.startswith("/api/reel-workspace/media/"):
        return None
    name = o.rsplit("/", 1)[-1].split(".", 1)[0]
    s = str((rec or {}).get("src_sha") or "")
    if s and name and not s.startswith(name):
        return ("the file sent to the media tool is not this Reel's file (its content is not the attached copy " + name[:12]
                + "; rv_upscale name clash, ap1128 H): not attached")
    return None


def _rejected():
    """ap1128 H: Reel ids rejected in Review (core/review_queue, read only); None when it cannot be read."""
    try:
        import review_queue as RQ
        held, _r = RQ.autopost_view()
    except Exception:  # noqa: BLE001
        return None
    return {rv for rv, why in (held or {}).items() if str(why).startswith("rejected in Review")}


def repair_swapped(dry: bool = True) -> dict:
    """ap1128 H: Reels whose BOTH file was made from ANOTHER Reel's video (_sent_mismatch on an attached record). Dry by default:
    lists them. Live: the Reel's own file (the output it was sent for) is put back with qa_status needs_review, so a person looks at
    the right video before it can post (its Analyst read may have been of the wrong one), and the record is cleared so the normal
    path sends its own file to the media tool. Never a Reel rejected in Review (Elle's call), published, or with a newer output.
    Safe to run twice. CLI (local only, not over the forced-command key): python core/media_autoclean.py repair-swapped [--live]"""
    d = load()
    res = {"dry": dry, "restore": [], "left": []}
    rej = _rejected()
    if rej is None:
        return {**res, "error": "Review rejects could not be read: nothing done"}
    for rv, rec in list((d.get("rvs") or {}).items()):
        if not isinstance(rec, dict) or rec.get("status") != "attached" or not _sent_mismatch(rec):
            continue
        row = {"rv_id": rv, "ec_id": rec.get("ec_id"), "own": rec.get("from_output"), "wrong": rec.get("output")}
        if rv in rej:
            res["left"].append({**row, "why": "rejected in Review: Elle's call"})
            continue
        try:
            RW, card, v = _variant(rec["ec_id"], rv)
        except Exception as exc:  # noqa: BLE001
            res["left"].append({**row, "why": f"card not readable: {str(exc)[:80]}"})
            continue
        if not v or v.get("published_url"):
            res["left"].append({**row, "why": "published or missing"})
            continue
        if v.get("output") != rec.get("output"):
            res["left"].append({**row, "why": "the Reel has another output now"})
            continue
        if _media_file(rec.get("from_output")) is None:
            res["left"].append({**row, "why": "its own file is not on disk"})
            continue
        if dry:
            res["restore"].append(row)
            continue
        for _ in range(3):
            card = RW.get_card(rec["ec_id"])
            try:
                RW.attach_output(rec["ec_id"], rv, output=rec["from_output"], qa_status="needs_review",
                                 expected_revision=int((card.get("workspace") or {}).get("revision") or 0),
                                 actor="media-autoclean repair (ap1128 H): the media tool was sent another Reel's file; "
                                       "its own file is back for a person's look")
                break
            except RW.RevisionConflict:
                continue
        else:
            res["left"].append({**row, "why": "EC kept changing (3 tries)"})
            continue
        d2 = load()
        d2["rvs"].pop(rv, None)
        d2["log"].append({"at": _now(), "rv_id": rv, "event": "swapped_restored", "output": rec["from_output"],
                          "wrong": rec.get("output")})
        save(d2)
        res["restore"].append(row)
    return res


def _up(rv_id: str) -> dict:
    return (json.loads((ROOT / "state" / "rv_upscale.json").read_text()).get("rvs") or {}).get(rv_id) or {}


RV_PER_RUN = 6   # 2026-11-08: Review RVs (not from rv_upscale) offered per list, besides rv_upscale's
REVIEW_STAGES = {"stage_a", "usr_repair", "account_qualification", "stage_b", "c2", "production", "production_usr_repair"}  # = review_queue
DIMS = ROOT / "state" / ".media_autoclean_dims.json"


def _dims(f: Path) -> tuple[int, int]:
    """(width, height) of a video, cached by path + size + mtime (the list runs every 5 min)."""
    try:
        st = f.stat()
        key = f"{f}|{st.st_size}|{int(st.st_mtime)}"
        try:
            c = json.loads(DIMS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            c = {}
        if key not in c:
            pr = probe(f)
            c = {k: v for k, v in c.items() if k.split("|")[0] != str(f)}
            c[key] = [pr["width"], pr["height"]]
            try:
                DIMS.write_text(json.dumps(c), encoding="utf-8")
            except OSError:
                pass
        return int(c[key][0]), int(c[key][1])
    except Exception:  # noqa: BLE001
        return 0, 0


def _review_rows(d: dict, have: set) -> list[dict]:
    """2026-11-08 (Vincent ~14:08 ICT: "make sure only reels that pass to Both and picture that get pass to Both get to be here so
    when we send to tpublish we dont need to send it to both again"): besides rv_upscale's files, every QA-passed, unpublished RV on
    a Stage A / Production Test (the HoleBot Reels Review list) and every remake on Review -> Remakes (not rejected) whose CURRENT
    output is not the media tool's BOTH file yet. Same checks as before: short side >= SHORT_MIN (a 720p never goes), never an
    autopost-captioned file, not published, not already waiting in the media tool, hand-placed ("manual") RVs left alone."""
    import reel_workspace as RW
    import reel_post as RP
    import media_gate as MG
    import state as S
    try:
        import remake_ok as RO
        rem = {e.get("rv_id") for e in RO.entries().values() if e.get("rv_id") and e.get("state") != "skipped"}
    except Exception:  # noqa: BLE001
        rem = set()
    try:
        apr = json.loads((ROOT / "state" / "autopost.json").read_text()).get("rvs") or {}
    except (OSError, ValueError):
        apr = {}
    capt = {x for r in apr.values() if isinstance(r, dict) for x in (r.get("captioned_output"), r.get("no_speech_output")) if x}
    posts: dict = {}
    for p in RP._read()["posts"]:
        if p.get("kind") != "bonus" and p.get("rv_id"):
            live = p.get("status") in ("queued", "scheduled", "uploading") or (
                p.get("status") == "cancelled" and "COO review" in str(p.get("cancel_reason") or ""))
            posts.setdefault(p["rv_id"], []).append((p.get("status"), live))
    try:
        import job_exclusions as JX
        held = JX.held_tests()
    except Exception:  # noqa: BLE001
        held = {}
    camps: dict = {}
    out: list[dict] = []
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        tids = sorted({t.get("test_id") for t in work.get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")})
        stage_ok = False
        if len(tids) == 1:
            if tids[0] not in camps:
                camps[tids[0]] = S.get_campaign(tids[0]) or {}
            c = camps[tids[0]]
            stage_ok = (not c.get("archived") and str(c.get("ofm_stage") or c.get("stage") or "") in REVIEW_STAGES
                        and str(tids[0]).lower() not in held)
        for v in card.get("variants") or []:
            rv, o = str(v.get("id") or ""), v.get("output")
            if not rv or not o or rv in have or v.get("published_url") or o in capt or not RV_RE.match(rv):
                continue
            always = _review_regardless(v)   # R-REEL-REVIEW (Vincent 2026-11-09 12:44 ICT): every finished Reel reaches Review
            unassigned_ok = (len(tids) == 0 and always and not _upscale_enabled() and not _person_rejected(rv, o))
            if not ((stage_ok and (v.get("qa_status") == "passed" or always)) or unassigned_ok or rv in rem):
                continue
            ps = posts.get(rv) or []
            if rv not in rem and (any(s in ("published", "sent") for s, _l in ps) or (ps and not always and not any(l for _s, l in ps))):
                continue   # posted / sending, or only failed / cancelled rows: not on the Review list (as review_queue._build)
            rec = d["rvs"].get(rv) or {}
            if rec.get("status") in ("manual", "in_media_tool") or (rec.get("status") == "attached" and rec.get("output") == o):
                continue
            if MG.check_output(o, RW, RP) is None:   # already the BOTH file (or a recorded copy / caption of one)
                continue
            if str(o).startswith("/api/reel-workspace/media/"):
                f = RW.media_path(o.split("/api/reel-workspace/media/", 1)[1])
            else:
                link = RP.bridge_link(o) or {}
                f = Path(str(link["local"])) if link.get("local") else None
            if not f or not Path(f).is_file():
                continue
            f = Path(f)
            w, h = _dims(f)
            if min(w, h) < _short_min():
                continue
            out.append({"rv_id": rv, "ec_id": card["id"], "size": f.stat().st_size, "sha": MG.sha_of(f) or sha(f), "wh": f"{w}x{h}",
                        "_file": str(f), "_output": o})
            if len(out) >= RV_PER_RUN:
                return out
    return out


def pending() -> list[dict]:
    """What the media tool still has to make (agent-vps `list`): rv_upscale 1080p files + the Review RVs (_review_rows)."""
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in _pending_rows()]


def _pending_rows() -> list[dict]:
    """RVs whose rv_upscale 1080p file is still the RV's current output and has not been sent to the media tool; then the Review
    RVs whose current 1080p output is not BOTH yet (2026-11-08). Rows carry _file / _output (not printed by list)."""
    d = load()
    if d["on"] is not True:
        return []
    out = []
    ups = json.loads((ROOT / "state" / "rv_upscale.json").read_text()).get("rvs") or {}
    for rv_id, r in ups.items():
        if r.get("status") != "upscaled" or rv_id in d["rvs"]:
            continue
        # [Coder 2026-11-07, COS 16:25 ICT] never a file that already carries autopost subtitles (no double captions)
        apr = (json.loads((ROOT / "state" / "autopost.json").read_text()).get("rvs") or {}).get(rv_id) or {}
        if r.get("from_output") and r.get("from_output") in (apr.get("captioned_output"), apr.get("no_speech_output")):
            continue
        # ap1128 H: send the copy the Reel actually has (content-named), never the record's "file": a generic Reel id shared one
        # file name, so "file" could hold another Reel's video by now (EC-DRAFT-9CDADBDCAE's, sent for six other Reels, Nov 28)
        f = Path(str(r.get("file") or ""))
        if not f.is_file():
            continue
        _name = str(r.get("to_output") or "").rsplit("/", 1)[-1].split(".", 1)[0]
        if str(r.get("to_output") or "").startswith("/api/reel-workspace/media/") and not str(sha(f)).startswith(_name):
            f = _media_file(r.get("to_output"))   # "file" is another Reel's video now: only the attached copy may go
            if f is None:
                continue
            f = Path(f)
        try:
            _RW, _card, v = _variant(r["ec_id"], rv_id)
        except Exception:
            continue
        cur = (v or {}).get("output")
        # ap1128 builder O: the bridge auto-attach put the 720p SOURCE back over the 1080p upscale (C1-REPAIR-20261108-EC01-RV2,
        # Nov 10 12:15 -> 12:17). rv_upscale never redoes it and the Review list skips 720p outputs, so it was never picked up. An output
        # that is the very file the upscale was made from goes through with the 1080p file, sent from the CURRENT output (put checks it).
        reverted = bool(r.get("from_output")) and cur == r.get("from_output")
        if not v or (cur != r.get("to_output") and not reverted) or v.get("published_url"):
            continue
        try:
            pr = probe(f)
        except Exception:
            continue
        if min(pr["width"], pr["height"]) < SHORT_MIN:
            continue
        out.append({"rv_id": rv_id, "ec_id": r["ec_id"], "size": f.stat().st_size, "sha": sha(f), "wh": f"{pr['width']}x{pr['height']}",
                    "_file": str(f), "_output": cur if reverted else r.get("to_output")})
    try:
        out += _review_rows(d, {r["rv_id"] for r in out})
    except Exception as exc:  # noqa: BLE001  (never break the rv_upscale list)
        sys.stderr.write(f"review rvs: {type(exc).__name__}: {str(exc)[:200]}\n")
    return out


# ------------------------------------------------------------------ images (R-MEDIA-BOTH, 2026-11-08)
def _img_load() -> dict:
    try:
        d = json.loads(IMG_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("images", {})
    d.setdefault("log", [])
    return d


def _img_save(d: dict) -> None:
    d["log"] = d["log"][-300:]
    d["updated"] = _now()
    fd, name = tempfile.mkstemp(prefix=".media_both_images-", dir=IMG_STATE.parent)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(name, 0o644)
    os.replace(name, IMG_STATE)


def _img_update(fn) -> dict:
    with open(IMG_LOCK, "a+") as lk:
        import fcntl
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _img_load()
        fn(d)
        _img_save(d)
        return d


def image_sources() -> list[dict]:
    """Story masters (not held) + slides of completed carousel jobs (state/carousel_ready.json, 2-10 slides)."""
    out = []
    try:
        rp = json.loads((ROOT / "state" / "repost_pipeline.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rp = {}
    for k, m in sorted((rp.get("story_masters") or {}).items(), key=lambda kv: str(kv[1].get("added_at") or "")):
        f = Path(str(m.get("file") or ""))
        if not m.get("hold") and f.suffix.lower() in IMG_EXT and f.is_file():
            out.append({"file": f, "kind": "story", "ref": k})
    try:
        snap = json.loads((ROOT / "state" / "carousel_ready.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        snap = {}
    for job_id, j in (snap.get("jobs") or {}).items():
        slides = j.get("slides") or []
        if j.get("state") != "completed" or not 2 <= len(slides) <= 10:
            continue
        for s in slides:
            f = Path(str(s.get("path") or ""))
            if f.suffix.lower() in IMG_EXT and f.is_file():
                out.append({"file": f, "kind": "carousel_slide", "ref": f"{job_id}#{s.get('n')}"})
    return out


def image_pending() -> list[dict]:
    """Images whose BOTH version is not asked for yet (or a failed one due a retry)."""
    if load()["on"] is not True:
        return []
    import media_gate as MG
    reg = MG.registry()
    st = _img_load()["images"]
    now = datetime.now(timezone.utc)
    rows, seen, self_both = [], set(), []
    for src in image_sources():
        s = MG.sha_of(src["file"])
        if not s or s in seen:
            continue
        seen.add(s)
        rec = st.get(s) or {}
        if rec.get("status") in ("in_media_tool", "ready"):
            continue
        if rec.get("status") == "failed":
            try:
                age = (now - datetime.fromisoformat(str(rec.get("failed_at")))).total_seconds()
            except (TypeError, ValueError):
                age = 0
            if int(rec.get("tries") or 0) >= IMG_TRIES or age < IMG_RETRY_S:
                continue
        if MG.is_both(s, reg):          # already a media tool BOTH output: it is its own BOTH version
            self_both.append((s, src))
            continue
        size = src["file"].stat().st_size
        if size > IMG_MAX_BYTES:
            continue
        ext = src["file"].suffix.lower().replace(".jpeg", ".jpg")
        rows.append({"id": "im-" + s[:24], "sha": s, "size": size, "ext": ext, "kind": src["kind"], "ref": src["ref"]})
        if len(rows) >= IMG_PER_RUN:
            break
    if self_both:
        def _mark(d):
            for s, src in self_both:
                d["images"][s] = {"id": "im-" + s[:24], "status": "ready", "src_file": str(src["file"]), "kinds": [src["kind"]],
                                  "refs": [src["ref"]], "both_file": str(src["file"]), "both_sha": s,
                                  "both_name": reg[s].get("name"), "at": _now(), "note": "the source is itself a both/ output"}
        _img_update(_mark)
    return rows


def _img_by_id(img_id: str) -> tuple[str | None, dict]:
    st = _img_load()["images"]
    s = next((k for k, v in st.items() if v.get("id") == img_id), None)
    return s, (st.get(s) or {}) if s else {}


def _check_img(img_id: str) -> str:
    if not IMG_RE.match(img_id):
        raise SystemExit("bad image id")
    return img_id


def cmd_iget(img_id: str) -> int:
    row = next((p for p in image_pending() if p["id"] == img_id), None)
    src = next((x for x in image_sources() if row and x["ref"] == row["ref"]), None)
    if not row or not src:
        sys.stderr.write("not pending\n")
        return 3
    with open(src["file"], "rb") as fh:
        while c := fh.read(1 << 20):
            sys.stdout.buffer.write(c)
    return 0


def cmd_isent(img_id: str) -> int:
    row = next((p for p in image_pending() if p["id"] == img_id), None)
    if not row:
        sys.stderr.write("not pending\n")
        return 3
    srcs = [x for x in image_sources() if x["ref"] == row["ref"]]

    def _mark(d):
        old = d["images"].get(row["sha"]) or {}
        d["images"][row["sha"]] = {"id": img_id, "status": "in_media_tool", "sent_at": _now(), "ext": row["ext"],
                                   "src_file": str(srcs[0]["file"]) if srcs else None, "kinds": [row["kind"]], "refs": [row["ref"]],
                                   "tries": int(old.get("tries") or 0) + 1}
        d["log"].append({"at": _now(), "id": img_id, "event": "sent_to_media_inbox", "kind": row["kind"], "ref": row["ref"]})
    _img_update(_mark)
    print("ok")
    return 0


def cmd_ifail(img_id: str) -> int:
    s, rec = _img_by_id(img_id)
    if not s or rec.get("status") != "in_media_tool":
        sys.stderr.write("image not waiting for the media tool\n")
        return 3
    err = sys.stdin.read(2000).strip()[:300] or "the media tool moved it to failed/both"

    def _mark(d):
        d["images"][s].update(status="failed", failed_at=_now(), error=err)
        d["log"].append({"at": _now(), "id": img_id, "event": "failed", "error": err})
    _img_update(_mark)
    print("ok")
    return 0


def cmd_iput(img_id: str, dry: bool) -> int:
    if load()["on"] is not True:
        sys.stderr.write("off\n")
        return 4
    s, rec = _img_by_id(img_id)
    if not s or (rec.get("status") != "in_media_tool" and not (dry and rec.get("status") == "ready")):
        sys.stderr.write("image not waiting for the media tool output\n")
        return 3
    IMG_OUT.mkdir(parents=True, exist_ok=True)
    os.chmod(IMG_OUT, 0o755)
    tmp = IMG_OUT / f".{img_id}_001.upload"
    with open(tmp, "wb") as fh:
        n = 0
        while c := sys.stdin.buffer.read(1 << 20):
            n += len(c)
            if n > IMG_MAX_BYTES:
                tmp.unlink(missing_ok=True)
                sys.stderr.write("too big\n")
                return 6
            fh.write(c)
    try:
        b = sha(tmp)
        reg = (json.loads((ROOT / "state" / "media_tool_outputs.json").read_text()).get("files") or {})
        name = str((reg.get(b) or {}).get("name") or "")
        if not name:
            sys.stderr.write("sha not in the media-tool registry yet (retry next run)\n")
            return 5
        if not name.startswith(f"both/{img_id}"):
            sys.stderr.write(f"registry has this file as {name}, not a both/{img_id} output: refused (R-MEDIA-BOTH)\n")
            return 6
        pi = probe(tmp)
        src = Path(str(rec.get("src_file") or ""))
        po = probe(src) if src.is_file() else None
        if not pi["width"] or not pi["height"]:
            sys.stderr.write("not an image\n")
            return 6
        if po and po["width"] and po["height"]:
            ra, rb = pi["width"] / pi["height"], po["width"] / po["height"]
            if abs(ra - rb) / rb > 0.04 or pi["width"] < 0.8 * po["width"]:
                sys.stderr.write(f"shape differs from the source ({pi['width']}x{pi['height']} vs {po['width']}x{po['height']})\n")
                return 6
        if dry:
            print(json.dumps({"dry": True, "would_keep": img_id, "both_name": name, "size": f"{pi['width']}x{pi['height']}", "sha": b}))
            return 0
        dest = IMG_OUT / f"{img_id}_001.jpg"
        os.replace(tmp, dest)
        os.chmod(dest, 0o644)

        def _mark(d):
            d["images"][s].update(status="ready", both_file=str(dest), both_sha=b, both_name=name, at=_now(),
                                  size=f"{pi['width']}x{pi['height']}")
            d["images"][s].pop("error", None)
            d["log"].append({"at": _now(), "id": img_id, "event": "both_ready", "both_name": name})
        _img_update(_mark)
        print(json.dumps({"ready": img_id, "both_name": name, "size": f"{pi['width']}x{pi['height']}"}))
        return 0
    finally:
        tmp.unlink(missing_ok=True)


def _check_rv(rv_id: str) -> str:
    if not RV_RE.match(rv_id):
        raise SystemExit("bad rv id")
    return rv_id


def cmd_get(rv_id: str) -> int:
    rows = {p["rv_id"]: p for p in _pending_rows()}
    if rv_id not in rows:
        sys.stderr.write("not pending\n")
        return 3
    f = Path(rows[rv_id]["_file"])
    with open(f, "rb") as fh:
        while c := fh.read(1 << 20):
            sys.stdout.buffer.write(c)
    return 0


def cmd_sent(rv_id: str) -> int:
    rows = {p["rv_id"]: p for p in _pending_rows()}
    if rv_id not in rows:
        sys.stderr.write("not pending\n")
        return 3
    d = load()
    d["rvs"][rv_id] = {"ec_id": rows[rv_id]["ec_id"], "status": "in_media_tool", "sent_at": _now(), "src_sha": rows[rv_id]["sha"],
                       "src_file": rows[rv_id]["_file"], "from_output": rows[rv_id]["_output"]}
    d["log"].append({"at": _now(), "rv_id": rv_id, "event": "sent_to_media_inbox"})
    save(d)
    print("ok")
    return 0


def cmd_put(rv_id: str, dry: bool) -> int:
    d = load()
    if d["on"] is not True:
        sys.stderr.write("off\n")
        return 4
    rec = d["rvs"].get(rv_id)
    if not rec or (rec.get("status") != "in_media_tool" and not (dry and rec.get("status") == "attached")):
        sys.stderr.write("rv not waiting for the media tool output\n")
        return 3
    _bad = _sent_mismatch(rec)   # ap1128 H: a media tool result made from another Reel's file is never attached
    if _bad:
        sys.stderr.write(_bad + "\n")
        return 9
    OUTDIR.mkdir(parents=True, exist_ok=True)
    tmp = OUTDIR / f".{rv_id}_1080_001.upload"
    with open(tmp, "wb") as fh:
        while c := sys.stdin.buffer.read(1 << 20):
            fh.write(c)
    try:
        s = sha(tmp)
        reg = (json.loads((ROOT / "state" / "media_tool_outputs.json").read_text()).get("files") or {})
        if s not in reg:
            sys.stderr.write("sha not in the media-tool registry yet (retry next run)\n")
            return 5
        pi = probe(tmp)
        up = _up(rv_id)
        if rec.get("from_output"):   # 2026-11-08: sent from its current output (any 1080p RV), compare with that file
            up = {"file": rec.get("src_file"), "to_output": rec.get("from_output")}
        po = probe(up["file"]) if up.get("file") and Path(up["file"]).is_file() else None
        if min(pi["width"], pi["height"]) < _short_min():
            sys.stderr.write(f"too small {pi['width']}x{pi['height']}\n")
            return 6
        if po and ((pi["width"] < pi["height"]) != (po["width"] < po["height"]) or abs(pi["duration"] - po["duration"]) > 1.0):
            sys.stderr.write("shape or duration differs from the source\n")
            return 6
        RW, card, v = _variant(rec["ec_id"], rv_id)
        if not v:
            sys.stderr.write("rv missing\n")
            return 7
        if v.get("published_url"):
            sys.stderr.write("rv already published (locked)\n")
            return 7
        if up.get("to_output") and v.get("output") != up.get("to_output") and rec.get("status") == "in_media_tool":
            sys.stderr.write("rv got a different output since the upscale; not replacing it\n")
            return 7
        if dry:
            print(json.dumps({"dry": True, "would_attach": rv_id, "ec_id": rec["ec_id"], "size": f"{pi['width']}x{pi['height']}",
                              "qa_status_kept": v.get("qa_status"), "sha": s}))
            return 0
        _tag = "1080" if min(pi["width"], pi["height"]) >= SHORT_MIN else "720"
        dest = OUTDIR / f"{rv_id}_{_tag}_001.mp4"
        os.replace(tmp, dest)
        media = RW.store_local_media(str(dest))
        for _ in range(3):
            card = RW.get_card(rec["ec_id"])
            v = next(x for x in card.get("variants") or [] if x.get("id") == rv_id)
            try:
                RW.attach_output(rec["ec_id"], rv_id, output=media, qa_status=v.get("qa_status") or "needs_review",
                                 expected_revision=int((card.get("workspace") or {}).get("revision") or 0), actor=ACTOR)
                break
            except RW.RevisionConflict:
                continue
        else:
            sys.stderr.write("EC kept changing (3 tries)\n")
            return 8
        d = load()
        d["rvs"][rv_id] = {**rec, "status": "attached", "attached_at": _now(), "output": media, "sha": s,
                           "size": f"{pi['width']}x{pi['height']}", "qa_status_kept": v.get("qa_status")}
        d["log"].append({"at": _now(), "rv_id": rv_id, "event": "attached", "output": media})
        save(d)
        print(json.dumps({"attached": rv_id, "output": media}))
        return 0
    finally:
        tmp.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    if argv and argv[0] == "repair-swapped":   # ap1128 H: local CLI only (the forced-command key arrives as "serve")
        print(json.dumps(repair_swapped(dry="--live" not in argv[1:]), indent=1))
        return 0
    if argv and argv[0] == "serve":
        argv = (os.environ.get("SSH_ORIGINAL_COMMAND") or "").split()
    if not argv:
        sys.stderr.write(__doc__)
        return 2
    c = argv[0]
    if c == "list":
        try:
            imgs = image_pending()
        except Exception as exc:  # noqa: BLE001  (never break the Reel list)
            sys.stderr.write(f"images: {type(exc).__name__}: {str(exc)[:200]}\n")
            imgs = []
        try:   # R-QUAL-FLOW (PC Claude 2026-11-08): Qualification Databank Reels, one input per account, rows marked kind "qual"
            import qual_flow as QF   # (core/qual_flow.py; same carrier: <id>_1080.mp4 -> inbox/both -> output/both <id>_1080_001.mp4)
            qual = QF.carrier_rows()
        except Exception as exc:  # noqa: BLE001  (never break the Reel list)
            sys.stderr.write(f"qual: {type(exc).__name__}: {str(exc)[:200]}\n")
            qual = []
        print(json.dumps({"on": load()["on"], "short_min": _short_min(), "pending": pending() + qual, "images": imgs}))
        return 0
    if c == "status":
        print(json.dumps(load(), indent=1))
        return 0
    if c == "istatus":
        from collections import Counter
        d = _img_load()
        print(json.dumps({"by_status": dict(Counter(v.get("status") for v in d["images"].values())), "images": len(d["images"]),
                          "log": d["log"][-10:]}, indent=1))
        return 0
    if c in ("iget", "isent", "iput", "ifail") and len(argv) >= 2:
        i = _check_img(argv[1])
        return {"iget": cmd_iget, "isent": cmd_isent, "ifail": cmd_ifail}[c](i) if c != "iput" else cmd_iput(i, "--dry" in argv[2:])
    if c in ("get", "sent", "put") and len(argv) >= 2 and argv[1].startswith("qf-"):   # R-QUAL-FLOW kind "qual" (own store)
        import qual_flow as QF
        return QF.carrier(c, argv[1], "--dry" in argv[2:])
    if c in ("get", "sent", "put") and len(argv) >= 2:
        rv = _check_rv(argv[1])
        if c == "get":
            return cmd_get(rv)
        if c == "sent":
            return cmd_sent(rv)
        return cmd_put(rv, "--dry" in argv[2:])
    sys.stderr.write("unknown command\n")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
