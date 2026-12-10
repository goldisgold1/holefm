"""Story idea types (fix1201 batchB 6, Vincent Dec 1 2026): every Story idea in the inspiration library (state/story_inspo.json
items, scraped by core/story_inspo) gets ONE type, once: selfie / cta_selfie (link selfie) / scenery_daily (scenery) / highlight,
or "unsure". New items are typed as they arrive.

FOR    Elle's Stories queue (which ideas to send as which Story type, R-STORY-ROLE: 1 selfie, 1 CTA selfie, 1 scenery a day) and
       the supply per type (measured Dec 1: 1,493 ideas, every one with an empty type; selfie runway 7 days, scenery 0).
READER the existing label reader path: core/reel_labels.gemini (one generateContent call, JSON schema), the label model and prices
       of state/trend_settings.json (label_model, the cheap Flash-Lite), cost from the API's own usage (reel_labels.cost).
       Input: the picture (a video: its cover frame), made small (768 px long side), plus two scraped facts as text (a link
       sticker the scraper found on it; whether the creator kept it in a highlight). One call per idea, never repeated once typed.
CAPS   the shared daily label caps (label_spend_cap_usd_day, label_max_per_day): Reel + carousel labels + these reads together.
       Its own spend/count ledger: state/story_idea_types.json (core/carousel_labels and core/caps_settings add it in).
       At most TYPE_MAX_PER_RUN a run. While the label provider is out of credit or down (the Reel labels' last run says so, or
       this reader's own last call did) no call is made: the backlog waits and runs by itself when credit returns.
FAILS  a failed read is recorded on the idea (type_read.error, tries) and retried after 6 h, 3 tries; a provider outage uses no try.
LOOP   agreement(): the reader's type vs the purpose Elle or Vincent SENT the idea as (the person's call, the answer key; 2 on
       Dec 1), with counts. A spread alarm is written on every run when one type takes over 80% of 50+ typed ideas.
Off switch: state/upstream.json switches.story_idea_types = false (absent = on, as Vincent asked it to run when credit returns).
CLI: python -m core.story_idea_types tick [--max N] [--dry] | status | agree
"""
from __future__ import annotations

import argparse
import fcntl
import io
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent

STATE = Path(os.environ.get("SIT_STATE_DIR") or ROOT / "state")
STORE = STATE / "story_idea_types.json"
LOCK = STATE / ".story_idea_types.lock"
RUN_LOCK = STATE / ".story_idea_types.run.lock"
UTC = timezone.utc
TYPE_V = 1
TYPES = ("selfie", "cta_selfie", "scenery_daily", "highlight")
ANSWERS = TYPES + ("unsure",)
LABEL = {"selfie": "Selfie", "cta_selfie": "Link selfie (CTA)", "scenery_daily": "Scenery", "highlight": "Highlight",
         "unsure": "Unsure"}
TYPE_MAX_PER_RUN = 15          # TARGET: one labels run every 10-14 min -> about 60-75 an hour while the shared cap lasts
RETRY_ERROR_S = 6 * 3600
MAX_TRIES = 3
OUTAGE_WAIT_S = 3600           # after an outage answer, this reader waits an hour before its next try (one call an hour at most)
REEL_RUN_FRESH_S = 1800        # the Reel labels' last run counts as "the provider is out" only when this fresh
SPREAD_MIN, SPREAD_MAX = 50, 0.80
MAX_SIDE = 768
SWITCH = "story_idea_types"
GEMINI_HOOK = None             # tests: fn(prompt, images) -> (json_text, usage)
SETTINGS_HOOK = None           # tests: fn() -> settings dict
INSPO_HOOK = None              # tests: module-like with _read(), _locked(), LIB
REEL_STATE_HOOK = None         # tests: fn() -> the Reel labels' state dict


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _rl():
    import reel_labels as RL
    return RL


def _day(now: datetime) -> str:
    return _rl()._day(now)


def _ts(v) -> float:
    return _rl()._ts(v)


def _si():
    if INSPO_HOOK is not None:
        return INSPO_HOOK
    import story_inspo as SI
    return SI


def _settings() -> dict:
    if SETTINGS_HOOK:
        return SETTINGS_HOOK()
    import market_trends as MT
    return MT.settings()


# ------------------------------------------------------------------ own ledger (spend / count per ICT day, runs)
def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            d = {}
    except (OSError, ValueError):
        d = {}
    for k in ("spend", "count"):
        d.setdefault(k, {})
    d.setdefault("runs", [])
    return d


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".story_idea_types-", suffix=".tmp", dir=str(STATE))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, ensure_ascii=False)
            fh.write("\n")
        os.chmod(name, 0o644)
        os.replace(name, STORE)
    except BaseException:
        try:
            os.unlink(name)
        except FileNotFoundError:
            pass
        raise


@contextmanager
def _update():
    STATE.mkdir(parents=True, exist_ok=True)
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        yield d
        _save(d)


def spent_today(now: datetime | None = None) -> tuple[float, int]:
    """(usd, reads) this reader used today (ICT day, the label caps' day): read by core/carousel_labels and core/caps_settings."""
    d = load()
    day = _day(now or _now())
    return float((d.get("spend") or {}).get(day) or 0.0), int((d.get("count") or {}).get(day) or 0)


def _shared_spend(now: datetime) -> tuple[float, int]:
    """Reel + carousel label use today (the caps are shared)."""
    RL = _rl()
    day = _day(now)
    usd, n = 0.0, 0
    try:
        r = REEL_STATE_HOOK() if REEL_STATE_HOOK else RL.load()
        usd += float((r.get("spend") or {}).get(day) or 0.0)
        n += int((r.get("count") or {}).get(day) or 0)
    except Exception:  # noqa: BLE001
        pass
    try:
        import carousel_labels as CL
        c = CL.load()
        usd += float((c.get("spend") or {}).get(day) or 0.0)
        n += int((c.get("count") or {}).get(day) or 0)
    except Exception:  # noqa: BLE001
        pass
    return usd, n


def switch_on() -> bool:
    """Absent = on; switches.story_idea_types false = off; an unreadable switch file = off."""
    try:
        import upstream_switches as US
        return US.switches().get(SWITCH) is not False
    except Exception:  # noqa: BLE001
        return False


# ------------------------------------------------------------------ the rulebook (prompt) and the answer shape
RULEBOOK = """Story types (pick exactly ONE; evidence first):
- selfie: the creator herself is the main subject, her face clearly visible (a selfie, a mirror selfie, a photo of her taken
  for her). A casual moment of her day. No call to action. NOT this: she is small in the frame, turned away, or one of a group.
- cta_selfie (link selfie): a selfie as above that is BUILT around a call to action: a link sticker, a "link" / "tap here" /
  arrow sticker or text pointing somewhere, OR an obvious clear empty area (plain wall, sky, bed sheet) where a link sticker
  sits. NOT this: a selfie with no call to action and no clear empty area; a link sticker on a picture without her face.
- scenery_daily (scenery): a place, view, room, food, drink, car, pet, object, outfit laid out, or a daily-life moment WITHOUT
  her as the subject (no face, or a person tiny / turned away / only hands or feet). A link sticker on such a picture keeps it
  scenery. NOT this: anything where her face is the focus.
- highlight: made to be KEPT in a profile highlight, not a one-day moment: a highlight cover (an icon, logo or one word on a
  plain background), or a text-led card (about me, FAQ, rules, menu or prices, reviews, screenshots of messages). NOT this: a
  normal selfie or scene that merely sits in a highlight (type it selfie / cta_selfie / scenery_daily).
- unsure: none fits clearly, two fit equally, or the picture cannot be read (black, blurred, mostly text you cannot read).
Never guess: unsure is a good answer."""


def prompt(item: dict) -> str:
    facts = []
    ls = ((item.get("detected") or {}).get("link_sticker") or {})
    facts.append("the scraper found a link sticker on it" if ls else "the scraper found no link sticker on it")
    hl = item.get("highlights") or []
    facts.append("the creator kept it in a highlight" if hl else "it was not found in a highlight")
    kind = "the cover frame of a video Story" if item.get("media_type") == "video" else "a picture Story"
    return f"""You sort one Instagram Story idea for an adult-creator agency's Story planning (market research, never reposted).
You get {kind} from a creator's Stories or highlights. Facts from the scraper: {"; ".join(facts)}.
Answer ONLY with JSON matching the schema: first "evidence" (one or two lines: what is visible, where her face is, any sticker
or text, any clear empty area), then "her_face", then "call_to_action", then "type".

{RULEBOOK}"""


def schema() -> dict:
    return {"type": "OBJECT", "properties": {
        "evidence": {"type": "STRING"},
        "her_face": {"type": "STRING", "enum": ["clear", "small_or_partial", "none"]},
        "call_to_action": {"type": "STRING", "enum": ["link_sticker_or_cta", "empty_space_for_link", "none"]},
        "type": {"type": "STRING", "enum": list(ANSWERS)}},
        "required": ["evidence", "her_face", "call_to_action", "type"]}


def clean(raw) -> dict:
    """The reader's answer -> {type, evidence, her_face, call_to_action}. Anything outside the closed list = unsure."""
    d = raw if isinstance(raw, dict) else json.loads(raw)
    t = str(d.get("type") or "").strip()
    return {"type": t if t in ANSWERS else "unsure", "evidence": str(d.get("evidence") or "").strip()[:300],
            "her_face": str(d.get("her_face") or "")[:20], "call_to_action": str(d.get("call_to_action") or "")[:30]}


# ------------------------------------------------------------------ one idea
def media_path(item: dict, lib: Path) -> Path | None:
    """The picture read: the image itself, or a video's cover frame. None = nothing on disk to read."""
    rel = item.get("cover") if item.get("media_type") == "video" else item.get("file")
    if not rel:
        return None
    p = Path(lib) / str(rel)
    return p if p.is_file() else None


def _small(p: Path) -> bytes:
    try:
        from PIL import Image
        im = Image.open(p).convert("RGB")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82)
        return buf.getvalue()
    except Exception:  # noqa: BLE001  an unreadable picture is sent as it is (the reader may still answer unsure)
        return p.read_bytes()


def _gemini(text: str, images: list, model: str, sch: dict):
    if GEMINI_HOOK:
        return GEMINI_HOOK(text, images)
    return _rl().gemini(text, images, model, sch)


def read_one(item: dict, lib: Path, s: dict) -> dict:
    p = media_path(item, lib)
    if p is None:
        raise RuntimeError("no picture on the server for this idea")
    raw, usage = _gemini(prompt(item), [_small(p)], s["label_model"], schema())
    out = clean(raw)
    return {**out, "v": TYPE_V, "model": s["label_model"], "cost_usd": _rl().cost(usage, s),
            "tokens": {"in": usage.get("promptTokenCount"), "out": usage.get("candidatesTokenCount")}, "at": _iso(), "by": "reader"}


def todo(items: dict, handles: dict, now: datetime) -> list[dict]:
    """Ideas still without a type: unsent and not skipped first, then the newest; failed reads only after RETRY_ERROR_S and
    under MAX_TRIES (an outage uses no try)."""
    RL = _rl()
    rows = []
    for it in (items or {}).values():
        if not isinstance(it, dict) or it.get("type") in ANSWERS:
            continue
        tr = it.get("type_read") or {}
        if tr.get("error"):
            if now.timestamp() - _ts(tr.get("at")) < RETRY_ERROR_S:
                continue
            if int(tr.get("tries") or 0) >= MAX_TRIES and not RL.outage(tr.get("error")):
                continue
        rows.append(it)
    act = {h for h, r in (handles or {}).items() if isinstance(r, dict) and r.get("active", True)}
    rows.sort(key=lambda i: str(i.get("taken_at") or ""), reverse=True)
    rows.sort(key=lambda i: (bool(i.get("sent") or i.get("skipped")), i.get("handle") not in act))
    return rows


def _provider_out(d: dict, now: datetime) -> str | None:
    """Why no call is made now, or None. The Reel labels' fresh outage, or this reader's own outage under an hour old."""
    RL = _rl()
    w = d.get("outage_at")
    if w and now.timestamp() - _ts(w) < OUTAGE_WAIT_S:
        return "the label provider was out of credit or down at this reader's last call: waits an hour before trying again"
    try:
        r = (REEL_STATE_HOOK() if REEL_STATE_HOOK else RL.load()).get("runs") or []
    except Exception:  # noqa: BLE001
        r = []
    if r:
        last = r[-1]
        if now.timestamp() - _ts(last.get("at")) < REEL_RUN_FRESH_S and "out of credit or down" in str(last.get("skipped") or ""):
            return "the Reel labels' last run found the label provider out of credit or down: the backlog waits"
    return None


def _spread(items: dict) -> str | None:
    typed = [i.get("type") for i in (items or {}).values() if isinstance(i, dict) and i.get("type") in ANSWERS]
    if len(typed) < SPREAD_MIN:
        return None
    top = max(set(typed), key=typed.count)
    share = typed.count(top) / len(typed)
    return (f"spread alarm: {typed.count(top)} of {len(typed)} typed ideas are {LABEL[top]} ({share:.0%}); look at 20 of them"
            if share > SPREAD_MAX else None)


def tick(max_n: int | None = None, dry: bool = False, log=print, now: datetime | None = None) -> dict:
    now = now or _now()
    out = {"typed": [], "errors": [], "skipped": None}
    if not switch_on():
        return {**out, "skipped": "switched off (switches.story_idea_types = false)"}
    n = max(0, int(max_n if max_n is not None else TYPE_MAX_PER_RUN))
    if dry:   # reads only: no lock file, no ledger, no call
        data = _si()._read()
        rows = todo(data.get("items") or {}, data.get("handles") or {}, now)
        return {**out, "left": len(rows), "dry": True, "would_read": [r["id"] for r in rows[:n]]}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another Story idea types run"}
        SI = _si()
        lib = Path(getattr(SI, "LIB", "/var/lib/story-inspo"))
        data = SI._read()
        rows = todo(data.get("items") or {}, data.get("handles") or {}, now)
        out["left"] = len(rows)
        s = _settings()
        cap_usd, cap_n = float(s["label_spend_cap_usd_day"]), int(s["label_max_per_day"])
        d = load()
        day = _day(now)
        mine_usd, mine_n = float(d["spend"].get(day) or 0.0), int(d["count"].get(day) or 0)
        oth_usd, oth_n = _shared_spend(now)
        why_out = _provider_out(d, now)
        if why_out:
            out["skipped"] = why_out
        elif mine_usd + oth_usd >= cap_usd:
            out["skipped"] = f"daily spend cap reached (${mine_usd + oth_usd:.4f} of ${cap_usd:.2f}, Reel + carousel labels + Story types)"
        elif mine_n + oth_n >= cap_n:
            out["skipped"] = f"daily label cap reached ({mine_n + oth_n})"
        else:
            RL = _rl()
            for it in rows[:n]:
                if mine_usd + oth_usd >= cap_usd or mine_n + oth_n >= cap_n:
                    out["skipped"] = "a daily cap was reached during the run"
                    break
                iid = it["id"]
                try:
                    res = read_one(it, lib, s)
                except Exception as exc:  # noqa: BLE001  one idea failing does not stop the run
                    err = f"{type(exc).__name__}: {str(exc)[:200]}"
                    outage = RL.outage(exc)
                    with SI._locked() as dd:
                        cur = dd["items"].get(iid)
                        if cur is not None and cur.get("type") not in ANSWERS:
                            prev = cur.get("type_read") or {}
                            cur["type_read"] = {"error": err, "at": _iso(),
                                                "tries": int(prev.get("tries") or 0) + (0 if outage else 1)}
                    out["errors"].append({"id": iid, "error": err[:160]})
                    if outage:
                        with _update() as ld:
                            ld["outage_at"] = _iso(now)
                        out["skipped"] = "the label provider is out of credit or down: the rest waits"
                        break
                    continue
                mine_usd += res["cost_usd"]
                mine_n += 1
                with _update() as ld:
                    ld["spend"][day] = round(float(ld["spend"].get(day) or 0.0) + res["cost_usd"], 6)
                    ld["count"][day] = int(ld["count"].get(day) or 0) + 1
                    ld.pop("outage_at", None)
                with SI._locked() as dd:
                    cur = dd["items"].get(iid)
                    if cur is not None and cur.get("type") not in ANSWERS:   # once: a type already there is never replaced
                        cur["type"] = res["type"]
                        cur["type_read"] = {k: res[k] for k in ("v", "evidence", "her_face", "call_to_action", "model", "cost_usd",
                                                                "tokens", "at", "by")}
                out["typed"].append({"id": iid, "type": res["type"], "cost_usd": res["cost_usd"]})
                log(f"typed {iid}: {res['type']} (${res['cost_usd']:.5f})")
        out["left"] = max(0, len(rows) - len(out["typed"]))
        try:
            alarm = _spread(SI._read().get("items") or {})
        except Exception:  # noqa: BLE001
            alarm = None
        out["alarm"] = alarm
        with _update() as ld:
            ld["runs"] = (ld.get("runs") or [])[-19:] + [{"at": _iso(now), "typed": len(out["typed"]), "errors": len(out["errors"]),
                                                          "skipped": out["skipped"], "left": out["left"], "alarm": alarm,
                                                          "spend_today": round(mine_usd, 6)}]
    return out


# ------------------------------------------------------------------ the answer key: what a person sent each idea as
def agreement(items: dict | None = None) -> dict:
    """The reader's type vs the purpose Elle or Vincent SENT the idea as (sent.purpose: cta_selfie / selfie / scenery_daily),
    per type with counts. Highlight has no person's call yet (nothing is sent as a highlight)."""
    items = items if items is not None else (_si()._read().get("items") or {})
    per, n, agree = {}, 0, 0
    for it in items.values():
        purpose = (it.get("sent") or {}).get("purpose")
        if purpose not in TYPES or it.get("type") not in ANSWERS:
            continue
        n += 1
        row = per.setdefault(purpose, {"key": 0, "agree": 0})
        row["key"] += 1
        if it["type"] == purpose:
            row["agree"] += 1
            agree += 1
    return {"answer_key": n, "agree": agree, "rate": round(agree / n, 3) if n else None, "per_type": per,
            "note": "answer key = ideas a person sent as a Story type; under 30 = not proven"}


def status() -> dict:
    items = _si()._read().get("items") or {}
    by = {}
    for it in items.values():
        t = it.get("type") if it.get("type") in ANSWERS else ("failed, waits" if (it.get("type_read") or {}).get("error") else "not typed")
        by[t] = by.get(t, 0) + 1
    d = load()
    return {"ideas": len(items), "by_type": by, "spend": dict(list(sorted(d["spend"].items()))[-7:]), "last_runs": d["runs"][-3:],
            "switch_on": switch_on(), "agreement": agreement(items)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Story idea types (fix1201 batchB 6)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--max", type=int)
    t.add_argument("--dry", action="store_true")
    sub.add_parser("status")
    sub.add_parser("agree")
    a = ap.parse_args(argv)
    if a.cmd == "tick":
        print(json.dumps(tick(a.max, dry=a.dry), indent=1, default=str))
    elif a.cmd == "status":
        print(json.dumps(status(), indent=1, default=str))
    else:
        print(json.dumps(agreement(), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
