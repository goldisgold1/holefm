"""node_calls (calls-1125, Vincent Nov 25 "yeah"; placement from mockup birdseye-v12, its on-node boxes + count badges only):
every open decision ALSO shows on its own step of the Bird's-eye map. The Board and its widgets stay exactly as they are.

One decision = one record. The records are the Board's OWN objects, read through the Board's own reads:
  - today_view.api_get("Vincent")  the Today steps (Money / Tests / Production / POS / Rules & owners), same 60 s memo as the Board
  - cluster_bank.actions + _notice the bank's done notices (Undo / Review), the same ones the Board's Production section shows
  - cluster_bank.bank_rows         flow per main-posting cluster (drying = "+ Add creators")
  - state/upstream_health.json     cluster_bank.health(), the hourly upstream snapshot (labels behind + their cause)
  - positioning_gold.load          open creator-label conflicts (his label vs the bot's)
place() puts each record on exactly ONE node ("<model id>:<node>", "machine:<step>" or "you"); "also" lists where a mirror is drawn
without counting it again. The page's buttons post to the SAME endpoints the Board uses. Read-only; Vincent only (Elle gets none).

onlyyou-1126 (mockup birdseye-v11): owner_tasks() adds the NON-decision things only Vincent can do to the Only-you strip, each from
live state and gone by itself when that state clears (nothing is hardcoded):
  - apify_intake.state()                  "no APIFY_TOKEN on the server" (a secret: only he adds it; switched off on purpose = no line)
  - state/upstream_health.json labels row  failing on Gemini credits -> "Top up Gemini" (other causes stay on the Labels call)
  - state/system_tracker.json boxes        provider_blocks (paid tools blocked by credit), scraper "burners ready 0 of N",
                                           pixel_reads (the Insights phone); a snapshot older than 6 h says its age
  - rules_of_record pending                rule changes that bind at the next Monday 06:00 ICT release window
The Labels calls (labels behind, creators to label) stay on Labels and are mirrored in the strip ("also": you), never counted twice.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YOU = "you"
NOTICES_SHOWN = 6   # the Board's noticesCard shows the newest 6


def _first_live(models: list) -> dict:
    return next((m for m in models or [] if m.get("status") == "live"), None) or {}


def _by_name(models: list, name) -> dict | None:
    n = str(name or "").strip().lower()
    return next((m for m in models or [] if str(m.get("name") or "").strip().lower() == n), None) if n else None


def _here(m: dict) -> str:
    return next((x.get("key") for x in m.get("road") or [] if x.get("here")), None) or "built"


def _row_state(steps: list, test_id) -> str | None:
    for st in steps or []:
        for m in ((st.get("battle") or {}).get("models") or []):
            for r in m.get("rows") or []:
                if (r.get("test") or {}).get("id") == test_id:
                    return r.get("state")
    return None


TRACKER_OLD_H = 6   # a tracker snapshot older than this says its age on the lines it feeds
BURNERS_RX = re.compile(r"burners ready (\d+) of (\d+)")
READ_AGE_RX = re.compile(r"newest read (\d+ (?:days?|h)) old")


def _age_h(iso, now) -> float | None:
    from datetime import datetime
    try:
        t = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return (now - t).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def _bad(box) -> bool:
    return isinstance(box, dict) and box.get("status") in ("red", "yellow")


def owner_tasks(tracker: dict | None, health_rows: list | None, apify: dict | None, pending: list | None, now) -> list:
    """Pure. The non-decision owner tasks for the Only-you strip, one plain line each: [{id, title, sub}] (order = upstream first)."""
    out = []
    boxes = (tracker or {}).get("boxes") or {}
    age = _age_h((tracker or {}).get("generated_at"), now)
    aged = f" · checked {int(age)} h ago" if age is not None and age > TRACKER_OLD_H else ""
    if apify and not apify.get("on") and "APIFY_TOKEN" in str(apify.get("why") or ""):
        out.append({"id": "owner:apify", "title": "Add the Apify token on the server", "sub": "creator search by Apify is off until it is there"})
    lab = next((r for r in health_rows or [] if r.get("key") == "labels"), None)
    if lab and lab.get("state") in ("red", "yellow") and re.search(r"Gemini credits", str(lab.get("why") or "")):
        n = lab.get("value")
        out.append({"id": "owner:gemini", "title": "Top up Gemini", "sub": f"labels stopped · {n} Reels waiting" if isinstance(n, int) else "labels stopped"})
    pb = boxes.get("provider_blocks")
    if _bad(pb):
        out.append({"id": "owner:credits", "title": "Top up the paid tools", "sub": (str(pb.get("face") or "a job is blocked by credit")[:70] + aged)})
    m = BURNERS_RX.search(str((boxes.get("scraper") or {}).get("face") or ""))
    if m and int(m.group(1)) == 0:
        out.append({"id": "owner:burners", "title": "Sign in a burner account", "sub": f"burners ready 0 of {m.group(2)} · scraping waits{aged}"})
    px = boxes.get("pixel_reads")
    if isinstance(px, dict) and px.get("status") == "red":
        r = READ_AGE_RX.search(str(px.get("face") or ""))
        out.append({"id": "owner:phone", "title": "Insights phone offline", "sub": (f"newest read {r.group(1)} old" if r else "no reads coming in") + " · tests can't be judged" + aged})
    pend = [p for p in pending or [] if isinstance(p, dict)]
    if pend:
        out.append({"id": "owner:rules", "title": f"{len(pend)} rule change{'' if len(pend) == 1 else 's'} wait for Monday",
                    "sub": "they bind Mon 06:00 · read them before then"})
    return out


def place(steps: list, models: list, notices: list | None = None, health_rows: list | None = None, gold: list | None = None,
          bank: list | None = None, names: dict | None = None, owner: list | None = None) -> dict:
    """Pure. -> {"items": [{id, kind, where, also[], tag, tone, src}], "count": {where: n}, "total": n}.
    steps = today_view's Vincent steps; models = the model-sheet index models (id, name, status, road)."""
    live = _first_live(models)
    lid = live.get("id") or "?"
    names = names or {}
    items: list = []
    seen: set = set()

    def add(iid, kind, where, src, tag, tone="gold", also=None, slot_test=None):
        if iid in seen:   # one decision = one record (a card already placed is never placed twice)
            return
        seen.add(iid)
        it = {"id": iid, "kind": kind, "where": where, "also": list(also or []), "tag": tag, "tone": tone, "src": src}
        if slot_test:
            it["slot_test"] = slot_test
        items.append(it)

    drying: dict = {}
    for st in steps or []:
        k = st.get("key")
        for c in st.get("dcards") or []:
            key = str(c.get("key") or "")
            if k == "money":
                where, tag, tone = f"{lid}:main_posting", "Money", "red"
            elif k == "tests":
                main = re.search(r"main posting|production", str(c.get("title") or ""), re.I)
                where, tag, tone = f"{lid}:{'main_posting' if main else 'stage_a'}", "Your call", "gold"
            elif k == "pos":
                where, tag, tone = f"{lid}:persona", "Your call", "gold"
            else:   # Rules & owners (rule changes, Doctor / loop cards) and anything new the Board adds: the Only-you strip
                where, tag, tone = YOU, "Only you", "red" if c.get("kind") == "stuck" else "gold"
            add("card:" + key, "dcard", where, c, tag, tone)
        for call in ((st.get("battle") or {}).get("calls") or []):
            m = _by_name(models, call.get("model")) or live
            node = "main_posting" if _row_state(steps, call.get("test_id")) == "production" else "stage_a"
            short = "past its end" in str(call.get("question") or "")
            add("test:" + str(call.get("test_id")), "test", f"{m.get('id') or lid}:{node}", call, "Overdue test" if short else "Test ready",
                "red" if short else "gold", slot_test=call.get("test_id"))
        if k == "pos":
            for i in st.get("items") or []:
                if i.get("done"):
                    continue
                lab = str(i.get("label") or "")
                who, _, rest = lab.partition(" · ")
                m = _by_name(models, who)
                if not m:
                    m, rest = live, lab
                if re.match(r"pick her wardrobe", rest, re.I):
                    node = "persona"
                elif re.match(r"write her profile", rest, re.I):
                    node = "profile_persona"
                else:
                    node = _here(m) if m.get("status") != "live" else "persona"
                add("pos:" + lab, "pos", f"{m.get('id') or lid}:{node}", dict(i, text=rest), "To do" if m.get("status") == "live" else "Next")
        for r in ((st.get("prod") or {}).get("rows") or []):
            if r.get("low"):
                drying[str(r.get("cluster") or "").upper()] = {"cluster": r.get("cluster"), "name": names.get(r.get("cluster")) or r.get("cluster"),
                                                               "weeks": r.get("weeks"), "model": r.get("model"), "why": "under 2 weeks of sources"}
    for r in bank or []:
        if r.get("main") and r.get("flow_low"):
            c = str(r.get("cluster") or "").upper()
            ws = r.get("weeks") or []
            d = drying.setdefault(c, {"cluster": r.get("cluster"), "name": r.get("name") or names.get(r.get("cluster")) or r.get("cluster"),
                                      "weeks": None, "model": None})
            d["name"] = r.get("name") or d["name"]
            d["per_week"] = ws[-1] if ws else 0
            d["why"] = f"{d['per_week']} new source{'' if d['per_week'] == 1 else 's'} a week (needs 4+)"
    for c, d in sorted(drying.items()):
        m = _by_name(models, d.get("model")) or live
        add("dry:" + c, "creators", f"{m.get('id') or lid}:main_posting", d, "Supply drying", "red", also=["machine:creators"])
    shown = (notices or [])[:NOTICES_SHOWN]
    for n in shown:
        if not n.get("undone"):
            add("bank:" + str(n.get("id")), "bank", "machine:bank", n, "Bank move", "gold")
    lab = next((r for r in health_rows or [] if r.get("key") == "labels"), None)
    topup = bool(lab and re.search(r"Gemini credits", str(lab.get("why") or "")) and any(t.get("id") == "owner:gemini" for t in owner or []))
    if lab and lab.get("state") in ("red", "yellow"):   # onlyyou-1126: mirrored in the strip (its top-up line says it when it is credit)
        add("labels", "labels", "machine:labels", lab, "Only you", "red" if lab.get("state") == "red" else "gold", also=[] if topup else [YOU])
    op = [g for g in gold or [] if isinstance(g, dict) and g.get("state") == "open"]
    if op:
        add("gold", "gold", "machine:labels", {"n": len({g.get("handle") for g in op}),
                                               "rows": [{"handle": g.get("handle"), "gold": g.get("gold"), "read": g.get("read"), "month": g.get("month")} for g in op]},
            "Only you", "gold", also=[YOU])
    for t in owner or []:   # onlyyou-1126: the non-decision owner tasks, each from live state
        add(t["id"], "owner", YOU, t, "Only you", "red")
    count: dict = {}
    for it in items:
        count[it["where"]] = count.get(it["where"], 0) + 1
    return {"items": items, "count": count, "total": len(items)}


# ------------------------------------------------------------------ live inputs
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def live(models: list, person: str | None) -> dict | None:
    """The calls block for the model-sheet index. Vincent only (None for anyone else)."""
    if person != "Vincent":
        return None
    import today_view as TV
    td, _c = TV.api_get("Vincent")
    notices, bank, health_rows, gold = [], [], [], []
    try:
        import cluster_bank as CB
        try:
            import plain_names as PN
            nm = PN.names()
        except Exception:  # noqa: BLE001
            nm = {}
        notices = [CB._notice(a, nm) for a in CB.actions(30)]
        bank = CB.bank_rows(CB.load(), nm)
        health_rows = (_read(CB.HEALTH, {}) or {}).get("rows") or []
    except Exception:  # noqa: BLE001  the Board's own calls still show
        pass
    try:
        import positioning_gold as PG
        gold = PG.load().get("conflicts") or []
    except Exception:  # noqa: BLE001
        gold = []
    owner = []
    try:   # onlyyou-1126: each read on its own; one that fails just adds no line
        from datetime import datetime, timezone
        apify = None
        try:
            import apify_intake as AI
            apify = AI.state()   # presence of the token only; the token itself is never read out here
        except Exception:  # noqa: BLE001
            apify = None
        try:
            import rules_of_record as RR
            pending = (_read(RR.TABLE, {}) or {}).get("pending") or []
        except Exception:  # noqa: BLE001
            pending = []
        owner = owner_tasks(_read(ROOT / "state" / "system_tracker.json", {}) or {}, health_rows, apify, pending, datetime.now(timezone.utc))
    except Exception:  # noqa: BLE001  the strip keeps its decisions
        owner = []
    return place(td.get("steps") or [], models, notices, health_rows, gold, bank, td.get("names") or {}, owner=owner)
