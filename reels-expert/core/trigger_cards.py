"""trigger_cards (lights3-1202, finish list C-VD10; decisions A40, A49, A65): one card per build-later gate, raised ONCE to its owner when
its condition holds. The gates stay shut until then; nothing here builds or switches anything.

  originals       R-MIX (Vincent Nov 28-29: originals "after we validatws a good positioning"; memory originals-format-skill-1129):
                  a model's position passed profile visits (fit ladder gate "pos" done)                                 -> Vincent
  milk_check      R-WINNER-RECYCLE: an account first reaches 200 followers -> Elle checks the Trial Reels option on the phone and
                  marks the card done (that is the tick)                                                                 -> Elle
  milk_unlock     R-WINNER-RECYCLE: the model's profile-visit step passed + 200+ followers + Elle's tick (her card done)  -> Vincent
  bridge_split    R-BRIDGE-SPLIT: her look and profile steps passed (gates "pos" and "profile" done) AND about 40 link visits
                  a day (GUESS: the builder default written in the rule; owner may overrule)                            -> Vincent
  usfit_learner   our own Reels with a real US share, joined to their Reel card, reach 20 (GUESS: PC Claude's count; Vincent Nov 30
                  "us fit is learn overtime from our own data"; rows in state/us_fit_rows.json, C-RR05)                  -> Vincent
  agency          A49: the money gate (50 fans past 30 days, Vincent Nov 22) has been read (the money step has a verdict) -> Vincent
  business_limits A65 / R-RENEWAL: 30+ fans are due for the month-1 renewal read                                         -> Vincent

Inputs are read soft: an input that cannot be read raises no card (it is listed under "not_read" in state/trigger_cards.json).
Each card key is fired once (state/trigger_cards.json + the board's own one-card-per-key). Called from the doctor run, hourly.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "trigger_cards.json"
EVERY_MIN = 60
FOLLOWERS_MIN = 200          # R-WINNER-RECYCLE
LINK_VISITS_DAY = 40         # R-BRIDGE-SPLIT builder default (GUESS)
USFIT_ROWS_MIN = 20          # GUESS (PC Claude, Dec 2 brief)
DUE_FANS_MIN = 30            # R-RENEWAL
SPEC = "docs/superpowers/specs/2026-11-29-original-reels-format-skill.md"


def _gate(m: dict, key: str) -> str | None:
    for g in ((m.get("fit") or {}).get("gates") or []):
        if g.get("key") == key:
            return g.get("state")
    return None


def _step(m: dict, key: str) -> str | None:
    for s in m.get("steps") or []:
        if s.get("key") == key:
            return s.get("state")
    return None


def due(inp: dict) -> list[dict]:
    """Pure. inp: models [ladder rows], followers {handle: n} | None, model_of {handle: model id}, ticks {handle: bool},
    link_visits_day float | None, usfit_n int | None, due_fans int | None, fired set. -> cards not fired yet."""
    out, fired = [], set(inp.get("fired") or ())

    def add(key, owner, title, body, guess=False):
        if key not in fired:
            out.append({"key": key, "owner": owner, "title": title[:150], "body": body + ("\nGUESS: this condition is not on record "
                        "from Vincent; it was set by goal and can be changed." if guess else ""), "guess": guess})

    models = [m for m in inp.get("models") or [] if isinstance(m, dict) and m.get("id")]
    for m in models:
        mid, name = m["id"], m.get("name") or m["id"]
        if _gate(m, "pos") == "done":
            add(f"originals-{mid}", "ceo", f"Original Reels can start for {name}",
                f"{name}'s position passed profile visits (fit ladder: POS fit done). R-MIX: originals only after that, inside a format "
                f"that already won with direct copies, a small share, copies stay the control. Open the build from {SPEC}; you approve "
                "the start.")
        if _gate(m, "pos") == "done" and _gate(m, "profile") == "done" and inp.get("link_visits_day") is not None \
                and inp["link_visits_day"] >= LINK_VISITS_DAY:
            add(f"bridge_split-{mid}", "ceo", f"Bridge page split test can be built for {name}",
                f"Her look and profile steps passed and her link visits are {inp['link_visits_day']:.0f} a day (line {LINK_VISITS_DAY}). "
                "R-BRIDGE-SPLIT: version A to half her visitors, B to the other half, judged like today's funnel tests. Launching it "
                "stays yours.", guess=True)
        if _step(m, "money") in ("done", "failed"):
            add(f"agency-{mid}", "ceo", f"The money gate was read for {name}: outside chatting agency?",
                "Decision A49 (yours): outsource chatting to an agency for 15-20% of profit once the funnel brings subscribers and "
                "the money gate (50 fans past 30 days) has been read. It has been read now. Contract, money share and chat ownership "
                "stay your call.")
    fol, mof, ticks = inp.get("followers"), inp.get("model_of") or {}, inp.get("ticks") or {}
    if isinstance(fol, dict):
        by_id = {m["id"]: m for m in models}
        for h, n in sorted(fol.items()):
            if n is None or n < FOLLOWERS_MIN:
                continue
            add(f"milk_check-{h}", "coo", f"Check Trial Reels on @{h}",
                f"@{h} has {n} followers (200+). On the phone, check that Instagram offers Trial Reels on this account. If it does, "
                "mark this card done (that is your tick for winner milking, R-WINNER-RECYCLE). If it does not, leave a note.")
            m = by_id.get(mof.get(h))
            if m and _gate(m, "pos") == "done" and ticks.get(h):
                add(f"milk_unlock-{h}", "ceo", f"Winner milking unlocked on @{h}",
                    f"All three hold (R-WINNER-RECYCLE): her profile-visit step passed, @{h} has {n} followers, Elle confirmed Trial "
                    "Reels. Winners (under 7 days, 5x the account median, 3,000+ views, US 30%+) can now be milked as Trial Reels.")
    if inp.get("usfit_n") is not None and inp["usfit_n"] >= USFIT_ROWS_MIN:
        add("usfit_learner", "ceo", "The US-fit learner has enough of our own Reels",
            f"{inp['usfit_n']} of our Reels have a real US share joined to their Reel card (state/us_fit_rows.json). Your words "
            "Nov 30: \"us fit is learn overtime from our own data\". The learner can be built and scored against these.", guess=True)
    if inp.get("due_fans") is not None and inp["due_fans"] >= DUE_FANS_MIN:
        add("business_limits", "ceo", "Business limits can be set now",
            f"{inp['due_fans']} fans are due for the month-1 renewal read (R-RENEWAL needs 30+), so a renewal rate can be read. "
            "Decision A65: the business limits (margin, cost per $1 NET) wait for this; setting them is yours.")
    return out


# ---------------------------------------------------------------- live inputs (each soft: None = not read)
def _json(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _models():
    import pmf_ladder as PL
    d, code = PL.api_get("Vincent")
    return list(d.get("models") or []) if code == 200 and isinstance(d, dict) else None


def _followers():
    import insights as IN
    out = {}
    for h in IN.all_accounts():
        a = (IN.latest_scan(h) or {}).get("account") or {}
        if isinstance(a.get("total_followers"), (int, float)):
            out[str(h).lstrip("@")] = int(a["total_followers"])
    return out


def _model_of():
    reg = _json(STATE / "models.json", {}) or {}
    out = {}
    for pid, a in (reg.get("accounts") or {}).items():
        if isinstance(a, dict) and a.get("model"):
            h = str(a.get("handle") or a.get("ig_handle") or pid).lstrip("@")
            out[h] = a["model"]
    return out


def _link_visits_day():
    d = _json(STATE / "pmf_pos_funnel.json")
    if not isinstance(d, dict) or not d:
        return None
    _ts, v = d[sorted(d)[-1]]
    days = float(((v or {}).get("period") or {}).get("days") or 0)
    bv = (((v or {}).get("total") or {}).get("values") or {}).get("bridge_visits")
    return None if not days or bv is None else float(bv) / days


def _usfit_n():
    d = _json(STATE / "us_fit_rows.json")
    if not isinstance(d, dict) or not isinstance(d.get("rows"), list):
        return None
    # a row counts only with its real US share AND joined to its Reel card (where the Reel's features come from); Dec 2: 34 rows
    # carry a US share, 12 are joined to their card (outfit, hair, background, US cues and language are not stored yet)
    return sum(1 for r in d["rows"] if isinstance(r, dict) and isinstance(r.get("us_pct"), (int, float)) and r.get("joined_card"))


def _due_fans():
    b = (_json(STATE / "retention_snapshot.json", {}) or {}).get("build") or {}
    return int(b["due"]) if isinstance(b.get("due"), (int, float)) else None


def _ticks(store: dict) -> dict:
    """Elle's tick = her milk_check card marked done on the board."""
    ids = {k[len("milk_check-"):]: v.get("card") for k, v in (store.get("fired") or {}).items() if k.startswith("milk_check-")}
    if not ids:
        return {}
    import auto_verdict as AV
    _wp, _rev, tasks = AV._board()
    return {h: str((tasks.get(cid) or {}).get("status") or "") in ("done", "completed") for h, cid in ids.items() if cid}


def _save(store: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=str(STATE), prefix=".trigger_cards.", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STORE)


def run(now: datetime | None = None, dry: bool = False, card=None, force: bool = False) -> dict:
    """Read the inputs, raise the due cards once. card(owner, title, body, key) -> {id} | None (default: auto_verdict._card)."""
    now = now or datetime.now(timezone.utc)
    store = _json(STORE, {}) or {}
    last = store.get("at")
    if not force and last and now - datetime.fromisoformat(last) < timedelta(minutes=EVERY_MIN):
        return {"skipped": "ran under an hour ago"}
    inp, not_read = {"fired": set((store.get("fired") or {}).keys())}, []
    for k, fn in (("models", _models), ("followers", _followers), ("model_of", _model_of), ("link_visits_day", _link_visits_day),
                  ("usfit_n", _usfit_n), ("due_fans", _due_fans)):
        try:
            inp[k] = fn()
        except Exception as exc:  # noqa: BLE001  an unreadable input raises no card
            inp[k] = None
            not_read.append(f"{k}: {type(exc).__name__}")
        if inp[k] is None and not any(x.startswith(k + ":") for x in not_read):
            not_read.append(f"{k}: none")
    try:
        inp["ticks"] = _ticks(store)
    except Exception as exc:  # noqa: BLE001
        inp["ticks"] = {}
        not_read.append(f"ticks: {type(exc).__name__}")
    cards = due(inp)
    raised = []
    if not dry:
        if card is None:
            import auto_verdict as AV

            def card(owner, title, body, key):
                return AV._card("custom", owner, title, body, "", key, True, links_ok=False)
        fired = store.setdefault("fired", {})
        for c in cards:
            try:
                r = card(c["owner"], c["title"], c["body"], f"trigger-{c['key']}")
            except Exception as exc:  # noqa: BLE001  retried next hour
                not_read.append(f"card {c['key']}: {type(exc).__name__}")
                continue
            if r:
                fired[c["key"]] = {"at": now.isoformat(), "owner": c["owner"], "card": r.get("id"), "title": c["title"]}
                raised.append(c["key"])
        store.update(at=now.isoformat(), not_read=not_read,
                     inputs={k: (len(v) if isinstance(v, (list, dict, set)) else v) for k, v in inp.items() if k != "fired"})
        _save(store)
    return {"due": [c["key"] for c in cards], "raised": raised, "not_read": not_read}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "core"))
    print(json.dumps(run(dry="--dry" in sys.argv, force=True), indent=1, default=str))
