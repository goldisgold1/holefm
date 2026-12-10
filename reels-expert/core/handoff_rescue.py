"""Finished Reels the bridge never handed off -> the Reel card, so Review sees them (rescue-1113).

Vincent 2026-11-13: "Are producer making new reels im not seeing new reels why the review queue are using old reels". Found: 22 jobs
completed without a hand-off in 6 days; 5 finished C2 Reels (EC19, EC20, EC22, EC23, EC24) had their final video on the server but no
card output, because the spawned Reel Workers never submitted the approval gates, and the bridge only hands off a Reel whose gates are
all approved (bridge/server.py _maybe_handoff). Review lists only cards with an output, so they were invisible.

Every 30 min: a job that COMPLETED 2+ hours ago, has a video_master URL and an RV id, and whose card variant still has no output, gets
that video attached as qa_status "needs_review" (never "passed": Review is the person's gate). Read-only on the bridge database; writes
only through reel_workspace.attach_output (pinned: called, never edited). At most MAX_PER_RUN a run; each job once (state file).
rp-1127 (Vincent 2026-11-27 "Yes, fix all"): a Reel hand-off stuck at "pending" 2+ hours is picked up too. Those cards were saved
through the connector with variants that have no id, so the bridge's attach failed with "RV does not belong to this EC". The variant
gets the id {EC}-RV1 (or the next free one) through reel_workspace.save_card, then the final video is attached as needs_review.
Carousel slides and jobs with no final video are left alone; same state file, same cap.
cap1128 (Vincent 2026-11-28: "it need to look at the reels and see if the caption is usable, if its good we keep it if its caption
are errors and shit u have [clean] it"; choice "Good: keep. Bad: clean it"): a bridge job BLOCKED on captions whose final video exists
(video_master URL or the worker's output file) is judged once by caption_fix: clean / none -> the video is attached as needs_review;
garbled -> wiped (caption-inpaint, free), read again, attached if now clean / none; otherwise left blocked with the reason (the normal
redo path). Her words come from the job's audio stage. At most CAPTION_PER_RUN judged and 1 wipe a run (a wipe is about 30 s a pass,
MEASURED Nov 28 on an 18 s 720p Reel; the unit has a 300 s limit); a wipe is recorded before it starts, so a killed run never
repeats it. The bridge job itself is not changed (read only).
fa2-1129 P2 (MEASURED Nov 29, /root/ap1129/FAC/assign_test_dry.txt): a Reel attached here (or by the bridge's own attach, which
gets no test_id from its caller) kept a card with NO Test, and a card with no Test never posts (reel_post.check "the EC is not
assigned to a Test"; autopost skips it): 7 cards, 2 of them approved in Review. carry_test() gives the card the ONE Test its own
bridge job names (payload test_id / marketing_test, or a HoleOS task made for a live Test, production_autorelease.own_tasks_for_test), right
after the attach: never when the card already has a Test, never 0 or 2+ Tests, never when the model check (engine_rule.model_problem)
disagrees; reel_workspace.assign_test (pinned: called) keeps its own Test / account / stage / format checks. A failure never undoes
or blocks the attach; the reason is in the run result. The /api/factory/attach route calls it too.
pfix-1129 A (MEASURED Nov 29, /root/ap1129/POST/REPORT.txt): an ORPHAN job (completed, no hand-off row) whose card variant has no
id was skipped ("no matching variant"), and the bridge sends rv_id "" for those: 4 paid Kling renders never reached their cards.
Now an orphan gets the same naming as a stuck hand-off (_name_variant: the one id-less variant, or a first one, becomes {EC}-RV1),
then the normal attach as needs_review + carry_test. Two or more id-less variants are still skipped (never guessed).
CLI: python -m core.handoff_rescue run [--dry]
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
DB = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
STATE = ROOT / "state" / "handoff_rescue.json"
# pfix-1129 A: DAYS 7 -> 21, the same bounded window as STUCK_DAYS / CAPTION_DAYS. MEASURED Nov 29: 4 paid renders (ec03-ec06, 8-9 days
# old) were past 7 days; the 21-day window held exactly those 4 not-done orphans. Older jobs belong to Tests that are mostly over.
MIN_AGE_H, DAYS, MAX_PER_RUN = 2, 21, 10
STUCK_DAYS = 21   # rp-1127: stuck pending hand-offs looked at this far back
WORK = Path("/home/reels/.dot-bridge/work")   # cap1128: the worker's output files per job
CAPTION_PER_RUN, CAPTION_DAYS, WIPE_START_BY_S = 3, 21, 90   # TARGET caps: judged a run, look-back, no new wipe after 90 s
_CAPTION_BLOCK = re.compile(r"caption", re.I)
_REEL_RV = re.compile(r"(?:.+-)?RV\d+")


def _load() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"done": {}}


def _video_master(con, job: str) -> dict | None:
    """The job's last final video event (stage video_master, .mp4) from the bridge events."""
    last = None
    for (data,) in con.execute("select data from events where job_id = ? and kind = 'stage' order by rowid", (job,)):
        try:
            d = json.loads(data)
        except ValueError:
            continue
        if d.get("url") and d.get("stage") == "video_master" and str(d["url"]).endswith(".mp4"):
            last = d
    return last


def orphans(now: float | None = None, db: str | None = None) -> list[dict]:
    """Completed Reel jobs with a final video but no hand-off: [{job, ec, rv, url}]."""
    now = now or time.time()
    con = sqlite3.connect(db or DB, uri=True, timeout=5)
    try:
        hand = {r[0] for r in con.execute("select job_id from handoffs")}
        jobs = con.execute("select job_id, updated_at from jobs where state = 'completed' and created_at > ? and job_id not like '%-img-%'",
                           (now - DAYS * 86400,)).fetchall()
        out = []
        for job, upd in jobs:
            if job in hand or (upd and now - float(upd) < MIN_AGE_H * 3600):
                continue
            last = _video_master(con, job)
            if last:
                out.append({"job": job, "ec": str(last.get("ec_card") or last.get("ec_id") or "").split("·")[0],
                            "rv": str(last.get("rv_id") or ""), "url": last["url"]})
        return out
    finally:
        con.close()


def stuck(now: float | None = None, db: str | None = None) -> list[dict]:
    """rp-1127: Reel hand-offs at "pending" for 2+ h: [{job, ec, rv, url (None = no final video yet), stuck: True}]."""
    now = now or time.time()
    con = sqlite3.connect(db or DB, uri=True, timeout=5)
    try:
        rows = con.execute("select job_id, ec_card, rv_id, output_url from handoffs where status = 'pending' and updated_at < ? "
                           "and created_at > ?", (now - MIN_AGE_H * 3600, now - STUCK_DAYS * 86400)).fetchall()
        out = []
        for job, ec, rv, url in rows:
            rv = str(rv or "")
            if "-img-" in str(job) or not _REEL_RV.fullmatch(rv):   # carousel slides / images are not Reels
                continue
            last = _video_master(con, job)
            vid = (last or {}).get("url") or (url if str(url or "").split("?")[0].endswith(".mp4") else None)
            out.append({"job": job, "ec": str(ec or "").split("·")[0], "rv": rv, "url": vid, "stuck": True})
        return out
    finally:
        con.close()


def page_attached(now: float | None = None, db: str | None = None) -> list[dict]:
    """ap1128 H: hand-offs marked "attached" whose link is not a video file (the bridge job PAGE, Nov 28: EC-DRAFT-9F4A45A89E,
    EC-DRAFT-125F4FDF29) for a COMPLETED job that has a final video: [{job, ec, rv, url, page}]. orphans() skips every job with a
    hand-off row and stuck() reads only "pending" ones, so these were never looked at. Blocked jobs (no video) are left alone."""
    import video_link as VL
    now = now or time.time()
    con = sqlite3.connect(db or DB, uri=True, timeout=5)
    try:
        rows = con.execute("select h.job_id, h.ec_card, h.rv_id, h.output_url from handoffs h join jobs j on j.job_id = h.job_id "
                           "where h.status = 'attached' and j.state = 'completed' and h.created_at > ?",
                           (now - STUCK_DAYS * 86400,)).fetchall()
        out = []
        for job, ec, rv, url in rows:
            if "-img-" in str(job) or not VL.problem(url):
                continue
            last = _video_master(con, job)
            if last:
                out.append({"job": job, "ec": str(ec or "").split("·")[0], "rv": str(rv or ""), "url": last["url"], "page": str(url)})
        return out
    finally:
        con.close()


def _video_ok(out) -> str | None:
    """ap1128 Q: None when `out` is a video file, else why not (core/video_link, the same rule as /api/factory/attach)."""
    import video_link as VL
    return VL.problem(out)


def _name_variant(card: dict, want: str) -> tuple[list | None, str]:
    """rp-1127: the card's variants with the id-less one named `want` (or the next free {EC}-RVn); a card with no variants gets one.
    (None, why) when it is not clear which variant the video belongs to."""
    vs = copy.deepcopy(card.get("variants") or [])
    ids = {str(x.get("id")) for x in vs if x.get("id")}
    rv_id, n = want, 1
    while rv_id in ids:
        n += 1
        rv_id = f"{card['id']}-RV{n}"
    blank = [x for x in vs if not x.get("id")]
    if len(blank) > 1:
        return None, "several variants without an id"
    if blank:
        blank[0]["id"] = rv_id
    elif not vs:
        vs = [{"id": rv_id}]
    else:
        return None, "no matching variant"
    return vs, rv_id


# ---------------------------------------------------------------- cap1128: Reels blocked on captions
def _job_video(con, job: str, ec: str) -> tuple:
    """(final video URL or None, local file or None, her spoken words) from the bridge events and the worker's output folder."""
    url, spoken = None, ""
    for (data,) in con.execute("select data from events where job_id = ? and kind = 'stage' order by rowid", (job,)):
        try:
            d = json.loads(data)
        except ValueError:
            continue
        if d.get("stage") == "video_master" and str(d.get("url") or "").split("?")[0].endswith(".mp4"):
            url = d["url"]
        if d.get("stage") == "audio" and (d.get("variables") or {}).get("spoken_words"):
            spoken = str(d["variables"]["spoken_words"])
    out = WORK / job / "output"
    local = None
    try:
        files = sorted((f for f in out.glob("*.mp4") if f.is_file()), key=lambda f: f.stat().st_mtime)
    except OSError:
        files = []
    if url:
        name = url.split("?")[0].rsplit("/", 1)[-1]
        local = next((f for f in files if f.name == name), None)
        if local is None:
            try:
                import reel_post as RP
                lk = RP.bridge_link(url) or {}
                if lk.get("local") and Path(str(lk["local"])).is_file():
                    local = Path(str(lk["local"]))
            except Exception:  # noqa: BLE001
                local = None
    elif files:
        local = files[-1]
    return url, local, spoken


def caption_blocked(now: float | None = None, db: str | None = None) -> list[dict]:
    """Bridge jobs in state blocked whose block details mention captions: [{job, ec, rv, url, local, spoken}]."""
    now = now or time.time()
    con = sqlite3.connect(db or DB, uri=True, timeout=5)
    try:
        rows = con.execute("select job_id, result from jobs where state = 'blocked' and created_at > ? and job_id not like '%-img-%'",
                           (now - CAPTION_DAYS * 86400,)).fetchall()
        out = []
        for job, result in rows:
            try:
                det = str((json.loads(result or "{}") or {}).get("details") or "")
            except (ValueError, AttributeError):
                det = str(result or "")
            if not _CAPTION_BLOCK.search(det):
                continue
            ec = rv = ""
            for (data,) in con.execute("select data from events where job_id = ? and kind in ('stage', 'ec') order by rowid", (job,)):
                try:
                    d = json.loads(data)
                except ValueError:
                    continue
                ec = str(d.get("ec_card") or d.get("ec_id") or ec).split("\u00b7")[0].split("·")[0]
                rv = str(d.get("rv_id") or rv)
            url, local, spoken = _job_video(con, job, ec)
            out.append({"job": job, "ec": ec, "rv": rv, "url": url, "local": str(local) if local else None, "spoken": spoken})
        return out
    finally:
        con.close()


def _save_state(st: dict) -> None:
    STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")


def _engine_problem(job: str, ec: str, rv: str = "") -> str | None:
    """ap1128 E (R-ENGINE-WAN): why this job's Reel may not be attached (rendered on another engine than its row was locked to),
    else None. The same rule as /api/factory/attach (core/engine_rule). Never raises."""
    try:
        import engine_rule as ER
        return ER.factory_problem(ec, "", job_id=job)
    except Exception:  # noqa: BLE001
        return None


def job_tests(job: str, db: str | None = None, cache: dict | None = None) -> set:
    """fa2-1129 P2: the Test ids the bridge job names: payload test_id and marketing_test, plus every live Test whose HoleOS task is
    the job's task_id. Read only; an unreadable job = empty set (nothing is guessed)."""
    try:
        con = sqlite3.connect(db or DB, uri=True, timeout=5)
        try:
            row = con.execute("select payload from jobs where job_id = ?", (job,)).fetchone()
        finally:
            con.close()
        p = json.loads((row or [None])[0] or "{}") or {}
    except (sqlite3.Error, ValueError, TypeError):
        return set()
    if not isinstance(p, dict):
        return set()
    named = {str(p[k]) for k in ("test_id", "marketing_test") if isinstance(p.get(k), str) and p.get(k)}
    task = p.get("task_id")
    if task:
        try:
            import state as S
            import production_autorelease as PA
            cache = cache if cache is not None else {}
            named |= {t["id"] for t in S.get_campaigns() if isinstance(t, dict) and t.get("id") and not t.get("archived")
                      and task in PA.own_tasks_for_test(t["id"], cache)}   # stagea-task-1202: any Self task made for that Test
        except Exception:  # noqa: BLE001  the task map is unreadable: only the named Tests count
            pass
    return named


def job_for_output(ec: str, output: str, db: str | None = None) -> str | None:
    """fa2-1129 P2: the bridge job whose hand-off carried this file for this card (read only), else None."""
    try:
        con = sqlite3.connect(db or DB, uri=True, timeout=5)
        try:
            rows = {r[0] for r in con.execute("select job_id from handoffs where ec_card = ? and output_url = ?", (ec, output))}
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return next(iter(rows)) if len(rows) == 1 else None


def carry_test(ec: str, job: str | None, dry: bool = False, db: str | None = None, cache: dict | None = None) -> dict:
    """fa2-1129 P2: give a card with no Test the ONE Test its own job names. {} = the card has its Test (never overwritten);
    {"test": id} assigned; {"would_test": id} dry; {"test_left": why} not assigned. Never raises."""
    try:
        import reel_workspace as RW
        card = RW.get_card(ec)
        if not card:
            return {"test_left": "no card"}
        w = card.get("workspace") or {}
        if any(isinstance(a, dict) and a.get("test_id") for a in w.get("test_assignments") or []):
            return {}
        if not job:
            return {"test_left": "no bridge job known for this file"}
        named = job_tests(job, db, cache)
        if len(named) != 1:
            return {"test_left": f"job {job} names no Test" if not named else
                    f"job {job} names {len(named)} Tests {sorted(named)}: not guessed"}
        tid = next(iter(named))
        import engine_rule as ER
        why = ER.model_problem(ec, job_id=job, test_id=tid)
        if why:
            return {"test_left": why}
        if dry:
            return {"would_test": tid}
        RW.assign_test(ec, tid, expected_revision=int(w.get("revision") or 0),
                       actor=f"handoff rescue (fa2-1129: the Test its own job {job} names)"[:300])
        return {"test": tid}
    except Exception as exc:  # noqa: BLE001  the attach stands; the card waits for a person's Test as before
        return {"test_left": f"{type(exc).__name__}: {str(exc)[:160]}"}


def captions(st: dict, dry: bool = False, now: float | None = None, log=print) -> dict:
    """cap1128: judge each caption-blocked job once (caption_fix.fix); attach clean / cleaned videos as needs_review."""
    import caption_fix as CF
    import reel_workspace as RW
    t0 = time.time()
    done = st.setdefault("captions", {})
    res = {"attached": [], "left": [], "would": []}
    try:
        rows = caption_blocked(now)
    except sqlite3.Error as exc:
        return {**res, "error": f"bridge read: {exc}"}
    judged = wipes = 0
    for o in rows:
        prev = done.get(o["job"])
        if prev:
            if prev.get("state") == "wiping" and not dry:   # a run was killed during the wipe: never repeated
                done[o["job"]] = {**prev, "state": "left", "why": "the caption wipe did not finish (run stopped)"}
            continue
        if judged >= CAPTION_PER_RUN:
            break
        o = {k: v for k, v in o.items() if k != "spoken"} | {"spoken_words": len(str(o.get("spoken") or "").split())}
        row = next(r for r in rows if r["job"] == o["job"])
        card = RW.get_card(o["ec"])
        why = None
        if not row.get("url") and not row.get("local"):
            why = "no finished video for this job"
        elif not row.get("local"):
            why = "the finished video is not on this server"
        elif not card:
            why = "no card"
        elif not row.get("spoken"):
            why = "no spoken words recorded for this job"
        v = None
        if not why:
            want = o["rv"] if o["rv"].startswith(o["ec"] + "-") else f"{o['ec']}-{o['rv']}"
            v = next((x for x in card.get("variants") or [] if x.get("id") in (o["rv"], want)), None)
            if not v:
                why = "no matching variant on the card"
            elif v.get("output"):
                why = "the card already has an output"
            else:
                why = _engine_problem(o["job"], o["ec"], v["id"])
        if why:   # nothing to judge (yet): looked at again next run, never more than one log line
            res["left"].append({**o, "why": why})
            continue
        judged += 1
        can_wipe = not dry and wipes < 1 and time.time() - t0 < WIPE_START_BY_S
        key = "capfix-" + o["job"]
        if can_wipe:
            done[o["job"]] = {"state": "wiping", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            _save_state(st)   # on disk before the wipe starts: a killed run never repeats it
        try:
            fx = CF.fix(Path(row["local"]), card, row["spoken"].split(), key, wipe=can_wipe)
        except Exception as exc:  # noqa: BLE001
            fx = {"action": "hold", "why": f"{type(exc).__name__}: {str(exc)[:120]}"}
        if fx.get("action") == "would_wipe" or (fx.get("action") == "cleaned" and dry):
            done.pop(o["job"], None)
            if dry:
                res["would"].append({**o, "rv": v["id"], "verdict": fx.get("verdict"), "would": "wipe, read again, attach if clean",
                                     "words": (fx.get("words") or [])[:12]})
            else:   # the one wipe of this run is used: next run
                judged -= 1
            continue
        if fx.get("action") == "hold":
            if not dry:
                done[o["job"]] = {"state": "left", "verdict": fx.get("verdict"), "why": fx.get("why"),
                                  "words": (fx.get("words") or [])[:12], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            res["left"].append({**o, "why": fx.get("why"), "verdict": fx.get("verdict")})
            continue
        if fx.get("action") == "cleaned":
            wipes += 1
        output = row["url"] if fx.get("action") == "keep" and row.get("url") else None
        if dry:
            res["would"].append({**o, "rv": v["id"], "verdict": fx.get("verdict"), "would": "attach " + (output or "local copy")
                                 + " as needs_review", "words": (fx.get("words") or [])[:12]})
            continue
        how = ("cap1128: captions " + str(fx.get("verdict")) + (", wiped off" if fx.get("action") == "cleaned" else ", kept")
               + "; " + CF.WORDS)
        try:
            bad = _video_ok(output) if output is not None else None   # ap1128 Q: a bridge link must be the video file (our own
            if bad:                                                   # stored copy from store_local_media is one by construction)
                raise ValueError(bad)
            if output is None:
                output = RW.store_local_media(str(fx["path"]))
            rev = int((card.get("workspace") or {}).get("revision") or 0)
            RW.attach_output(o["ec"], v["id"], output=output, qa_status="needs_review", expected_revision=rev,
                             actor=f"handoff rescue ({how})"[:300])
            done[o["job"]] = {"state": "attached", "verdict": fx.get("verdict"), "after": fx.get("after"), "output": output,
                              "words": (fx.get("words") or [])[:12], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            res["attached"].append({**o, "rv": v["id"], "output": output, "verdict": fx.get("verdict"), "after": fx.get("after"),
                                    **carry_test(o["ec"], o["job"])})   # fa2-1129 P2
        except Exception as exc:  # noqa: BLE001  tried again next run
            done.pop(o["job"], None)
            res["left"].append({**o, "why": f"{type(exc).__name__}: {str(exc)[:120]}"})
        if not dry:
            _save_state(st)
    return res


def run(dry: bool = False, now: float | None = None, log=print) -> dict:
    import reel_workspace as RW
    try:   # rv1128: placeholder Reel ids (NEW-RV1) -> {EC}-RV{n} first, so the rescue and the Analyst's asks see real names
        import rv_rename as RVR
        renamed = RVR.sweep(dry=dry, log=log)
    except Exception as exc:  # noqa: BLE001  never stops the hand-off rescue
        renamed = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    st = _load()
    cards = {c.get("id"): c for c in RW._read()["cards"]}
    res = {"attached": [], "skipped": [], "rv_rename": renamed}
    try:
        rows = orphans(now) + stuck(now)
    except sqlite3.Error as exc:   # the bridge database is busy / moved: tried again next run
        return {**res, "error": f"bridge read: {exc}"}
    try:   # ap1128 H: + page hand-offs of completed jobs (a failed read never stops the rescue above)
        rows += page_attached(now)
    except Exception as exc:  # noqa: BLE001
        res["page_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
    for o in rows:
        if o["job"] in st["done"] or len(res["attached"]) >= MAX_PER_RUN:
            continue
        if not o.get("url"):
            res["skipped"].append({**o, "why": "no finished video for this job yet"}); continue
        bad = _video_ok(o["url"])   # ap1128 Q: never a job page or other non-video link (not marked done: tried again next run)
        if bad:
            res["skipped"].append({**o, "why": bad}); continue
        bad = _engine_problem(o["job"], o["ec"], o.get("rv") or "")   # ap1128 E: R-ENGINE-WAN
        if bad:
            res["skipped"].append({**o, "why": bad}); continue
        card = cards.get(o["ec"])
        if not card:
            res["skipped"].append({**o, "why": "no card"}); continue
        vs = card.get("variants") or []
        want = ((o["rv"] if o["rv"].startswith(o["ec"] + "-") else f"{o['ec']}-{o['rv']}") if o["rv"]
                else f"{o['ec']}-RV1")   # pfix-1129 A: the bridge sends rv_id "" for an id-less variant
        v = (next((x for x in vs if x.get("id") and x.get("id") in (o["rv"], want)), None)
             or (vs[0] if len(vs) == 1 and vs[0].get("id") else None))
        named = None
        if not v and not o.get("page"):   # rp-1127 stuck + pfix-1129 A orphans: a card whose variant has no id (or none at all)
            named, rv_id = _name_variant(card, want)
            if named is None:
                res["skipped"].append({**o, "why": rv_id}); continue
            v = next(x for x in named if x.get("id") == rv_id)
        if not v:
            res["skipped"].append({**o, "why": "no matching variant"}); continue
        if v.get("output") and not (o.get("page") and v.get("output") == o["page"]):   # ap1128 H: the page itself is replaced
            st["done"][o["job"]] = "card already has an output"; continue
        if dry:
            res["attached"].append({**o, "rv": v["id"], "dry": True, **({"names_variant": True} if named else {}),
                                    **carry_test(o["ec"], o["job"], dry=True)}); continue   # fa2-1129 P2
        how = ("rp-1127: hand-off stuck pending" if o.get("stuck") else
               "ap1128 H: the hand-off attached the job page, not the video" if o.get("page") else "rescue-1113: completed job, no hand-off")
        try:
            if named:
                RW.save_card({"id": o["ec"], "variants": named}, actor=f"handoff rescue ({how}; variant named {v['id']})",
                             expected_revision=int((card.get("workspace") or {}).get("revision") or 0))
                card = RW.get_card(o["ec"]) or card
            rev = int((card.get("workspace") or {}).get("revision") or 0)
            RW.attach_output(o["ec"], v["id"], output=o["url"], qa_status="needs_review", expected_revision=rev,
                             actor=f"handoff rescue ({how})")
            st["done"][o["job"]] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            res["attached"].append({**o, "rv": v["id"], **carry_test(o["ec"], o["job"])})   # fa2-1129 P2: the job's own Test
        except Exception as exc:  # noqa: BLE001  tried again next run (a named variant is found by its id then)
            res["skipped"].append({**o, "why": f"{type(exc).__name__}: {str(exc)[:120]}"})
        cards = {c.get("id"): c for c in RW._read()["cards"]}
    if not dry:
        STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    try:   # cap1128: Reels blocked on captions (after the hand-off rescue, so a slow wipe never holds it up)
        res["captions"] = captions(st, dry=dry, now=now, log=log)
    except Exception as exc:  # noqa: BLE001  never stops the hand-off rescue
        res["captions"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    if not dry:
        STATE.write_text(json.dumps(st, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    print(json.dumps(run(dry="--dry" in sys.argv), indent=1))
