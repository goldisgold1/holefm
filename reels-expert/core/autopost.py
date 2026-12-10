"""Autopost: posting runs by itself (PC Claude 2026-11-06; Vincent approved build b03 and the caption rule in chat).

Every 15 minutes, each finished Reel (RV with an attached output and QA passed) on an active Test that the server's own
post check clears (Analyst pre-publish US fit saved and at or over the bar, not held, never posted) is:
  1. captioned: subtitles of the Reel's own spoken words burned in with the media-features tool (clean style), then
     re-attached as the RV's output (the old output stays in output_history). A Reel with no speech keeps its file.
  2. queued on Zernio with the SOURCE Reel's caption as the post text (other creators' @handles and #tags removed),
     at the next free slot for its account: 6:15 pm and 9:15 pm New York, 2 a day per Test; more Tests on the same
     account use 7:45 pm, 10:45 pm, 5:15 pm, 8:15 pm. ap1129 D4: once the per-account cap (R-POST-CAP) is set, it is the one
     daily limit (4 a day per account, from any of its Tests, on the same slots and spacing).
  pfix-1129 C: queued posts autopost made move to an earlier free slot on their account under the caps in force at run time
     (reslot); next_slot reads R-POST-CAP itself when its caller's config does not carry it.
  pfix-1129 B: the Analyst is asked for the US-fit read and the words check as soon as a Reel file is attached (once per file).
  fix1201 (owner Dec 1): a failed send gets ONE automatic retry under a new request_id (autopost-<rv>-r2 ...), "queued" is logged only
     when enqueue wrote a new row, and a Test's slot-plan lane holds a future slot only while that Test has a cleared Reel ready.
It never writes a caption of its own: no source caption = the Reel waits, with the reason in state/autopost.json.
R-POST-GATE (Vincent 2026-11-07 "Yes, fix all"): only the Analyst's own pre-publish read of the finished Reel counts (70+), a
transcript drift under 0.90 blocks until the Analyst clears it, every run holds queued / scheduled posts that fail the rule
(reel_post.post_gate_sweep: Zernio delete + cancelled row, re-send needs "resend-approved") and wakes the Analyst through
state/wake_oneoff.json (one item per Reel and output; closed by itself when the rule is met or the Reel changes).
rp-1127 (Vincent 2026-11-27 "Yes, fix all"): when Instagram refuses the caption fetch (HTTP 400), the post text falls back to
what we stored about the SOURCE Reel, never our own words: the card's source caption field, then the sourcing scrape's caption,
then the source Reel's own spoken words (state/prepub_transcript.json sources); cached like a fetched caption. Nothing stored =
the Reel keeps waiting. A waiting Reel keeps its FIRST waiting_at (the doctor reads its age from it).
Off switch: state/autopost_config.json {"on": false}.   Run: python -m core.autopost [--dry]
"""
import difflib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
STATE = ROOT / "state"
CFG = STATE / "autopost_config.json"
LOG = STATE / "autopost.json"
CAPS = STATE / "source_captions.json"
SOURCING = STATE / "sourcing.json"          # rp-1127 fallback: the sourcing scrape (reels.<code>.caption)
PREPUB = STATE / "prepub_transcript.json"  # rp-1127 fallback: the source Reel's spoken words (sources."ig:<code>|...")
# Owner decision (Vincent, 2026-11-27 "Spoken words"): when the source posted no caption, post the source's spoken words as the caption, never a blank one.
OUT = ROOT / "outputs" / "captioned"
MF = Path("/opt/media-features")
ASR_LOCK = Path("/home/reels/.dot-bridge/asr.lock")
RUN_LOCK = STATE / ".autopost.lock"
NY = ZoneInfo("America/New_York")
WORDS = ("Vincent 2026-11-06 (PC Claude chat): posting runs by itself; captions = subtitles of the Reel's own words, "
         "clean style; post text = the source Reel's caption; 2 a day")
DEFAULT = {"on": True, "slots_et": ["09:30", "12:00", "14:30", "17:15", "19:45", "22:15"], "per_test_per_day": 2,
           "min_gap_min": 120, "caption_per_run": 3, "lead_min": 30, "days_ahead": 6, "preset": "clean", "position": 0.68,
           "stages": ["stage_a", "usr_repair", "stage_b", "c2", "production", "production_usr_repair"]}
LIVE_POST = ("queued", "scheduled", "sent", "published")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save(p: Path, data) -> None:
    fd, tmp = tempfile.mkstemp(prefix=f".{p.name}.", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def cfg() -> dict:
    return {**DEFAULT, **_load(CFG, {})}


# ---------------------------------------------------------------- ap1128 M: one named reason per hold (Task 5.3)
# Ordered: the first step that has to happen for the Reel to post names the hold. The full why stays in "why".
REASONS = (
    ("posting held: subtitles wait", "posting held (subtitles wait)"),   # wrapup-1202 C-PO12: an outside hold, named first
    ("rejected in Review", "Review reject"),
    ("held: COO review", "Review send-back: waits for the Producer's redo"),
    ("garbled", "burned-in captions"),   # its text ends "Review: Fix or Reject"
    ("Review:", "Review: waits for Approve"),
    ("no server job made this file", "no server job made this file"),
    ("media tool", "media tool BOTH file missing"),
    ("media gate", "media tool BOTH file missing"),
    ("R-SOURCE-VIDEO", "source video rule"),
    ("QA is", "QA"),
    ("no Analyst pre-publish read", "Analyst read"),
    ("Analyst pre-publish read of this Reel missing", "Analyst read"),
    ("Analyst pre-publish US fit", "Analyst US fit under the bar"),
    ("R-POST-GATE: Analyst pre-publish read of this Reel", "Analyst US fit under the bar"),
    ("from the code read of this file", "US fit under the bar (code read)"),   # usfit-first-1201: no Analyst re-read
    ("transcript", "transcript check"),
    ("1080p", "1080p master"),
    ("video link expired", "video file"),
    ("video file is missing", "video file"),
    ("model check", "model check"),
    ("automatic retry", "send failed after its automatic retry"),   # fix1201: retry_spent's hold text (before "account")
    ("account", "account setup"),
    ("caption", "post text (source caption)"),
    ("source Reel link", "post text (source caption)"),
    ("no free slot", "no free slot"),
)
ANALYST_REASONS = ("Analyst read", "Analyst US fit under the bar", "transcript check")
CAPTION_HOLDS = ("post text (source caption)", "burned-in captions",   # fix1201: a Reel held here last run backs no slot hold
                 "posting held (subtitles wait)")                         # wrapup-1202 C-PO12
ENCODE_HOLD_PREFIX = "posting held: subtitles wait"


def launch_hold() -> str:
    """safetyfix-1203: R-LAUNCH-HOLD (state/production_autorelease.json on=false AND batch_mode=false).
    '' = not held; else why it waits. Single home shared by encode_hold() and run()."""
    try:
        import wake_dispatch as _WDL
        d = json.loads(Path(_WDL.AUTORELEASE).read_text(encoding="utf-8"))
        if isinstance(d, dict) and not d.get("on") and not d.get("batch_mode"):
            return "production held until launch (R-LAUNCH-HOLD): nothing is posted on an unfinished machine"
    except Exception:  # noqa: BLE001
        pass
    return ""


def encode_hold() -> str:
    """wrapup-1202 C-PO12 (load build Dec 2: the subtitle burn costs ~8 min CPU a Reel while nothing can be sent). '' = burn now;
    else why it waits: Zernio refuses for payment (core/reel_post.zernio_refuses, the hourly Zernio read, R-ZERNIO-PAY) or production
    is held until launch (R-LAUNCH-HOLD: state/production_autorelease.json on false AND batch_mode false, the file
    core/wake_dispatch.AUTORELEASE names). A hold that cannot be read is not a hold HERE: the burn runs as before (CPU only; posting
    keeps its own holds). Read once per run by run(); caption() sees it in the run's config copy (c["encode_hold"])."""
    try:
        import reel_post as _RPZ
        why = _RPZ.zernio_refuses()
        if why:
            return why
    except Exception:  # noqa: BLE001
        pass
    return launch_hold()
ONE_REEL_PASS = STATE / "one_reel_pass.json"   # audit1-1202: the R-LAUNCH-HOLD one-Reel exception (rules 2026.12.02-24)
ONE_REEL_LIFTS = "production held until launch (R-LAUNCH-HOLD)"   # the only hold the pass lifts (encode_hold's launch text)


def one_reel_pass(rv_id, now=None, path=None) -> bool:
    """audit1-1202 (rules 2026.12.02-24; Vincent Dec 2: "Yes, run one Reel"): True only for the ONE RV state/one_reel_pass.json
    names ({"rv_id", "expires"}), before its expiry. caption() then lifts the launch hold for that RV alone; the Zernio payment
    hold and every other posting check stay. Absent, unreadable, another RV, no or past expiry = no pass."""
    try:
        d = json.loads(Path(path or ONE_REEL_PASS).read_text(encoding="utf-8"))
        exp = datetime.fromisoformat(str(d["expires"]).replace("Z", "+00:00"))
        return bool(rv_id) and str(d.get("rv_id") or "") == str(rv_id) and (now or datetime.now(timezone.utc)) < exp
    except Exception:  # noqa: BLE001
        return False


ANALYST_SERVICE_H = 12   # TARGET (plan Task 5.3): past this the doctor may alarm on an Analyst wait
WAKE_ITEMS = STATE / "wake_items.json"   # read only (core/wake_dispatch owns it)
RULES = STATE / "rules_of_record.json"   # read only (core/rules_of_record owns it)
POST_CAP_RULE = "R-POST-CAP"


def hold_reason(why) -> str:
    w = str(why or "")
    for needle, name in REASONS:
        if needle in w:
            return name
    return "other"


def _age_h(since, now: datetime | None = None):
    try:
        t = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    return round(((now or _now()) - t).total_seconds() / 3600, 1)


def post_cap():
    """ap1128 M (D4): Reels per Instagram account per New York day. None (no cap, today's behaviour) until R-POST-CAP is LIVE
    in the rule table (a pending proposal is not); then its numeric value."""
    t = _load(RULES, {})
    r = next((x for x in (t.get("rules") or []) if isinstance(x, dict) and x.get("id") == POST_CAP_RULE), None) if isinstance(t, dict) else None
    v = (r or {}).get("value")
    if not (isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0):
        return None   # R-POST-CAP not live: no cap (as before)
    # picker-1202 (Vincent Dec 2, "B: 6 normal + 12 trials for the whole account"): the rule being LIVE puts the cap in force;
    # the NUMBER comes from its one home, core/steer.LIMITS (the rule's value only describes it)
    import steer as _ST
    return int(_ST.LIMITS["prod_reels_per_account_day"])


# ---------------------------------------------------------------- ap1128 M: Review by scope (Task 5.2, D6)
def _review_mode(profile_id) -> tuple[str, str]:
    """(mode, model) from core/autopilot_scope (call only). No model on record, or a scope that cannot be read = manual."""
    try:
        import cluster_bank as CB
        import autopilot_scope as SC
        model = CB.model_of_account(profile_id)
        return (SC.mode_for(model, "review") if model else "manual"), (model or "no model")
    except Exception:  # noqa: BLE001
        return "unreadable", "?"


def _is_remake(ec_id: str, rv_id: str, resend: str) -> bool:
    """D6: a Review send-back redo, or a Reel whose EC has an approved remake of this version (core/remake_ok)."""
    if "redo" in str(resend or ""):
        return True
    try:
        import remake_ok as RO
        e = (RO.entries() or {}).get(ec_id) or {}
    except Exception:  # noqa: BLE001
        return False
    return e.get("state") in ("approved", "fix") and str(e.get("rv_id") or rv_id) == rv_id


def review_gate(ec_id: str, v: dict, profile_id, resend: str = "") -> str | None:
    """None = may post. auto (default, today): only remakes wait for a person's Approve of this file (D6). manual / shadow /
    unreadable: every Reel waits for it. An Approve for publish (R-REMAKE-OK, a named person) counts as that Approve.
    Never rejects, never sends back: those stay a person's."""
    import reel_post as RP
    out = str(v.get("output") or "")
    approved = RP.review_ok(v["id"], out) or RP.publish_as_is(v["id"], out)
    if approved:
        return None
    mode, model = _review_mode(profile_id)
    if mode == "unreadable":
        return "Review: the review scope could not be read, so it waits for a person's Approve of this file"
    if mode != "auto":
        return f"Review: waits for a person's Approve of this file (review set to {mode} for {model})"
    if _is_remake(ec_id, v["id"], resend):
        return "Review: a remake waits for a person's Approve of this file (D6)"
    return None


def machine_gate(v: dict) -> str | None:
    """REVIEWER Nov 29 (owner: the machine passes and rejects on its own). None = may post. Reel switch "machine_qa" off: None
    (today's gates only). On: a person's Approve of this file, an Approve for publish, or the machine reviewer's pass of THIS file
    (not a new pass while the reviewer is paused); anything else does not post, with the reason in plain words. Unreadable = no post."""
    import reel_post as RP
    out = str(v.get("output") or "")
    try:   # v1-reviewer-qa 1207: switches.inspector_live in state/upstream.json gates posting on HoleBot Reel Inspector
        import reel_inspector as RI
        if RI.inspector_live():
            if RP.review_ok(v["id"], out) or RP.publish_as_is(v["id"], out) or RI.inspector_ok(v["id"]):
                return None
            return RI.inspector_held_reason(v["id"])
    except Exception:  # noqa: BLE001
        return "Reel Inspector could not be read: this Reel does not post"
    try:
        import machine_review as MR
        if not MR.switch_on("reel"):
            return None
    except Exception:  # noqa: BLE001
        return None   # the module missing = the switch cannot be on
    out = str(v.get("output") or "")
    try:
        if RP.review_ok(v["id"], out) or RP.publish_as_is(v["id"], out) or MR.machine_ok("reel", v["id"], out):
            return None
        return MR.held_reason("reel", v["id"], out)
    except Exception:  # noqa: BLE001
        return "Machine reviewer could not be read: this Reel does not post"


# ---------------------------------------------------------------- fix1201: one automatic retry per failed send (was ap1128 M Task 5.3)
# MEASURED Dec 1: C2-PROD-20261027-EC38-RV1 failed at Zernio (HTTP 403, empty answer) at 00:15 CET and was never sent again: it held
# a Review release, so the old retry path (only row failed, no release) was skipped and autopost reused its old request_id;
# reel_post.enqueue replayed the failed row and autopost logged "queued" in 16 runs with no row written. Now the NEWEST post row
# decides, for every Reel: a "failed" row where Zernio holds no post gets ONE automatic retry under a NEW request_id
# (autopost-<rv>-r2, then -r3 ... the first one in no post row; v243: a failed send is final for its request_id only), and the new
# row carries retry_of = the failed request_id. A failed automatic retry is not retried again: it waits for a person with a named
# reason (a steady refusal would otherwise send once a slot for ever). Never after unknown / queued / uploading / scheduled / sent /
# published / cancelled. reel_post.check() is unchanged and still decides (never twice, one file once, cancelled needs a release).
AUTO_RETRY_ID = re.compile(r"^(autopost-.+)-(?:r|retry)\d+$")   # this rule's ids (ap1128 M's "-retry1" included)
RETRY_N_MAX = 99   # TARGET: bound on the free-id search (-r2 .. -r99)


def _zernio_holds_no_post(p: dict) -> bool:
    """A failed row Zernio holds no post for: it never reached Zernio (no post id, no 2xx answer), or confirm_published read it back
    as failed on the platform. Anything that may be live (a post id never read back, a 2xx answer) is False."""
    http = p.get("http")
    never_reached = not p.get("zernio_post_id") and not (isinstance(http, int) and 200 <= http < 300)
    read_back_failed = bool(p.get("zernio_post_id") and p.get("confirm_checked_at") and p.get("platform_status") == "failed")
    return never_reached or read_back_failed


def is_auto_retry(p: dict) -> bool:
    """fix1201: a row this rule queued: its retry_of marker, or (marker missing) an id autopost-<this rv>-r<n> / -retry<n>. The Reel's
    own first id autopost-<rv> never counts, whatever its RV id ends with."""
    if p.get("retry_of"):
        return True
    rid, own = str(p.get("request_id") or ""), f"autopost-{p.get('rv_id')}"
    m = AUTO_RETRY_ID.match(rid)
    return bool(m) and rid != own[:120] and own.startswith(m.group(1))


def retry_spent(rows: list[dict]) -> str | None:
    """fix1201: the request_id of this Reel's newest row when it is a FAILED automatic retry Zernio holds no post for (it waits for
    a person), else None."""
    p = rows[-1] if rows else {}
    return str(p.get("request_id") or "") if p.get("status") == "failed" and is_auto_retry(p) and _zernio_holds_no_post(p) else None


def retry_request(rows: list[dict], rv_id: str, used_ids=()) -> tuple[str, str] | None:
    """(new request_id, failed request_id) when this Reel's NEWEST post row (file order = enqueue order) failed where Zernio holds no
    post for it and is not itself an automatic retry. None when the newest row is anything but "failed", when it is a failed
    automatic retry, or when ANY failed row of this Reel may be live (check() does not count failed rows as live). The new id is the
    first free autopost-<rv>-r<n> (n from 2), never one in the posts file (used_ids) or in these rows; at most 120 characters."""
    if not rows:
        return None
    p = rows[-1]
    if p.get("status") != "failed" or is_auto_retry(p):
        return None
    if any(r.get("status") == "failed" and not _zernio_holds_no_post(r) for r in rows):
        return None
    taken = {str(x) for x in used_ids or ()} | {str(r.get("request_id") or "") for r in rows}
    base = f"autopost-{rv_id}"
    for n in range(2, RETRY_N_MAX + 1):
        tail = f"-r{n}"
        rid = base[:120 - len(tail)] + tail
        if rid not in taken:
            return rid, str(p.get("request_id") or "")
    return None


# ---------------------------------------------------------------- candidates
def candidates(c: dict) -> tuple[list[dict], list[dict]]:
    import reel_workspace as RW
    import reel_post as RP
    import state as S
    try:
        import job_exclusions as JX
        held = JX.held_tests()
    except Exception:
        held = {}
    ready, waiting = [], []
    rows_of: dict = {}
    _all = RP._read()["posts"]
    for p in _all:
        if p.get("kind") != "bonus":
            rows_of.setdefault((p.get("ec_id"), p.get("rv_id")), []).append(p)
    sent = set(rows_of)
    used_ids = {str(p.get("request_id") or "") for p in _all}   # fix1201: a retry never reuses a request_id (enqueue would replay it)
    try:   # 2026-11-07 COO Reels Review (R-AUTOPOST send-back hold from the Mon Nov 9 window; empty before): core/review_queue.py
        import review_queue as RQ
        rq_held, rq_resend = RQ.autopost_view()
    except Exception:  # noqa: BLE001  the review queue never stops posting
        rq_held, rq_resend = {}, {}
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        tids = sorted({t.get("test_id") for t in work.get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")})
        if len(tids) != 1:
            continue
        tid = tids[0]
        camp = S.get_campaign(tid) or {}
        stage = camp.get("ofm_stage") or camp.get("stage")
        if camp.get("archived") or stage not in c["stages"] or str(tid).lower() in held:
            continue
        for v in card.get("variants") or []:
            if not v.get("output") or v.get("published_url"):
                continue
            if (v.get("qa_status") != "passed" and not (v.get("qa_status") == "needs_review" and RP.look_ok(v["id"], v["output"]))
                    and not RP.bank_reel(v["id"], v["output"], work)):   # bankqual-1110: a proven bank Reel needs no QA look
                continue   # approvefix-1110: a person's Approve in Review is the look "needs_review" asks for
            row = {"ec_id": card["id"], "rv_id": v["id"], "test_id": tid, "stage": stage, "output": v["output"],
                   "source_url": work.get("source_url") or card.get("source_url"),
                   "finished_at": v.get("completed_at")}   # ap1128 Q: when this output was attached (the wait clock's evidence)
            if v["id"] in rq_held:   # COO review send-back: held until the Producer's redo lands or Elle approves it
                if str(rq_held[v["id"]]).startswith("rejected in Review"):   # ap1128 Task 0.4: a permanent reject is not a hold
                    continue
                waiting.append({**row, "why": rq_held[v["id"]]})
                continue
            if (card["id"], v["id"]) in sent:   # never-sent Reels, the one automatic retry of a failed send, or a Review release
                _rows = rows_of.get((card["id"], v["id"])) or []
                rt = retry_request(_rows, v["id"], used_ids)   # fix1201: newest row failed, Zernio holds no post -> a NEW request_id
                if rt:
                    row["request_id"], row["retry_of"] = rt
                    used_ids.add(rt[0])   # two cards with one generic RV id never get the same new id in one run
                elif _rows[-1].get("status") == "failed":   # fix1201: a failed newest row is sent again ONLY under retry_request's id
                    _spent = retry_spent(_rows)
                    if _spent:   # one automatic retry per failure: the retry failed too, so a person decides (never silent)
                        waiting.append({**row, "why": f"the automatic retry {_spent} failed too and Zernio holds no post for it:"
                                                      " a person decides whether to send it again"})
                    continue
                elif v["id"] not in rq_resend:   # a cancelled / queued / sent / unknown post is the Publisher's call
                    continue
            if v["id"] in rq_resend:   # a review hold was lifted (redo landed / approved): check() still refuses a second live post
                row["resend"] = rq_resend[v["id"]]
            chk = RP.check(card["id"], v["id"], tid, reason=row.get("resend", ""))
            gate = chk.get("post_gate") or {}
            us, bar = gate.get("us_fit"), gate.get("us_fit_bar", RP.US_FIT_BAR)
            if not chk.get("ok"):
                if not any("already sent" in b or "already published" in b for b in chk.get("blockers") or []):
                    waiting.append({**row, "why": "; ".join(chk.get("blockers") or [])[:300]})
                continue
            if RP.US_FIT_GATE and not gate.get("us_fit_waived") and (us is None or us < bar or gate.get("us_fit_kind") != "reel"):   # R-POST-GATE: respects RP.US_FIT_GATE (Vincent Dec 3)
                waiting.append({**row, "why": f"R-POST-GATE: Analyst pre-publish read of this Reel "
                                              f"{'missing' if gate.get('us_fit_kind') != 'reel' else us} (bar {bar})"})
                continue
            if (gate.get("transcript") or {}).get("verdict") == "not_checked":   # 2026-11-07: never a silent pass when automatic
                waiting.append({**row, "why": "transcript vs source not checked yet for this file (core/prepub_transcript, every 10 min)"})
                continue
            rg = review_gate(card["id"], v, chk.get("profile_id"), row.get("resend", ""))   # ap1128 M Task 5.2 + D6
            if rg:
                waiting.append({**row, "why": rg})
                continue
            mg = machine_gate(v)   # REVIEWER Nov 29: switch on = nothing posts unless a person approved it or the machine passed it
            if mg:
                waiting.append({**row, "why": mg})
                continue
            ready.append({**row, "profile_id": chk.get("profile_id"), "us_fit": us})
    return ready, waiting


# ---------------------------------------------------------------- captions (burned subtitles)
def _speech_words(words_json: Path) -> int:
    d = _load(words_json, {})
    segs = d.get("segments") if isinstance(d, dict) else d
    n = 0
    for s in segs or []:
        n += len(s.get("words") or []) if isinstance(s, dict) else 0
    if not n and isinstance(d, dict):
        n = len(d.get("words") or [])
    return n


_LOCAL = "/api/reel-workspace/media/"


def _sub_state(v: dict, output: str, rec: dict) -> tuple:
    """[p33, Vincent 2026-11-10: "some review video get double subtitles"] (render, already_subtitled).
    The render = the last output in this RV's history that is not a local copy (a new render arrives as a link; an upscale,
    a re-encode or the subtitled copy itself is a local file made FROM it). Subtitles are burned once per render: a local
    file that appeared after the subtitled one, for the same render, is a copy of it. Files that were the output BEFORE
    the first subtitled file stay clean (going back to one of them is subtitled again)."""
    chain = [str(e.get("output") or "") for e in (v.get("output_history") or []) if isinstance(e, dict)] + [str(output or "")]

    def render_at(i):
        for j in range(i, -1, -1):
            if chain[j] and not chain[j].startswith(_LOCAL):
                return chain[j]
        return chain[0]
    done = [x for x in (rec.get("subtitled_files") or []) if x]
    if not rec.get("subtitled_render") and rec.get("captioned_output") in chain:   # records from before this rule
        i = chain.index(rec["captioned_output"])
        rec["subtitled_render"] = render_at(i)
        done = [x for x in chain[i:] if x.startswith(_LOCAL)]
        rec["subtitled_files"] = done[-20:]
    rd = render_at(len(chain) - 1)
    if output in done:
        return rd, True
    if not rec.get("subtitled_render") or rec["subtitled_render"] != rd or not str(output).startswith(_LOCAL):
        return rd, False
    first = min((chain.index(x) for x in done if x in chain), default=None)
    if first is None or output in chain[:first]:
        return rd, False
    return rd, True


# ---------------------------------------------------------------- capqa-1118: captions the render already carries
_NORM = re.compile(r"[^a-z0-9]")


def caption_verdict(ocr_words: list, spoken: list) -> tuple:
    """('none' | 'clean' | 'garbled', share). Burned-in words read on the render vs her spoken words. Fewer than 3 caption-like
    words (a price sign, a logo) = none. 60%+ of them are her words = clean (keep them, no second layer); less = garbled (hold)."""
    said = {_NORM.sub("", str(w).lower()) for w in spoken} - {""}
    seen = [n for n in (_NORM.sub("", str(w).lower()) for w in ocr_words) if len(n) >= 3]
    if len(seen) < 3:
        return "none", 0.0
    share = sum(1 for n in seen if n in said) / len(seen)
    return ("clean" if share >= 0.6 else "garbled"), round(share, 2)


def _spoken(words_json: Path) -> list:
    d = _load(words_json, {})
    segs = d.get("segments") if isinstance(d, dict) else d
    out = []
    for s in segs or []:
        for w in (s.get("words") or []) if isinstance(s, dict) else []:
            out.append(w.get("word") if isinstance(w, dict) else w)
    if not out and isinstance(d, dict):
        out = [w.get("word") if isinstance(w, dict) else w for w in d.get("words") or []]
    return [str(w) for w in out if w]


def _render_caption_text(src: Path, words_json: Path, card: dict) -> tuple:
    """(verdict, words) for the burned-in text inside the SOURCE's caption bands (where a render copies them). A source with
    no captions in its pack, or a read that fails, = 'none' (subtitles are burned as before). cap1128: the read lives in
    caption_fix.read (one home for posting and the blocked-job rescue)."""
    import caption_fix as CF
    return CF.read(src, card, _spoken(words_json))


def _burn(src, stem: Path, c: dict, transcript_in: Path | None = None, no_burn: bool = False):
    """Her spoken words burned in as subtitles on `src` -> stem.mp4 + stem.words.json. None = done, else 'busy' / 'error: ...'."""
    lk = open(ASR_LOCK, "a+") if ASR_LOCK.parent.exists() else None
    try:
        if lk:
            try:
                fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return "busy"
        opts = {"input": str(src), "out": str(stem) + ".mp4", "preset": c["preset"], "language": "en",
                "position": c["position"], "srt": True, "transcript_out": str(stem) + ".words.json"}
        if transcript_in is not None:
            opts["transcript_in"] = str(transcript_in)
        if no_burn:
            opts["no_burn"] = True
        env = {**os.environ, "MF_MODEL_DIR": str(MF / "models"), "MF_THREADS": "2"}
        r = subprocess.run([str(ROOT / ".venv" / "bin" / "python"), str(MF / "media_features.py"), "subtitles", "--json",
                            json.dumps(opts)], capture_output=True, text=True, timeout=900, cwd=str(MF), env=env)
        try:
            res = json.loads((r.stdout or "").strip().splitlines()[-1])
        except (ValueError, IndexError):
            res = {"ok": False, "error": (r.stderr or r.stdout or "")[-300:]}
        if not res.get("ok"):
            return "error: subtitles " + str(res.get("error"))[:200]
        return None
    finally:
        if lk:
            lk.close()


_TX_OK_RX = re.compile(r"\s*transcript-ok\b(?!\s*(?:not|n't|no)\b)", re.I)
_SRC_CODE_RX = re.compile(r"instagram\.com/(?:[\w.]+/)?(?:reels?|p)/([\w-]+)")
ALIGN_MATCH_MIN = 0.90


def _clean_spoken_text(raw) -> str:
    txt = re.sub(r"\s+", " ", str(raw or "")).strip()
    return re.sub(r"^\s*[-–—]\s+", "", txt).strip()


def _tx_norm_words(text: str) -> list[str]:
    t = str(text or "").lower().replace("’", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    return [w.strip("'") for w in t.split() if w.strip("'")]


def _transcript_matches(verified_text: str, asr_text: str) -> bool:
    s, r = _tx_norm_words(verified_text), _tx_norm_words(asr_text)
    if not s or not r:
        return not s and not r
    sm = difflib.SequenceMatcher(None, s, r, autojunk=False)
    sim = sm.ratio()
    fs = sum(b.size for b in sm.get_matching_blocks()) / len(r)
    return max(sim, fs) >= ALIGN_MATCH_MIN


def _card_source_id(row: dict, card: dict | None) -> str | None:
    card = card or {}
    refs = card.get("source_references") or []
    src = next((r.get("source_reel_id") for r in refs if isinstance(r, dict) and r.get("role") == "primary" and r.get("source_reel_id")), None)
    if not src:
        src = next((r.get("source_reel_id") for r in refs if isinstance(r, dict) and r.get("source_reel_id")), None)
    if src:
        return str(src)
    work = card.get("workspace") or {}
    for url in (card.get("source_url"), work.get("source_url"), (row or {}).get("source_url")):
        m = _SRC_CODE_RX.search(str(url or ""))
        if m:
            return "ig:" + m.group(1)
    return None


def _is_hosted_engine(key: str, rec: dict) -> bool:
    eng = str((rec or {}).get("engine") or "")
    return key.endswith("|hosted") or "whisper-large-v3" in eng or "OpenRouter" in eng


def _verified_transcript(row: dict, card: dict | None) -> dict | None:
    """Verified spoken transcript for this Reel from (1) Analyst GRA-prepub transcript-ok read, (2) hosted prepub check
    of this exact output, (3) stored Analyst source transcript, or (4) hosted source transcript. Ignores noisy local base.en."""
    rv_id = str((row or {}).get("rv_id") or "")
    ec_id = str((row or {}).get("ec_id") or "")
    obs = _load(STATE / "reel_observations.json", {}) or {}
    recs = obs.get("records") or {}
    rec_iter = recs.values() if isinstance(recs, dict) else recs
    best = None
    for r in rec_iter:
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id") or "")
        if rid.startswith("GRA-prepubcode") or (r.get("analyzed_by") or {}).get("bot") == "code":
            continue
        u = r.get("prepub_us_fit") if isinstance(r.get("prepub_us_fit"), dict) else {}
        if u.get("by") == "code":
            continue
        ctx = r.get("context") or {}
        posts = r.get("posts") or []
        if rv_id and ctx.get("rv_id") != rv_id and f"prepub_{rv_id}" not in posts:
            continue
        own = bool(ec_id and rv_id.startswith(ec_id + "-"))
        if ec_id and ctx.get("ec_id") not in (None, "", ec_id) and not own:
            continue
        hook = (r.get("observed") or {}).get("hook")
        hook_val = hook.get("value") if isinstance(hook, dict) else hook
        tx_ok = any(isinstance(t, str) and _TX_OK_RX.match(t)
                    for t in (r.get("what_happened"), u.get("note"), hook_val))
        if not tx_ok:
            continue
        segs = []
        for s in r.get("transcript") or []:
            txt = _clean_spoken_text(s.get("text") if isinstance(s, dict) else s)
            if not txt:
                continue
            st = float(s.get("start") or 0) if isinstance(s, dict) else 0.0
            en = float(s.get("end") or 0) if isinstance(s, dict) else 0.0
            segs.append({"start": st, "end": en, "text": txt})
        if not segs:
            continue
        at = str(r.get("analyzed_at") or u.get("at") or "")
        if best is None or at > best[0]:
            best = (at, {"source": "analyst_prepub", "text": " ".join(s["text"] for s in segs), "segments": segs})
    if best is not None:
        return best[1]

    pt = _load(STATE / "prepub_transcript.json", {}) or {}
    out_rec = (pt.get("by_output") or {}).get((row or {}).get("output")) or {}
    if isinstance(out_rec, dict) and out_rec.get("verdict") == "match" and _is_hosted_engine("", out_rec):
        txt = _clean_spoken_text(out_rec.get("rv_text"))
        if txt:
            return {"source": "prepub_hosted_rv", "text": txt, "segments": None}

    source_id = _card_source_id(row, card)
    if not source_id:
        return None
    code = source_id.split(":", 1)[-1]
    svf = (_load(STATE / "source_video_fit.json", {}) or {}).get("records") or {}
    svf_r = svf.get(code) if isinstance(svf, dict) else None
    for x in ((svf_r or {}).get("transcript") or []), ((recs.get("GRA-" + code) if isinstance(recs, dict) else {}) or {}).get("transcript") or []:
        if x:
            txt = _clean_spoken_text(" ".join(str(s.get("text") if isinstance(s, dict) else s) for s in x))
            if txt:
                return {"source": "stored_source", "text": txt, "segments": None}

    for k, v in (pt.get("sources") or {}).items():
        if str(k).startswith(source_id + "|") and isinstance(v, dict) and _is_hosted_engine(str(k), v):
            txt = _clean_spoken_text(v.get("text"))
            if txt:
                return {"source": "hosted_source", "text": txt, "segments": None}
    return None


def _speech_spans(asr_tr: dict | None, fallback_segments: list | None) -> list[tuple[float, float]]:
    raw = []
    if isinstance(asr_tr, dict):
        for s in asr_tr.get("segments") or []:
            if not isinstance(s, dict):
                continue
            wlist = [w for w in (s.get("words") or []) if isinstance(w, dict) and float(w.get("end") or 0) > float(w.get("start") or 0)]
            if wlist:
                for w in wlist:
                    raw.append((float(w["start"]), float(w["end"])))
            elif float(s.get("end") or 0) > float(s.get("start") or 0):
                raw.append((float(s["start"]), float(s["end"])))
    if not raw and fallback_segments:
        for s in fallback_segments:
            if isinstance(s, dict) and float(s.get("end") or 0) > float(s.get("start") or 0):
                raw.append((float(s["start"]), float(s["end"])))
    elif raw and fallback_segments:
        max_asr_end = max(en for _st, en in raw)
        for s in fallback_segments:
            if not isinstance(s, dict):
                continue
            fs, fe = float(s.get("start") or 0), float(s.get("end") or 0)
            if fe > max_asr_end + 1.5 and fe > fs:
                st = max(fs, max_asr_end + 0.3)
                if fe > st:
                    raw.append((st, fe))
    if not raw:
        return [(0.0, 3.0)]
    raw.sort()
    merged = [raw[0]]
    for st, en in raw[1:]:
        ps, pe = merged[-1]
        if st - pe <= 0.6:
            merged[-1] = (ps, max(pe, en))
        else:
            merged.append((st, en))
    return merged


def _align_transcript(verified_text: str, verified_segments: list | None, asr_tr: dict | None) -> dict:
    """Map verified spoken words onto the ASR-detected active speech spans (or Analyst segment spans) for crisp ASS timing."""
    spans = _speech_spans(asr_tr, verified_segments)
    toks = [t for t in str(verified_text or "").split() if t]
    if not toks:
        return {"language": (asr_tr or {}).get("language") or "en", "segments": []}
    durs = [max(e - s, 0.05) for s, e in spans]
    total_d = sum(durs)
    weights = [max(len(_NORM.sub("", t)), 2) for t in toks]
    total_w = sum(weights)

    def _span_at(u: float) -> tuple[int, float]:
        acc = 0.0
        for idx, (s, e) in enumerate(spans):
            d = durs[idx]
            if u <= acc + d or idx == len(spans) - 1:
                frac = max(0.0, min(1.0, (u - acc) / d))
                return idx, s + frac * (e - s)
            acc += d
        return len(spans) - 1, spans[-1][1]

    words_out = []
    cum = 0.0
    for tok, w in zip(toks, weights):
        u0 = (cum / total_w) * total_d
        cum += w
        u1 = (cum / total_w) * total_d
        idx0, t0 = _span_at(u0)
        idx1, t1 = _span_at(u1)
        if idx0 != idx1:
            mid_idx, _ = _span_at((u0 + u1) / 2.0)
            if mid_idx == idx1:
                t0 = spans[idx1][0]
            else:
                t1 = spans[idx0][1]
        st = round(t0, 3)
        en = round(max(t1, st + 0.04), 3)
        words_out.append({"word": tok, "start": st, "end": en})
    return {
        "language": (asr_tr or {}).get("language") or "en",
        "segments": [{"start": words_out[0]["start"], "end": words_out[-1]["end"],
                      "text": verified_text, "words": words_out}],
    }


# ---------------------------------------------------------------- checklist-1203: the Reel Worker's CAPTIONS answer
# Vincent, Dec 3 2026: a Higgsfield/Wan render sometimes comes out with burned-in captions despite NO CAPTIONS. The Worker answers
# checklist line CAPTIONS in its render self-check (selfcheck.<EC>.json in its bridge job folder, kind "render", "captions":
# none | usable | garbled); a verdict recorded on the RV (captions_verdict) wins. none = our captions as today; usable = no second
# layer, upscale only; garbled = the free wipe, then ours; the wipe failed = one re-render request inside the paid-render cap, else
# parked. A self-check written before the RV's current render arrived describes an older render and is ignored.
WORKER_CAPTIONS = ("none", "usable", "garbled")
SELFCHECK_DIR = Path(os.environ.get("AP_SELFCHECK_DIR") or "/home/reels/.dot-bridge/work")


def _epoch(ts) -> float | None:
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _render_arrived(v: dict, output: str) -> float | None:
    """When the RV's current render (the newest output that is not a local copy) arrived: the replaced_at of the history entry
    before it. None = the first output (nothing older for a self-check to describe) or not readable."""
    hist = [e for e in (v.get("output_history") or []) if isinstance(e, dict)]
    chain = [str(e.get("output") or "") for e in hist] + [str(output or "")]
    ri = next((i for i in range(len(chain) - 1, -1, -1) if chain[i] and not chain[i].startswith(_LOCAL)), 0)
    return _epoch(hist[ri - 1].get("replaced_at")) if ri >= 1 else None


def worker_captions(ec_id: str, rv_id: str, v: dict, output: str) -> tuple:
    """(verdict or None, where it came from)."""
    rvv = str((v or {}).get("captions_verdict") or "").strip().lower()
    if rvv in WORKER_CAPTIONS:
        return rvv, "rv.captions_verdict"
    tail = str(rv_id or "").rsplit("-", 1)[-1].lower()
    since = _render_arrived(v or {}, output)
    best = None
    for p in SELFCHECK_DIR.glob(f"*/output/selfcheck.{ec_id}.json"):
        job = p.parent.parent.name.lower()
        if re.search(r"-rv\d+(?:-|$)", job) and not re.search(rf"-{re.escape(tail)}(?:-|$)", job):
            continue   # another RV's job folder
        try:
            mt = p.stat().st_mtime
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        cv = str((d or {}).get("captions") or "").strip().lower() if isinstance(d, dict) else ""
        if d.get("kind") != "render" or cv not in WORKER_CAPTIONS or (since is not None and mt < since):
            continue
        if best is None or mt > best[0]:
            best = (mt, cv, str(p))
    return (best[1], best[2]) if best else (None, "")


def _rerender_or_park(row: dict, why: str) -> str:
    """The wipe failed: one re-render request through the normal send-back (its own redo cap) while paid renders are under the
    cap, else parked. Always a 'garbled: ...' hold reason (autopost holds it; never posted)."""
    base = "garbled: the render carries garbled captions (Reel Worker self-check) and the free wipe failed (" + str(why)[:160] + ")"
    try:
        import higgsfield_step as HS
        paid, cap = len(HS.paid_renders(row["ec_id"])), int(HS.render_cap(row["ec_id"]))
    except Exception as exc:  # noqa: BLE001  unknown spend = no new render
        return base + f"; render count not readable ({type(exc).__name__}): parked"
    if paid >= cap:
        return base + f"; paid renders {paid} of {cap}: parked"
    try:
        import review_queue as RQ
        r = RQ.sendback("Finisher", row["rv_id"], row["ec_id"], reasons=["text"],
                        note="The render has garbled burned-in captions and the free caption wipe failed: regenerate without captions"
                             " (checklist line CAPTIONS).")
    except Exception as exc:  # noqa: BLE001
        r = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}"}
    if r.get("ok"):
        return base + f"; re-render requested (paid renders {paid} of {cap})"
    return base + "; re-render not requested (" + str(r.get("error"))[:160] + "): parked"


def _worker_wipe(row: dict, rec: dict, src: Path, card: dict, wfrom: str):
    """garbled: the wiped file (Path) for our captions, or the hold reason (str)."""
    import caption_fix as CF
    key = "capfix-" + row["rv_id"] + "-" + hashlib.sha1(row["output"].encode()).hexdigest()[:10]
    out, why = CF.wipe(src, card, key)
    if out is None:
        hold = _rerender_or_park(row, why)
        rec.update(worker_captions="garbled", worker_captions_from=wfrom, captions_garbled=row["output"],
                   wipe_failed_output=row["output"], wipe_hold=hold[:400], at=_iso())
        return hold
    rec.update(worker_captions="garbled", worker_captions_from=wfrom, captions_wiped_from=row["output"], captions_wiped_file=str(out),
               wipe_failed_output=None, wipe_hold=None, at=_iso())
    return Path(out)


def caption(row: dict, c: dict, log: dict, dry: bool) -> str:
    """'captioned' | 'no_speech' | 'busy' | 'error: ...' (the RV's output is replaced only on 'captioned')."""
    import reel_workspace as RW
    rec = log.setdefault("rvs", {}).setdefault(row["rv_id"], {})
    if rec.get("captioned_output") == row["output"] or rec.get("no_speech_output") == row["output"]:
        return "captioned" if rec.get("captioned_output") == row["output"] else "no_speech"
    if rec.get("wipe_failed_output") == row["output"] and rec.get("wipe_hold"):
        return rec["wipe_hold"]   # cap1128: this output's wipe already failed (held); a new output is judged again
    try:
        _c0 = RW.get_card(row["ec_id"]) or {}
        _v0 = next((x for x in _c0.get("variants") or [] if x.get("id") == row["rv_id"]), {})
        _rd, _had = _sub_state(_v0, row["output"], rec)
    except Exception:  # noqa: BLE001  an unreadable history never blocks posting; it behaves as before
        _rd, _had = None, False
    if _had:   # a copy of the file that already carries the subtitles (upscale, re-encode, resend): never a second layer
        if not dry:
            rec["subtitled_files"] = ([x for x in (rec.get("subtitled_files") or []) if x != row["output"]] + [row["output"]])[-20:]
            rec.update(captioned_output=row["output"], subtitles_kept_from=rec.get("captioned_output"), at=_iso())
        return "captioned"
    eh = c.get("encode_hold")   # wrapup-1202 C-PO12: no caption read and no burn while nothing can be sent; it runs once a send is due
    if eh and str(eh).startswith(ONE_REEL_LIFTS) and one_reel_pass(row.get("rv_id")):   # audit1-1202: the one audit Reel only
        eh = ""
    if eh:
        return f"{ENCODE_HOLD_PREFIX} ({eh[:200]})"
    try:   # checklist-1203: the Reel Worker's CAPTIONS answer for this render
        _wv, _wfrom = worker_captions(row["ec_id"], row["rv_id"], locals().get("_v0") or {}, row["output"])
    except Exception:  # noqa: BLE001  an unreadable self-check behaves as before
        _wv, _wfrom = None, ""
    if _wv == "usable":   # her words already sit in the render, readable, one layer: never a second layer
        if dry:
            return "would keep the render's own captions (Reel Worker: usable)"
        rec.update(captioned_output=row["output"], captions_kept="render (Reel Worker: usable)", worker_captions=_wv,
                   worker_captions_from=_wfrom, at=_iso())
        return "captioned"
    src = RW.media_path(row["output"].rsplit("/", 1)[-1]) if row["output"].startswith("/api/reel-workspace/media/") else None
    if src is None and row["output"].startswith("https://"):
        import reel_post as RP
        link = RP.bridge_link(row["output"]) or {}
        if link.get("local") and Path(str(link["local"])).is_file():
            src = Path(str(link["local"]))
    if src is None:
        return "error: the attached output is not a local file"
    if dry:
        return "would caption"
    OUT.mkdir(parents=True, exist_ok=True)
    stem = OUT / f"{row['rv_id']}-cap-{int(time.time())}"
    card0 = _c0 if isinstance(locals().get("_c0"), dict) else {}
    if _wv == "garbled":   # checklist-1203: wipe first, then our captions on the wiped file (never the render's text + ours)
        wiped = _worker_wipe(row, rec, src, card0, _wfrom)
        if not isinstance(wiped, Path):
            return wiped
        src = wiped
    vt = _verified_transcript(row, card0)
    transcript_in = None
    if vt:
        err = _burn(src, stem, c, no_burn=True)
        if err:
            if "No speech detected" in err and vt["source"] == "analyst_prepub" and vt.get("segments"):
                aligned = _align_transcript(vt["text"], vt["segments"], None)
                aligned_path = Path(str(stem) + ".aligned.words.json")
                aligned_path.write_text(json.dumps(aligned, ensure_ascii=False, indent=1), encoding="utf-8")
                words_json = aligned_path
                transcript_in = aligned_path
                rec["caption_aligned_from"] = vt["source"]
                rec.pop("caption_asr_replaced", None)
            else:
                return err
        else:
            words_json = Path(str(stem) + ".words.json")
            if _speech_words(words_json) == 0:
                if vt["source"] == "analyst_prepub" and vt.get("segments"):
                    aligned = _align_transcript(vt["text"], vt["segments"], None)
                    aligned_path = Path(str(stem) + ".aligned.words.json")
                    aligned_path.write_text(json.dumps(aligned, ensure_ascii=False, indent=1), encoding="utf-8")
                    words_json = aligned_path
                    transcript_in = aligned_path
                    rec["caption_aligned_from"] = vt["source"]
                    rec.pop("caption_asr_replaced", None)
                elif _wv == "garbled":   # nothing to say: the wiped file itself goes on
                    stem = Path(str(src)[:-4]) if str(src).endswith(".mp4") else stem
                else:
                    rec.update(no_speech_output=row["output"], at=_iso())
                    return "no_speech"
            else:
                asr_tr = _load(words_json, {})
                asr_text = " ".join(_spoken(words_json))
                if not _transcript_matches(vt["text"], asr_text):
                    aligned = _align_transcript(vt["text"], vt.get("segments"), asr_tr)
                    aligned_path = Path(str(stem) + ".aligned.words.json")
                    aligned_path.write_text(json.dumps(aligned, ensure_ascii=False, indent=1), encoding="utf-8")
                    words_json = aligned_path
                    transcript_in = aligned_path
                    rec["caption_aligned_from"] = vt["source"]
                    rec["caption_asr_replaced"] = asr_text[:300]
                else:
                    transcript_in = words_json
                    rec.pop("caption_aligned_from", None)
                    rec.pop("caption_asr_replaced", None)
    else:
        err = _burn(src, stem, c)
        if err:
            return err
        if _speech_words(Path(str(stem) + ".words.json")) == 0:
            if _wv == "garbled":   # nothing to say: the wiped file itself goes on
                stem = Path(str(src)[:-4]) if str(src).endswith(".mp4") else stem
            else:
                rec.update(no_speech_output=row["output"], at=_iso())
                return "no_speech"
        words_json = Path(str(stem) + ".words.json")
        rec.pop("caption_aligned_from", None)
        rec.pop("caption_asr_replaced", None)
    verdict, seen = (("none", []) if _wv == "garbled" else _render_caption_text(src, words_json, card0))
    if verdict == "clean":   # capqa-1118: the render already carries her words cleanly; no second subtitle layer
        rec.update(captioned_output=row["output"], captions_kept="render", render_caption_words=seen[:20], at=_iso())
        return "captioned"
    final = str(stem) + ".mp4"
    if verdict == "garbled":   # cap1128 (Vincent 2026-11-28 "Good: keep. Bad: clean it"): wipe them off, keep the Reel
        import caption_fix as CF
        key = "capfix-" + row["rv_id"] + "-" + hashlib.sha1(row["output"].encode()).hexdigest()[:10]
        fx = CF.after_garbled(src, card0, key, lambda p: _render_caption_text(p, words_json, card0))
        if fx["action"] != "cleaned":
            why = ("garbled: the render copied captions that do not match her words (" + " ".join(map(str, seen[:8])) + "); "
                   + fx["why"] + "; Review: Fix or Reject")
            rec.update(captions_garbled=row["output"], garbled_words=seen[:20], wipe_failed_output=row["output"],
                       wipe_hold=why[:400], at=_iso())
            return why
        rec.update(captions_wiped_from=row["output"], captions_wiped_file=str(fx["path"]), garbled_words=seen[:20],
                   wiped_after=fx["after"], wipe_failed_output=None, wipe_hold=None, at=_iso())
        if fx["after"] == "clean":   # what is left reads as her words: no second layer
            final = str(fx["path"])
            rec["captions_kept"] = "render after wipe"
        else:
            stem2 = OUT / f"{row['rv_id']}-cap-{int(time.time())}-wiped"
            err = _burn(fx["path"], stem2, c, transcript_in=transcript_in)
            if err:
                return err
            final = str(stem2) + ".mp4"
    elif transcript_in is not None:
        err = _burn(src, stem, c, transcript_in=transcript_in)
        if err:
            return err
    media = RW.store_local_media(final)
    for _ in range(3):
        card = RW.get_card(row["ec_id"]) or {}
        v = next((x for x in card.get("variants") or [] if x.get("id") == row["rv_id"]), {})
        if v.get("output") != row["output"]:
            return "error: the RV got a new output meanwhile; next run"
        try:
            RW.attach_output(row["ec_id"], row["rv_id"], output=media, qa_status=v.get("qa_status") or "passed",
                             expected_revision=int((card.get("workspace") or {}).get("revision") or 0),
                             actor="autopost captions (" + WORDS[:80] + ")" + (" + caption wipe cap1128" if rec.get("captions_wiped_from") == row["output"] else ""))
            break
        except RW.RevisionConflict:
            time.sleep(1)
    else:
        return "error: the EC kept changing (3 tries)"
    rec.update(captioned_from=row["output"], captioned_output=media, at=_iso())
    rec["subtitled_render"] = _rd or rec.get("subtitled_render")
    rec["subtitled_files"] = ([x for x in (rec.get("subtitled_files") or []) if x != media] + [media])[-20:]
    row["output"] = media
    return "captioned"


# ---------------------------------------------------------------- post text = the source Reel's caption
def _clean_caption(raw) -> str:
    """Other creators' @handles and #tags removed, spaces tidied."""
    text = re.sub(r"(^|\s)[@#][\w.]+", " ", str(raw or ""))
    text = re.sub(r"[ \t]+", " ", text).strip()
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def stored_source_caption(url: str, ec_id: str | None = None) -> tuple[str | None, str]:
    """rp-1127: the source Reel's caption from what we already stored (no Instagram call), best first."""
    code = (re.search(r"/(?:reels?|p)/([\w-]+)", url or "") or [None, None])[1]
    if ec_id:
        try:
            import reel_workspace as RW
            card = RW.get_card(ec_id) or {}
        except Exception:  # noqa: BLE001
            card = {}
        work = card.get("workspace") or {}
        for where, box in (("card", card), ("card workspace", work)):
            for key in ("source_caption", "source_transcript"):
                text = _clean_caption(box.get(key)) if isinstance(box.get(key), str) else ""
                if text:
                    return text, f"{where} {key}"
    if code:
        rec = ((_load(SOURCING, {}) or {}).get("reels") or {}).get(code) or {}
        text = _clean_caption(rec.get("caption"))
        if text:
            return text, "sourcing scrape caption"
        svf = (_load(STATE / "source_video_fit.json", {}) or {}).get("records") or {}
        svf_r = svf.get(code) if isinstance(svf, dict) else None
        obs_r = ((_load(STATE / "reel_observations.json", {}) or {}).get("records") or {}).get("GRA-" + code)
        for src_r, label in ((svf_r, "Analyst source transcript"), (obs_r, "Analyst source observation")):
            tr = (src_r or {}).get("transcript") if isinstance(src_r, dict) else None
            if tr:
                text = _clean_caption(" ".join(str(s.get("text") if isinstance(s, dict) else s) for s in tr))
                if text:
                    return text, label
        sources = (_load(PREPUB, {}) or {}).get("sources") or {}
        for want_hosted in (True, False):
            for key, rec in sources.items():
                if str(key).split("|")[0] == f"ig:{code}" and isinstance(rec, dict) and _is_hosted_engine(str(key), rec) == want_hosted:
                    text = _clean_caption(rec.get("text"))
                    if text:
                        return text, "source Reel's spoken words (prepub transcript)"
    return None, "nothing stored for the source Reel"


def source_caption(url: str | None, log: dict, dry: bool, ec_id: str | None = None) -> tuple[str | None, str]:
    if not url:
        return None, "the EC has no source Reel link"
    caps = _load(CAPS, {})
    hit = caps.get(url)
    if hit and hit.get("text") is not None:
        return hit["text"], "cached"
    if dry:
        fb, where = stored_source_caption(url, ec_id)
        return (fb, f"dry: would fetch first; fallback ready ({where})") if fb else (None, "would fetch the source caption")
    cookies = ROOT / "secrets" / "ig_cookies_burner.txt"
    cmd = [str(ROOT / ".venv" / "bin" / "python"), "-m", "yt_dlp", "-q", "--no-warnings", "--skip-download",
           "--print", "%(description)j"] + (["--cookies", str(cookies)] if "instagram.com" in url and cookies.exists() else []) + [url]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=90, cwd=str(ROOT))
        raw = json.loads((r.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError, subprocess.TimeoutExpired, OSError) as exc:
        err = ((getattr(locals().get("r"), "stderr", "") or "").strip().splitlines() or [type(exc).__name__])[-1][:160]
        fb, where = stored_source_caption(url, ec_id)   # rp-1127: Instagram answers 400; use what we stored about the source
        if not fb:
            return None, "source caption not readable: " + err + f" (fallback: {where})"
        caps[url] = {"text": fb, "via": "fallback: " + where, "fetch_error": err, "at": _iso()}
        _save(CAPS, caps)
        return fb, "fallback: " + where
    text = _clean_caption(raw)
    caps[url] = {"text": text or None, "raw": str(raw or "")[:2200], "at": _iso()}
    _save(CAPS, caps)
    return (text or None), ("fetched" if text else "the source caption is empty after removing other creators' tags")


def _utc(t):
    """ap1128 Q: an ISO time (any offset) as a UTC datetime; None when unreadable or in the future."""
    try:
        d = datetime.fromisoformat(str(t).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    d = (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    return d if d <= _now() else None


def _since(kept, finished) -> tuple[str, str]:
    """ap1128 Q: the wait clock starts at the EARLIER of the first hold already kept and the output's finished time
    (variant completed_at). Neither readable = now. Returns (waiting_at, what it is from)."""
    k, f = _utc(kept) if kept else None, _utc(finished) if finished else None
    if f and (not k or f < k):
        return f.strftime("%Y-%m-%dT%H:%M:%SZ"), "output finished"
    if k:
        return (kept if str(kept).endswith("Z") else k.strftime("%Y-%m-%dT%H:%M:%SZ")), "first held"
    return _iso(), "first held"


def _hold(rec: dict, why: str, finished=None) -> None:
    """rp-1127: a Reel that keeps waiting keeps its FIRST waiting_at (the reason may change).
    ap1128 Q: the clock starts no later than when the output was finished (finished = the variant's completed_at)."""
    kept = rec.get("waiting_at") if rec.get("waiting") else None
    at, src = _since(kept, finished)
    if kept and at == kept and rec.get("waiting_from"):
        src = rec["waiting_from"]
    rec.update(waiting=why, waiting_at=at, waiting_from=src,
               waiting_reason=hold_reason(why))   # ap1128 M: one named reason next to the age


def _finished_times() -> dict:
    """ap1128 Q: rv_id -> completed_at of its current output, from the Reel workspace (read only)."""
    import reel_workspace as RW
    return {v["id"]: v.get("completed_at") for card in RW._read()["cards"] for v in card.get("variants") or []
            if isinstance(v, dict) and v.get("id") and v.get("completed_at")}


def backfill_hold_since(dry: bool = False, finished: dict | None = None) -> dict:
    """ap1128 Q one-off (safe to run again): every Reel waiting on disk gets the evidence-based waiting_at (_since).
    Touches only waiting_at / waiting_from of records that are waiting. Takes the run lock so a posting run never interleaves.
    Run: python -m core.autopost --backfill-hold-since [--dry]"""
    with open(RUN_LOCK, "a+") as rl:
        fcntl.flock(rl, fcntl.LOCK_EX)
        fin = _finished_times() if finished is None else finished
        log = _load(LOG, {"rvs": {}, "runs": []})
        changed = []
        for rv, rec in (log.get("rvs") or {}).items():
            if not isinstance(rec, dict) or not rec.get("waiting"):
                continue
            at, src = _since(rec.get("waiting_at"), fin.get(rv))
            if at != rec.get("waiting_at"):
                changed.append({"rv_id": rv, "was": rec.get("waiting_at"), "now": at, "from": src})
                rec.update(waiting_at=at, waiting_from=src)
        if changed and not dry:
            _save(LOG, log)
    return {"dry": dry, "changed": changed}


# ---------------------------------------------------------------- slots
def _when(s) -> datetime | None:
    """pfix-1129 C: an ISO time (any offset) as an aware datetime, None when unreadable."""
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _held_by_others(profile_id: str, test_id: str, c: dict, posts: list[dict], earliest: datetime) -> dict | None:
    """fix1201 (owner Dec 1): {New York day: slots on this account that `test_id` may not take past its own lane}. A Test holds a
    future slot only while it has a cleared Reel ready for it: its ready Reels not placed yet (c["ready_by_test"], autopost's own post
    check this run) back its open lane slots (the plan's lane minus its live rows that day), earliest day first, never more than the
    room left that day under the account cap or the free slot times that day a hold can keep (past the lead time and the spill, not
    within 20 minutes of a taken time); the rest carry to the next day. A lane with no ready Reel, or a lane not opened yet (no Test),
    holds nothing. Idle and qualification slots ("kept") stay closed as today (only the spill opens them). None = no lanes or no
    readiness passed (qual_flow / qual_autoschedule): today's rule, every lane slot held.
    MEASURED Dec 1: the plan gave all 28 main-account slots of 7 days to camp_0016 (0 ready Reels), so EC38 (camp_0015) found none."""
    lanes_fn, ready = c.get("lanes"), c.get("ready_by_test")
    if lanes_fn is None or ready is None:
        return None
    cap = c.get("per_account_day")
    left = {t: int(n) for t, n in ready.items() if t != test_id and isinstance(n, int) and n > 0}
    used, live_n, live_day = [], {}, {}
    for p in posts:
        tid, t = p.get("test_id") or p.get("requested_test_id"), _when(p.get("scheduled_for") or p.get("sent_at") or p.get("at"))
        if not t:
            continue
        used.append(t)   # spacing counts every row passed in, as _slot_pick does
        if p.get("trial"):   # picker-1202: a Trial Reel keeps its spacing but takes no normal place (send_gate counts it as a trial)
            continue
        if p.get("profile_id") == profile_id:
            d0 = t.astimezone(NY).date()
            live_day[d0] = live_day.get(d0, 0) + 1
            if tid:
                live_n[(tid, d0)] = live_n.get((tid, d0), 0) + 1
    held: dict = {}
    now = _now()
    spill = timedelta(hours=float(c.get("spill_h") or 0))
    today = now.astimezone(NY).date()
    for k in range(c["days_ahead"] + 1):
        day = today + timedelta(days=k)
        ln = lanes_fn(day) or {}
        kept = int(ln.get("kept") or 0)
        avail = 0
        for hm in c["slots_et"]:
            at = datetime(day.year, day.month, day.day, *(int(x) for x in hm.split(":")), tzinfo=NY)
            if at >= earliest and at - now > spill and not any(abs((at - u).total_seconds()) < int(c.get("min_gap_min", 120)) * 60 for u in used):
                avail += 1   # a slot a hold can keep: inside the spill any Test may take it anyway
        if cap:
            avail = min(avail, max(0, int(cap) - live_day.get(day, 0) - kept))   # room left under the account cap that day
        backed = 0
        for t, n_lane in sorted((ln.get("tests") or {}).items()):
            if not left.get(t) or backed >= avail:
                continue
            h = min(max(0, int(n_lane) - live_n.get((t, day), 0)), left[t], avail - backed)
            left[t] -= h
            backed += h
        if kept or backed:
            held[day] = kept + backed
    return held


def _slot_pick(profile_id: str, test_id: str, c: dict, posts: list[dict]) -> str | None:
    """The first free slot for one Reel of `test_id` on `profile_id`, given every live row on that account (pure; posts = the rows
    that hold a time on this account, incl. ones taken this run)."""
    used, per_test, per_acct = [], {}, {}
    cap = c.get("per_account_day")   # ap1128 M (D4): None = no cap until R-POST-CAP is live
    import send_gate as _SG   # launch1202 CAP-SEND: a post that went counts on the day it went (one definition with the sender)
    for p in posts:
        t = _SG.day_time(p)
        if t is None:
            continue
        used.append(t)
        if p.get("trial"):   # picker-1202: a Trial Reel keeps its spacing but takes no normal place (send_gate counts it as a trial)
            continue
        if p.get("test_id") == test_id or p.get("requested_test_id") == test_id:
            day = t.astimezone(NY).date()
            per_test[day] = per_test.get(day, 0) + 1
        if p.get("profile_id") == profile_id:   # taken rows of this run carry profile_id; spacing above is unchanged
            d0 = t.astimezone(NY).date()
            per_acct[d0] = per_acct.get(d0, 0) + 1
    earliest = _now() + timedelta(minutes=c["lead_min"])
    today = _now().astimezone(NY).date()
    held = _held_by_others(profile_id, test_id, c, posts, earliest)   # fix1201: None = today's lane rule
    for k in range(c["days_ahead"] + 1):
        day = today + timedelta(days=k)
        # ap1129 D4 (Vincent Nov 29, "the per-account limit is the one that counts"): once the per-account cap is set (R-POST-CAP
        # live, or per_account_day in the config) it is the ONE daily limit; the per-Test count no longer holds a Reel back below
        # the account's cap (one Test per account used to stop at 2 while the account could take 4). No cap = today's per-Test 2.
        # Spacing (min_gap_min, default 120 min), the windows (slots_et), lead time and every other guard below are unchanged.
        if cap:
            if per_acct.get(day, 0) >= cap:
                continue
        elif per_test.get(day, 0) >= c["per_test_per_day"]:
            continue
        for hm in c["slots_et"]:
            h, m = (int(x) for x in hm.split(":"))
            at = datetime(day.year, day.month, day.day, h, m, tzinfo=NY)
            if at < earliest or any(abs((at - u).total_seconds()) < int(c.get("min_gap_min", 120)) * 60 for u in used):
                continue
            # ap1129 SLOT: inside the account's cap each Test keeps to its lane in the slot plan; a slot closer than spill_h may be
            # taken by any lane so no slot stays empty (no lane_cap in c = switch off = today's pick; a day the plan has no rule for = None)
            _lane = c["lane_cap"](day) if c.get("lane_cap") is not None else None
            if _lane is not None and per_test.get(day, 0) >= _lane and at - _now() > timedelta(hours=float(c.get("spill_h") or 0)):
                # fix1201: past its own lane a Test may still take a slot no other Test holds with a cleared Reel ready for it
                if held is None or not cap or per_acct.get(day, 0) + held.get(day, 0) >= cap:
                    continue
            return at.isoformat()
    return None



LEGACY_EC_CUTOFF = "2026-12-08"
_EC_DATE_RE = re.compile(r"(20\d{2})-?(\d{2})-?(\d{2})")


def legacy_backlog_audit(posts: list[dict] | None = None, cutoff: str = LEGACY_EC_CUTOFF) -> list[dict]:
    """Read-only audit returning queued/scheduled/waiting posts whose ec_id predates `cutoff` (default 2026-12-08)."""
    if posts is None:
        raw = _load(STATE / "reel_posts.json", {})
        posts = raw.get("posts", []) if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    out: list[dict] = []
    for p in posts or []:
        if not isinstance(p, dict):
            continue
        if str(p.get("status") or "").strip().lower() not in ("queued", "scheduled", "waiting"):
            continue
        ec_id = str(p.get("ec_id") or "")
        m = _EC_DATE_RE.search(ec_id)
        if not m:
            continue
        d_str = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        if d_str < cutoff:
            out.append(p)
    return out


def _cap_in_force(c: dict) -> dict:
    """pfix-1129 C: a config without per_account_day (qual_flow / qual_autoschedule pass cfg()) gets the cap in force NOW
    (R-POST-CAP live in the rule table, else None = per-Test 2). A config that carries the key (run(), tests) is used as is."""
    if "per_account_day" in c:
        return c
    try:
        cap = post_cap()
    except Exception:  # noqa: BLE001  an unreadable table = no cap (today's behaviour)
        cap = None
    return {**c, "per_account_day": cap}


def _with_lane(c: dict, profile_id: str, test_id) -> dict:
    """ap1129 SLOT: the slot plan's lane cap for this Test (core/slot_plan; switch state/slot_plan.json, off = None = c unchanged).
    fix1201: when the caller passes readiness (c["ready_by_test"], autopost's run), also every Test's lanes on this account, so a lane
    holds only while its Test has a cleared Reel ready (_held_by_others). No lanes readable = every lane slot stays held (today's)."""
    try:
        import slot_plan as _SP
        _lc = _SP.lane_cap_for(profile_id, test_id)
        if _lc is not None:
            out = {**c, "lane_cap": _lc, "spill_h": _SP.spill_h()}
            if c.get("ready_by_test") is not None:
                try:
                    _ln = _SP.lanes_for(profile_id)   # None when the plan cannot be read
                except Exception:  # noqa: BLE001  no lanes = every lane slot stays held (today's rule); the lane cap stays
                    _ln = None
                if _ln is not None:
                    out["lanes"] = _ln
            return out
    except Exception:  # noqa: BLE001  the plan never stops posting: today's slot pick
        pass
    return c


def next_slot(profile_id: str, test_id: str, c: dict, taken: list[dict]) -> str | None:
    import reel_post as RP
    c = _with_lane(_cap_in_force(c), profile_id, test_id)   # ap1129 SLOT: lane cap only when the slot plan is on for her
    posts = [p for p in RP._read()["posts"] if p.get("profile_id") == profile_id and p.get("status") in LIVE_POST
             and p.get("kind") != "bonus"]
    # pfix-1129 C: rows taken this run on ANOTHER account no longer block this account's slots (spacing is per account, as in
    # core/send_gate); a taken row without profile_id still counts (as before)
    posts += [t for t in taken if t.get("profile_id") in (None, "", profile_id)]
    return _slot_pick(profile_id, test_id, c, posts)


# ---------------------------------------------------------------- picker-1202: the first normal Reels of the day, then Trial Reels
# Vincent Dec 2 (work tracker, trial Reels): "B: 6 normal + 12 trials for the whole account" (per account a day). Each New York
# day, per account, the first per_account_day (steer.LIMITS, 6) cleared Reels post as normal; the rest post as Trial Reels, up to
# steer.LIMITS trial_reels_per_account_day (12), spaced (core/trial_reels), only with state/trial_reels.json on and the account
# unlocked (200+ followers + the Trial Reel option tick). Otherwise the Reel stays normal: the next day's normal slots, never dropped.
def trial_pick(profile_id, c: dict, taken=(), now: datetime | None = None, posts: list | None = None, trial_cfg: dict | None = None,
               unlock_fn=None) -> dict:
    """{"kind": "normal", "why"} or {"kind": "trial", "slot", "rows", "now", "cfg"}. A trial slot is always TODAY (New York)."""
    import send_gate as _SG
    import trial_reels as _TR
    cap = c.get("per_account_day")
    if not cap or not profile_id:
        return {"kind": "normal", "why": "no per-account cap in force"}
    if posts is None:
        import reel_post as RP
        posts = [p for p in RP._read()["posts"] if p.get("profile_id") == profile_id and p.get("status") in LIVE_POST
                 and p.get("kind") != "bonus"]
    rows = list(posts) + [{**t, "profile_id": profile_id, "status": t.get("status") or "queued"} for t in taken or ()
                          if t.get("profile_id") in (None, "", profile_id)]
    now = now or _now()
    today = now.astimezone(NY).date()
    n = 0
    for p in rows:
        t = _SG.day_time(p) if p.get("profile_id") == profile_id and not p.get("trial") else None
        n += bool(t and t.astimezone(NY).date() == today)
    if n < int(cap):
        return {"kind": "normal", "why": f"{n} of {cap} normal Reels today on this account"}
    tc = trial_cfg if trial_cfg is not None else _TR.config()
    if not tc.get("on"):
        return {"kind": "normal", "why": f"the day's {cap} normal Reels are taken and Trial Reels are off: the next day's normal slots"}
    u = (unlock_fn or _TR.unlock)(profile_id)
    if not u.get("unlocked"):
        return {"kind": "normal", "why": f"the day's {cap} normal Reels are taken and the account is locked for Trial Reels "
                                         f"({u.get('why')}): the next day's normal slots"}
    earliest = now + timedelta(minutes=int(c.get("lead_min") or 0))
    slot = _TR.next_slot(profile_id, rows, earliest, tc, days=0)
    if not slot or _when(slot) is None or _when(slot).astimezone(NY).date() != today:
        return {"kind": "normal", "why": "no free Trial Reel slot left today: the next day's normal slots"}
    return {"kind": "trial", "slot": slot, "rows": rows, "now": earliest, "cfg": tc}


def _trial_send(row: dict, text: str, pick: dict, enqueue=None) -> dict:
    """Queue one cleared Reel as a Trial Reel through core/trial_reels.queue (it checks the switch and the lock again)."""
    import functools
    import trial_reels as _TR
    if enqueue is None:
        import reel_post as RP
        enqueue = functools.partial(RP.enqueue, test_id=row["test_id"],
                                    reason=f"autopost picker-1202: past the account's normal Reels today, a Trial Reel ({WORDS})",
                                    **({"retry_of": row["retry_of"]} if row.get("retry_of") else {}))
    return _TR.queue(row["ec_id"], row["rv_id"], caption=text, request_id=row.get("request_id") or f"autopost-{row['rv_id']}"[:120],
                     profile_id=row["profile_id"], now=pick["now"], posts=pick["rows"], cfg=pick["cfg"], enqueue=enqueue)


# ---------------------------------------------------------------- pfix-1129 C: queued posts move to earlier free slots
# MEASURED Nov 29: 7 queued posts of camp_0015 on one account were spread to Dec 2 by the per-Test 2 a day while camp_0016's slots on
# the same account were empty; next_slot only places NEW Reels, so the cap of 4 per account (R-POST-CAP, live Nov 29 23:00Z) would
# not have reached them. A queued row waits on our server until its time (R-HOLD-TILL-TIME), so moving it is a change of
# scheduled_for only: no Zernio call, no new row. Only rows autopost made (request_id autopost-*), status queued, Reels (not bonus
# Stories), whose old AND new time are both at least lead_min ahead (never one the sender may be picking up). Each move goes through
# the same _slot_pick as a new Reel with every other live row on the account counted, so no cap in force, no spacing and no window
# is broken. The posts file is read again right before the write; a row that changed meanwhile is not moved.
RESLOT_PER_RUN = 10   # TARGET: moves a run


def _movable(p: dict, earliest: datetime) -> bool:
    t = _when(p.get("scheduled_for"))
    return bool(p.get("status") == "queued" and p.get("kind") != "bonus" and not p.get("trial") and p.get("route") != "adspower"
                and str(p.get("request_id") or "").startswith("autopost-") and p.get("profile_id")
                and (p.get("test_id") or p.get("requested_test_id")) and t and t >= earliest)


def reslot(c: dict, dry: bool = False) -> dict:
    """pfix-1129 C: move queued autopost posts to the earliest free slot of their account under the caps in force. Returns
    {"moved": [{request_id, rv_id, from, to}], "dry": bool}. Never raises on a busy file: an unreadable posts file raises
    reel_post.PostsUnreadable before anything is written (fails closed)."""
    import reel_post as RP
    c = _cap_in_force(c)
    res = {"moved": [], "dry": dry}
    earliest = _now() + timedelta(minutes=c["lead_min"])
    rows = [dict(p) for p in RP._read()["posts"] if p.get("status") in LIVE_POST and p.get("kind") != "bonus"]
    plan = []
    for pid in sorted({p.get("profile_id") for p in rows if _movable(p, earliest)}):
        acct = [p for p in rows if p.get("profile_id") == pid]
        for m in sorted((p for p in acct if _movable(p, earliest)), key=lambda p: (_when(p["scheduled_for"]), p["request_id"])):
            if len(plan) >= RESLOT_PER_RUN:
                break
            others = [p for p in acct if p is not m]
            _tid = m.get("test_id") or m.get("requested_test_id")
            slot = _slot_pick(pid, _tid, _with_lane(c, pid, _tid), others)   # ap1129 SLOT: a move keeps to the lane too
            new, old = _when(slot), _when(m["scheduled_for"])
            if not new or not old or new >= old - timedelta(minutes=1) or new < earliest:
                continue
            plan.append({"request_id": m["request_id"], "rv_id": m.get("rv_id"), "from": m["scheduled_for"], "to": slot})
            m["scheduled_for"] = slot   # later rows of this account see it at its new time
    if not plan:
        return res
    if dry:
        res["moved"] = [{**x, "dry": True} for x in plan]
        return res
    d = RP._read()   # again, right before the write: only rows still queued at the planned old time move
    by = {p.get("request_id"): p for p in d["posts"]}
    for x in plan:
        p = by.get(x["request_id"])
        if not p or p.get("status") != "queued" or p.get("scheduled_for") != x["from"]:
            continue
        p.update(scheduled_for=x["to"], rescheduled_from=x["from"], reslot_at=_iso(),
                 reslot_why="pfix-1129: an earlier slot on this account was free under the caps in force")
        res["moved"].append(x)
    if res["moved"]:
        RP._write(d)
    return res


# ---------------------------------------------------------------- R-POST-GATE: Analyst wakes (2026-11-07)
ONEOFF = STATE / "wake_oneoff.json"
PG_PREFIX = "postgate-"


def _pg_sig(blockers: list[str]) -> str:
    parts = []
    if any("no Analyst pre-publish read" in b or "Analyst pre-publish US fit" in b for b in blockers):
        parts.append("read")
    if any("transcript match" in b for b in blockers):
        parts.append("tx")
    return "-".join(parts)


GENERIC_RV = re.compile(r"(?:NEW-)?RV\d+")   # A4 1128: template / bare Reel ids that many cards share (NEW-RV1, RV1)
FILE_BASE = "https://ai.holeacquisition.com"   # reel_post._local_file: our own /api/reel-workspace/media/ files


def _pg_name(ec_id: str, rv_id: str) -> str:
    """A4 1128: how the Analyst is told which Reel: the Reel id when it names its card, else card + Reel id (never NEW-RV1 alone)."""
    return rv_id if not GENERIC_RV.fullmatch(str(rv_id or "")) else f"{ec_id}/{rv_id}"


def _pg_file(output: str) -> str:
    """Return a fetchable URL for a post-gate Reel: signed /media/h/ link for local workspace media (avoids 401 on /api/)."""
    o = str(output or "")
    media_rel = o[len(FILE_BASE):] if o.startswith(FILE_BASE + "/api/reel-workspace/media/") else o
    if media_rel.startswith("/api/reel-workspace/media/"):
        name = media_rel.split("/api/reel-workspace/media/", 1)[1].split("?", 1)[0]
        try:
            import higgsfield_step as _HF
            import reel_post as _RP
            import review_queue as _RQ
            src = _RP._rw().media_path(name)
            if src.is_file():
                placed = _RQ._placed(src, f"postgate/{name}")
                if placed:
                    return _HF.media_link(str(placed), 12 * 3600)["url"]
        except Exception:  # noqa: BLE001  fall back to FILE_BASE URL if signing fails
            pass
    return FILE_BASE + o if o.startswith("/api/") else o


def _pg_note(rv_id: str, sig: str, sim, ec_id: str = "") -> str:
    s = f"{sim:.2f}" if isinstance(sim, (int, float)) else "?"
    who = (rv_id if not ec_id or str(rv_id).startswith(str(ec_id) + "-")
           else f"card {ec_id} Reel {rv_id}")   # A4 1128: the card id leads (a bare RV id named no card: 6 failed asks)
    if sig == "read":
        return (f"R-POST-GATE {who}: no pre-publish read of the finished Reel (file in item). Save your US-fit read "
                f"(observation + us_rubric). Posts only at 70+.")
    if sig == "tx":
        return (f"R-POST-GATE {who}: words match source {s} (bar 0.90). Watch vs source: fine = re-save with us_rubric, "
                f"note starting transcript-ok; wrong = ack why.")
    return (f"R-POST-GATE {who}: needs your read; words match source {s} (bar 0.90). Save it (us_rubric); its note starts "
            f"transcript-ok only if words are fine.")


def _out_tag(output: str) -> str:
    import hashlib
    return hashlib.sha1(str(output or "").encode()).hexdigest()[:6]


# pfix-1129 B (MEASURED Nov 29, /root/ap1129/POST/REPORT.txt): the spoken-word and US-fit checks were asked only for Reels in autopost's
# `waiting` list, and a needs_review Reel reaches that list only after a person approves it: approved Reels waited 8-10 days for the
# Analyst, and 9 human looks went to Reels a machine check had already flagged. Now a Reel is asked as soon as its video is attached
# (any QA status, before Review), once per Reel FILE: one ask per check part (read = US-fit read, tx = words vs source) per file,
# never a second item for the same file while one is open, and a ledger (state/postgate_asked.json) so a trimmed done list can never
# re-open an ask. What the checks decide (reel_post._post_gate / post_gate_block, bars 70 and 0.90) is not touched; wakes and the
# Analyst's daily wake cap stay core/wake_dispatch's (the one second ask is its REASK, unchanged).
EARLY_PER_RUN, EARLY_PER_DAY, EARLY_DAYS = 4, 24, 7   # TARGET: new attach-time asks a run / a UTC day; EARLY_DAYS = prepub_transcript
# RECENT_DAYS (an older file never gets a words check, so never an ask). Ledger: state/postgate_asked.json, next to ONEOFF.
ASKED_KEEP_DAYS, ASKED_MAX = 45, 5000
_PG_KEY = re.compile(r"^postgate-(.+?)-(read-tx|read|tx)-([0-9a-f]{6})$")


def _asked_path() -> Path:
    """pfix-1129 B: the once-only ledger lives next to wake_oneoff.json (a test that moves ONEOFF moves it too)."""
    return ONEOFF.with_name("postgate_asked.json")


def _pg_fid(key) -> str | None:
    """pfix-1129 B: the Reel-file id inside a post-gate key (postgate-<name>-<sig>-<file tag>) = <name>-<file tag>."""
    m = _PG_KEY.match(str(key or ""))
    return f"{m.group(1)}-{m.group(3)}" if m else None


def _parts(sig) -> set:
    return {p for p in str(sig or "").split("-") if p in ("read", "tx")}


def _asked_load(tasks: list) -> dict:
    """pfix-1129 B: the once-only ledger {file id: {"parts": [...], "at", "early_at"?}}, seeded from every post-gate item still listed."""
    led = _load(_asked_path(), {})
    led = led if isinstance(led, dict) else {}
    for t in tasks:
        if not isinstance(t, dict) or not str(t.get("key") or "").startswith(PG_PREFIX):
            continue
        fid = t.get("fid") or _pg_fid(t["key"])
        m = _PG_KEY.match(t["key"])
        parts = _parts(t.get("sig") or (m.group(2) if m else ""))
        if not fid or not parts:
            continue
        rec = led.setdefault(fid, {"parts": [], "at": str(t.get("added_at") or _iso())})
        rec["parts"] = sorted(set(rec.get("parts") or []) | parts)
    return led


def _asked_save(led: dict) -> None:
    cut = (_now() - timedelta(days=ASKED_KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    keep = sorted(((k, v) for k, v in led.items() if isinstance(v, dict) and str(v.get("at") or "") >= cut),
                  key=lambda kv: str(kv[1].get("at") or ""))[-ASKED_MAX:]
    _save(_asked_path(), dict(keep))


def _early_ok(card: dict, v: dict, rows: set, rejected: dict, camps: dict) -> str | None:
    """pfix-1129 B: the attach-time scope. Returns the output's finished time (sort key) when this Reel file is asked before Review,
    else None: recent (EARLY_DAYS), no post row yet (posted / queued / cancelled Reels stay on the existing paths), not rejected in
    Review, not a bank Reel, its Test (if any) not archived, one Test at most."""
    import reel_post as RP
    work = card.get("workspace") or {}
    t = _utc(v.get("completed_at"))
    if not t or _now() - t > timedelta(days=EARLY_DAYS):
        return None
    if (card.get("id"), v.get("id")) in rows or v.get("id") in rejected:
        return None
    tids = sorted({a.get("test_id") for a in work.get("test_assignments") or [] if isinstance(a, dict) and a.get("test_id")})
    if len(tids) > 1:
        return None
    if tids:
        if tids[0] not in camps:
            try:
                import state as S
                camps[tids[0]] = S.get_campaign(tids[0]) or {}
            except Exception:  # noqa: BLE001  an unreadable Test = not asked this run
                camps[tids[0]] = {"archived": True}
        if camps[tids[0]].get("archived"):
            return None
    try:
        if RP.bank_reel(v["id"], str(v.get("output") or ""), work):   # a proven bank Reel needs no Analyst read
            return None
    except Exception:  # noqa: BLE001
        return None
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def analyst_wakes(waiting: list[dict], dry: bool = False, code_state=None) -> dict:
    """One oneoff Analyst item per Reel FILE that fails R-POST-GATE: autopost's own waiting Reels, the Reels whose post was held under
    the rule and (pfix-1129 B) every recently attached Reel file before Review. Items whose Reel now meets the rule, got a new output,
    was published or rejected are closed.
    usfit-first-1201 (Vincent Dec 1 2026): code_state(output) = the code US-fit reader's state of that file (usfit_read.state_of).
    "due" = the code reads it first: no Analyst US-read ask (the file goes to res["code_due"]; a words ask still goes out); any other
    state (off, failed, full, done) = the Analyst is asked as before. A file already asked of the Analyst keeps its ask. None = as before."""
    import reel_workspace as RW
    import reel_post as RP
    res = {"opened": [], "closed": [], "open": 0, "early": [], "early_deferred": [], "already_asked": [], "kept": [], "code_due": []}
    if ONEOFF.exists():
        d = _load(ONEOFF, None)
        if not isinstance(d, dict):
            return {**res, "error": "wake_oneoff.json not readable: nothing written"}
    else:
        d = {"tasks": []}
    tasks = d.setdefault("tasks", [])
    posts = RP._read()["posts"]
    live = {p.get("rv_id") for p in posts if p.get("status") in LIVE_POST and p.get("kind") != "bonus"}
    held = {p.get("rv_id") for p in posts if p.get("held_rule") == RP.POST_GATE_RULE and p.get("status") == "cancelled"} - live
    scope = held | {w.get("rv_id") for w in waiting or [] if RP.POST_GATE_RULE in str(w.get("why") or "")}
    rows = {(p.get("ec_id"), p.get("rv_id")) for p in posts if p.get("kind") != "bonus"}
    try:
        import review_queue as RQ
        rejected = {rv: w for rv, w in (RQ.autopost_view()[0] or {}).items() if str(w).startswith("rejected in Review")}
    except Exception:  # noqa: BLE001  the review store unreadable: no attach-time asks this run (the old paths still run)
        rejected = None
    have = {t.get("key"): t for t in tasks if isinstance(t, dict)}
    open_by_fid = {}
    for t in tasks:
        if isinstance(t, dict) and str(t.get("key") or "").startswith(PG_PREFIX) and not t.get("done"):
            fid = t.get("fid") or _pg_fid(t["key"])
            if fid:
                open_by_fid.setdefault(fid, t["key"])
    led = _asked_load(tasks)
    led0 = json.dumps(led, sort_keys=True)
    want, early, camps = {}, [], {}
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        for v in card.get("variants") or []:
            if not v.get("id") or not v.get("output") or v.get("published_url"):
                continue
            name = _pg_name(card["id"], v["id"])   # A4 1128: a generic id gets a per-card key (NEW-RV1 keys collided across cards)
            fid = f"{name.replace('/', '-')}-{_out_tag(v['output'])}"
            kept = fid in open_by_fid and not (rejected and v["id"] in rejected)   # unknown review store: an open ask stays open
            fin = None
            if v["id"] not in scope and not kept:
                fin = _early_ok(card, v, rows, rejected, camps) if rejected is not None else None
                if not fin:
                    continue
            if RP.source_video_block(v):   # R-SOURCE-VIDEO (2026-11-07): this Reel is remade, not read again
                continue
            try:
                g = RP._post_gate(card, v)
            except Exception:  # noqa: BLE001  one unreadable Reel never stops the others
                continue
            sig = _pg_sig(g.get("rule_blockers") or [])
            if not sig:
                continue
            if (code_state is not None and "read" in _parts(sig) and "read" not in ((led.get(fid) or {}).get("parts") or [])
                    and _code_state_of(code_state, v["output"]) == "due" and _code_wait_ok(led, fid)):   # usfit-first-1201
                res["code_due"].append({"ec_id": card["id"], "rv_id": v["id"], "output": v["output"], "why": CODE_DUE_WHY})
                sig = "-".join(p for p in ("read", "tx") if p in _parts(sig) and p != "read")
                if not sig:
                    continue
            if fin and (g.get("transcript") or {}).get("verdict") == "not_checked":
                continue   # pfix-1129 B: the words check runs every 10 min; then ONE ask covers both checks
            key = f"{PG_PREFIX}{name.replace('/', '-')}-{sig}-{_out_tag(v['output'])}"
            t = {"key": key, "bot": "analyst",
                 "note": _pg_note(v["id"], sig, (g.get("transcript") or {}).get("similarity"), card["id"])[:200],
                 "ref": name, "account": "post gate (R-POST-GATE)", "rv_id": v["id"], "ec_id": card["id"],
                 "file": _pg_file(v["output"]), "fid": fid,
                 "sig": sig, "held": v["id"] in held, "added_at": _iso(), "by": "core/autopost R-POST-GATE"}
            if fin:
                early.append((fin, key, {**t, "via": "attached (pfix-1129: asked before Review)"}))
            else:
                want[key] = t
    today = _iso()[:10]
    used = sum(1 for r in led.values() if isinstance(r, dict) and str(r.get("early_at") or "")[:10] == today)
    room = max(0, min(EARLY_PER_RUN, EARLY_PER_DAY - used))
    keep, to_open = set(), []

    def place(k, t, is_early):   # pfix-1129 B: once per Reel file
        nonlocal room
        if k in have:
            want[k] = t
            return
        other = open_by_fid.get(t["fid"])
        if other:   # an ask on this file is already open (e.g. it asked the read; now the words result is in): it stays the one ask
            keep.add(other)
            res["kept"].append(other)
            return
        if not (_parts(t["sig"]) - set((led.get(t["fid"]) or {}).get("parts") or [])):
            res["already_asked"].append(k)
            return
        if is_early:
            if room <= 0:
                res["early_deferred"].append(k)
                return
            room -= 1
            res["early"].append(k)
        want[k] = t
        to_open.append(k)
        open_by_fid[t["fid"]] = k
        rec = led.setdefault(t["fid"], {"parts": [], "at": _iso()})
        rec["parts"] = sorted(set(rec.get("parts") or []) | _parts(t["sig"]))
        if is_early:
            rec["early_at"] = _iso()

    for k, t in list(want.items()):
        place(k, t, False)
    for _fin, k, t in sorted(early, key=lambda x: (x[0], x[1])):   # oldest finished file first
        if k not in want:
            place(k, t, True)
    for t in tasks:
        if (isinstance(t, dict) and str(t.get("key") or "").startswith(PG_PREFIX) and not t.get("done")
                and t["key"] not in want and t["key"] not in keep):
            res["closed"].append(t["key"])
            if not dry:
                t.update(done=True, done_at=_iso(), done_reason="R-POST-GATE met, new output, published or rejected")
    fill = []
    for k, t in want.items():
        if k in to_open:
            res["opened"].append(k)
            if not dry:
                tasks.append(t)
        elif k in have and not have[k].get("done") and any(t.get(f) and not have[k].get(f) for f in ("ec_id", "rv_id", "file")):
            fill.append(k)   # A4 1128: an open ask made before the ids rode along gets them once (note and key kept)
            if not dry:
                have[k].update({f: t[f] for f in ("ec_id", "rv_id", "file") if t.get(f) and not have[k].get(f)})
    res["filled"] = fill
    res["open"] = len(want) + len(keep)
    if not dry and (res["opened"] or res["closed"] or fill):
        keep_t = [t for t in tasks if not (isinstance(t, dict) and str(t.get("key") or "").startswith(PG_PREFIX) and t.get("done"))]
        done_pg = [t for t in tasks if isinstance(t, dict) and str(t.get("key") or "").startswith(PG_PREFIX) and t.get("done")]
        d["tasks"] = keep_t + done_pg[-30:]   # closed post-gate items: last 30 kept (the ledger is the once-only record)
        _save(ONEOFF, d)
    if not dry and json.dumps(led, sort_keys=True) != led0:
        _asked_save(led)
    return res


CODE_READ_PER_RUN = 3   # TARGET: code US-fit reads a run (the daily label cap is the brake)
CODE_DUE_WHY = ("R-POST-GATE: no Analyst pre-publish read of this finished Reel yet: the code US-fit read runs first"
                " (usfit-first-1201)")


def _code_state(output: str) -> str:
    """usfit-first-1201: the code US-fit reader's state of this Reel file (usfit_read.state_of); unreadable = "off" (the Analyst)."""
    try:
        import usfit_read as UR
        return UR.state_of(output)
    except Exception:  # noqa: BLE001
        return "off"


def _code_state_of(fn, output: str) -> str:
    try:
        return str(fn(output))
    except Exception:  # noqa: BLE001  unknown = the Analyst is asked (as before)
        return "off"


CODE_WAIT_H = 2   # TARGET: a file left to the code reader longer than this (ASR busy, budget, a read that never lands) goes to the Analyst


def _code_wait_ok(led: dict, fid: str) -> bool:
    """usfit-first-1201: may this file still wait for its code read? The first wait is stamped once on the asked-ledger row
    (code_due_at); past CODE_WAIT_H the Analyst is asked after all, so no Reel waits on a code read that never lands."""
    rec = led.setdefault(fid, {"parts": [], "at": _now().strftime("%Y-%m-%dT%H:%M:%SZ")})
    first = rec.setdefault("code_due_at", _now().strftime("%Y-%m-%dT%H:%M:%SZ"))
    t = _utc(first)
    return t is None or _now() - t <= timedelta(hours=CODE_WAIT_H)


def code_reads(waiting: list[dict], dry: bool = False, budget: int = CODE_READ_PER_RUN) -> list[dict]:
    """A4 1128: Reels held only for "no Analyst pre-publish read" get a code US-fit read first (core/usfit_read, behind
    state/usfit_read.json, default OFF). Saved in the Analyst's store marked by: code; the gate reads it next run. A Reel the code
    could not read keeps its Analyst wake (the bot is the fallback). Words (transcript-ok) are never the code's."""
    import usfit_read as UR
    if not UR.is_on():
        return []
    out = []
    for w in waiting or []:
        if len(out) >= budget:
            break
        why = str(w.get("why") or "")
        if "no Analyst pre-publish read" not in why or not w.get("ec_id") or not w.get("output"):
            continue
        r = UR.read(w["ec_id"], w["rv_id"], w["output"], dry=dry)
        out.append({"rv_id": w["rv_id"], "status": r.get("status"), "score": r.get("score"), "why": r.get("why")})
        if r.get("status") == "skipped" and "cap" in str(r.get("why")):
            break
    return out


def _analyst_asks() -> tuple[dict, dict]:
    """({rv_id: first added_at of its R-POST-GATE Analyst items}, {rv_id: latest wake item state + the bot's last answer}).
    Read only: state/wake_oneoff.json (shared one-off list) and state/wake_items.json (core/wake_dispatch's)."""
    first, wake = {}, {}
    keys = {}
    for t in (_load(ONEOFF, {}) or {}).get("tasks") or []:
        if not isinstance(t, dict) or not str(t.get("key") or "").startswith(PG_PREFIX):
            continue
        rv = t.get("rv_id") or t.get("ref")
        if not rv:
            continue
        keys["oneoff:" + t["key"]] = rv
        a = str(t.get("added_at") or "")
        if a and (rv not in first or a < first[rv]):
            first[rv] = a
    wi = _load(WAKE_ITEMS, {}) or {}
    items = wi.get("items") if isinstance(wi, dict) else wi
    for it in (items.values() if isinstance(items, dict) else items or []):
        if not isinstance(it, dict) or it.get("key") not in keys:
            continue
        rv = keys[it["key"]]
        at = str((it.get("last_ack") or {}).get("at") or it.get("woken_at") or it.get("created_at") or "")
        if rv not in wake or at >= wake[rv]["at"]:
            la = it.get("last_ack") or {}
            wake[rv] = {"at": at, "state": it.get("state"), "answer": str(la.get("note") or "")[:160], "by": la.get("by")}
    return first, wake


def _label_waiting(out: dict, log: dict, dry: bool) -> None:
    """Every waiting row gets reason (one named reason), since (first waiting_at) and age_h. Reels waiting on the Analyst also get
    analyst_asked_at (first ask, kept) in state/autopost.json and a line in out["analyst_waits"] with the age, the TARGET service
    time and what the bot last answered, so the doctor can alarm on it. Nothing here wakes anyone or changes a check."""
    now = _now()
    first, wake = _analyst_asks()
    rvs = log.setdefault("rvs", {})
    out["analyst_waits"] = []
    on_analyst = set()
    for w in out["waiting"]:
        rec = rvs.get(w["rv_id"]) or {}
        w["reason"] = hold_reason(w.get("why"))
        w["since"] = rec.get("waiting_at") if rec.get("waiting") else None
        w["age_h"] = _age_h(w["since"], now) if w["since"] else None
        if w["reason"] not in ANALYST_REASONS or w["rv_id"] in on_analyst:
            continue
        on_analyst.add(w["rv_id"])
        asked = (rec.get("analyst_asked_at") if rec.get("analyst_asked_at") else None) or first.get(w["rv_id"])
        if asked and not dry:
            rvs.setdefault(w["rv_id"], {})["analyst_asked_at"] = asked
        age = _age_h(asked, now) if asked else None
        wk = wake.get(w["rv_id"]) or {}
        out["analyst_waits"].append({"rv_id": w["rv_id"], "ec_id": w.get("ec_id"), "reason": w["reason"], "asked_at": asked,
                                     "age_h": age, "over_service_time": bool(age is not None and age > ANALYST_SERVICE_H),
                                     "service_h": ANALYST_SERVICE_H, "wake_state": wk.get("state"), "bot_answer": wk.get("answer"),
                                     "answered_at": wk.get("at")})
    if not dry:
        for rv, rec in rvs.items():
            if isinstance(rec, dict) and rec.get("analyst_asked_at") and rv not in on_analyst:
                rec["analyst_asked_at"] = None


# ---------------------------------------------------------------- run
def run(dry: bool = False) -> dict:
    c = cfg()
    if c.get("per_account_day") is None:
        try:
            c["per_account_day"] = post_cap()   # ap1128 M: None until R-POST-CAP is live in the rule table
        except Exception:  # noqa: BLE001  an unreadable table = today's behaviour (no cap)
            c["per_account_day"] = None
    out = {"at": _iso(), "dry": dry, "on": c["on"], "captioned": [], "queued": [], "waiting": [], "errors": []}
    if not c["on"]:
        return out
    c["encode_hold"] = encode_hold()   # wrapup-1202 C-PO12: read once a run (c is this run's own copy of the config)
    if c["encode_hold"]:
        out["encode_hold"] = c["encode_hold"][:200]
    c["launch_hold"] = launch_hold()   # safetyfix-1203: blocks ALL Reels (incl. pre-captioned / no_speech) under R-LAUNCH-HOLD
    if c["launch_hold"]:
        out["launch_hold"] = c["launch_hold"][:200]
    with open(RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return {**out, "skipped": "already running"}
        import reel_post as RP
        log = _load(LOG, {"rvs": {}, "runs": []})
        try:   # R-POST-GATE (Vincent 2026-11-07 "Yes, fix all"): hold queued / scheduled posts that fail the rule now
            sw = RP.post_gate_sweep(dry=dry)
        except Exception as exc:  # noqa: BLE001  never stops posting of the others
            sw = {"held": [], "failed": [{"error": f"post gate sweep: {str(exc)[:200]}"}]}
        out["post_gate_held"] = [{k: h.get(k) for k in ("rv_id", "request_id", "scheduled_for", "why", "dry")} for h in sw.get("held") or []]
        try:   # ap1129 D4: the account status guard (core/post_switch.status_sweep) pauses an account Instagram won't recommend
            import post_switch as _PSW
            out["status_guard"] = {k: v for k, v in _PSW.status_sweep(dry=dry).items() if k != "lines"}
        except Exception as exc:  # noqa: BLE001  never stops posting of the others
            out["errors"].append({"rv_id": None, "error": f"status guard: {type(exc).__name__}: {str(exc)[:200]}"})
        try:   # launch1202 CNT (C-PO01): Reels per account per New York day against the cap (feedback only, never holds)
            import post_cap_count as _PCC
            out["cap_count"] = _PCC.run(c.get("per_account_day"), dry=dry)
        except Exception as exc:  # noqa: BLE001  never stops posting of the others
            out["errors"].append({"rv_id": None, "error": f"cap count: {type(exc).__name__}: {str(exc)[:200]}"})
        out["errors"] += [{"rv_id": f.get("rv_id"), "error": "post gate hold: " + str(f.get("error"))[:200]} for f in sw.get("failed") or []]
        if sw.get("held") and not dry:
            log["post_gate_holds"] = (log.get("post_gate_holds") or [])[-200:] + [{**h, "at": _iso()} for h in sw["held"]]
        ready, waiting = candidates(c)
        out["waiting"] = [{k: w.get(k) for k in ("ec_id", "rv_id", "test_id", "why")} for w in waiting]   # rv1128: + ec_id
        ready_left: dict = {}   # fix1201: cleared Reels per Test not placed yet this run; a Test's lane holds a slot only for one
        backing: set = set()
        for _r in ready:
            if (log["rvs"].get(_r["rv_id"]) or {}).get("waiting_reason") in CAPTION_HOLDS:
                continue   # held at the caption step last run: it backs no hold until its post text / captions are fixed
            ready_left[_r["test_id"]] = ready_left.get(_r["test_id"], 0) + 1
            backing.add((_r["ec_id"], _r["rv_id"]))
        c["ready_by_test"] = ready_left   # read by reslot and next_slot (_with_lane / _held_by_others); c is this run's own copy
        try:   # pfix-1129 C: queued posts move to earlier free slots first (they waited longest); new Reels take what is left
            out["reslot"] = reslot(c, dry=dry)
            for _x in out["reslot"].get("moved") or []:
                if not dry and isinstance(log["rvs"].get(_x.get("rv_id")), dict):
                    log["rvs"][_x["rv_id"]]["slot"] = _x["to"]
        except Exception as exc:  # noqa: BLE001  never stops posting of the others
            out["errors"].append({"rv_id": None, "error": f"reslot: {type(exc).__name__}: {str(exc)[:200]}"})
        if not dry:   # ap1128 Task 0.4: every post-check hold goes through _hold (first waiting_at kept; the doctor reads its age)
            for w in waiting:
                _hold(log["rvs"].setdefault(w["rv_id"], {}), str(w.get("why") or "waiting")[:300], w.get("finished_at"))
        budget, taken = c["caption_per_run"], []
        for row in sorted(ready, key=lambda r: (r["test_id"], r["ec_id"], r["rv_id"])):
            rec = log["rvs"].setdefault(row["rv_id"], {})
            done_cap = rec.get("captioned_output") == row["output"] or rec.get("no_speech_output") == row["output"]
            if not done_cap:
                if budget <= 0:
                    continue   # fix1201: not its turn this run (caption budget): it keeps holding its lane slot
                budget -= 1
            if (row["ec_id"], row["rv_id"]) in backing:   # fix1201: its turn now: placed below (then a taken row) or held; no hold after
                backing.discard((row["ec_id"], row["rv_id"]))
                ready_left[row["test_id"]] -= 1
            st = caption(row, c, log, dry)
            if st.startswith(ENCODE_HOLD_PREFIX):   # wrapup-1202 C-PO12: posting is held, so no burn yet; it waits, named
                if not dry:
                    _hold(rec, st, row.get("finished_at"))
                out["waiting"].append({"ec_id": row["ec_id"], "rv_id": row["rv_id"], "test_id": row["test_id"], "why": st[:300]})
                continue
            if st.startswith("garbled"):   # capqa-1118: never posted; held with the reason
                _hold(rec, st, row.get("finished_at"))
                out["waiting"].append({"ec_id": row["ec_id"], "rv_id": row["rv_id"], "test_id": row["test_id"], "why": st[:300]})
                continue
            if st.startswith("error") or st == "busy":
                rec.update(last_error=st, error_at=_iso())
                out["errors"].append({"rv_id": row["rv_id"], "error": st})
                continue
            if st == "captioned" and not done_cap:
                out["captioned"].append(row["rv_id"])
            text, how = source_caption(row.get("source_url"), log, dry, ec_id=row["ec_id"])
            if not text:
                if not dry:
                    _hold(rec, how, row.get("finished_at"))
                out["waiting"].append({"ec_id": row["ec_id"], "rv_id": row["rv_id"], "test_id": row["test_id"], "why": how})
                continue
            lh = c.get("launch_hold")
            if lh and not one_reel_pass(row.get("rv_id")):   # safetyfix-1203: R-LAUNCH-HOLD blocks pre-captioned / no_speech Reels before enqueue
                why = f"posting held: {lh[:200]}"
                if not dry:
                    _hold(rec, why, row.get("finished_at"))
                out["waiting"].append({"ec_id": row["ec_id"], "rv_id": row["rv_id"], "test_id": row["test_id"], "why": why[:300]})
                continue
            try:   # picker-1202 (Vincent Dec 2: "B: 6 normal + 12 trials for the whole account"): past the day's normal Reels
                _tp = trial_pick(row.get("profile_id"), c, taken)
            except Exception as exc:  # noqa: BLE001  the picker never stops posting: the normal path below
                _tp = {"kind": "normal", "why": f"trial pick: {type(exc).__name__}"}
            if _tp.get("kind") == "trial":
                _tr = {"queued": True, "slot": _tp["slot"], "row": {}}
                if not dry:
                    _save(LOG, log)   # the gate reads captioned_from from disk at enqueue (as for a normal Reel)
                    try:
                        _tr = _trial_send(row, text, _tp)
                    except Exception as exc:  # noqa: BLE001 - one Reel never stops the others
                        rec.update(last_error=f"trial queue: {str(exc)[:200]}", error_at=_iso())
                        out["errors"].append({"rv_id": row["rv_id"], "error": f"trial queue: {str(exc)[:200]}"})
                        continue
                if (_tr.get("row") or {}).get("replayed"):
                    msg = f"trial queue: request_id {_tr['row'].get('request_id')} was used before: no new post row, nothing queued"
                    rec.update(last_error=msg[:300], error_at=_iso())
                    out["errors"].append({"rv_id": row["rv_id"], "error": msg[:300]})
                    continue
                if _tr.get("queued"):
                    taken.append({"scheduled_for": _tr["slot"], "test_id": row["test_id"], "profile_id": row.get("profile_id"),
                                  "trial": True, "status": "queued"})
                    if not dry:
                        rec.update(queued_at=_iso(), slot=_tr["slot"], request_id=(_tr.get("row") or {}).get("request_id"), trial=True,
                                   waiting=None, waiting_at=None, waiting_from=None, last_error=None)
                    out["queued"].append({"rv_id": row["rv_id"], "slot": _tr["slot"], "caption": text[:80], "trial": True,
                                          **({"dry": True} if dry else {})})
                    continue
                # held at the trial gate (switch, lock or slot changed since the pick): the normal path below, never dropped
            slot = next_slot(row["profile_id"], row["test_id"], c, taken)
            if not slot:
                if not dry:   # ap1128 Task 0.4: through _hold, like every other hold
                    _hold(rec, "no free slot in the next days", row.get("finished_at"))
                out["waiting"].append({"ec_id": row["ec_id"], "rv_id": row["rv_id"], "test_id": row["test_id"], "why": "no free slot in the next days"})
                continue
            taken.append({"scheduled_for": slot, "test_id": row["test_id"], "profile_id": row.get("profile_id")})
            if dry:
                out["queued"].append({"rv_id": row["rv_id"], "slot": slot, "caption": text[:80], "dry": True})
                continue
            _save(LOG, log)   # [Coder 2026-11-07, COS 16:25 ICT] the gate reads captioned_from from disk at enqueue
            try:
                r = RP.enqueue(row["ec_id"], row["rv_id"], caption=text, request_id=row.get("request_id") or f"autopost-{row['rv_id']}"[:120],
                               scheduled_for=slot, test_id=row["test_id"], actor="autopost",
                               reason=f"autopost ({WORDS})" + (f" {row['resend']}" if row.get("resend") else "")
                               + (f" (the one automatic retry of {row['retry_of']}: Zernio holds no post for it, fix1201)"
                                  if row.get("retry_of") else ""),
                               **({"retry_of": row["retry_of"]} if row.get("retry_of") else {}))
                if r.get("replayed"):   # fix1201: enqueue handed back an OLD row (its request_id was used before): nothing was queued
                    msg = (f"queue: request_id {r.get('request_id')} was used before (that row is {r.get('status')}): no new post row"
                           " written, nothing queued")
                    rec.update(last_error=msg[:300], error_at=_iso())
                    out["errors"].append({"rv_id": row["rv_id"], "error": msg[:300]})
                    taken.pop()   # the slot it would have used stays free for the next Reel in this run
                    continue
                rec.update(queued_at=_iso(), slot=slot, request_id=r.get("request_id"), waiting=None, waiting_at=None, waiting_from=None,
                           last_error=None)
                out["queued"].append({"rv_id": row["rv_id"], "slot": slot, "caption": text[:80]})
            except Exception as exc:  # noqa: BLE001 - one Reel never stops the others
                rec.update(last_error=f"queue: {str(exc)[:200]}", error_at=_iso())
                out["errors"].append({"rv_id": row["rv_id"], "error": f"queue: {str(exc)[:200]}"})
        if not dry:   # ap1128 Task 0.4: a Reel no longer waiting (nor ready this run) keeps no stale hold age
            _now_waiting = {x["rv_id"] for x in out["waiting"]} | {r["rv_id"] for r in ready}
            for _rv, _rec in log["rvs"].items():
                if isinstance(_rec, dict) and (_rec.get("waiting") or _rec.get("waiting_at")) and _rv not in _now_waiting:
                    _rec.update(waiting=None, waiting_at=None, waiting_reason=None, waiting_from=None)
        try:   # A4 1128: code US-fit read first (switch OFF by default); the Analyst wake below stays the fallback
            out["code_reads"] = code_reads([{**w, "output": w.get("output")} for w in waiting], dry=dry)
        except Exception as exc:  # noqa: BLE001
            out["errors"].append({"rv_id": None, "error": f"code reads: {str(exc)[:200]}"})
        try:   # R-POST-GATE: the Analyst is woken for every held / blocked Reel (state/wake_oneoff.json); usfit-first-1201: for a
            # missing US read only when the code reader cannot read that file
            out["post_gate_wakes"] = analyst_wakes(waiting, dry=dry, code_state=_code_state)
        except Exception as exc:  # noqa: BLE001
            out["errors"].append({"rv_id": None, "error": f"post gate wakes: {str(exc)[:200]}"})
        try:   # usfit-first-1201: the files it left to the code reader (attach time too), inside the same per-run budget
            _done = {x.get("rv_id") for x in out.get("code_reads") or []}
            _due = [x for x in (out.get("post_gate_wakes") or {}).get("code_due") or [] if x["rv_id"] not in _done]
            _left = CODE_READ_PER_RUN - len(out.get("code_reads") or [])
            if _due and _left > 0:
                out["code_reads"] = list(out.get("code_reads") or []) + code_reads(_due, dry=dry, budget=_left)
        except Exception as exc:  # noqa: BLE001
            out["errors"].append({"rv_id": None, "error": f"code reads (attached): {str(exc)[:200]}"})
        try:   # ap1128 M Task 5.3: one named reason + an age on every waiting Reel; the age of every Analyst wait
            _label_waiting(out, log, dry)
        except Exception as exc:  # noqa: BLE001  labels never stop posting
            out["errors"].append({"rv_id": None, "error": f"waiting labels: {str(exc)[:200]}"})
        if not dry:
            log["runs"] = (log.get("runs") or [])[-200:] + [{k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}]
            log["last"] = out
            _save(LOG, log)
    return out


if __name__ == "__main__":
    if "--backfill-hold-since" in sys.argv:
        print(json.dumps(backfill_hold_since(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(run(dry="--dry" in sys.argv), ensure_ascii=False, indent=1))
