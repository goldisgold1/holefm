"""Machine reviewer (REVIEWER, PC Claude Nov 29 2026): the machine passes or rejects finished Reels, Stories and carousels by itself.

Owner words, Vincent Nov 28: "the machine passes or fails Reels". Nov 29: "you forgot about stories and carousels as well", and:
"the machine review and pass on its own and reject on its own without me, but Elle and me only review them once a week or daily if
we like, like how billionaires do: we don't always review it but just see the week's outputs and add comments."

One registry of checks per content kind (CHECKS). Each check answers pass / fail / unsure (+ a plain reason). Verdict of one file:
  any check fail                         -> fail    rejected with the reason; sent to the existing fix / remake path inside its caps
  any check unsure / error / input gone  -> unsure  NOT passed (never posts); read once more after RETRY_AFTER_MIN; still unsure ->
                                                    "could not judge": sent to the same remake path; no remake left = dropped, counted
  every check pass (>= 1 ran)            -> pass    cleared to post
A verdict is per exact FILE (Reel: its output; Story / carousel: its media tool BOTH sha list), recorded once (+ at most one re-read).
Nothing ever waits for a person. A person who does decide (Approve / Fix / Reject in Review) always wins over the machine.

SWITCHES (state/upstream.json "switches", one per kind, OFF at install): machine_qa (Reels), machine_qa_stories,
machine_qa_carousels. OFF = SHADOW: every new item is judged and recorded beside what people decide; nothing is routed or cleared.
ON = the gates accept the machine's pass (reel_post.look_ok, autopost.machine_gate, content_ok.state_of), fails and could-not-judge
go to the fix path by themselves (route()), and those items leave the people's waiting lists (review_filter / content_filter).
REELS SINCE DEC 1 (reviewer-gate-1201, gate()): what happens to a Reel is its gate, not the bare verdict. Only a check proven on the
answer key (core/reviewer_score: >= 9 in 10 of its own rejects caught, <= 1 in 20 approvals stopped, fresh) AND switched on fails a
Reel (remake).
reviewer-decides-1201b (Vincent Dec 1 2026: "elle sees every reels and can double check if needed, the reviewer decide on its own
and elle can see rejects reels and approve re to correct it"): with machine_qa on the reviewer's decision stands and NOTHING waits for
Elle. A Reel is rejected only by a proven check (above); every other Reel passes and may post: an unproven would-fail, an unsure or an
unread check never blocks, it only marks the Reel "worth a look" (gate "look"). The old "send to Elle" route and the
machine_qa_skip_elle switch are gone (a verdict recorded under them counts as a pass). Elle's Review keeps EVERY finished Reel with
the machine's verdict on it (review_filter "reviewer"; a Reel the machine rejected stays in her feed too, core/review_cache); she
may flip any of them: Approve a reject (review_queue.approve releases it), Reject or Fix a pass before it posts. Her flip wins
(machine_ok) and is logged as answer-key data (feedback_scan: "flips", missed / false_alarms; the answer key reads her Review
decisions from review_log). Stories keep the rules above; carousels are decided by the Analyst's audit (carq-noelle-1201b,
core/carousel_post) and never leave Elle's carousel list here (content_filter).

PEOPLE AFTER THE FACT: outputs(period) = everything the machine passed and rejected (this week / today / a random few), with verdict
and reason, inside the existing Review place. feedback(): thumbs up / down + a comment. Down or a comment on a pass = MISSED fault;
up on a reject = FALSE ALARM; both go to the backtest set (state "missed" / "false_alarms") and the agreement number per kind.
Comments are reported weekly (report()); they never change a check without a build.

SAFETY WITHOUT A PERSON (builder's DEFAULTS, owner may change, PAUSE below): a kind PAUSES passing by itself when
  (a) over half of the last 24 h's items were rejected or could not be judged (minimum 6 items), or
  (b) people turned down more than 1 in 10 rated passes over 7 days (minimum 10 rated).
Paused = no NEW pass clears anything (already-cleared stock still posts), nothing is sent to a person queue, and ONE exception card
goes to Vincent (problems.log, once per kind per day). Only a person ends a pause: python core/machine_review.py resume <kind>.
Hard checks never pass on doubt: her face (a different face = fail; a doubtful face = not passed); which model the item is for
(unknown = not passed). NOT CHECKED by any code yet: anything suggesting a minor, platform-ban risks (see NOTES.txt): the switches
are not to be turned on until those exist or the owner accepts the gap.

What it reads (MEASURED limits: /root/ap1129/REVIEWER/NOTES.txt):
  reel      qa_eyes.review: her face (2 s and 1 s stretches), hair, blank / frozen frames, doubled / garbled captions. Local CPU only.
  story     her face on the BOTH image vs her pictures + approved-Reel bank (dlib, local). Body, skin, "looks fake", persona facts,
            positioning are NOT read (most Story rejects).
  carousel  slide count 2-10, her face on every slide that shows a face. Order, slide text, positioning: NOT read. The grid
            (R-GRID-TRY) is never picked or reordered here.
No paid model, no network. Cost per item = CPU seconds (recorded). Files: state/machine_review.json, state/machine_review_log.jsonl,
state/machine_review_alarms.jsonl. Timer: reels-machine-review.timer.
CLI: python core/machine_review.py run [--kind K] [--limit N] | status | agree [K] | outputs [today|week] | ready | faults [K] | tune K [--apply P | --rollback K] | doctor K | daily | report | resume K | eyes PATH MODEL
"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MACHINE_REVIEW_STATE") or ROOT / "state")
STORE = STATE / "machine_review.json"
LOG = STATE / "machine_review_log.jsonl"
ALARMS = STATE / "machine_review_alarms.jsonl"
LOCKF = STATE / ".machine_review.lock"
PY = os.environ.get("MACHINE_REVIEW_PY") or str(ROOT / ".venv" / "bin" / "python")
BY = "Machine reviewer"
PEOPLE = ("Elle", "Vincent")
KINDS = ("reel", "story", "carousel")
SWITCH = {"reel": "machine_qa", "story": "machine_qa_stories", "carousel": "machine_qa_carousels"}
SHAPE_SWITCH = "machine_qa_shape"   # prepost_shape (hook / tension / payoff / readable text): SHADOW ONLY while off (recorded, never decides)
LIMIT = {"reel": 2, "story": 20, "carousel": 4}     # TARGET: items judged per run (a Reel costs ~60-200 CPU s on this box)
NEW_DAYS = None   # read-all-1202 (C-RV01): every unposted Reel is read, newest first (was 3: 52 older unposted Reels never got a verdict)
REEL_TIMEOUT_S = 1500                                # one Reel's reading; over it = unsure
RETRY_AFTER_MIN = 60                                 # an unsure item is read once more after this (TARGET)
READS = 2                                            # reads per file before "could not judge"
# PAUSE: builder's defaults (owner may change)
PAUSE = {"day_bad_share": 0.5, "day_min_items": 6, "rated_bad_share": 0.10, "rated_min": 10, "rated_days": 7}
LIST_MAX_AGE_S = 3600                                # the Review list snapshot older than this is not trusted for Stories / carousels
# Story / carousel face bars (dlib distance to her nearest reference: pictures + bank_M1). MEASURED on 174 real Story decisions
# (/root/ap1129/REVIEWER/bt_stories.jsonl): approved max 0.68 (one), next 0.55, rest <= 0.40; 12 of 72 approved show no readable face.
# The "face not Scarlett" rejects read 0.19-0.37 (dlib calls them her): this check does NOT catch that class. fail 0.70 = 0 approvals.
IMG = {"fail": 0.70, "unsure": 0.52}
TEST_HOOKS: dict = {}   # tests only: "switch" fn(kind)->bool, "eyes" fn(path, model)->dict, "face" fn(path)->dict, "card" fn(**kw)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v):
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------------ store
def _load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    for k in ("verdicts", "feedback", "pause"):
        d.setdefault(k, {})
    for k in ("missed", "false_alarms", "flips"):
        d.setdefault(k, [])
    return d


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCKF, "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _load()
        yield d
        fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".machine_review.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
        os.chmod(tmp, 0o644)
        os.replace(tmp, STORE)


def _append(path: Path, row: dict) -> None:
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass


def file_id(kind: str, file_ref) -> str:
    s = "|".join(map(str, file_ref)) if isinstance(file_ref, (list, tuple)) else str(file_ref or "")
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def vkey(kind: str, item_id: str, fid: str) -> str:
    return f"{kind}|{item_id}|{fid}"


def _vk(kind, item_id, file_ref) -> str:
    return vkey(kind, item_id, file_id(kind, file_ref))


def verdict(kind: str, item_id: str, file_ref) -> dict | None:
    return _load()["verdicts"].get(_vk(kind, item_id, file_ref))


def record(kind: str, item_id: str, file_ref, v: dict) -> tuple[dict, bool]:
    """Once only: the first verdict for this exact file stays (a second call returns it, new=False)."""
    k = _vk(kind, item_id, file_ref)
    with _locked() as d:
        if k in d["verdicts"]:
            return d["verdicts"][k], False
        row = {"kind": kind, "id": item_id, "file": file_id(kind, file_ref), "file_ref": file_ref if kind != "reel" else str(file_ref),
               "at": _iso(), "reads": 1, "version": version(), **v}
        d["verdicts"][k] = row
    _append(LOG, row)
    return row, True


def reread(kind: str, item_id: str, file_ref, v: dict) -> dict | None:
    """The one extra read of an unsure file. Only an unsure verdict with reads < READS is replaced; anything else stays."""
    k = _vk(kind, item_id, file_ref)
    with _locked() as d:
        cur = d["verdicts"].get(k)
        if not cur or cur.get("verdict") != "unsure" or int(cur.get("reads") or 1) >= READS:
            return None
        hist = (cur.get("history") or []) + [{k2: cur.get(k2) for k2 in ("verdict", "reasons", "at")}]
        cur.update({**v, "reads": int(cur.get("reads") or 1) + 1, "history": hist, "at": _iso()})
        if cur["verdict"] == "unsure" and cur["reads"] >= READS:
            cur["final"] = "could_not_judge"
        row = dict(cur)
    _append(LOG, {**row, "reread": True})
    return row


# ------------------------------------------------------------------------------------------------ switches, pause, gates
def switch_on(kind: str) -> bool:
    """Unreadable = off (shadow)."""
    if "switch" in TEST_HOOKS:
        return bool(TEST_HOOKS["switch"](kind))
    try:
        import upstream_switches as US
        return bool(US.on(SWITCH[kind]))   # explicit switch wins; else its rule (Reels: R-MACHINE-QA) if one is ever live
    except Exception:  # noqa: BLE001
        return False


# machine-qa-mode-1202 (PC Claude Dec 2, option (b) under Vincent's delegation; R-MACHINE-QA): what machine_qa MEANS for Reels, by
# name, instead of a side effect of the rule's presence. The switch itself is the explicit "machine_qa" in state/upstream.json.
MODE_OFF, MODE_PERSON, MODE_MACHINE = "off", "person approves", "machine decides"
MODE_WORDS = {MODE_OFF: "Off (practice): today's gates decide; the machine's verdict is only shown",
              MODE_PERSON: "Person approves: every Reel waits for Elle's or Vincent's Approve; the machine only practises until a"
                           " Review check is proven on the answer key",
              MODE_MACHINE: "Machine decides: a proven check rejects, every other Reel passes; Elle sees every Reel and can flip it"}


def deciding_checks(now=None) -> list:
    """The Review checks that may decide a Reel today: switched on AND proven on the answer key (core/reviewer_score.proven), the
    same two things gate() needs before a check may reject."""
    if "deciding" in TEST_HOOKS:
        return list(TEST_HOOKS["deciding"]())
    return [n for n, sw in GATE_SWITCH.items() if _named_on(sw) and (_named_on("machine_qa_ceo_live") or _proven(n, now))]


def _inspector_owns_reels() -> bool:
    """When HoleBot Reviewer (switches.inspector_live) is live, it owns Reel QA (zero legacy Gemini API calls).
    Disabled under TEST_HOOKS so unit tests of legacy machine_review checks stay deterministic."""
    if TEST_HOOKS:
        return False
    try:
        import reel_inspector as _RI
        return bool(_RI.inspector_live())
    except Exception:  # noqa: BLE001
        return False


def reel_mode(now=None) -> str:
    """off = machine_qa off (shadow, today's gates). person approves = machine_qa on while NO check may decide: every Reel needs a
    person's Approve, the machine's own verdicts never let a Reel post, never pause, never send it to remake. machine decides =
    machine_qa on and at least one check may decide (R-REEL-REVIEW)."""
    if not switch_on("reel"):
        return MODE_OFF
    if _inspector_owns_reels():
        return MODE_MACHINE
    return MODE_MACHINE if deciding_checks(now) else MODE_PERSON


def deciding(kind: str) -> bool:
    """This kind's machine verdicts act (clear posting, route to remake, pause): Reels only in "machine decides"; Stories and
    carousels keep their own switch."""
    return reel_mode() == MODE_MACHINE if kind == "reel" else switch_on(kind)


def paused(kind: str) -> dict | None:
    try:
        p = _load()["pause"].get(kind) or {}
    except Exception:  # noqa: BLE001
        return {"on": True, "since": _iso(), "why": "machine reviewer store unreadable"}
    return p if p.get("on") else None


fallback_on = lambda kind: bool(paused(kind))   # noqa: E731  (name used by the autopost gate)


def _person_holds(kind: str, item_id: str, file_ref) -> dict | None:
    """reviewer-decides-1201b: a person's Reject or Fix (send back) of THIS file: her flip wins over the machine's pass."""
    try:
        pd = person_decision(kind, item_id, file_ref)
    except Exception:  # noqa: BLE001
        return None
    return pd if pd and pd.get("same_file") and pd.get("decision") in ("rejected", "fix") else None


def machine_ok(kind: str, item_id: str, file_ref) -> dict | None:
    """{"by", "at", "machine": True} when this kind's switch is on AND the machine passed THIS exact file (and, while the kind is
    paused, only a pass made before the pause: already-cleared stock). Else None. A person's Approve is checked by the caller first.
    reviewer-decides-1201b, Reels: passed = decision() "pass" (an unproven fail or an unsure never blocks; "look" rides along), and
    a person's Reject or Fix of this file wins over it. machine-qa-mode-1202: Reels clear only in "machine decides"."""
    if not item_id or not file_ref or not deciding(kind):
        return None
    v = verdict(kind, item_id, file_ref)
    if kind == "reel":
        if decision(v) != "pass" or _person_holds(kind, item_id, file_ref):
            return None
    elif not v or v.get("verdict") != "pass":
        return None
    p = paused(kind)
    if p and (_ts(v.get("at")) or _now()) >= (_ts(p.get("since")) or _now()):
        return None
    out = {"by": BY, "at": v.get("at"), "machine": True}
    if kind == "reel" and look(v):
        out["look"] = gate_words(v)
    return out


def held_reason(kind: str, item_id: str, file_ref) -> str:
    """Plain words for a Reel that does not post (switch on)."""
    v = verdict(kind, item_id, file_ref)
    if kind == "reel" and reel_mode() == MODE_PERSON:   # machine-qa-mode-1202: a person approves every Reel for now
        ph = _person_holds(kind, item_id, file_ref)
        if ph:
            return (f"{ph.get('by') or 'A person'} " + ("rejected it" if ph.get("decision") == "rejected" else "sent it back to fix")
                    + " in Review")
        seen = {"pass": "it would pass it", "fail": "it would reject it"}.get(decision(v), "it has not read it yet")
        return ("Waits for Elle's or Vincent's Approve in Review: no Review check is proven on the answer key yet, so the machine"
                f" reviewer only practises ({seen})")
    if kind == "reel":   # reviewer-decides-1201b: the machine's decision, or the person's flip that overrides it
        if not v:
            return "Machine reviewer: not read yet (it never posts unread)"
        dec = decision(v)
        g = v.get("gate") or {}
        why = str(g.get("why") or "; ".join(v.get("reasons") or []))[:240]
        if dec == "fail":
            rt = v.get("routed") or {}
            return ("Machine reviewer rejected it: " + why
                    + (" (sent to remake)" if rt.get("ok") else " (it goes to remake on the reviewer's next run)")
                    + ". Elle or Vincent can Approve it in Review to post it anyway")
        if dec is None:
            return "Machine reviewer: not read under today's rules yet (it never posts unread)"
        ph = _person_holds(kind, item_id, file_ref)
        if ph:
            return (f"{ph.get('by') or 'A person'} " + ("rejected it" if ph.get("decision") == "rejected" else "sent it back to fix")
                    + " in Review: the person's decision wins over the machine's pass")
        if paused(kind):
            return "Machine reviewer paused (too many rejects or turned-down passes): new passes do not post until Vincent resumes it"
        return "Machine reviewer passed it; another check holds it"
    if paused(kind) and v and v.get("verdict") == "pass":
        return "Machine reviewer paused (too many rejects or turned-down passes): new passes do not post until Vincent resumes it"
    if not v:
        return "Machine reviewer: not read yet (it never posts unread)"
    if v.get("final") == "could_not_judge":
        return "Machine reviewer could not judge it after 2 reads: sent to remake; dropped if no remake is left"
    if v.get("verdict") == "fail":
        return "Machine reviewer rejected it: " + "; ".join(v.get("reasons") or [])[:240] + " (sent to remake)"
    return "Machine reviewer was unsure: not passed, read once more within the hour"


# ------------------------------------------------------------------------------------------------ checks (one registry per kind)
def _band_to(b: str) -> str:
    return {"CLEAN": "pass", "BROKEN": "fail"}.get(str(b), "unsure")


def check_reel_eyes(item: dict) -> dict:
    path, model = item.get("path"), item.get("model")
    if not path or not Path(str(path)).is_file():
        return {"name": "eyes", "result": "unsure", "reason": "the Reel's video file is not on the server"}
    if not model:
        return {"name": "eyes", "result": "unsure", "reason": "which model this Reel is for is not known"}
    if "eyes" in TEST_HOOKS:
        r = TEST_HOOKS["eyes"](path, model)
    else:
        try:
            p = subprocess.run(["nice", "-n", "15", PY, str(HERE / "machine_review.py"), "eyes", str(path), str(model)],
                               capture_output=True, text=True, timeout=REEL_TIMEOUT_S)
            r = json.loads(p.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            return {"name": "eyes", "result": "unsure", "reason": f"reading took over {REEL_TIMEOUT_S} s"}
        except Exception as e:  # noqa: BLE001
            return {"name": "eyes", "result": "unsure", "reason": f"the reader failed: {type(e).__name__}"}
    out = {"name": "eyes", "result": _band_to(r.get("band")), "reason": "; ".join(r.get("reasons") or []),
           "cpu_s": r.get("seconds"), "readings": r.get("readings")}
    sh = r.get("shape")
    if sh is not None:   # prepost_shape: recorded beside the verdict; it changes the outcome only with its own switch on
        out["shape"] = {"result": sh.get("result"), "reasons": sh.get("reasons"), "counted": _named_on(SHAPE_SWITCH)}
        if out["shape"]["counted"] and sh.get("result") != "pass" and out["result"] == "pass":
            out["result"], out["reason"] = "unsure", "shape: " + "; ".join(sh.get("reasons") or ["could not read"])
    return out


def _named_on(name: str) -> bool:
    if "named" in TEST_HOOKS:
        return bool(TEST_HOOKS["named"](name))
    try:
        import upstream_switches as US
        return bool(US.on(name))
    except Exception:  # noqa: BLE001
        return False


_BANKS: dict = {}


def _face(path: str, model: str) -> dict:
    """Her face on one still image: smallest distance of the largest face to her pictures + approved-Reel bank."""
    if "face" in TEST_HOOKS:
        return TEST_HOOKS["face"](path)
    import numpy as np
    from PIL import Image, ImageOps
    import qa_eyes as Q
    if model not in _BANKS:
        b = Q.load_bank(model)
        _BANKS[model] = np.concatenate([b["pics"], b["reels"]]).reshape(-1, 128)
    ref = _BANKS[model]
    if not len(ref):
        return {"error": "no reference face for this model"}
    det, sp, enc = Q._dlib()
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB"); k = 1280 / max(im.size)
    if k < 1:
        im = im.resize((int(im.width * k), int(im.height * k)))
    a = np.array(im); fs = [f for f in det(a, 1) if _readable_face(f.width() / a.shape[1])]
    if not fs:
        return {"faces": 0}
    f = max(fs, key=lambda r: r.area())
    e = np.array(enc.compute_face_descriptor(a, sp(a, f), 1), np.float32)
    return {"faces": len(fs), "dist": round(float(np.min(np.linalg.norm(ref - e, axis=1))), 3)}


MIN_FACE_W = 0.05   # MEASURED: real Story faces >= 6.3 % of the width; a false face in a flower wall 3.9 % (first live carousel run)


def _readable_face(width_frac: float) -> bool:
    return float(width_frac) >= MIN_FACE_W


def _face_result(path: str, model: str, label: str, need_face: bool, fail_bar: float | None = None) -> dict:
    if not path or not Path(str(path)).is_file():
        return {"result": "unsure", "reason": f"{label}: file not on the server"}
    if not model:
        return {"result": "unsure", "reason": f"{label}: which model it is for is not known"}
    try:
        r = _face(str(path), str(model))
    except Exception as e:  # noqa: BLE001
        return {"result": "unsure", "reason": f"{label}: face reader failed ({type(e).__name__})"}
    if r.get("error"):
        return {"result": "unsure", "reason": f"{label}: {r['error']}"}
    if not r.get("faces"):
        return ({"result": "unsure", "reason": f"{label}: her face was not found"} if need_face else {"result": "pass", "reason": ""})
    d = r["dist"]; fb = IMG["fail"] if fail_bar is None else float(fail_bar); rd = {"dist": d}
    if d >= fb:
        return {"result": "fail", "reason": f"{label}: not her face (distance {d:.2f}, bar {fb})", "dist": d, "readings": rd}
    if d >= min(IMG["unsure"], fb):
        return {"result": "unsure", "reason": f"{label}: face may not be her (distance {d:.2f})", "dist": d, "readings": rd}
    return {"result": "pass", "reason": "", "dist": d, "readings": rd}


def _story_purpose(item: dict) -> str:
    p = str((item or {}).get("purpose") or "").strip().lower()
    if p:
        return p
    iid = str((item or {}).get("id") or "")
    if iid.startswith("story:"):
        sha = iid.split(":", 1)[1]
        try:
            rp = json.loads((STATE / "repost_pipeline.json").read_text(encoding="utf-8"))
            return str(((rp.get("story_masters") or {}).get(sha) or {}).get("purpose") or "").strip().lower()
        except (OSError, ValueError):
            return ""
    return ""


def check_story_face(item: dict) -> dict:
    # R-STORY-SOURCING: scenery_daily is 0-face vetted scenery (reposted as-is, never face-swapped).
    # Exempt from face-presence verification ("her face was not found") while keeping file/model checks intact.
    need_face = _story_purpose(item) != "scenery_daily"
    return {"name": "face", **_face_result(item.get("path"), item.get("model"), "Story", need_face=need_face,
                                            fail_bar=knob_value("story", "story_face_bar"))}


def check_carousel_slides(item: dict) -> dict:
    n = len(item.get("paths") or [])
    if 2 <= n <= 10:
        return {"name": "slides", "result": "pass", "reason": ""}
    return {"name": "slides", "result": "fail" if n else "unsure", "reason": f"{n} slides (a carousel has 2-10)"}


def check_carousel_faces(item: dict) -> dict:
    fb = knob_value("carousel", "slide_face_bar")
    rs = [_face_result(p, item.get("model"), f"slide {i + 1}", need_face=False, fail_bar=fb) for i, p in enumerate(item.get("paths") or [])]
    if not rs:
        return {"name": "faces", "result": "unsure", "reason": "no slide files"}
    for want in ("fail", "unsure"):
        bad = [r["reason"] for r in rs if r["result"] == want]
        if bad:
            return {"name": "faces", "result": want, "reason": "; ".join(bad)[:300]}
    if not any("dist" in r for r in rs):
        return {"name": "faces", "result": "unsure", "reason": "her face was not found on any slide"}
    return {"name": "faces", "result": "pass", "reason": "", "readings": {"dist": max(r["dist"] for r in rs if "dist" in r)}}


SOURCE_SWITCH = "machine_qa_source"   # compare-1130: SHADOW ONLY while off (recorded beside the verdict, never decides)


def _source_of(ec_id) -> str | None:
    """The source clip this Reel was rendered from (the newest render row of its card with a file that still exists)."""
    try:
        d = json.loads((STATE / "higgsfield_step.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    rows = [r for r in (d.get("records") or {}).values() if isinstance(r, dict) and str(r.get("ec_id")) == str(ec_id)]
    for r in sorted(rows, key=lambda r: str(r.get("created_at") or ""), reverse=True):
        s = r.get("source") or {}
        for p in (s.get("clip"), s.get("path")):
            if p and Path(str(p)).is_file():
                return str(p)
    return None


def _source_code(ec_id) -> str:
    """The source Reel's code for this card (from its render rows)."""
    try:
        d = json.loads((STATE / "higgsfield_step.json").read_text(encoding="utf-8"))
        rows = [r for r in (d.get("records") or {}).values() if isinstance(r, dict) and str(r.get("ec_id")) == str(ec_id)]
        for r in sorted(rows, key=lambda r: str(r.get("created_at") or ""), reverse=True):
            c = (r.get("source") or {}).get("code")
            if c:
                return str(c)
    except (OSError, ValueError):
        pass
    return ""


def _source_input(item: dict, make_card: bool = True) -> tuple:
    """(source clip, its variables card as text) for this Reel's card; (None, "") with no source clip. vars-1130: the same card
    the director worked from (core/reel_vars); no card = the comparison as before. make_card=False (the scorer) only reads a card
    already written: no new call."""
    src = _source_of(item.get("ec_id"))
    if not src:
        return None, ""
    hint = ""
    try:
        import reel_vars as RV
        code = _source_code(item.get("ec_id"))
        hint = RV.text(RV.card(code, src) if make_card else RV.cached(code))
    except Exception:  # noqa: BLE001
        pass
    return src, hint


def _source_would(r: dict) -> bool:
    """True = the render lost something the source depends on (the source check's would-fail rule)."""
    return r.get("verdict") == "lost" or any(x.get("kept") == "no" for x in r.get("depends_on") or [])


def check_reel_source(item: dict) -> dict:
    """compare-1130 (Vincent Nov 30: "the review need to look at reel closely snd compare two of the reels"): one multimodal read
    of the source next to the render (core/reel_compare). Something the source depends on is missing = would fail.
    It decides only with its own switch on; no source, no answer or the switch off = pass, with what it saw recorded."""
    none = {"name": "source", "result": "pass", "reason": "", "readings": {"read": False}}
    try:
        if "source" in TEST_HOOKS:
            r = TEST_HOOKS["source"](item)
        else:
            path = item.get("path")
            src, hint = _source_input(item) if path and Path(str(path)).is_file() else (None, "")
            if not src:
                return {**none, "readings": {"read": False, "why": "no source clip on record for this Reel"}}
            import reel_compare as RC
            r = RC.compare(src, str(path), hint=hint)
        if not r or not r.get("ok"):
            return {**none, "readings": {"read": False, "why": "no answer from the reader"}}
        import reel_compare as RC
        bad = _source_would(r)
        counted = _named_on(SOURCE_SWITCH)
        why = RC.reason(r) or ("lost from the source: " + str(r.get("worst") or "")) if bad else ""
        return {"name": "source", "result": "fail" if bad and counted else "pass", "reason": why if bad and counted else "",
                "readings": {"read": True, "verdict": r.get("verdict"), "would": "fail" if bad else "pass", "counted": counted,
                             "why": why, "worst": r.get("worst"), "model": r.get("model"),
                             "depends_on": [{k: str(x.get(k))[:160] for k in ("thing", "in_source", "in_render", "kept")}
                                            for x in (r.get("depends_on") or [])[:5]]}}
    except Exception as e:  # noqa: BLE001  the comparison never turns a Reel down by breaking
        return {**none, "readings": {"read": False, "why": f"check failed: {type(e).__name__}"}}


FACE_GEMINI_SWITCH = "machine_qa_face_gemini"   # face-gemini-1201: SHADOW ONLY while off (recorded beside the verdict, never decides)


def check_reel_face_gemini(item: dict) -> dict:
    """face-gemini-1201 (Vincent Dec 1: the face and hair check runs on Gemini, not on local face models): one Gemini read of the
    Reel next to her 2 locked face pictures and her current hair (core/face_gemini). Off (as installed): recorded only, never
    decides, never holds. On: a clear "no" fails the Reel; unsure or no answer never holds. A test run (any TEST_HOOKS set) never
    calls Gemini unless it hooks this check."""
    none = {"name": "face_gemini", "result": "pass", "reason": ""}
    try:
        if "face_gemini" in TEST_HOOKS:
            r = TEST_HOOKS["face_gemini"](item)
        elif TEST_HOOKS:
            return {**none, "readings": {"read": False, "why": "test run: no paid call"}}
        else:
            path, model = item.get("path"), item.get("model")
            if not path or not model:
                return {**none, "readings": {"read": False, "why": "no Reel file or no model"}}
            import face_gemini as FG
            r = FG.read(str(path), model, ec_id=str(item.get("ec_id") or ""))
        import face_gemini as FG
        return {**none, **FG.review_result(r, _named_on(FACE_GEMINI_SWITCH))}
    except Exception as e:  # noqa: BLE001  the face read never turns a Reel down by breaking
        return {**none, "readings": {"read": False, "why": f"check failed: {type(e).__name__}"}}


FLAWS_SWITCH = "machine_qa_flaws"   # reel-flaws-1201: SHADOW ONLY while off (recorded beside the verdict, never decides)


def check_reel_flaws(item: dict) -> dict:
    """reel-flaws-1201: one Gemini read of the Reel with its source beside it, for glitches and a breaking background
    (core/reel_flaws). Off (as installed): recorded only. On: a clear flaw is a would-fail; gate() decides whether that fails the
    Reel alone (only a check proven on the answer key does) or sends it to Elle. No source clip or no answer = not read. A test run
    (any TEST_HOOKS set) never calls Gemini unless it hooks this check."""
    none = {"name": "flaws", "result": "pass", "reason": ""}
    try:
        if "flaws" in TEST_HOOKS:
            r = TEST_HOOKS["flaws"](item)
        elif TEST_HOOKS:
            return {**none, "readings": {"read": False, "why": "test run: no paid call"}}
        else:
            path = item.get("path")
            if not path or not Path(str(path)).is_file():
                return {**none, "readings": {"read": False, "why": "the Reel's video file is not on the server"}}
            src = _source_of(item.get("ec_id"))
            if not src:
                return {**none, "readings": {"read": False, "why": "no source clip on record for this Reel"}}
            import reel_flaws as RF
            r = RF.read(str(path), src)
        import reel_flaws as RF
        return {**none, **RF.review_result(r, _named_on(FLAWS_SWITCH))}
    except Exception as e:  # noqa: BLE001  the flaws read never turns a Reel down by breaking
        return {**none, "readings": {"read": False, "why": f"check failed: {type(e).__name__}"}}


BODY_READ_SWITCH = "machine_qa_body_read"   # body-check-1202: OFF (as installed) = no live read, nothing spent; SILENT either way


def check_reel_body(item: dict) -> dict:
    """body-check-1202 (decision A06, Vincent's Dec 2 delegation): her chest size against her 2 locked pictures and her hair length
    against her current hair (core/body_check, one Gemini read). SILENT: it always passes, it is never in the gate and never makes
    a Reel "worth a look", until it meets the bar on the answer key (core/reviewer_score "body" / "hair_length") and a later build
    wires it in. A live read only with its own switch on (off as installed). A test run never calls Gemini unless it hooks it."""
    none = {"name": "body", "result": "pass", "reason": "", "silent": True}
    try:
        if "body" in TEST_HOOKS:
            r = TEST_HOOKS["body"](item)
        elif TEST_HOOKS:
            return {**none, "readings": {"read": False, "why": "test run: no paid call"}}
        elif not _named_on(BODY_READ_SWITCH):
            return {**none, "readings": {"read": False, "why": f"live read off (switch {BODY_READ_SWITCH})"}}
        else:
            path, model = item.get("path"), item.get("model")
            if not path or not model:
                return {**none, "readings": {"read": False, "why": "no Reel file or no model"}}
            import body_check as BC
            r = BC.read(str(path), model, ec_id=str(item.get("ec_id") or ""))
        import body_check as BC
        return {**none, **BC.review_result(r)}
    except Exception as e:  # noqa: BLE001  a silent read never turns a Reel down by breaking
        return {**none, "readings": {"read": False, "why": f"check failed: {type(e).__name__}"}}


CHECKS = {"reel": [check_reel_eyes, check_reel_source, check_reel_face_gemini, check_reel_flaws, check_reel_body], "story": [check_story_face],
          "carousel": [check_carousel_slides, check_carousel_faces]}


# ------------------------------------------------------------------------------------------------ the gate (Reels): who decides
# reviewer-gate-1201 (owner rules, Dec 1): a check may decide alone only when the newest score file (core/reviewer_score) shows it
# at or above the bar, it is switched on, and no run behind that score is older than 30 days. The verdict stays what the checks
# say (shadow learning goes on); the gate is what happens, and only while machine_qa is on (route, machine_ok, review_filter).
# reviewer-decides-1201b (Vincent Dec 1): only such a proven check rejects; every other Reel passes (an unproven fail, an unsure or
# an unread check only marks it "worth a look"). Nothing is sent to Elle to decide; SKIP_SWITCH is no longer read (kept as a name).
GATE_SWITCH = {"source": SOURCE_SWITCH, "face_gemini": FACE_GEMINI_SWITCH, "flaws": FLAWS_SWITCH}   # eyes: local, never scored
SKIP_SWITCH = "machine_qa_skip_elle"   # retired Dec 1 (reviewer-decides-1201b): nothing reads it


def _proven(name: str, now=None) -> bool:
    if "proven" in TEST_HOOKS:
        return bool(TEST_HOOKS["proven"](name))
    try:
        import reviewer_score as RS
        return RS.proven(name, now)
    except Exception:  # noqa: BLE001  no score = not proven
        return False


def _would(c: dict) -> str:
    """What one check says on its own, switch or not: pass / fail / unsure. Not read = unsure."""
    rd = c.get("readings") if isinstance(c.get("readings"), dict) else {}
    if rd.get("read") is False:
        return "unsure"
    w = rd.get("would", c.get("result"))
    return w if w in ("pass", "fail", "unsure") else "unsure"


def _route(v: dict | None) -> str | None:
    return ((v or {}).get("gate") or {}).get("route")


def _scored_model(name: str, rd: dict) -> bool:
    """The answer came from the model the score is for (core/reel_compare falls back to a second model when the first fails: that
    answer was never scored, so it never decides alone). An answer that names no model is taken as the scored one."""
    m = rd.get("model")
    if not m:
        return True
    try:
        import reviewer_score as RS
        return m == RS.live_model(name)
    except Exception:  # noqa: BLE001
        return False


def gate(checks: list, now=None) -> dict:
    """reviewer-decides-1201b: {"route": "fail" (a proven, switched-on check fails it: remake) | "pass" (anything else: it may
    post), "look": True when a check that may not decide said fail or unsure, or was not read (worth a look, a flag only: it never
    holds the Reel), "why", "checks": [{name, would, switch, proven}]}."""
    rows = []
    for c in checks:
        if c.get("silent"):   # body-check-1202: a silent check is recorded only: never a reject, never a "worth a look"
            continue
        sw = GATE_SWITCH.get(c.get("name"))
        on = bool(sw) and _named_on(sw)
        rd = c.get("readings") if isinstance(c.get("readings"), dict) else {}
        rows.append({"name": c.get("name"), "would": _would(c), "switch": on,
                     "proven": on and (_named_on("machine_qa_ceo_live") or (_proven(c.get("name"), now) and _scored_model(c.get("name"), rd))),
                     "why": str(c.get("reason") or rd.get("why") or "")[:240]})
    fails = [r for r in rows if r["proven"] and r["would"] == "fail"]
    odd = [r for r in rows if r["would"] != "pass"]
    if fails:
        return {"route": "fail", "look": False, "why": "; ".join(r["why"] or r["name"] for r in fails)[:400], "checks": rows}
    if odd:
        why = "; ".join(f"{r['name']}: " + ({"fail": "would fail", "unsure": "unsure"}[r["would"]]
                                            + (f" ({r['why']})" if r["why"] else "")) for r in odd)
    else:
        why = "every check passed" if rows else "no check ran"
    return {"route": "pass", "look": bool(odd) or not rows, "why": why[:400], "checks": rows}


def decision(v: dict | None) -> str | None:
    """reviewer-decides-1201b: what the machine decided for this Reel verdict: "fail" = a proven check rejected it when it was
    judged (the verdict stands, the gate is not re-run); "pass" = anything else that was judged (routes recorded today under the
    old names "elle" / "skip" are passes); a verdict from before the gate is judged by its stored checks through today's gate;
    None = no verdict, or nothing stored to judge it by."""
    if not v:
        return None
    r = _route(v)
    if r == "fail":
        return "fail"
    if r in ("pass", "skip", "elle"):
        return "pass"
    chk = v.get("checks")
    if not chk:
        return None
    try:
        return "fail" if gate(chk)["route"] == "fail" else "pass"
    except Exception:  # noqa: BLE001  unreadable = not judged (never posts on a guess)
        return None


def look(v: dict | None) -> bool:
    """A passed Reel worth a look (a flag for Elle only; it never holds the Reel)."""
    if decision(v) != "pass":
        return False
    g = (v or {}).get("gate") or {}
    if "look" in g:
        return bool(g["look"])
    if g.get("route") == "elle":
        return True
    chk = (v or {}).get("checks")
    if g.get("route") is None and chk:
        try:
            return bool(gate(chk).get("look"))
        except Exception:  # noqa: BLE001
            return True
    return (v or {}).get("verdict") != "pass"


CHECK_WORD = {"eyes": "Face and captions (local read)", "source": "Same as the source", "face_gemini": "Her face",
              "flaws": "Glitches"}


def gate_words(v: dict | None) -> str:
    """reviewer-decides-1201b: plain words for Elle on why the machine decided as it did, each check with its own reason: a reject
    names the proven checks that failed it; a pass worth a look names the checks that said fail or unsure or were not read.
    "" = nothing to say (every check passed, or not judged)."""
    dec = decision(v)
    if dec is None:
        return ""
    g = (v or {}).get("gate") or {}
    rows = g.get("checks") if isinstance(g.get("checks"), list) and g.get("checks") else None
    if rows is None and (v or {}).get("checks"):
        try:
            rows = gate(v["checks"]).get("checks")
        except Exception:  # noqa: BLE001
            rows = None
    if not rows:   # nothing stored to name the checks by: the verdict's own reasons
        return _plain("; ".join((v or {}).get("reasons") or []))
    if dec == "fail":
        pick = [r for r in rows if r.get("proven") and r.get("would") == "fail"] or [r for r in rows if r.get("would") == "fail"]
    else:
        pick = [r for r in rows if r.get("would") != "pass"]
    out = []
    for r in pick:
        w = CHECK_WORD.get(r.get("name"), str(r.get("name") or "a check"))
        why = _plain(r.get("why") or "") or {"fail": "would fail", "unsure": "unsure or not read"}.get(r.get("would"), "")
        out.append(f"{w}: {why}" if why else w)
    return "; ".join(out)[:300]


def _passed(v: dict | None) -> bool:
    """What the machine passed: Reels by their decision (reviewer-decides-1201b), Stories / carousels by the bare verdict."""
    if (v or {}).get("kind") == "reel":
        return decision(v) == "pass"
    return (v or {}).get("verdict") == "pass"


def decided_alone(v: dict | None) -> str | None:
    """reviewer-decides-1201b: "pass" = the machine passed it (it may post); "fail" = rejected and sent to remake (or dropped);
    None = not judged, or a reject not yet routed (machine_qa was off when it was judged)."""
    dec = decision(v)
    if dec == "fail":
        rt = (v or {}).get("routed") or {}
        return "fail" if rt.get("ok") and rt.get("to") in ("remake", "dropped") else None
    return dec


def judge(kind: str, item: dict) -> dict:
    """Run every check of this kind. Never a pass on an error, a missing input or no check at all."""
    t0 = time.time(); out = []
    for fn in CHECKS.get(kind) or []:
        try:
            r = fn(item)
        except Exception as e:  # noqa: BLE001
            r = {"name": getattr(fn, "__name__", "check"), "result": "unsure", "reason": f"check failed: {type(e).__name__}"}
        if r.get("result") not in ("pass", "fail", "unsure"):
            r = {**r, "result": "unsure", "reason": (r.get("reason") or "") + " (no clear answer)"}
        out.append(r)
    res = [r["result"] for r in out]
    v = "fail" if "fail" in res else ("unsure" if ("unsure" in res or not res) else "pass")
    reasons = [r["reason"] for r in out if r["result"] != "pass" and r.get("reason")] or ([] if v == "pass" else ["no check ran"])
    cpu = sum(float(r.get("cpu_s") or 0) for r in out)
    res = {"verdict": v, "reasons": reasons, "checks": [{k: r.get(k) for k in ("name", "result", "reason", "readings", "shape", "silent") if k in r}
                                                        for r in out],
           "wall_s": round(time.time() - t0, 1), "cpu_s": round(cpu, 1), "paid_calls": 0, "usd": 0.0, "model": item.get("model")}
    if kind == "reel":
        try:
            res["gate"] = gate(out)
        except Exception as e:  # noqa: BLE001  a broken gate never clears a Reel: decision() re-runs it on the stored checks
            res["gate"] = {"route": "error", "why": f"gate failed: {type(e).__name__}", "checks": []}
    return res


# ------------------------------------------------------------------------------------------------ what is waiting to be judged
def _url_path(url: str) -> str | None:
    """A signed /media/h/ link carries its local file in its first part (base64 JSON {"p": path})."""
    try:
        seg = str(url).split("/media/h/", 1)[1].split(".", 1)[0]
        p = json.loads(base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4)))["p"]
        return p if Path(p).is_file() else None
    except Exception:  # noqa: BLE001
        return None


def _model_of(profile_id) -> str | None:
    try:
        import cluster_bank as CB
        return CB.model_of_account(profile_id)
    except Exception:  # noqa: BLE001
        return None


def _only_model() -> str | None:
    """Stories / carousels carry no model yet: the one live model, else unknown (= not passed)."""
    try:
        import models as M
        live = [k for k, v in M.load()["models"].items() if v.get("status") == "live"]
        return live[0] if len(live) == 1 else None
    except Exception:  # noqa: BLE001
        return None


def pending_reels(now: datetime | None = None) -> list[dict]:
    import reel_workspace as RW
    import review_queue as RQ
    now = now or _now(); out = []
    for card in RW._read()["cards"]:
        work = card.get("workspace") or {}
        if work.get("deleted_at") or work.get("archived_at"):
            continue
        for v in card.get("variants") or []:
            o = v.get("output")
            at = _ts(v.get("completed_at"))
            if not o or v.get("published_url") or not at or (NEW_DAYS and at < now - timedelta(days=NEW_DAYS)):
                continue
            p = RQ._local(o)
            out.append({"id": v["id"], "ec_id": card["id"], "file_ref": o, "path": str(p) if p else None,
                        "model": _model_of(work.get("profile_id")), "done_at": _iso(at)})
    out.sort(key=lambda i: i["done_at"], reverse=True)   # read-all-1202: newest first, so the old backlog never delays a fresh Reel
    return out


def _list_snapshot() -> dict | None:
    d = STATE / "review_list_cache"
    try:
        fs = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime)
        if not fs or time.time() - fs[-1].stat().st_mtime > LIST_MAX_AGE_S:
            return None
        return json.loads(fs[-1].read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None


_VIEWS: dict = {}


def _content_view(kind: str) -> dict:
    """The waiting Stories / carousels: the Review list snapshot when fresh, else the Review views built here (once per run).
    MEASURED Nov 29: the snapshot is only refreshed when someone opens Review (13 h old on the first live run)."""
    name = "stories" if kind == "story" else "carousels"
    snap = _list_snapshot()
    if snap and isinstance(snap.get(name), dict):
        return snap[name]
    if name not in _VIEWS:
        import review_queue as RQ
        _VIEWS[name] = (RQ.stories_view if kind == "story" else RQ.carousels_view)("Elle")
    return _VIEWS[name] or {}


def _valid_model(val, account=None) -> str | None:
    """modelfix-1210: validate creator model_id against models.json so image engines (SEEDREAM_V5_PRO) never pass as a model,
    and multi-model live carousels/stories keep working once M2+ goes live."""
    try:
        import models as _MD
        known = {str(k).strip().upper(): str(k) for k in (_MD.load().get("models") or {}).keys()}
    except Exception:
        known = {}
    cand = str(val or "").strip().upper()
    if cand and cand in known:
        return known[cand]
    if account:
        m = _model_of(account)
        if m and (not known or str(m).strip().upper() in known):
            return m
    return _only_model() or (known.get("M1") if known else None)


def pending_content(kind: str) -> list[dict]:
    tab = _content_view(kind)
    out = []
    for it in tab.get("items") or []:
        if not it.get("both") or it.get("test"):
            continue
        mid = _valid_model(it.get("model"), it.get("profile_id") or it.get("account"))
        if kind == "story":
            out.append({"id": it["key"], "file_ref": list(it["both"]), "path": _url_path(it.get("image")),
                        "model": mid, "purpose": it.get("purpose")})
        else:
            job = str(it.get("job_id") or str(it["key"]).split(":", 1)[1])
            out.append({"id": f"carousel:{job}|{it.get('ec_id') or ''}", "ec_id": it.get("ec_id") or "", "page_key": it["key"],
                        "file_ref": list(it["both"]), "model": mid,
                        "paths": [_url_path(s.get("url")) for s in it.get("slides") or []]})
    return out


# ------------------------------------------------------------------------------------------------ the people side
def person_decision(kind: str, item_id: str, file_ref) -> dict | None:
    """What a PERSON decided for this item: {"decision": approved|rejected|fix, "by", "at", "same_file"} or None (the machine's own
    routed decisions are not a person's)."""
    try:
        if kind == "reel":
            import review_queue as RQ
            it = (RQ._store().get("items") or {}).get(str(item_id)) or {}
            dec = {"approved": "approved", "rejected": "rejected", "sent_back": "fix", "sent_back_dry": "fix",
                   "redo_ready": "fix"}.get(it.get("state"))
            if not dec or not it.get("by") or it.get("by") == BY:
                return None
            return {"decision": dec, "by": it.get("by"), "at": it.get("at"),
                    "same_file": str(it.get("output") or it.get("held_output") or "") == str(file_ref)}
        import content_ok as CO
        rec = (CO.load().get("items") or {}).get(str(item_id)) or {}
        dec = {"approved": "approved", "skipped": "rejected", "fix": "fix"}.get(rec.get("state"))
        if not dec or rec.get("by") == BY:
            return None
        return {"decision": dec, "by": rec.get("by"), "at": rec.get("at"), "same_file": list(rec.get("both") or []) == list(file_ref or [])}
    except Exception:  # noqa: BLE001
        return None


def route(kind: str, item: dict, v: dict) -> dict | None:
    """Switch ON only, once per file. A reject or a could-not-judge goes to the EXISTING remake path inside its caps:
    Reels -> review_queue.sendback (held; one Producer redo per send-back, REDO cap); Stories / carousels -> review_queue.content_decide
    "fix" (maker remakes, FIX_CAP), and once no remake is left -> "reject" (dropped for good, counted). Never a person queue.
    reviewer-gate-1201 / reviewer-decides-1201b: a Reel goes to remake only when the machine rejected it (decision "fail": a proven
    check failed it); everything else, could not judge included, passes (it may post; nothing waits for Elle)."""
    if kind == "reel":
        final = decision(v) == "fail"
    else:
        final = v.get("verdict") == "fail" or v.get("final") == "could_not_judge"
    if not final or not deciding(kind):   # machine-qa-mode-1202: never a remake while a person approves every Reel
        return None
    if person_decision(kind, item["id"], item["file_ref"]):
        return {"skipped": "a person already decided"}
    if kind == "story" and _story_purpose(item) == "scenery_daily":
        return {"skipped": "scenery_daily is never an image-producer remake"}
    why = (str((v.get("gate") or {}).get("why") or "") if kind == "reel" else "") or "; ".join(v.get("reasons") or [])
    note = ("Machine reviewer: " + ("could not judge: " if v.get("verdict") != "fail" else "") + why)[:400]
    try:
        import review_queue as RQ
        if kind == "reel":
            r = RQ.sendback(BY, item["id"], item.get("ec_id") or "", reasons=["other"], note=note)
            plan = r.get("plan") or {}
            dropped = "no redo left" in str(plan.get("redo") or "")
            return {"to": "remake", "ok": bool(r.get("ok")), "dropped": dropped, "message": str(r.get("message") or r.get("error"))[:200]}
        page_key = item.get("page_key") or item["id"]
        r = RQ.content_decide(BY, page_key, item.get("ec_id") or "", "fix", note=note, reasons=["other"])
        if not r.get("ok") and "Fix" in str(r.get("error") or "") and "left" in str(r.get("error") or ""):
            r = RQ.content_decide(BY, page_key, item.get("ec_id") or "", "reject", note=note + " (no remake left)", reasons=["other"])
            return {"to": "dropped", "ok": bool(r.get("ok")), "dropped": True, "message": str(r.get("message") or r.get("error"))[:200]}
        return {"to": "remake", "ok": bool(r.get("ok")), "message": str(r.get("message") or r.get("error"))[:200]}
    except Exception as e:  # noqa: BLE001
        return {"to": "remake", "ok": False, "message": f"{type(e).__name__}: {str(e)[:120]}"}


# ------------------------------------------------------------------------------------------------ run
USFIT_PER_RUN = 2   # TARGET (review2-1202, D08): code US-fit reads of older finished Reels per run; core/usfit_read caps 20 a day


def usfit_backfill(now: datetime | None = None, n: int | None = None, dry: bool = False):
    """review2-1202 (D08; Vincent Dec 1 2026 "Yes, switch on"): the unposted Reels this reviewer reads (pending_reels) get their
    code US-fit read (core/usfit_read.backfill, behind its own switch and day cap); a Reel a person rejected is not read."""
    import usfit_read as UR
    if not UR.is_on():
        return None

    def keep(i):
        return (person_decision("reel", i["id"], i["file_ref"]) or {}).get("decision") != "rejected"
    return UR.backfill(pending_reels(now), n=USFIT_PER_RUN if n is None else n, dry=dry, keep=keep)


def timer_run(kinds=KINDS, limit: dict | None = None) -> dict:
    """review2-1202: what the reviewer's timer runs (CLI "run"): run(), then, when Reels were in it, the code US-fit backfill.
    Kept out of run() on purpose: tests call run() on their own temp state and must never reach a paid read."""
    res = run(kinds, limit)
    if "reel" in kinds:
        try:
            res["usfit_backfill"] = usfit_backfill()
        except Exception as e:  # noqa: BLE001  never stops the reviewer
            res["usfit_backfill"] = f"{type(e).__name__}: {str(e)[:120]}"
        try:   # review2-1202 (C-SL18, A27): the label reader's weekly blind re-read of 10 Reels (own switch, once a week, load < 20)
            import blind_reread as BR
            br = BR.tick(log=lambda *_: None)
            if br is not None:
                res["blind_reread"] = {k: br.get(k) for k in ("week", "read", "agree", "rate", "stopped", "skipped") if k in br}
        except Exception as e:  # noqa: BLE001  never stops the reviewer
            res["blind_reread"] = f"{type(e).__name__}: {str(e)[:120]}"
    return res


def run(kinds=KINDS, limit: dict | None = None, now: datetime | None = None) -> dict:
    """Judge new items once each, re-read unsure ones once; route (switch on); check the pause. Shadow when the switch is off."""
    now = now or _now(); lim = {**LIMIT, **(limit or {})}; res = {}
    for kind in kinds:
        if kind == "reel" and _inspector_owns_reels():
            res[kind] = {"waiting": 0, "judged": [], "switch": switch_on(kind), "via": "holebot_reviewer"}
            continue
        try:
            items = pending_reels(now) if kind == "reel" else pending_content(kind)
        except Exception as e:  # noqa: BLE001
            res[kind] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
            continue
        seen = _load()["verdicts"]
        todo = []
        for i in items:
            cur = seen.get(_vk(kind, i["id"], i["file_ref"]))
            if cur is None:
                todo.append((i, False))
            elif (cur.get("verdict") == "unsure" and int(cur.get("reads") or 1) < READS
                  and (_ts(cur.get("at")) or now) <= now - timedelta(minutes=RETRY_AFTER_MIN)):
                todo.append((i, True))
        done = []
        for it, again in todo[: lim[kind]]:
            v = judge(kind, it)
            v["person_first"] = person_decision(kind, it["id"], it["file_ref"])
            v["media"] = it.get("path") if kind != "carousel" else (it.get("paths") or [None])[0]
            if kind == "carousel":
                v["media_all"] = [x for x in it.get("paths") or [] if x]   # every slide, for the big view
            row = reread(kind, it["id"], it["file_ref"], v) if again else record(kind, it["id"], it["file_ref"], v)[0]
            if row and not row.get("routed"):
                rt = route(kind, it, row)
                if rt:
                    with _locked() as d:
                        d["verdicts"][_vk(kind, it["id"], it["file_ref"])]["routed"] = {**rt, "at": _iso()}
            done.append((it["id"], (row or {}).get("verdict")))
        late = []
        if kind == "reel" and deciding(kind):   # reviewer-decides-1201b: a reject judged while machine_qa was off goes to remake now
            judged = {x[0] for x in done}
            for it in items:
                if len(late) >= lim[kind]:
                    break
                k = _vk(kind, it["id"], it["file_ref"])
                row = seen.get(k)
                if it["id"] in judged or not row or row.get("routed") or decision(row) != "fail":
                    continue
                rt = route(kind, it, row)
                if rt:
                    with _locked() as d:
                        d["verdicts"][k]["routed"] = {**rt, "at": _iso(), "late": True}
                    late.append(it["id"])
        res[kind] = {"waiting": len(items), "judged": done, "switch": switch_on(kind), **({"routed_late": late} if late else {})}
    try:
        feedback_scan()
        res["pause"] = check_pause(now)
    except Exception as e:  # noqa: BLE001
        res["pause_error"] = f"{type(e).__name__}"
    try:
        res["derived_tags_added"] = backfill_derived()
        res["daily_rows"] = write_daily(now)
    except Exception as e:  # noqa: BLE001
        res["loop_error"] = f"{type(e).__name__}: {str(e)[:120]}"
    return res


# ------------------------------------------------------------------------------------------------ outputs + feedback (after the fact)
def outputs(period: str = "week", kind: str | None = None, random_n: int | None = None, now: datetime | None = None) -> list[dict]:
    """Everything the machine passed and rejected in the period (today / week = last 7 days), newest first, with its people's
    feedback. random_n = "show me a random few". Blocks nothing and posts nothing."""
    now = now or _now(); d = _load()
    start = (now.replace(hour=0, minute=0, second=0, microsecond=0) if period == "today" else now - timedelta(days=7))
    rows = []
    for k, v in d["verdicts"].items():
        if kind and v.get("kind") != kind:
            continue
        if (_ts(v.get("at")) or now) < start:
            continue
        dec = decision(v) if v.get("kind") == "reel" else None   # reviewer-decides-1201b: a Reel's label is what the machine decided
        label = ({"pass": "passed", "fail": "rejected"}.get(dec) or "not judged yet" if v.get("kind") == "reel" else
                 "machine could not judge" if v.get("final") == "could_not_judge" else
                 {"pass": "passed", "fail": "rejected", "unsure": "unsure, read again"}.get(v.get("verdict"), v.get("verdict")))
        rows.append({"vkey": k, "kind": v["kind"], "id": v["id"], "file_ref": v.get("file_ref"), "verdict": v.get("verdict"),
                     "label": label, "reasons": v.get("reasons"), "at": v.get("at"), "routed": v.get("routed"),
                     "route": dec, "look": look(v) if dec else False, "feedback": d["feedback"].get(k) or []})
    rows.sort(key=lambda r: r["at"] or "", reverse=True)
    if random_n:
        rows = random.Random().sample(rows, min(int(random_n), len(rows)))
    return rows


def feedback(person: str, vk: str, thumb: str | None = None, comment: str = "", via: str = "outputs") -> dict:
    """Elle or Vincent after the fact: thumb "up" / "down" / None + a comment. Down or a comment on a pass = MISSED fault; up on a
    reject (or could-not-judge) = FALSE ALARM. Both join the backtest set. One entry per person per item (a second one replaces it)."""
    if person not in PEOPLE:
        return {"ok": False, "error": "only Elle or Vincent"}
    if thumb not in ("up", "down", None) or (thumb is None and not str(comment).strip()):
        return {"ok": False, "error": "thumbs up, thumbs down, or a comment"}
    with _locked() as d:
        v = d["verdicts"].get(vk)
        if not v:
            return {"ok": False, "error": "no machine verdict for this item"}
        fb = {"by": person, "thumb": thumb, "comment": str(comment)[:600], "at": _iso(), "via": via, "kind": v["kind"]}
        d["feedback"][vk] = [x for x in d["feedback"].get(vk) or [] if x.get("by") != person] + [fb]
        passed = _passed(v)   # reviewer-decides-1201b: a Reel by what the machine decided, not the bare verdict
        entry = {"vkey": vk, "kind": v["kind"], "id": v["id"], "file_ref": v.get("file_ref"), "by": person, "at": fb["at"],
                 "comment": fb["comment"], "machine": (decision(v) if v.get("kind") == "reel" else v.get("verdict")),
                 "machine_reasons": v.get("reasons"), "checks": v.get("checks")}
        for lst in ("missed", "false_alarms"):
            d[lst] = [x for x in d[lst] if not (x["vkey"] == vk and x["by"] == person)]
        if passed and (thumb == "down" or (thumb is None and fb["comment"])):
            d["missed"].append(entry); kind = "missed fault"
        elif not passed and thumb == "up":
            d["false_alarms"].append(entry); kind = "false alarm"
        else:
            kind = "agrees"
    return {"ok": True, "counted_as": kind, "feedback": fb}


def feedback_scan() -> int:
    """A person who decides an item the machine already judged, in the normal Review buttons, is feedback too (same file).
    reviewer-decides-1201b: a Reel decision that goes against the machine's (Approve on a reject, Reject / Fix on a pass) is a FLIP:
    one row in "flips" (+ the log), answer-key data beside the missed / false-alarm lists. Her decision itself wins in machine_ok
    and review_queue; the answer key (core/face_gemini.answer_key) reads it from review_log."""
    n = 0; d = _load()
    for vk, v in list(d["verdicts"].items()):
        if any((x.get("via") == "review") for x in d["feedback"].get(vk) or []):
            continue
        pd = person_decision(v["kind"], v["id"], v.get("file_ref"))
        if pd and pd.get("same_file") and pd.get("by") in PEOPLE:
            approved = pd["decision"] == "approved"
            r = feedback(pd["by"], vk, "up" if approved else "down", comment=f"{pd['decision']} in Review", via="review")
            n += bool(r.get("ok"))
            dec = decision(v) if v.get("kind") == "reel" else None
            if dec and approved != (dec == "pass"):
                row = {"vkey": vk, "kind": "reel", "id": v["id"], "file_ref": v.get("file_ref"), "machine": dec,
                       "person": pd["decision"], "by": pd["by"], "person_at": pd.get("at"), "at": _iso(),
                       "why": str(((v.get("gate") or {}).get("why")) or "; ".join(v.get("reasons") or []))[:300]}
                with _locked() as dd:
                    if not any(x.get("vkey") == vk and x.get("by") == pd["by"] for x in dd["flips"]):
                        dd["flips"].append(row)
                        dd["flips"] = dd["flips"][-2000:]
                _append(LOG, {**row, "flip": True})
    return n


def agreement_rate(kind: str, days: int, now: datetime | None = None, keep=None, since: datetime | None = None) -> dict:
    """Rated items of this kind in the window: how many people agreed with the machine. passes_down / rejects_up separately.
    keep(verdict) -> bool limits it to some verdicts (check_pause: the Reels the machine decided alone)."""
    now = now or _now(); d = _load(); rated = pd_ = ru = pr = 0
    start = now - timedelta(days=days)
    if since is not None and since > start:
        start = since
    for vk, fbs in d["feedback"].items():
        v = d["verdicts"].get(vk) or {}
        if v.get("kind") != kind or (keep is not None and not keep(v)):
            continue
        for fb in fbs:
            if (_ts(fb.get("at")) or now) < start or fb.get("thumb") is None and not fb.get("comment"):
                continue
            rated += 1
            if _passed(v):
                pr += 1
                pd_ += int(fb.get("thumb") == "down" or (fb.get("thumb") is None and bool(fb.get("comment"))))
            else:
                ru += int(fb.get("thumb") == "up")
    bad = pd_ + ru
    return {"rated": rated, "rated_passes": pr, "passes_turned_down": pd_, "rejects_turned_up": ru,
            "agree": (round(1 - bad / rated, 3) if rated else None)}


RESUME_REFUSED = ("Refused: no Review check is proven on the answer key and switched on yet, so a Resume would let unproven passes"
                  " post. Every Reel waits for Elle's or Vincent's Approve until a check passes its score (R-MACHINE-QA).")


def pause_card(kind: str, why: str, mode: str | None = None) -> dict:
    """machine-qa-mode-1202: the pause card's words. Reels while no check may decide: no Resume (it is refused, R-MACHINE-QA)."""
    noun = {"reel": "Reels", "story": "Stories", "carousel": "carousels"}[kind]
    why = str(why or "").rstrip(". ")
    if kind == "reel" and (mode or reel_mode()) != MODE_MACHINE:
        return {"details": (f"{why}. The machine reviewer only practises: no Review check is proven on the answer key and switched"
                            " on yet, so every Reel waits for Elle's or Vincent's Approve in Review and the machine's own passes"
                            " never let a Reel post. Resume is refused until at least one check passes its score (R-MACHINE-QA)."),
                "asks_for": ["Nothing to press: Elle or Vincent approve each Reel in Review"],
                "recommendation": "Nothing to press now. The reviewer can be resumed only after a Review check passes its score."}
    return {"details": why + ". New passes do not post; already-cleared ones still do; nothing waits in a person queue.",
            "asks_for": [f"Look at this week's {noun} outputs and resume (python core/machine_review.py resume {kind})",
                         f"Leave it paused: no new {noun} post"],
            "recommendation": "Look at the rejected and turned-down items first, then resume."}


def _raise_card(kind: str, why: str, now: datetime) -> str | None:
    day = now.strftime("%Y-%m-%d")
    if "card" in TEST_HOOKS:
        return TEST_HOOKS["card"](kind=kind, why=why, key=f"mrpause:{kind}:{day}")
    try:
        import problems as PB
        noun = {"reel": "Reels", "story": "Stories", "carousel": "carousels"}[kind]
        c = pause_card(kind, why)
        r = PB.log(title=f"Machine reviewer paused for {noun}", owner="ceo", raised_by="Machine reviewer", kind="decision",
                   details=c["details"], asks_for=c["asks_for"], recommendation=c["recommendation"], severity="normal", due=day,
                   key=f"mrpause:{kind}:{day}", actor="machine reviewer", request_id=f"mrpause-{kind}-{day}")
        return (r.get("problem") or {}).get("id")
    except Exception as e:  # noqa: BLE001
        return f"card failed: {type(e).__name__}"


def sync_pause_card(pb=None) -> int:
    """machine-qa-mode-1202: an open pause card (key mrpause:<kind>:<day>) says what is true now; its words are rewritten once when
    they differ (one history note). pb = the problems module (tests pass one on a temp board); without it, only the live reviewer
    (no test hooks, the live state folder) touches the live board. Returns how many cards were rewritten."""
    if pb is None:
        if TEST_HOOKS or STATE.resolve() != (ROOT / "state").resolve():
            return 0
        import problems as pb
    store = _load()
    n = 0
    with pb._Locked():
        d = pb._read()
        for p in d["problems"]:
            key = str(p.get("key") or "")
            kind = key.split(":")[1] if key.startswith("mrpause:") and key.count(":") >= 2 else None
            if kind not in KINDS or p.get("status") not in ("open", "parked"):
                continue
            why = ((store.get("pause") or {}).get(kind) or {}).get("why") or str(p.get("details") or "").split(". ")[0]
            want = pause_card(kind, why)
            if all(p.get(k) == v for k, v in want.items()):
                continue
            p.update(want)
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            p["updated_at"] = now
            p.setdefault("history", []).append({"at": now, "action": "note", "by": "machine reviewer",
                                                "note": "words updated: " + (reel_mode() if kind == "reel" else "switch")})
            n += 1
        if n:
            pb._write(d)
    return n


def check_pause(now: datetime | None = None) -> dict:
    """PAUSE rules (a) a bad day, (b) people disagree with passes. Pausing records once + ONE card (switch on only; shadow just
    records "would pause"). Reels: counted on what the machine decided (reviewer-decides-1201b: every judged Reel, pass or reject).
    resumefix-1210: after a human resume(kind), clamp 24h and 7d pause windows to resumed_at so pre-resume history never re-pauses it."""
    now = now or _now(); out = {}; d = _load()
    for kind in KINDS:
        pinfo = (d.get("pause") or {}).get(kind) or {}
        resumed_at = _ts(pinfo.get("at")) if (not pinfo.get("on") and pinfo.get("at")) else None
        day_start = now - timedelta(hours=24)
        if resumed_at is not None and resumed_at > day_start:
            day_start = resumed_at
        day = [v for v in d["verdicts"].values() if v.get("kind") == kind and (_ts(v.get("at")) or now) >= day_start]
        if kind == "reel":   # reviewer-decides-1201b: the machine decides every Reel it judged
            day = [v for v in day if decision(v) is not None]
            badn = sum(1 for v in day if decision(v) == "fail")
            r = agreement_rate(kind, PAUSE["rated_days"], now, keep=lambda v: decision(v) == "pass", since=resumed_at)
        else:
            badn = sum(1 for v in day if v.get("verdict") != "pass")
            r = agreement_rate(kind, PAUSE["rated_days"], now, since=resumed_at)
        why = None
        if len(day) >= PAUSE["day_min_items"] and badn / len(day) > PAUSE["day_bad_share"]:
            why = f"{badn} of {len(day)} {kind} items in 24 h were rejected or could not be judged (limit {PAUSE['day_bad_share']:.0%})"
        elif r["rated_passes"] >= PAUSE["rated_min"] and r["passes_turned_down"] / r["rated_passes"] > PAUSE["rated_bad_share"]:
            why = (f"people turned down {r['passes_turned_down']} of {r['rated_passes']} rated {kind} passes in {PAUSE['rated_days']} "
                   f"days (limit {PAUSE['rated_bad_share']:.0%})")
        on = deciding(kind)   # machine-qa-mode-1202: while a person approves every Reel, a bad week is recorded, never a pause
        if why and not paused(kind):
            if on:
                with _locked() as dd:
                    dd["pause"][kind] = {"on": True, "since": _iso(now), "why": why}
                card = _raise_card(kind, why, now)
                _append(ALARMS, {"at": _iso(now), "kind": kind, "alarm": "machine reviewer paused", "why": why, "card": card})
            else:
                with _locked() as dd:
                    dd.setdefault("would_pause", {})[kind] = {"at": _iso(now), "why": why}
        out[kind] = {"day_items": len(day), "day_bad": badn, **r, "paused": bool(paused(kind)), "why": why}
    try:   # machine-qa-mode-1202: an open pause card keeps saying what is true now (no Resume while a person approves every Reel)
        sync_pause_card()
    except Exception:  # noqa: BLE001  the words of a card never stop the reviewer
        pass
    return out


def resume(kind: str, person: str = "Vincent") -> dict:
    """Only a person ends a pause. machine-qa-mode-1202: for Reels, refused (the pause stays) until a check may decide."""
    if kind == "reel" and not deciding_checks():
        return {"ok": False, "kind": kind, "error": RESUME_REFUSED}
    now_iso = _iso()
    with _locked() as d:
        p = d["pause"].get(kind)
        d["pause"][kind] = {"on": False, "resumed_by": person, "at": now_iso, "was": p}
    if not TEST_HOOKS and STATE.resolve() == (ROOT / "state").resolve():
        try:
            import problems as pb
            with pb._Locked():
                pd = pb._read()
                changed = False
                for card in pd.get("problems") or []:
                    key = str(card.get("key") or "")
                    if key.startswith(f"mrpause:{kind}:") and card.get("status") in ("open", "parked"):
                        card["status"] = "closed"
                        card["closed_at"] = now_iso
                        card["updated_at"] = now_iso
                        card.setdefault("history", []).append({"at": now_iso, "action": "closed", "by": person,
                                                               "note": f"resumed by {person}"})
                        changed = True
                if changed:
                    pb._write(pd)
        except Exception:
            pass
    return {"ok": True, "kind": kind}


def report(now: datetime | None = None) -> dict:
    """Weekly: per kind the agreement (7 and 30 days), counts, top machine reasons for rejects, people's top comments."""
    now = now or _now(); d = _load(); out = {}
    for kind in KINDS:
        wk = outputs("week", kind, now=now)
        reasons = {}
        for r in wk:
            if r["verdict"] != "pass":
                for x in r["reasons"] or []:
                    key = x.split("(")[0].split(" around ")[0].strip()[:80]
                    reasons[key] = reasons.get(key, 0) + 1
        comments = [x["comment"] for x in d["missed"] + d["false_alarms"] if x["kind"] == kind
                    and (_ts(x["at"]) or now) >= now - timedelta(days=7) and x.get("comment")]
        out[kind] = {"passed": sum(r["label"] == "passed" for r in wk), "rejected": sum(r["label"] == "rejected" for r in wk),
                     "could_not_judge": sum(r["label"] == "machine could not judge" for r in wk),
                     "agree_7d": agreement_rate(kind, 7, now), "agree_30d": agreement_rate(kind, 30, now),
                     "top_reject_reasons": sorted(reasons.items(), key=lambda kv: -kv[1])[:5], "people_comments": comments[:10],
                     "missed_total": sum(1 for x in d["missed"] if x["kind"] == kind),
                     "false_alarms_total": sum(1 for x in d["false_alarms"] if x["kind"] == kind)}
    rd = ready(now)
    waiting = sorted(str(x) for x in PROPOSALS.glob("*.json")) if PROPOSALS.is_dir() else []
    applied = {h.get("proposal") for h in _knobs()["history"]}
    for kind in KINDS:
        f = faults(kind); a = agreement_rate(kind, 7, now)
        w = [x for x in waiting if Path(x).name.startswith(kind + "-") and x not in applied]
        out[kind]["summary"] = {"agreement": a["agree"], "rated_7d": a["rated"], "top_reasons": [e["tag"] for e in f["tags"][:3]],
                                "top_uncovered": f["top_uncovered"], "proposal_waiting": w[-1] if w else None,
                                "status": rd[kind]["status"], "why": rd[kind]["why"]}
    return out



# ------------------------------------------------------------------------------------------------ switch-on bar (never switches)
# The coordinator's bar for switching a kind on (Nov 29). DEFAULTS, the owner may change them.
READY_BAR = {"min_rated": 10, "max_pass_turned_down": 0.10, "max_false_alarm": 0.10,
             "note": "defaults (coordinator Nov 29): >= 10 person-rated items, <= 1 in 10 passes turned down, <= 1 in 10 false alarms"}


# ------------------------------------------------------------------------------------------------ outputs view (COO HUD Review)
KIND_WORD = {"reel": "Reel", "story": "Story", "carousel": "Carousel"}
WORDS_ON = "Outputs · look when you like, comment"
WORDS_SHADOW = "Practice: people still decide"


def _plain(reason: str) -> str:
    """One plain line: no numbers in brackets, no ids."""
    import re
    return re.sub(r"\s*\([^)]*\)", "", str(reason or "")).strip()[:160]


def _media(row: dict):
    """(thumbnail link, big link, slide links) for one output: signed /media/h/ links through the Review queue's own helpers.
    Reel: the video; Story: the full-size picture; carousel: every slide."""
    try:
        import review_queue as RQ
        v = _load()["verdicts"].get(row["vkey"]) or {}
        src = v.get("media")
        if row["kind"] == "reel" and not src:
            p = RQ._local(row.get("file_ref"))
            src = str(p) if p else None
        if not src or not Path(src).is_file():
            return None, None, []
        key = "mr-" + hashlib.sha1(row["vkey"].encode()).hexdigest()[:12]
        th = RQ._sign(RQ._thumb(Path(src), key, video=row["kind"] == "reel"))
        big = RQ._sign(RQ._placed(Path(src), "mr/" + key + Path(src).suffix))
        slides = []
        if row["kind"] == "carousel":
            for i, sp in enumerate(v.get("media_all") or [src]):
                if sp and Path(sp).is_file():
                    slides.append(RQ._sign(RQ._placed(Path(sp), f"mr/{key}-{i + 1}{Path(sp).suffix}")))
        return th, big, [x for x in slides if x]
    except Exception:  # noqa: BLE001
        return None, None, []


def outputs_card(media=None, now: datetime | None = None, limit: int = 30) -> dict:
    """The outputs view inside Elle's Review: this week's machine verdicts, newest first, picture-first, one plain reason, the mark
    as a word + colour, the person's call beside it while the kind is in practice (shadow). Blocks and posts nothing."""
    now = now or _now(); media = media or _media
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    on = {k: deciding(k) for k in KINDS}   # machine-qa-mode-1202: Reels in "person approves" show as practice
    items = []
    vs = _load()["verdicts"]
    for r in outputs("week", now=now)[:limit]:
        reason = _plain((r.get("reasons") or [""])[0]) if r["verdict"] != "pass" else ""
        if r["kind"] == "reel":   # reviewer-decides-1201b: what the machine decided; "worth a look" is a flag, never a hold
            mark, tone = {"passed": ("passed", "ok"), "rejected": ("rejected", "bad")}.get(r["label"], ("not judged yet", "hold"))
            v = vs.get(r["vkey"]) or {}
            reason = gate_words(v) if r["label"] == "rejected" or r.get("look") else ""
        elif r["label"] == "machine could not judge":
            mark, tone = "could not judge", "hold"
        elif r["verdict"] == "pass":
            mark, tone = "passed", "ok"
        elif r["verdict"] == "fail":
            mark, tone = "rejected", "bad"
        else:
            mark, tone = "not passed yet", "hold"
        pd = person_decision(r["kind"], r["id"], r["file_ref"])
        person = (f"{pd['by']} {pd['decision'] if pd['decision'] != 'fix' else 'sent it to fix'}" if pd and pd.get("same_file")
                  else "not decided yet")
        m = media(r)
        th, play, slides = (m + ([],))[:3] if len(m) == 2 else m
        items.append({"vkey": r["vkey"], "id": r["id"], "kind": r["kind"], "kind_word": KIND_WORD.get(r["kind"], r["kind"]),
                      "mark": mark, "tone": tone, "reason": reason, "look": bool(r.get("look")),
                      "at": r["at"], "today": (_ts(r["at"]) or now) >= midnight, "thumb": th, "play": play, "slides": slides or [],
                      "practice": not on[r["kind"]], "person": person,
                      "looked": [{"by": f.get("by"), "thumb": f.get("thumb"), "comment": f.get("comment")} for f in r["feedback"]
                                 if f.get("via") != "review"]})   # a Review decision shows under "People", not as her own look
    kinds = {}
    for k in KINDS:
        rows = [x for x in items if x["kind"] == k]
        kinds[k] = {"on": on[k], "title": WORDS_ON if on[k] else WORDS_SHADOW, "word": KIND_WORD[k],
                    "passed": sum(x["mark"] == "passed" for x in rows), "rejected": sum(x["mark"] in ("rejected", "could not judge") for x in rows)}
    wk = outputs("week", now=now)
    summary = (f"Outputs this week: {sum(r['label'] == 'passed' for r in wk)} passed, "
               f"{sum(r['label'] in ('rejected', 'machine could not judge') for r in wk)} rejected")
    return {"items": items, "kinds": kinds, "any_on": any(on.values()), "summary": summary}


def board_line(now: datetime | None = None) -> str | None:
    """Vincent's one line in his Production section, only while a kind is switched on."""
    if not any(deciding(k) for k in KINDS):
        return None
    wk = outputs("week", now=now)
    passed = sum(r["label"] == "passed" for r in wk)
    rejected = sum(r["label"] in ("rejected", "machine could not judge") for r in wk)
    return f"Outputs this week: {passed} passed, {rejected} rejected"


def board_into(steps: list, now: datetime | None = None) -> list:
    """Puts board_line() in front of the 'why' of his existing Production section (no new widget). Off = steps unchanged."""
    try:
        line = board_line(now)
    except Exception:  # noqa: BLE001
        line = None
    if not line:
        return steps
    return [dict(s, why=f"{line} · {s.get('why') or ''}".rstrip(" ·")) if isinstance(s, dict) and s.get("key") == "production" else s
            for s in steps]



# ================================================================================================ REASON TAGS (Nov 29)
# Owner: "if Elle approves Reels and ticks why as tags and notes, does the AI learn from it". Tag lists FROM RECORDS: the reject / fix
# reasons people wrote, last 30 days (review_log.jsonl: 50 Reel rows; 174 Story decisions). Approve tags: no approval notes on
# record, so they are the builder's DEFAULT. Carousels: no person decision ever, so their list is the builder's DEFAULT too.
TAGS = {
    "reel": {"reject": ["Face not hers", "Doubled or garbled captions", "Second person missing", "Looks fake", "Body size",
                        "Background moves", "Wrong hair", "Audio wrong", "Source not followed", "Glitch"],
             "approve": ["Face right", "Looks real", "Follows the source", "Clean captions", "Strong hook"],
             "from_reason": {"face": "Face not hers", "text": "Doubled or garbled captions", "body": "Body size", "motion": "Glitch",
                             "source": "Source not followed", "background": "Background moves", "quality": "Low quality",
                             "first_frame": "First frame wrong", "outfit": "Outfit wrong", "presentation": "Presentation off",
                             "us_fit": "Not US fit"},
             "source": "reject: from 30 days of Reel reject / fix records; approve: builder's default (no approval notes on record); "
                       "from_reason: each existing Why? button, codes untouched (no Reel record ties 'low quality' to 'looks fake')"},
    "story": {"reject": ["Breast size", "Face not hers", "Face looks fake", "Body shape", "Skin tone", "Doesn't fit her",
                         "Phone not iPhone", "Tattoo or accessory", "Persona facts wrong", "Looks fake"],
              "approve": ["Face right", "Looks real", "Body right", "Fits her"],
              "from_reason": {"face": "Face not hers", "body": "Body shape", "outfit": "Outfit wrong", "quality": "Low quality",
                              "cta_area": "Link sticker blocked", "text": "Text wrong", "us_fit": "Doesn't fit her"},
              "source": "reject: from 174 Story decisions (Nov 8-28); approve: builder's default"},
    "carousel": {"reject": ["Face not hers", "Looks fake", "Body size", "Text on a slide", "Slide order"],
                 "approve": ["Face right", "Looks real", "Good order"],
                 "from_reason": {"face": "Face not hers", "outfit": "Outfit wrong", "quality": "Low quality", "text_overlay": "Text on a slide",
                                 "order": "Slide order", "us_fit": "Doesn't fit her"},
                 "source": "builder's default: no carousel has a person's decision yet"},
}
# which machine check covers a reject tag (everything else = not covered)
COVER = {"reel": {"Face not hers": "her face, 2 s and 1 s stretches", "Doubled or garbled captions": "caption reading",
                  "Wrong hair": "hair of the main face only",
                  "Source not followed": "the source video rule at posting (outside this reviewer)"},
         "story": {"Face not hers": "her face on the picture"},
         "carousel": {"Face not hers": "her face on each slide", "Slide order": None}}
COVER["carousel"].pop("Slide order")
# rules that turn an old free-text note / reason into tags (DERIVED; her words are never changed)
_DERIVE = {
    "reel": [("Face not hers", ["mặt", "doesnt lool like", "doesnt look like", "doesn't look like", "look like scarlett", "look like vivian", "not vivian", "identity"], ["face"]),
             ("Doubled or garbled captions", ["caption", "phụ đề", "subtitle"], ["text"]),
             ("Second person missing", ["một mình", "2 người", "two people", "thằng kia"], []),
             ("Looks fake", ["fake", "giả"], []),
             ("Body size", ["ngực", "too big", "béo", "gầy"], ["body"]),
             ("Background moves", ["tường", "background", "nền"], ["background"]),
             ("Wrong hair", ["tóc", "hair", "gương", "mirror"], []),
             ("Audio wrong", ["audio", "âm thanh"], []),
             ("Source not followed", ["video gốc", "source video", "source recreation", "replace the girl", "referneces", "references"], ["source"]),
             ("Glitch", ["lỗi", "glitch"], ["motion"])],
    "story": [("Breast size", ["ngực", "breast", "boob"], []),
              ("Face not hers", ["giống scarlett", "not scarlett", "giống vivian", "not vivian", "mặt kh giống", "mặt không giống"], ["face"]),
              ("Face looks fake", ["búp bê", "doll", "mặt giả", "mặt fake", "mặt đơ"], []),
              ("Body shape", ["gầy", "béo", "ốm", "trẻ con"], ["body"]),
              ("Skin tone", ["da trắng", "da đen", "trắng quá", "đen quá", "skin"], []),
              ("Doesn't fit her", ["positioning", "không hợp"], ["us_fit"]),
              ("Phone not iPhone", ["iphone"], []),
              ("Tattoo or accessory", ["hình xăm", "tattoo", "kính", "bông tai", "earring"], []),
              ("Persona facts wrong", ["single", "độc thân", "ở mỹ", "in the us"], []),
              ("Looks fake", ["fake", "giả"], [])],
    "carousel": [("Face not hers", ["mặt", "face"], ["face"]), ("Looks fake", ["fake", "giả"], []),
                 ("Text on a slide", ["chữ", "text"], ["text_overlay"]), ("Slide order", ["thứ tự", "order"], ["order"])],
}


_SOURCE_AUDIO = re.compile(r"\b(?:source|original|orignal)\s+video\s+audio\b")


def derive_tags(kind: str, note: str, reasons) -> list:
    """Rule-based tags from an old note / reason buttons. Nothing matched = no tag (never guessed).
    source-audio-1202: "use the source video audio" asks for the source's SOUND (an audio note), not "source not followed"
    (Vincent Nov 7 on EC05: "... keep the video but just use ffmpeg to put in the orignal video audio")."""
    t = _SOURCE_AUDIO.sub("audio", str(note or "").lower()); rs = {str(r) for r in reasons or []}; out = []
    for tag, words, codes in _DERIVE.get(kind, []):
        if (any(w in t for w in words) or rs & set(codes)) and tag not in out:
            out.append(tag)
    if kind == "story" and "Face looks fake" in out and "Looks fake" in out:
        out.remove("Looks fake")
    return out


def record_tags(person: str, kind: str, item_id: str, file_ref, decision: str, tags, note: str = "") -> dict:
    """A person's tags on their own Approve / Fix / Reject (exact file). Never required; nothing stored when there is no tag or note."""
    if person not in PEOPLE:
        return {"ok": False, "error": "only Elle or Vincent"}
    allowed = (set(TAGS.get(kind, {}).get("reject", [])) | set(TAGS.get(kind, {}).get("approve", []))
               | set((TAGS.get(kind, {}).get("from_reason") or {}).values()))
    tg = [t for t in (tags or []) if t in allowed]
    note = str(note or "")[:1000]
    if not tg and not note.strip():
        return {"ok": True, "stored": False}
    row = {"by": person, "kind": kind, "id": str(item_id), "file": file_id(kind, file_ref), "decision": str(decision), "tags": tg,
           "note": note, "at": _iso()}
    with _locked() as d:
        d.setdefault("tags", []).append(row)
        d["tags"] = d["tags"][-20000:]
    return {"ok": True, "stored": True, "tags": tg}


_LOG_KIND = {"production": "reel", "stage_a": "reel", "qualification": "reel", "remakes": "reel"}


def backfill_derived(log_path=None) -> int:
    """Old reject / fix records -> DERIVED tags in their own field (labelled derived). Her words stay untouched. Once per row."""
    p = Path(log_path) if log_path else STATE / "review_log.jsonl"
    try:
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0
    add = []
    with _locked() as d:
        have = {x["key"] for x in d.setdefault("derived_tags", [])}
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            act = str(r.get("action") or "")
            if r.get("test") or not any(w in act for w in ("reject", "sendback", "fix")):
                continue
            kind = "story" if act.startswith("story") else "carousel" if act.startswith("carousel") else _LOG_KIND.get(r.get("tab"), "reel")
            key = hashlib.sha1(f"{r.get('at')}|{r.get('rv_id')}|{act}".encode()).hexdigest()[:16]
            if key in have:
                continue
            tg = derive_tags(kind, r.get("note"), r.get("reasons"))
            if not tg:
                continue
            ref = r.get("output") if kind == "reel" else (r.get("both") or [])
            row = {"key": key, "kind": kind, "id": str(r.get("rv_id") or ""), "file": file_id(kind, ref), "decision": act, "tags": tg,
                   "by": r.get("person"), "at": r.get("at"), "derived": True, "rule": "keywords in the note / reason buttons"}
            d["derived_tags"].append(row); have.add(key); add.append(row)
    return len(add)


def _fault_rows(kind: str) -> list:
    d = _load()
    stored = [x for x in d.get("tags") or [] if x["kind"] == kind and x["decision"] in ("reject", "fix", "sendback")]
    return stored + [x for x in d.get("derived_tags") or [] if x["kind"] == kind]


def faults(kind: str) -> dict:
    """Per reject tag: how often (person tags + derived), misses / false alarms against the machine, covered / not covered."""
    d = _load(); rows = _fault_rows(kind); tab = {}
    by_file = {(v["id"], v["file"]): v for v in d["verdicts"].values() if v.get("kind") == kind}
    for x in rows:
        for t in x.get("tags") or []:
            e = tab.setdefault(t, {"tag": t, "count": 0, "misses": 0, "false_alarms": 0, "derived": 0})
            e["count"] += 1; e["derived"] += int(bool(x.get("derived")))
            v = by_file.get((x["id"], x["file"]))
            if v and v.get("verdict") == "pass":
                e["misses"] += 1
    for e in tab.values():
        e["covered"] = "covered" if e["tag"] in COVER.get(kind, {}) else "not covered"
        e["check"] = COVER.get(kind, {}).get(e["tag"])
    out = sorted(tab.values(), key=lambda e: (-e["count"], e["tag"]))
    unc = [e for e in out if e["covered"] == "not covered"]
    return {"kind": kind, "tags": out, "top_uncovered": unc[0]["tag"] if unc else None}


# ================================================================================================ THE LOOP (Antifragile step 4)
# KPIs: builder's DEFAULTS, the owner may change. A version is judged only on >= 30 items a person decided under THAT version.
KPI = {"max_miss": 0.10, "max_false_alarm": 0.10, "max_could_not_judge": 0.10, "min_items_per_version": 30, "min_to_look": 10}
KNOBS = {   # each bar tied to its tag; hard = a face / model mix-up guard: tune may only make it stricter (floor = today's value)
    "reel": [{"name": "face_2s_bar", "cfg": "id_broken", "reading": "identity_worst", "tag": "Face not hers", "hard": True},
             {"name": "face_1s_bar", "cfg": "id_short_broken", "reading": "identity_short", "tag": "Face not hers", "hard": True},
             {"name": "face_doubt_bar", "cfg": "id_unsure", "reading": "identity_worst", "tag": "Face not hers", "hard": True},
             {"name": "garbled_words", "cfg": "caption_nonwords_unsure", "reading": "caption_nonword_n", "tag": "Doubled or garbled captions"},
             {"name": "hair_colour", "cfg": "hair_unsure_dE", "reading": "hair_dE_worst", "tag": "Wrong hair"}],
    "story": [{"name": "story_face_bar", "img": "fail", "reading": "dist", "tag": "Face not hers", "hard": True}],
    "carousel": [{"name": "slide_face_bar", "img": "fail", "reading": "dist", "tag": "Face not hers", "hard": True}],
}
KNOBS_FILE = STATE / "machine_review_knobs.json"
DAILY_FILE = STATE / "machine_review_daily.json"
PROPOSALS = STATE / "machine_review_proposals"


def _knobs() -> dict:
    try:
        d = json.loads(KNOBS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d.setdefault("values", {}); d.setdefault("history", []); d.setdefault("n", 0)
    return d


def _knobs_save(d: dict) -> None:
    KNOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(KNOBS_FILE.parent), prefix=".mrk.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1)
    os.chmod(tmp, 0o644); os.replace(tmp, KNOBS_FILE)


def version() -> str:
    """Changes whenever a bar or a check changes: the knob overrides + the list of checks per kind."""
    k = _knobs()
    sig = json.dumps({"v": k["values"], "checks": {kk: [f.__name__ for f in v] for kk, v in CHECKS.items()}}, sort_keys=True)
    return f"v{k['n']}-{hashlib.sha1(sig.encode()).hexdigest()[:6]}"


def _knob_def(kind: str, name: str) -> dict | None:
    return next((k for k in KNOBS.get(kind, []) if k["name"] == name), None)


def knob_value(kind: str, name: str):
    kd = _knob_def(kind, name)
    ov = _knobs()["values"].get(f"{kind}.{name}")
    if ov is not None:
        return ov
    if kd and "cfg" in kd:
        import qa_eyes as Q
        return Q.CONFIG.get(kd["cfg"])
    return IMG.get(kd["img"]) if kd else None


def reel_overrides() -> dict:
    """qa_eyes CONFIG values changed by an applied tune (read by the eyes reader)."""
    return {kd["cfg"]: knob_value("reel", kd["name"]) for kd in KNOBS["reel"] if f"reel.{kd['name']}" in _knobs()["values"]}


def captions_read(path: str) -> dict:
    """reviewer-score-1201: the caption part of the eyes reader on its own (core/qa_eyes text_read + text_verdict, the live bars
    incl. tuned overrides): {"broken": [...], "unsure": [...]}. Local OCR, no paid call. This module stays qa_eyes' one caller."""
    import qa_eyes as Q
    Q.CONFIG.update(reel_overrides())
    br, un, _ff = Q.text_verdict(Q.text_read(str(path)))
    return {"broken": br, "unsure": un}


def caption_bars() -> dict:
    """The caption bars the live eyes reader uses now (for core/reviewer_score's version of the captions check)."""
    import qa_eyes as Q
    cfg = {**Q.CONFIG, **reel_overrides()}
    return {k: v for k, v in sorted(cfg.items()) if k.startswith("caption_") or k in ("ocr", "ocr_fps")}


def _reading(v: dict, key: str):
    for c in v.get("checks") or []:
        r = (c.get("readings") or {}).get(key)
        if isinstance(r, (int, float)):
            return float(r)
    return None


def _decided(kind: str) -> list:
    """Items a person decided (same file), oldest first: (verdict, person decision)."""
    out = []
    for v in _load()["verdicts"].values():
        if v.get("kind") != kind:
            continue
        pd = person_decision(kind, v["id"], v.get("file_ref"))
        if pd and pd.get("same_file"):
            out.append((v, pd))
    out.sort(key=lambda x: str(x[1].get("at") or ""))
    return out


def _score(rows: list) -> dict:
    passes = [x for x in rows if _passed(x[0])]; good = [x for x in rows if x[1]["decision"] == "approved"]
    miss = sum(1 for v, p in passes if p["decision"] != "approved")
    fa = sum(1 for v, p in good if not _passed(v))
    cnj = sum(1 for v, p in rows if v.get("final") == "could_not_judge")
    return {"n": len(rows), "passes": len(passes), "good": len(good), "misses": miss, "false_alarms": fa, "could_not_judge": cnj,
            "miss_rate": round(miss / len(passes), 3) if passes else 0.0, "false_alarm_rate": round(fa / len(good), 3) if good else 0.0,
            "cnj_rate": round(cnj / len(rows), 3) if rows else 0.0, "bad_rate": round((miss + fa) / len(rows), 3) if rows else 0.0}


def daily_rows(now: datetime | None = None, days: int = 30) -> dict:
    """One row per kind per day, credited to the day a person decided the item. Pure on the records: re-run = same rows."""
    now = now or _now(); rows = {}
    d = _load(); tags = {}
    for x in (d.get("tags") or []) + (d.get("derived_tags") or []):
        tags.setdefault((x["kind"], x["id"], x["file"]), []).extend(x.get("tags") or [])
    for kind in KINDS:
        for v, pd in _decided(kind):
            day = str(pd.get("at") or "")[:10]
            if not day or day < (now - timedelta(days=days)).strftime("%Y-%m-%d"):
                continue
            r = rows.setdefault(f"{day}|{kind}", {"day": day, "kind": kind, "both": 0, "agreed": 0, "misses": 0, "false_alarms": 0,
                                                   "could_not_judge": 0, "tags": {}, "versions": {}})
            ok = pd["decision"] == "approved"; mp = _passed(v)
            r["both"] += 1; r["agreed"] += int(ok == mp); r["misses"] += int(mp and not ok); r["false_alarms"] += int(ok and not mp)
            r["could_not_judge"] += int(v.get("final") == "could_not_judge")
            for t in tags.get((kind, v["id"], v["file"]), []):
                r["tags"][t] = r["tags"].get(t, 0) + 1
            vv = v.get("version") or "v0"
            r["versions"][vv] = r["versions"].get(vv, 0) + 1
    for r in rows.values():
        r["version"] = max(r["versions"].items(), key=lambda kv: kv[1])[0] if r["versions"] else None
    return dict(sorted(rows.items()))


def write_daily(now: datetime | None = None) -> int:
    """The timer path writes the daily log (idempotent: the same records give the same rows)."""
    rows = daily_rows(now)
    try:
        old = json.loads(DAILY_FILE.read_text(encoding="utf-8")).get("rows", {})
    except (OSError, ValueError):
        old = {}
    old.update(rows)
    fd, tmp = tempfile.mkstemp(dir=str(DAILY_FILE.parent), prefix=".mrd.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({"rows": old, "at": _iso(now), "note": "one row per kind per day, credited to the day a person decided"}, fh, indent=1)
    os.chmod(tmp, 0o644); os.replace(tmp, DAILY_FILE)
    return len(rows)


def ready(now: datetime | None = None) -> dict:
    """Per kind: enough to look (>= 10 rated) vs enough to switch (>= 30 decided under THIS version, KPIs met). Never switches."""
    out = {"_bar": {**READY_BAR, "min_items_per_version": KPI["min_items_per_version"], "kpi": KPI,
                    "note": READY_BAR["note"] + "; builder's defaults: a version is judged on >= 30 items decided under it; "
                            "misses <= 1 in 10 passes, false alarms <= 1 in 10 good items, could not judge <= 1 in 10"}}
    vnow = version(); hist = _knobs()["history"]
    for kind in KINDS:
        a = agreement_rate(kind, 3650, now)
        dec = _decided(kind)
        cur = [x for x in dec if (x[0].get("version") or "v0") == vnow]
        sc = _score(cur)
        prev_v = next((h["version_before"] for h in reversed(hist) if h.get("kind") == kind), None)
        prev = _score([x for x in dec if (x[0].get("version") or "v0") == prev_v]) if prev_v else None
        n = len(cur); why = ""
        if n < KPI["min_items_per_version"]:
            status = "NOT YET"
            why = (f"{'enough to look, but ' if max(a['rated'], len(dec)) >= KPI['min_to_look'] else ''}not enough data yet: "
                   f"{n} of {KPI['min_items_per_version']} items decided by a person under this version")
        else:
            bad = [w for w, ok in (("misses", sc["miss_rate"] <= KPI["max_miss"]), ("false alarms", sc["false_alarm_rate"] <= KPI["max_false_alarm"]),
                                   ("could not judge", sc["cnj_rate"] <= KPI["max_could_not_judge"])) if not ok]
            status = "READY" if not bad else "NOT YET"
            why = "KPIs met on " + str(n) + " items" if not bad else "over the line: " + ", ".join(bad)
            if prev and prev["n"] >= KPI["min_items_per_version"] and sc["bad_rate"] > prev["bad_rate"]:
                status = "NOT YET"
                why = f"worse than last version: roll back (python core/machine_review.py tune --rollback {kind})"
        out[kind] = {"rated": a["rated"], "rated_passes": a["rated_passes"], "passes_turned_down": a["passes_turned_down"],
                     "false_alarms": a["rejects_turned_up"], "switch": switch_on(kind), "status": status, "why": why,
                     "version": vnow, "decided_this_version": n, "score_this_version": sc}
    return out


def _tag_errors(kind: str) -> dict:
    d = _load(); tg = {}
    for x in (d.get("tags") or []) + (d.get("derived_tags") or []):
        if x["kind"] == kind:
            tg.setdefault((x["id"], x["file"]), set()).update(x.get("tags") or [])
    err = {}
    for v, pd in _decided(kind):
        if (pd["decision"] == "approved") != (v.get("verdict") == "pass"):
            for t in tg.get((v["id"], v["file"]), set()):
                err[t] = err.get(t, 0) + 1
    return err


def tune(kind: str, now: datetime | None = None) -> dict:
    """ONE knob at a time: the one whose tag has the most misses + false alarms. Fit on the older 70% of person-decided items, score
    on the newest 30%. Writes a PROPOSAL file only; never applies itself. Hard (face) bars only ever get stricter."""
    dec = _decided(kind)
    if len(dec) < KPI["min_items_per_version"]:
        return {"status": "not enough data yet", "decided": len(dec), "need": KPI["min_items_per_version"]}
    err = _tag_errors(kind)
    order = sorted({k["tag"] for k in KNOBS.get(kind, [])}, key=lambda t: -err.get(t, 0))
    if not order or not err.get(order[0]):
        return {"status": "nothing to tune: no tagged miss or false alarm on a bar's tag", "decided": len(dec)}
    for kd in [k for k in KNOBS[kind] if k["tag"] == order[0]]:
        rows = [(v, pd, _reading(v, kd["reading"])) for v, pd in dec]
        rows = [x for x in rows if x[2] is not None]
        if len(rows) < KPI["min_items_per_version"]:
            continue
        cut = int(round(len(rows) * 0.7)); fit, held = rows[:cut], rows[cut:]
        cur = float(knob_value(kind, kd["name"]))

        def errs(part, bar):
            m = sum(1 for v, pd, r in part if pd["decision"] != "approved" and r < bar)
            f = sum(1 for v, pd, r in part if pd["decision"] == "approved" and r >= bar)
            return m, f
        cands = sorted({round(r, 3) for _v, _p, r in fit} | {cur})
        if kd.get("hard"):
            cands = [c for c in cands if c <= cur]   # never loosen a face / mix-up guard
        best = min(cands, key=lambda c: (sum(errs(fit, c)), abs(c - cur)))
        b0, b1 = errs(held, cur), errs(held, best)
        p = {"kind": kind, "knob": kd, "current": cur, "value": best, "version_now": version(), "fit_n": len(fit), "score_n": len(held),
             "before": {"misses": b0[0], "false_alarms": b0[1]}, "after": {"misses": b1[0], "false_alarms": b1[1]},
             "tag_errors": err, "at": _iso(now), "applied": False}
        PROPOSALS.mkdir(parents=True, exist_ok=True)
        f = PROPOSALS / f"{kind}-{kd['name']}-{(now or _now()).strftime('%Y%m%dT%H%M%S')}.json"
        f.write_text(json.dumps(p, indent=1), encoding="utf-8")
        return {"status": "proposal", **p, "proposal": str(f)}
    return {"status": "not enough data yet for the bar of " + order[0], "decided": len(dec)}


def tune_apply(path: str, person: str = "Vincent") -> dict:
    """Applies one proposal: new bar, version bump, old value kept for rollback, fresh count. A looser hard bar is refused."""
    try:
        p = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"ok": False, "error": f"proposal unreadable: {type(e).__name__}"}
    kind, kd = p.get("kind"), _knob_def(p.get("kind"), (p.get("knob") or {}).get("name"))
    if not kd:
        return {"ok": False, "error": "unknown bar"}
    old = float(knob_value(kind, kd["name"])); new = float(p["value"])
    if kd.get("hard") and new > old:
        return {"ok": False, "error": f"{kd['name']} guards her face: it may only get stricter ({new} > {old}); refused"}
    k = _knobs(); vb = version()
    k["values"][f"{kind}.{kd['name']}"] = new; k["n"] += 1
    _knobs_save(k)
    k = _knobs(); k["history"].append({"kind": kind, "knob": kd["name"], "old": old, "new": new, "by": person, "at": _iso(),
                                       "version_before": vb, "version_after": version(), "proposal": str(path)})
    _knobs_save(k)
    return {"ok": True, "knob": kd["name"], "old": old, "new": new, "version": version()}


def tune_rollback(kind: str, person: str = "Vincent") -> dict:
    k = _knobs(); last = next((h for h in reversed(k["history"]) if h.get("kind") == kind and not h.get("rolled_back")), None)
    if not last:
        return {"ok": False, "error": "nothing to roll back"}
    vb = version()
    k["values"][f"{kind}.{last['knob']}"] = last["old"]; k["n"] += 1; last["rolled_back"] = _iso()
    _knobs_save(k)
    k = _knobs(); k["history"].append({"kind": kind, "knob": last["knob"], "old": last["new"], "new": last["old"], "by": person, "at": _iso(),
                                       "version_before": vb, "version_after": version(), "rollback": True})
    _knobs_save(k)
    return {"ok": True, "knob": last["knob"], "value": last["old"], "version": version()}


def _timer_active() -> bool:
    if "timer" in TEST_HOOKS:
        return bool(TEST_HOOKS["timer"]())
    try:
        return subprocess.run(["systemctl", "is-active", "reels-machine-review.timer"], capture_output=True, text=True,
                              timeout=10).stdout.strip() == "active"
    except Exception:  # noqa: BLE001
        return False


def _bank(model: str) -> dict:
    if "bank" in TEST_HOOKS:
        return TEST_HOOKS["bank"](model)
    p = ROOT / "state" / "qa_eyes" / f"bank_{model}.npz"
    return {"exists": p.is_file(), "age_days": round((time.time() - p.stat().st_mtime) / 86400, 1) if p.is_file() else None}


def doctor(kind: str, now: datetime | None = None) -> dict:
    """Fixed order: (a) outside events, (b) never worked vs sudden drop (what changed), (c) upstream (new fault type from Making),
    (d) per-bar table; next check to build = the most common reason no check covers."""
    now = now or _now(); d = _load(); wk = now - timedelta(days=7)
    recent = [v for v in d["verdicts"].values() if v.get("kind") == kind and (_ts(v.get("at")) or now) >= wk]
    found = []
    if not _timer_active():
        found.append("timer not running: nothing new is being judged (systemctl start reels-machine-review.timer)")
    for m in sorted({v.get("model") for v in recent if v.get("model")} or {"M1"}):
        b = _bank(m)
        if not b.get("exists"):
            found.append(f"face bank missing for {m}: her face is judged on two pictures only")
        elif (b.get("age_days") or 0) > 30:
            found.append(f"face bank for {m} is {b['age_days']} days old")
    gone = sum(1 for v in recent if any("not on the server" in r for r in v.get("reasons") or []))
    nomodel = sum(1 for v in recent if any("which model" in r for r in v.get("reasons") or []))
    if gone:
        found.append(f"{gone} item(s) had no file on the server")
    if nomodel:
        found.append(f"{nomodel} item(s) are for an account with no model mapped (not passed until mapped)")
    dec = _decided(kind)
    a_now = _score([x for x in dec if (_ts(x[1].get("at")) or now) >= wk])
    a_prev = _score([x for x in dec if wk - timedelta(days=7) <= (_ts(x[1].get("at")) or now) < wk])
    changes = [f"version {h['version_before']} -> {h['version_after']} ({h['knob']} {h['old']} -> {h['new']}, {h['at'][:10]})"
               for h in _knobs()["history"] if h.get("kind") == kind and (_ts(h.get("at")) or now) >= wk - timedelta(days=7)]
    models_now = sorted({v.get("model") for v in recent if v.get("model")})
    if len(dec) < 5:
        drop = {"step": "drop", "state": "never worked yet: fewer than 5 items decided by a person", "changes": changes, "version_now": version()}
    elif a_prev["n"] >= 5 and a_now["bad_rate"] - a_prev["bad_rate"] >= 0.2:
        drop = {"step": "drop", "state": f"sudden drop: wrong calls {a_prev['bad_rate']:.0%} -> {a_now['bad_rate']:.0%}",
                "changes": changes or ["no version change"], "models_this_week": models_now, "version_now": version()}
    else:
        drop = {"step": "drop", "state": f"steady: wrong calls this week {a_now['bad_rate']:.0%} (last week {a_prev['bad_rate']:.0%})",
                "changes": changes, "version_now": version()}
    t_now, t_prev = {}, {}
    for x in _fault_rows(kind):
        at = _ts(x.get("at")) or now
        tgt = t_now if at >= wk else t_prev if at >= wk - timedelta(days=7) else None
        if tgt is not None:
            for t in x.get("tags") or []:
                tgt[t] = tgt.get(t, 0) + 1
    spikes = [f"{t}: {n} this week vs {t_prev.get(t, 0)} last week" for t, n in sorted(t_now.items(), key=lambda kv: -kv[1])
              if n >= 3 and n >= 2 * max(1, t_prev.get(t, 0))]
    up = {"step": "upstream", "found": spikes or ["no new fault type from Making this week"]}
    f = faults(kind)
    table = [{"tag": e["tag"], "count": e["count"], "misses": e["misses"], "false_alarms": _tag_errors(kind).get(e["tag"], 0) - e["misses"]
              if _tag_errors(kind).get(e["tag"], 0) > e["misses"] else 0, "covered": e["covered"]} for e in f["tags"]]
    return {"kind": kind, "sections": [{"step": "outside", "found": found or ["nothing outside: timer running, face bank present, files there"]},
                                       drop, up, {"step": "knobs", "table": table}],
            "next_check": f["top_uncovered"], "version": version()}


def agreement(kind: str | None = None) -> dict:
    """Shadow table: per item machine verdict vs what a person then decided (same file), with counts per pair."""
    rows, pairs = [], {}
    for k, v in _load()["verdicts"].items():
        if kind and v.get("kind") != kind:
            continue
        pd = person_decision(v["kind"], v["id"], v.get("file_ref"))
        person = (pd or {}).get("decision") if (pd or {}).get("same_file") else None
        rows.append({"kind": v["kind"], "id": v["id"], "machine": v.get("verdict"), "person": person or "not decided",
                     "reasons": v.get("reasons"), "at": v.get("at")})
        key = f"{v['kind']}:{v.get('verdict')}->{person or 'not decided'}"
        pairs[key] = pairs.get(key, 0) + 1
    return {"pairs": dict(sorted(pairs.items())), "rows": rows}


# ------------------------------------------------------------------------------------------------ people's waiting lists (switch on)
def reviewer_mark(v: dict | None, on: bool = True) -> dict:
    """reviewer-decides-1201b: the machine's verdict on one Review Reel, in plain words. mark passed / rejected / not read yet;
    look = worth a look (a flag only); practice = machine_qa is off (the machine's call does not count yet, the mark only shows)."""
    dec = decision(v)
    lk = look(v)
    if dec == "fail":
        why = gate_words(v)
        words = (f"Machine rejected it: {why}" if why else "Machine rejected it") + (
            ". Approve posts it anyway" if on else " (practice: the machine's call does not count yet)")
        mark, tone = "rejected", "bad"
    elif dec == "pass":
        why = gate_words(v) if lk else ""
        words = ("Machine passed it" + (f". Worth a look: {why}" if lk and why else ". Worth a look" if lk else "")
                 + (". Reject or Fix stops it before it posts" if on else " (practice: the machine's call does not count yet)"))
        mark, tone = "passed", "ok"
    else:
        why, words, mark, tone = "", "Machine has not read it yet", "not read yet", "hold"
    return {"mark": mark, "tone": tone, "why": why, "look": lk, "decided": dec is not None, "practice": not on,
            "words": words[:300]}


def review_filter(build: dict) -> dict:
    """Reels tabs of review_queue.build(). reviewer-decides-1201b (Vincent Dec 1: "elle sees every reels"): EVERY finished Reel
    stays on Elle's list, each with the machine's verdict ("reviewer": reviewer_mark), so she can flip it (Approve a reject; Reject
    or Fix a pass before it posts). Switch ON: a Reel the machine decided does not count as waiting (nothing waits for Elle);
    OFF (practice): the counts stay as they are."""
    on = deciding("reel")   # machine-qa-mode-1202: while a person approves every Reel, every Reel still waits for her
    tabs = build.get("tabs") or {}
    try:
        vs = _load()["verdicts"]
    except Exception:  # noqa: BLE001  the Review list never fails on the machine's store
        return build
    wb = dict(build.get("waiting_by_tab") or {}); decided = 0; out_tabs = {}
    for name, items in tabs.items():
        if not isinstance(items, list):
            out_tabs[name] = items
            continue
        keep = []
        for it in items:
            rv, out = it.get("rv_id"), it.get("output")
            if rv and out:
                m = reviewer_mark(vs.get(_vk("reel", rv, out)), on)
                it = {**it, "reviewer": m}
                if on and m["decided"] and ((it.get("review") or {}).get("state") or "new") in ("new", "redo_ready"):
                    decided += 1
                    if isinstance(wb.get(name), int):
                        wb[name] = max(0, wb[name] - 1)
            keep.append(it)
        out_tabs[name] = keep
    build = {**build, "tabs": out_tabs}
    if decided:
        build["waiting_by_tab"] = wb or build.get("waiting_by_tab")
        if isinstance(build.get("waiting"), int):
            build["waiting"] = max(0, build["waiting"] - decided)
    return build


def content_filter(kind: str, view: dict) -> dict:
    """Stories tab: switch ON = items the machine judged leave the waiting list. carq-noelle-1201b (Vincent Dec 1): carousels are
    decided by the Analyst's audit and Elle sees every one of them (she may flip it): nothing leaves her carousel list here."""
    if kind == "carousel" or not switch_on(kind) or not isinstance(view, dict):
        return view
    keep = []
    for it in view.get("items") or []:
        iid = it["key"] if kind == "story" else f"carousel:{it.get('job_id') or str(it['key']).split(':', 1)[1]}|{it.get('ec_id') or ''}"
        v = verdict(kind, iid, list(it["both"])) if it.get("both") else None
        if v and not (v.get("verdict") == "pass" and not machine_ok(kind, iid, list(it["both"]))) and not (v.get("routed") or {}).get("skipped"):
            continue
        keep.append(it)
    return {**view, "items": keep, "waiting": len(keep)}


def status() -> dict:
    d = _load(); by = {}
    for v in d["verdicts"].values():
        by.setdefault(v["kind"], {}).setdefault(v.get("final") or v.get("verdict"), 0)
        by[v["kind"]][v.get("final") or v.get("verdict")] += 1
    return {"switches": {k: switch_on(k) for k in KINDS}, "reel_mode": reel_mode(), "reel_mode_words": MODE_WORDS[reel_mode()],
            "deciding_checks": deciding_checks(), "paused": {k: bool(paused(k)) for k in KINDS}, "verdicts": by,
            "missed": len(d["missed"]), "false_alarms": len(d["false_alarms"]), "flips": len(d["flips"]),
            "would_pause": d.get("would_pause"),
            "agreement_7d": {k: agreement_rate(k, 7) for k in KINDS}}


def _eyes_cli(path: str, model: str) -> None:
    import qa_eyes as Q
    Q.CONFIG.update(reel_overrides())   # a bar changed by tune --apply
    r = Q.review(path, model)
    o = {k: r.get(k) for k in ("band", "reasons", "seconds", "wall_seconds", "readings")}
    try:   # prepost_shape in shadow: its own reading, never mixed into the eyes band here
        import prepost_shape as PS
        o["shape"] = PS.check_video(path)
    except Exception as e:  # noqa: BLE001
        o["shape"] = {"result": "hold", "reasons": [f"shape reader failed: {type(e).__name__}"]}
    print(json.dumps(o, default=str))


if __name__ == "__main__":
    a = sys.argv[1:]
    cmd = a[0] if a else "status"
    if cmd == "eyes":
        _eyes_cli(a[1], a[2])
    elif cmd == "run":
        ks = [a[a.index("--kind") + 1]] if "--kind" in a else list(KINDS)
        lim = {k: int(a[a.index("--limit") + 1]) for k in ks} if "--limit" in a else None
        print(json.dumps(timer_run(ks, lim), default=str))
    elif cmd == "agree":
        print(json.dumps(agreement(a[1] if len(a) > 1 else None)["pairs"], indent=1))
    elif cmd == "outputs":
        print(json.dumps(outputs(a[1] if len(a) > 1 else "week"), indent=1, default=str))
    elif cmd == "ready":
        r = ready()
        print(r["_bar"]["note"])
        for k in KINDS:
            x = r[k]
            print(f"{k:9s} rated {x['rated']:3d} | passes turned down {x['passes_turned_down']} of {x['rated_passes']} | "
                  f"false alarms {x['false_alarms']} | this version {x['decided_this_version']} decided | switch "
                  f"{'on' if x['switch'] else 'off'} | {x['status']}: {x['why']}")
    elif cmd == "faults":
        for k in ([a[1]] if len(a) > 1 else list(KINDS)):
            f = faults(k)
            print(f"{k}: next check to build = {f['top_uncovered']}")
            for e in f["tags"]:
                print(f"   {e['tag']:30s} {e['count']:4d} ({e['derived']} derived) | machine passed {e['misses']} | {e['covered']}")
    elif cmd == "tune":
        if "--apply" in a:
            print(json.dumps(tune_apply(a[a.index("--apply") + 1], a[a.index("--by") + 1] if "--by" in a else "Vincent"), indent=1))
        elif "--rollback" in a:
            print(json.dumps(tune_rollback(a[a.index("--rollback") + 1]), indent=1))
        else:
            print(json.dumps(tune(a[1] if len(a) > 1 else "reel"), indent=1, default=str))
    elif cmd == "doctor":
        print(json.dumps(doctor(a[1] if len(a) > 1 else "reel"), indent=1, default=str))
    elif cmd == "daily":
        print(write_daily(), "rows written to", DAILY_FILE)
    elif cmd == "report":
        print(json.dumps(report(), indent=1, default=str))
    elif cmd == "resume":
        print(json.dumps(resume(a[1], a[2] if len(a) > 2 else "Vincent")))
    elif cmd == "mode":   # machine-qa-mode-1202: what machine_qa means for Reels right now
        print(json.dumps({"reel_mode": reel_mode(), "words": MODE_WORDS[reel_mode()], "deciding_checks": deciding_checks()}))
    elif cmd == "card":   # machine-qa-mode-1202: rewrite an open pause card's words now
        print(json.dumps({"cards_rewritten": sync_pause_card()}))
    else:
        print(json.dumps(status(), indent=1, default=str))
