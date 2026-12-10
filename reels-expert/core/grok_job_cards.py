"""v189 "Reel job ready" cards for the Grok Producer (task_v189 step 2, 2026-10-26).

A bridge job with executor="grok" is offered in /var/lib/dot-bridge/grok.sqlite (v187 grok_hub). This turns every offer
into a Weekly-work card owned by the Producer, so the Producer's card loop sees it without polling bridge_grok_queue:
  offered            -> card "Reel job ready: <job>" (planned, today ICT); a re-offer reopens it
  claimed / working  -> in_progress
  paused             -> waiting   (a gate decision offers it again)
  completed          -> done      (evidence: the job id + the bot's summary)
  withdrawn / failed -> cancelled (Claude took over, or the job was cancelled)
Same card path as autoloop._sync_bot_cards (work_planning.apply, one request id per job), read-only on the bridge DBs.
State: state/grok_job_cards.json. Run: python core/grok_job_cards.py [--dry]  (systemd reels-grok-cards.timer, 1 min)."""
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import work_planning as WP  # noqa: E402

ROOT = HERE.parent
STATE_FILE = ROOT / "state" / "grok_job_cards.json"
GROK_DB = Path(os.environ.get("GROK_DB", "/var/lib/dot-bridge/grok.sqlite"))
QUEUE_DB = Path(os.environ.get("BRIDGE_QUEUE_DB", "/var/lib/dot-bridge/queue.sqlite"))
ICT = ZoneInfo("Asia/Bangkok")
MAX_AGE_S = 2 * 86400          # offers older than this are never carded
TARGET = {"offered": "planned", "claimed": "in_progress", "working": "in_progress", "paused": "waiting",
          "completed": "done", "withdrawn": "cancelled", "failed": "cancelled"}
OPEN = ("planned", "in_progress", "waiting", "blocked")


def _ro(path):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)


def _offers():
    with _ro(GROK_DB) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM offers")]
    return [r for r in rows if time.time() - float(r.get("offered_at") or 0) < MAX_AGE_S]


def _payload(job_id):
    try:
        with _ro(QUEUE_DB) as db:
            r = db.execute("SELECT payload FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return json.loads(r[0]) if r and r[0] else {}
    except (sqlite3.Error, ValueError):
        return {}


def _ict(ts):
    return datetime.fromtimestamp(float(ts), timezone.utc).astimezone(ICT).strftime("%H:%M ICT")


def _rid(*parts):
    return "".join(ch if ch.isalnum() or ch in "_.:-" else "-" for ch in "-".join(map(str, parts)))[:200]


def _apply(action, **kw):
    for attempt in range(3):
        try:
            return WP.apply(action, expected_revision=WP.view(include_all=True)["revision"], **kw)
        except WP.WorkPlanningError as exc:
            if getattr(exc, "code", "") == "revision_conflict" and attempt < 2:
                continue
            raise


def _card_patch(offer):
    job_id = offer["job_id"]
    p = _payload(job_id)
    info = json.loads(offer.get("info") or "{}")
    deadline = float(offer.get("offered_at") or time.time()) + float(info.get("claim_timeout_s") or 600)
    test = p.get("marketing_test") or p.get("test_id")
    what = ", ".join(f"{k} {p[k]}" for k in ("workstream", "cluster", "account", "mode") if p.get(k))
    kind = {"resume": " (continue from ./output)", "message": " (owner message)"}.get(offer.get("kind"), "")
    ij = (p.get("plan") or {}).get("image_job")
    if ij:                                     # v194: image jobs are the Image Producer's
        n = len(ij.get("sources") or [])
        return {"kind": "custom", "owner": "producer", "scheduled_date": datetime.now(ICT).date().isoformat(),
                "title": f"Image job ready: {job_id}{kind}"[:200],
                "details": (f"For the Image Producer bot: a Story image job ({ij.get('kind')}, {n} image(s), model "
                            f"{ij.get('model')}) is offered{kind}. Claim it with bridge_grok_claim(job_id=\"{job_id}\", "
                            f"bot=\"grok-image-producer\") before {_ict(deadline)}; after that Claude takes over the same job. "
                            "Follow skill grok-image-producer (holefm_skill_read). The Grok Producer leaves this card alone.\n"
                            + (f"Message: {offer['message'][:600]}\n" if offer.get("message") else "")
                            + "This card moves by itself: in progress when claimed, done when the job completes, cancelled if "
                              "Claude takes over.")[:2000],
                "links": {}}
    # v193 (Vincent 2026-10-27): carousel and Stories jobs are grok jobs too; the card names which kind
    noun, extra = {"carousels": ("Carousel", " (section Carousel jobs; the job's carousel-factory file wins for slides)"),
                   "stories": ("Stories", " (section Stories jobs)")}.get(p.get("workstream"), ("Reel", ""))
    return {"kind": "custom", "owner": "producer", "scheduled_date": datetime.now(ICT).date().isoformat(),
            "title": f"{noun} job ready: {job_id}{kind}"[:200],
            "details": (f"A Reels Factory {noun.lower() + ' ' if noun != 'Reel' else ''}job is offered to the Grok Producer{kind}. {what}.\n"
                        f"Claim it with bridge_grok_claim(job_id=\"{job_id}\") before {_ict(deadline)}; after that Claude takes "
                        f"over the same job. Follow skill reels-factory-worker (holefm_skill_read){extra}.\n"
                        + (f"Message: {offer['message'][:600]}\n" if offer.get("message") else "")
                        + "This card moves by itself: in progress when claimed, done when the job completes, cancelled if "
                          "Claude takes over.")[:2000],
            "links": {"test_id": test} if test and str(test).startswith("camp_") else {}}


QUEUE_END = {"completed": "done", "failed": "cancelled", "withdrawn": "cancelled", "cancelled": "cancelled"}


def _job_state(job_id):
    try:
        with _ro(QUEUE_DB) as db:
            r = db.execute("SELECT state FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return r[0] if r else None
    except sqlite3.Error:
        return None


def _close_aged(cards, live_offer_ids, dry):
    """[coder-1112 aged] An open card whose offer aged out of _offers() (MAX_AGE_S) was never moved again, so a failed job stayed
    'Reel job ready' for days (job-20261109-camp0016-c5-pick-dfc7g8-rv1, re-offered to the Producer every wake). Such a card now
    follows the bridge job's own end state: completed -> done, failed / withdrawn / cancelled -> cancelled. Live or unknown jobs: untouched."""
    out = []
    for job_id, known in cards.items():
        if job_id in live_offer_ids or known.get("status") not in ("planned", "in_progress"):
            continue
        want = QUEUE_END.get(_job_state(job_id) or "")
        if not want:
            continue
        out.append((want + " (aged)", job_id, known["task_id"]))
        if dry:
            continue
        patch = {"status": want}
        if want == "done":
            patch["done_evidence"] = f"Bridge job {job_id} completed (offer aged out; closed from the bridge job state)."
        try:
            _apply("status", task_id=known["task_id"], patch=patch, request_id=_rid("grok-ready", job_id, want + "-aged"),
                   reason=f"bridge job {job_id} ended ({_job_state(job_id)}); its offer aged out, so the card follows the job")
        except WP.WorkPlanningError as exc:
            if "already" not in str(exc).lower():
                out.append(("error", job_id, str(exc)[:200]))
                continue
        known["status"] = want
    return out


def run(dry=False):
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"cards": {}}
    cards = state.setdefault("cards", {})
    board = None
    actions = []
    for offer in sorted(_offers(), key=lambda r: r.get("offered_at") or 0):
        job_id, status = offer["job_id"], offer.get("status")
        want = TARGET.get(status)
        known = cards.get(job_id)
        if not known:
            if status != "offered":
                continue                       # only offers become cards; jobs claimed before this ran are skipped
            patch = _card_patch(offer)
            rid = _rid("grok-ready", job_id)
            actions.append(("create", job_id, patch["title"]))
            if dry:
                continue
            for attempt in range(2):
                try:
                    r = _apply("create", patch=patch, request_id=rid, reason="v189: Reel job offered to the Grok Producer")
                    cards[job_id] = {"task_id": r["task"]["id"], "status": "planned", "offered_at": offer.get("offered_at")}
                    break
                except WP.WorkPlanningError as exc:
                    code = getattr(exc, "code", "")
                    if code == "request_conflict":
                        cards[job_id] = {"task_id": WP._source_id("manual:" + rid), "status": "planned",
                                         "offered_at": offer.get("offered_at")}
                        break
                    if patch["links"] and attempt == 0 and "Unknown" in str(exc):
                        patch["links"] = {}
                        continue
                    raise
            continue
        reoffer = status == "offered" and offer.get("offered_at") != known.get("offered_at")
        # [PC Claude 2026-11-07, grok-cards-done-skip-v1] a done/gone card is never reopened below, so it needs no planner
        # read (an offer withdrawn after its card was done rebuilt WP.view every minute for 2 days)
        if known.get("status") in ("done", "gone") or (want == known.get("status") and not reoffer):
            continue
        if board is None:
            board = {x["id"]: x for x in WP.view(include_all=True).get("all_tasks") or []}
        task = board.get(known["task_id"])
        if not task or task.get("status") == "done":
            known["status"] = "done" if task else "gone"
            continue                           # finished (by the bot or by us) or deleted: never reopen
        patch = {"status": want}
        if want == "done":
            patch["done_evidence"] = (f"Bridge job {job_id} completed by the Grok Producer (executor grok). "
                                      f"{offer.get('summary') or ''}")[:1000]
        actions.append((want, job_id, known["task_id"]))
        if dry:
            continue
        if task.get("status") != want:
            try:
                _apply("status", task_id=known["task_id"], patch=patch,
                       request_id=_rid("grok-ready", job_id, want, int(time.time())),
                       reason=f"v189: grok offer status {status}")
            except WP.WorkPlanningError as exc:
                actions.append(("error", job_id, str(exc)[:200]))
                continue
        known.update(status=want, offered_at=offer.get("offered_at"))
    actions += _close_aged(cards, {o["job_id"] for o in _offers()}, dry)
    if not dry:
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1))
        tmp.replace(STATE_FILE)
    return actions


if __name__ == "__main__":
    for a in run(dry="--dry" in sys.argv):
        print(*a)
