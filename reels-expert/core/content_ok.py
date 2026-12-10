"""R-COO-CONTENT-OK (PC Claude 2026-11-08). Owner words, Vincent 2026-11-08 ~11:30 ICT:
  "Oh shit one more thing coo have to approve stories and carousels as well build That into review queues of course all content
   need to be an ouput of the BOTH folder on the vps ( media tool)"

A Story image or a carousel posts ONLY after the COO (Elle) approves it in HoleBot Review (bot.holeacquisition.com/review/,
Stories / Carousels tabs). Vincent may approve too; who decided is recorded. Nothing is approved by default; Skip keeps it off.
An approval is for the exact media tool BOTH version that was shown (R-MEDIA-BOTH, core/media_gate.py): a new BOTH file needs a
new look. (Reels differ: an unreviewed Reel posts at its slot, R-AUTOPOST.)

state/content_ok.json (0644: the connector's read worker checks carousels too)
  {"items": {"story:<master sha>" | "carousel:<job_id>|<ec_id>": rec}, "log": [...]}
  rec = {"kind": story|carousel, "state": approved|skipped, "by": Elle|Vincent, "at", "note", "both": [BOTH shas, slide order],
         "master" | "job_id" + "ec_id", "history": [...]}
Readers: core/repost_pipeline.story_ready (Zernio Stories + the Pixel plan), core/reel_post.bonus_check (a Story file must be a
copy of an approved BOTH image), core/carousel_post.check (blocker until approved). Writer: core/review_queue (HoleBot Review).
CLI: python -m core.content_ok status | show KEY

Approve / Fix / Reject (PC Claude 2026-11-08; Vincent ~13:45 ICT "its not suppose to be skip but REJECT or APPROVE", ~13:50 "No those
need a Fix button that send back to its agent to remake if needed"): Fix = held while the agent that made it (Image Producer /
Story Maker / Carousel Maker) remakes it once from the reasons + note (state "fix"; at most FIX_CAP fixes along one item's chain of
remakes; the remake comes back to Review as a new item linked to this one, core/review_queue). Reject = dropped for good (stored
as the old internal state "skipped", with the reasons + note for the maker's lessons). Nothing on screen says Skip any more.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "state" / "content_ok.json"
LOCK = ROOT / "state" / ".content_ok.lock"
APPROVERS = ("Elle", "Vincent")
RULE = "R-COO-CONTENT-OK"
FIX_CAP = 2   # Fix (the maker remakes it) at most twice per item, counted along its chain of remakes (Vincent 2026-11-08 ~13:50 ICT)
WORDS_FIX = ('Vincent 2026-11-08 ~13:45 ICT: "its not suppose to be skip but REJECT or APPROVE"; ~13:50: "No those need a Fix button '
             'that send back to its agent to remake if needed"')
WORDS = ('Vincent 2026-11-08 ~11:30 ICT: "coo have to approve stories and carousels as well build That into review queues of '
         'course all content need to be an ouput of the BOTH folder on the vps ( media tool)"')
PAGE = "https://bot.holeacquisition.com/review/"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d.setdefault("items", {})
    d.setdefault("log", [])
    return d


def _save(d: dict) -> None:
    d["log"] = d["log"][-2000:]
    d["updated"] = _now()
    fd, tmp = tempfile.mkstemp(dir=STORE.parent, prefix=".content_ok.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def story_key(master_sha: str) -> str:
    return "story:" + str(master_sha)


def carousel_key(job_id: str, ec_id: str) -> str:
    return f"carousel:{job_id}|{ec_id}"


def state_of(key: str, both: list | None = None, d: dict | None = None) -> tuple[str, dict]:
    """(waiting | approved | skipped | fix | fix_back | changed, rec). "changed" = approved, but the BOTH file(s) differ from what was
    approved. skipped = Rejected (dropped for good). fix = sent back to its maker for a remake (held); fix_back = this same item
    (a carousel job run again) now has other BOTH files than the ones sent back: its remake is back and waits for a new look."""
    rec = (d or load())["items"].get(key) or {}
    st = rec.get("state")
    if st == "skipped":
        return "skipped", rec
    if st == "fix":
        return ("fix_back" if both is not None and list(both) != list(rec.get("both") or []) else "fix"), rec
    if st != "approved":
        if not st and both:   # v1-reviewer-qa 1207: switches.inspector_live on -> Image Inspector PASS approves Story/carousel
            try:
                import reel_inspector as _RI
                if _RI.inspector_live():
                    im = _RI.image_inspector_ok(key)
                    if im:
                        return "approved", {"state": "approved", "by": im["by"], "at": im["at"], "both": list(both), "inspector": True}
            except Exception:  # noqa: BLE001
                pass
        if not st and both:   # REVIEWER Nov 29: nobody decided -> the machine's pass of these exact BOTH files (switch per kind)
            try:
                import machine_review as _MR
                kind = "story" if str(key).startswith("story:") else "carousel"
                m = _MR.machine_ok(kind, key, list(both))
                if m:
                    return "approved", {"state": "approved", "by": m["by"], "at": m["at"], "both": list(both), "machine": True}
            except Exception:  # noqa: BLE001  unreadable = waits for a person
                pass
        return "waiting", rec
    if both is not None and list(both) != list(rec.get("both") or []):
        return "changed", rec
    return "approved", rec


def _why(kind: str, st: str, rec: dict) -> str:
    tab = "Stories" if kind == "story" else "Carousels"
    if st == "skipped":
        return f"rejected in HoleBot Review by {rec.get('by')} ({str(rec.get('at') or '')[:16]}): dropped for good ({RULE})"
    if st == "fix":
        return (f"sent back for a remake (Fix {rec.get('fix_n') or 1} of {FIX_CAP}) in HoleBot Review by {rec.get('by')}: held until "
                f"the remake comes back and is approved in HoleBot Review -> {tab} ({RULE})")
    if st == "fix_back":
        return f"its remake is back: it posts only after a new Approve in HoleBot Review -> {tab} ({RULE})"
    if st == "changed":
        return (f"its media tool BOTH version changed since {rec.get('by')} approved it: it needs a new Approve in HoleBot Review "
                f"-> {tab} ({RULE})")
    return f"not approved by the COO yet: it posts only after Elle (or Vincent) approves it in HoleBot Review -> {tab} ({RULE})"


def story_ok(master_sha: str, both_sha: str | None) -> tuple[bool, str]:
    st, rec = state_of(story_key(master_sha), [both_sha] if both_sha else None)
    if st == "approved" and both_sha:
        return True, f"approved by {rec.get('by')} {str(rec.get('at') or '')[:16]}"
    return False, _why("story", st, rec)


def carousel_ok(job_id: str, ec_id: str, both: list | None) -> tuple[bool, str]:
    st, rec = state_of(carousel_key(job_id, ec_id), both)
    if st == "approved" and both:
        return True, f"approved by {rec.get('by')} {str(rec.get('at') or '')[:16]}"
    if st == "approved" and not both:
        return False, f"approved by {rec.get('by')}, but its media tool BOTH slides are missing (R-MEDIA-BOTH)"
    return False, _why("carousel", st, rec)


def story_accounts_pick(accounts, now: datetime | None = None) -> list | None:
    """R-POST-ACCOUNTS (Vincent Nov 22, from post_accounts.RULE_FROM): at Approve in HoleBot Review -> Stories every eligible Story
    account is ticked by default; Elle may untick. None given = all eligible. Every id must be eligible for Stories now; unticking
    all of them is a Reject, not an Approve. Before the switch: None (every account, as before)."""
    import post_accounts as PA
    if not PA.active(now):
        return None
    el = [r["id"] for r in PA.eligible("story", now)]
    if accounts is None:
        if not el:
            raise ValueError("no account is eligible for Stories now (R-POST-ACCOUNTS): nothing to approve it for")
        return el
    picked = list(dict.fromkeys(str(a or "").strip() for a in accounts if str(a or "").strip()))
    if not picked:
        raise ValueError("tick at least one account (unticking every account is a Reject)")
    bad = [a for a in picked if a not in el]
    if bad:
        raise ValueError("not eligible for Stories now: " + "; ".join(f"{a}: {PA.why_not(a, 'story', now) or 'not eligible'}"
                                                                       for a in bad[:6]) + " (R-POST-ACCOUNTS)")
    return picked


def account_ticked(rec: dict, account: str) -> bool:
    """A Story approval's ticked accounts (R-POST-ACCOUNTS); no list (approved before the rule) = every account."""
    acc = (rec or {}).get("accounts")
    return acc is None or str(account) in acc


def story_file_block(out: str, rw, rp) -> str | None:
    """reel_post.bonus_check (content_type story with a media file): None = this file is a per-account copy of a Story image
    whose BOTH version the COO approved (lineage in state/media_both_lineage.json); else the blocker text."""
    import media_gate as MG
    sha = MG._output_sha(out, rw, rp)
    lin = MG.lineage(sha) if sha else None
    if not lin or lin.get("kind") != "story" or not lin.get("master"):
        return (f"this Story file was not made from an approved Story image: only copies of a media tool BOTH image that the COO "
                f"approved in HoleBot Review -> Stories post ({RULE}, R-MEDIA-BOTH)")
    ok, why = story_ok(str(lin["master"]), str(lin.get("from_both_sha") or ""))
    if ok and lin.get("account"):
        _st, rec = state_of(story_key(str(lin["master"])))
        if not account_ticked(rec, lin["account"]):
            return (f"{rec.get('by')} unticked account {lin['account']} when approving this Story in HoleBot Review -> Stories: "
                    "it gets no copy (R-POST-ACCOUNTS)")
    return None if ok else why


def _machine_may(person: str, kind: str) -> bool:
    """REVIEWER Nov 29 (owner: the machine rejects on its own): the machine reviewer may send a Story / carousel to Fix or Reject
    only while that kind's switch is on (machine_qa_stories / machine_qa_carousels). Anything unreadable = no."""
    try:
        import machine_review as _MR
        return person == _MR.BY and _MR.switch_on("story" if kind == "story" else "carousel")
    except Exception:  # noqa: BLE001
        return False


def decide(person: str, kind: str, key: str, action: str, *, both: list, note: str = "", meta: dict | None = None,
           reasons: list | None = None, slides: list | None = None, fix: dict | None = None) -> dict:
    """One Approve / Fix / Reject from HoleBot Review (person = the signed-in HoleBot login). reject (old name skip) = dropped for
    good; fix = held while its maker remakes it (fix = {n, cap, bot, wake, asked_at, ...} from core/review_queue)."""
    if person not in APPROVERS and not _machine_may(person, kind):
        return {"ok": False, "error": "Only Elle (COO) or Vincent can approve Stories and carousels."}
    if action == "skip":
        action = "reject"
    if kind not in ("story", "carousel") or action not in ("approve", "fix", "reject"):
        return {"ok": False, "error": "kind story|carousel, action approve|fix|reject"}
    if action == "approve" and not both:
        return {"ok": False, "error": "Its media tool BOTH version is not back yet: nothing to approve."}
    if action in ("fix", "reject") and not (reasons or str(note or "").strip()):
        return {"ok": False, "error": "Pick at least one reason or write a note."}
    if action == "fix" and not fix:
        return {"ok": False, "error": "fix details missing"}
    now = _now()
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        old = d["items"].get(key) or {}
        hist = (old.get("history") or []) + ([{k: old.get(k) for k in ("state", "by", "at", "note", "both")}] if old else [])
        rec = {"kind": kind, "state": {"approve": "approved", "fix": "fix"}.get(action, "skipped"), "decision": action, "by": person,
               "at": now, "note": str(note or "").strip()[:1000], "both": list(both or []), **(meta or {}), "history": hist[-20:]}
        if reasons:
            rec["reasons"] = [str(r) for r in reasons][:15]
        if slides:
            rec["slides"] = [int(s) for s in slides][:20]
        if fix:
            rec["fix"], rec["fix_n"] = dict(fix), int(fix.get("n") or 1)
        d["items"][key] = rec
        d["log"].append({"at": now, "key": key, "kind": kind, "action": action, "by": person, "both": list(both or []),
                         "note": rec["note"], "was": old.get("state") or "waiting", **({"reasons": rec["reasons"]} if reasons else {}),
                         **({"fix_n": rec["fix_n"]} if fix else {})})
        _save(d)
    return {"ok": True, "key": key, "state": rec["state"], "by": person, "at": now}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="content_ok")
    ap.add_argument("cmd", choices=["status", "show"])
    ap.add_argument("key", nargs="?")
    a = ap.parse_args(argv)
    d = load()
    if a.cmd == "show":
        print(json.dumps(d["items"].get(a.key or ""), indent=1, ensure_ascii=False))
        return 0
    from collections import Counter
    print(json.dumps({"rule": RULE, "approvers": APPROVERS, "items": len(d["items"]),
                      "by_state": dict(Counter(f"{r.get('kind')}:{r.get('state')}" for r in d["items"].values())),
                      "last": d["log"][-5:]}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
