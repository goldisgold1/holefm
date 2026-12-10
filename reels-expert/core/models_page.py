"""Models page (#models), models-1111: per model, the offer in force, the one layer to work on, her accounts and clusters,
and the setup of a new model (pictures, hair words, paid page, team).

Vincent 2026-11-10: "add things to the dashboard to support multiple Models and Positoning ... each model get accounts, and those
account divided to test"; "we start by setting up the face and body and upload it"; "the new model also have her own bridge links".
Read side: the hourly record core/back_plan writes ("offers", from core/offer_read) plus the card texts from
state/parent_cards.json (read-only; core/parent_cards.py owns them). A model the hourly read has not seen yet is shown from
core/models directly. Write side: Vincent or Elle only, through core/models (logged with who). Launching a model: Vincent only."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHOW = {"ICP": [("core_desire", "What he wants"), ("relationship_role", "Who she is to him"), ("adult_market", "Which men"), ("triggers", "What pulls him in")],
        "POS": [("meaning", "What she means"), ("persona", "Persona"), ("core_difference", "Why her and not the others"),
                ("proof_signals", "Proof on screen"), ("she_is_not", "She is not")],
        "BC": [("premise", "Premise"), ("wardrobe", "Wardrobe"), ("world", "Her world"), ("voice", "Voice")]}
EMPTY_VERDICT = {"layer": "not enough data", "text": "Nothing has run for her yet.", "why": []}


def _load(name: str, default):
    try:
        return json.loads((ROOT / "state" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _card(cards: dict, cid, kind: str) -> dict:
    c = cards.get(str(cid or "")) or {}
    f = c.get("fields") or {}
    rows = []
    for key, label in SHOW[kind]:
        v = f.get(key)
        if isinstance(v, list):
            v = [str(x) for x in v if x][:6]
        elif v:
            v = str(v)[:700]
        if v:
            rows.append({"label": label, "value": v})
    return {"id": cid, "name": c.get("name"), "status": c.get("status"), "rows": rows}


def _plain(m: dict) -> dict:
    """Plain words for the page: no card ids, no short names."""
    m = dict(m)
    nc = m.get("niche_check") or {}
    if nc.get("met") is not None:
        days = nc.get("days")
        nc = dict(nc, status=("Warning: the model herself may be the problem" if "not suspected" not in str(nc.get("status") or "").lower()
                              else "No sign that the model herself is the problem") + f": {nc.get('met')} of 4 warning signs"
                             + (f", {days:.0f} days in." if isinstance(days, (int, float)) else "."))
        m["niche_check"] = nc
    if m.get("position_status"):
        m["position_status"] = str(m["position_status"]).replace("PVR", "profile visits").replace("testing:", "Still testing:")
    dest = str(m.get("paid_page") or "")
    if dest.startswith("stacked:/"):
        m["paid_page"] = "Stacked, " + dest.split("/")[1]
    return m


def _first(rec: dict) -> bool:
    return rec.get("offer_source") == "business_state"


def _pic_src(M, rec: dict, kind: str):
    """Her picture file, or None. The first model's pictures are today's files; another model's are in her own folder only."""
    f = M.REF_FILES.get(kind)
    if not f:
        return None
    p = (M.REFS_ROOT if _first(rec) else M.REFS_ROOT / str(rec["id"])) / f
    return p if p.is_file() else None


def profile(M, rec: dict, o: dict, cards: dict) -> dict:
    """What a person sees of her: pictures (links, None when she has none) and a short description (her own words, else her card)."""
    pics = {}
    for kind in M.REF_FILES:
        src = _pic_src(M, rec, kind)
        pics[kind] = f"/api/models/v1/pic?model={rec['id']}&kind={kind}&v={src.stat().st_mtime_ns:x}" if src else None
    f = (cards.get(str(o.get("position") or "")) or {}).get("fields") or {}
    about = str(rec.get("about") or "").strip()
    from_card = str(f.get("meaning") or f.get("persona") or o.get("position_text") or "").strip()
    return {"pics": pics, "about": (about or from_card)[:400], "about_source": "written" if about else ("card" if from_card else "none"),
            "hair": rec.get("hair_words") or ""}


def pic_file(q: dict):
    """GET /api/models/v1/pic?model=<id>&kind=identity|face_close|sheet: a phone-sized copy (full=1: the file itself)."""
    import os
    import tempfile
    import models as M
    one = lambda k: str((q.get(k) or [""])[0] if isinstance(q.get(k), list) else q.get(k) or "")
    try:
        rec = M.get(one("model"))
    except Exception:  # noqa: BLE001
        return None
    if one("kind").startswith("inspo:"):   # studio-pics-1112: a market picture she keeps as face & body inspo (look only)
        import market_workshop as MW
        f = MW.inspo_file(rec["id"], one("kind")[6:])
        return f if f is not None and f.is_file() else None
    src = _pic_src(M, rec, one("kind") or "identity")
    if not src or one("full") == "1":
        return src
    out = Path(tempfile.gettempdir()) / "hole-model-thumbs" / f"{rec['id']}-{one('kind') or 'identity'}-{src.stat().st_mtime_ns:x}.jpg"
    if not out.exists():
        try:
            from PIL import Image
            out.parent.mkdir(parents=True, exist_ok=True)
            im = Image.open(src).convert("RGB")
            im.thumbnail((720, 720))
            tmp = out.with_suffix(f".{os.getpid()}.tmp")
            im.save(tmp, "JPEG", quality=84)
            os.replace(tmp, out)
        except Exception:  # noqa: BLE001
            return src
    return out


def view(person: str | None = None) -> dict:
    import models as M
    bp = _load("back_plan.json", {}) or {}
    off = bp.get("offers") or {}
    cards = (_load("parent_cards.json", {}) or {}).get("cards") or {}
    d = M.load()
    age_min = None
    try:
        at = datetime.fromisoformat(str(off.get("at")).replace("Z", "+00:00"))
        age_min = round((datetime.now(timezone.utc) - at).total_seconds() / 60)
    except (TypeError, ValueError):
        pass
    seen = {m.get("id"): m for m in off.get("models") or []}
    try:   # model-sync-1111: her page on Stacked, from the last read (refreshed in the background, a view never waits)
        import model_pages as MP
        mp = MP.load()
        MP.kick()
    except Exception:  # noqa: BLE001
        MP, mp = None, {}
    pages, pnotes = mp.get("pages") or {}, mp.get("notes") or {}
    live_acc = M.accounts(d)
    models = []
    for rec in M.all_models(d):
        mid = rec["id"]
        o = M.offer(mid, d)
        m = seen.get(mid)
        if m is None:   # the hourly read has not seen her yet: her record, no numbers
            m = {"id": mid, "clusters": [], "winning": "Nothing has run for her yet.", "verdict": EMPTY_VERDICT,
                 "position_status": None, "niche_check": None, "accounts": []}
        m = dict(m, name=rec.get("name"), status=rec.get("status"), team=(rec.get("team") or {}).get("executor"), paid_page=rec.get("destination"))
        nums = {a.get("profile_id"): a for a in m.get("accounts") or []}
        m["accounts"] = [dict(nums.get(a["profile_id"]) or {}, **a) for a in live_acc if a["model"] == mid]   # who she has NOW; numbers from the last read
        m = _plain(m)
        m["cards"] = [dict(_card(cards, o.get("icp"), "ICP"), kind="Who it is for"),
                      dict(_card(cards, o.get("position"), "POS"), kind="Who she is"),
                      dict(_card(cards, o.get("brand_core"), "BC"), kind="How she shows up")]
        m["setup"] = M.setup(mid, d)
        m["profile"] = profile(M, rec, o, cards)
        m["form"] = {"hair_words": rec.get("hair_words") or "", "hair_avoid": rec.get("hair_avoid") or "", "destination": rec.get("destination") or "",
                     "team": (rec.get("team") or {}).get("executor") or "claude", "offer": {k: o.get(k) for k in ("icp", "position", "brand_core")}, "offer_text": {k: o.get(k + "_text") or "" for k in ("icp", "position", "brand_core")},
                     "goal_month_usd": rec.get("goal_month_usd"), "about": rec.get("about") or "", "team_on": bool((rec.get("team") or {}).get("on")),
                     "first": rec.get("offer_source") == "business_state"}
        pg = pages.get(mid)   # model-sync-1111
        m["chat"] = {"page": pg, "note": pnotes.get(mid)}
        line = (f"Stacked page found: {pg.get('name')}" + (", in the chat app" if pg.get("in_chat_app") else ", not in the chat app yet: connect her page there")
                + (", Telegram connected" if pg.get("telegram") else ", no Telegram account connected yet") if pg
                else pnotes.get(mid) or ("Stacked could not be read" if mp.get("stale") or not mp else ""))
        for s in (m["setup"].get("steps") or []):
            if s.get("key") == "paid_page" and line:
                s["note"] = (s.get("note") or "") + ". " + line[0].upper() + line[1:]
        if MP and pg and not rec.get("destination") and rec.get("offer_source") != "business_state":
            fm = M.get(M.default(d), d)
            m["form"]["destination_suggest"] = MP.destination_for(pg, pages.get(fm.get("id")), fm.get("destination"))
        models.append(m)
    choices = {k: [{"id": cid, "name": (c or {}).get("name") or cid} for cid, c in sorted(cards.items()) if str(cid).startswith(pre)]
               for k, pre in (("icp", "ICP-"), ("position", "POS-"), ("brand_core", "BC-"))}
    return {"ok": bool(models), "error": None if models else "No model on the server.",
            "age_min": age_min, "stale": age_min is None or age_min > 130,
            "models": models, "unassigned": [a["handle"] for a in live_acc if not a["model"]],
            "unassigned_rows": [a for a in live_acc if not a["model"]],
            "link_issues": M.link_issues(d),
            "link_rate_target_pct": off.get("link_rate_target_pct"),
            "roles": list(M.ROLES), "can_edit": person in M.PEOPLE, "can_launch": person == "Vincent", "launch_rule": launch_rule(), "person": person,
            "choices": choices,
            "stacked_loose": mp.get("loose") or [], "stacked_stale": bool(mp.get("stale")),
            "all_models": [{"id": m["id"], "name": m.get("name"), "status": m.get("status")} for m in M.all_models(d)]}


def launch_rule() -> dict:
    """R-NICHE (core/war_map_v2.niche_gate): open, or closed with the reason. Unreadable = closed (the override still works)."""
    try:
        import war_map_v2 as WM
        g = WM.niche_gate()
        return {"open": bool(g.get("open")), "why": str(g.get("why") or "").replace("POS", "position")}
    except Exception as exc:  # noqa: BLE001
        return {"open": False, "why": f"the launch rule could not be read ({type(exc).__name__})"}


def api_get(path: str, q: dict, person: str | None) -> tuple[dict, int]:
    if path == "/api/models/v1/sheet-picks":   # sheetpicks-1126: the market machine's picks inside Bird's-eye (core/sheet_picks.py; Vincent only)
        import sheet_picks as SPK
        try:
            return SPK.view(person), 200
        except Exception as e:  # noqa: BLE001
            return {"models": {}, "error": f"The picks could not be built ({type(e).__name__})."}, 200
    if path == "/api/models/v1/iterate":   # iterate-1126: the war map's iteration panel (core/iterate_view.py; only when a step is due; Vincent only)
        import iterate_view as ITV
        try:
            return ITV.view(person, q), 200
        except Exception as e:  # noqa: BLE001
            return {"models": [], "error": f"The iteration view could not be built ({type(e).__name__})."}, 200
    if path == "/api/models/v1/tests-board":   # studio-1112: Stage A picks per account (core/tests_board.py)
        import tests_board as TB
        mid = q.get("model")
        mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
        try:
            return TB.cached(mid), 200
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)[:200]}, 500
    if path == "/api/models/v1/battle-brief":   # battle-1112: what changed on the field (state/battle_log.json, no rebuild)
        import battle_brief as BBR
        mid = q.get("model")
        mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "M1")
        return BBR.for_report(person or "Vincent", mid), 200
    if path == "/api/models/v1/map":   # map-1112: her desires + clusters map (core/market_map.py, reads caches only)
        import market_map as MMAP
        mid = q.get("model")
        mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
        try:
            return MMAP.build(mid, fresh=bool(q.get("fresh"))), 200
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"The map could not be built ({type(e).__name__})."}, 500
    if path == "/api/models/v1/workshop":   # workshop-1111: the positioning workshop (core/market_workshop.py)
        import market_workshop as MW
        return MW.api_get(q, person)
    if path == "/api/models/v1/board":   # models-1111 part 5: every model side by side + the total (core/model_board)
        import model_board as MB
        import models as M
        b = MB.build()
        d = M.load()
        cards = (_load("parent_cards.json", {}) or {}).get("cards") or {}
        for m in b.get("models") or []:   # part 10: her picture and description travel with her numbers
            try:
                m["profile"] = profile(M, M.get(m["id"], d), M.offer(m["id"], d), cards)
            except Exception:  # noqa: BLE001
                m["profile"] = {"pics": {}, "about": "", "about_source": "none", "hair": ""}
        return b, 200
    if path == "/api/models/v1/list":
        return view(person), 200
    if path == "/api/models/v1/handoff":   # grok-handoff-1111: the texts a person pastes into Grokbot for her Grok team
        import grok_handoff as GH
        import models as M
        if person not in M.PEOPLE:
            return {"ok": False, "error": "Only Vincent or Elle can open the Grok handoff."}, 403
        mid = q.get("model")
        mid = str((mid[0] if isinstance(mid, list) and mid else mid) or "")
        try:
            h = GH.build(mid)
        except (KeyError, ValueError) as e:
            return {"ok": False, "error": str(e).strip("'\"") or "No such model."}, 400
        return h, (200 if h.get("ok") else 500)
    return {"error": "not found"}, 404


def api_post(path: str, body: dict, person: str | None) -> tuple[dict, int]:
    import models as M
    if person not in M.PEOPLE:
        return {"ok": False, "error": "Only Vincent or Elle can change models and accounts."}, 403
    try:
        if path == "/api/models/v1/tests-board":   # studio-1112: a person's Stage A pick for one account
            import tests_board as TB
            try:
                return TB.pick(str(body.get("model") or ""), str(body.get("profile_id") or ""), str(body.get("cluster") or ""), person), 200
            except PermissionError as e:
                return {"ok": False, "error": str(e)}, 403
        if path == "/api/models/v1/look":   # look-1112: her description from the Battle map (old row kept as a ghost)
            import market_supply as MSU
            try:
                r = MSU.look_save(person, str(body.get("model") or ""), body)
            except (PermissionError, ValueError) as e:
                return {"ok": False, "error": str(e)}, 400
            try:
                import market_map as MMAP
                MMAP._MEMO.clear()
            except Exception:  # noqa: BLE001
                pass
            return r, 200
        if path == "/api/models/v1/workshop":   # workshop-1111: one step of her card, Vincent or Elle (checked above and again inside)
            import market_workshop as MW
            return MW.api_post(body, person)
        if path == "/api/models/v1/account":
            M.set_account(str(body.get("profile_id") or ""), person, model=body.get("model") or None, role=body.get("role") or None)
            return {"ok": True, "note": "Saved. The numbers on this page follow at the next hourly read."}, 200
        if path == "/api/models/v1/model":
            mid = str(body.get("id") or "") or M.next_id()
            new = mid not in M.load()["models"]
            f = {}
            for k in ("name", "hair_words", "hair_avoid", "destination"):
                if k in body:
                    f[k] = str(body.get(k) or "").strip()[:200]
            if body.get("team") in M.EXECUTORS:
                _old = {} if new else dict(M.get(mid).get("team") or {})
                f["team"] = _old if _old.get("executor") == body["team"] else {"executor": body["team"]}   # same team: its on/off stays
            if "about" in body:   # a short description of her, for people (never used in a prompt)
                f["about"] = str(body.get("about") or "").strip()[:400]
            if not new and M.get(mid).get("offer_source") == "business_state":
                f = {k: v for k, v in f.items() if k in ("team", "about")}   # the first model: her name, page and offer stay where they are today
                if not f:
                    return {"ok": False, "error": "The first model's name, page and offer are not changed here."}, 400
            elif isinstance(body.get("offer"), dict):
                cards = (_load("parent_cards.json", {}) or {}).get("cards") or {}
                o = dict(({} if new else M.get(mid).get("offer")) or {})
                for k in ("icp", "position", "brand_core"):
                    v = body["offer"].get(k)
                    if v:
                        if v not in cards:
                            return {"ok": False, "error": f"No card {v}."}, 400
                        o[k] = v
                f["offer"] = o
            own = new or M.get(mid).get("offer_source") != "business_state"
            if own and isinstance(body.get("offer_text"), dict):   # her own words when no existing card fits (kept on her record)
                o = dict(f.get("offer") or ({} if new else M.get(mid).get("offer")) or {})
                for k in ("icp", "position", "brand_core"):
                    if k in body["offer_text"]:
                        o[k + "_text"] = str(body["offer_text"].get(k) or "").strip()[:1500]
                f["offer"] = o
            if own and str(body.get("goal_month_usd") or "").strip():
                try:
                    f["goal_month_usd"] = max(0.0, float(str(body["goal_month_usd"]).replace(",", "").replace("$", "")))
                except ValueError:
                    return {"ok": False, "error": "The monthly goal is a number, like 5000."}, 400
            if f.get("destination"):
                others = [m for m in M.all_models() if m["id"] != mid and (m.get("destination") or "") == f["destination"]]
                if others:
                    return {"ok": False, "error": f"That paid page is already {others[0].get('name')}'s. Every model has her own."}, 400
            if new and not f.get("name"):
                return {"ok": False, "error": "A new model needs a name."}, 400
            if new and len(M.load()["models"]) == 1:   # before a second model: the first one and her accounts are written down as they are today
                M.save_model(M.default(), person, note=M.SEED["M1"]["note"])
                M.pin_accounts(person)
            M.save_model(mid, person, **f)
            try:   # model-sync-1111: a new or renamed model looks for her Stacked page right away
                import model_pages as MP
                MP.kick(force=True)
            except Exception:  # noqa: BLE001
                pass
            return {"ok": True, "id": mid, "note": "Saved."}, 200
        if path == "/api/models/v1/team":   # her Grok team on / off: Vincent only, recorded (core/model_team sends only when on)
            if person != "Vincent":
                return {"ok": False, "error": "Only Vincent switches a team on or off."}, 403
            mid = str(body.get("model") or "")
            t = dict(M.get(mid).get("team") or {})
            if t.get("executor") != "grok":
                return {"ok": False, "error": "Her team is the Claude bots. Choose Grok bots first."}, 400
            t.update(on=bool(body.get("on")), on_by=person, on_at=M._now())
            M.save_model(mid, person, team=t)
            return {"ok": True, "note": "Her Grok team is on. Tasks go out once the Grok bots' wake addresses are saved." if t["on"] else "Her Grok team is off. Her tasks wait."}, 200
        if path == "/api/models/v1/ref":
            raw = str(body.get("data_b64") or "")
            if "," in raw[:80]:
                raw = raw.split(",", 1)[1]
            try:
                data = base64.b64decode(raw, validate=False)
            except Exception:  # noqa: BLE001
                return {"ok": False, "error": "The picture did not arrive whole. Try again."}, 400
            r = M.save_ref(str(body.get("model") or ""), str(body.get("kind") or ""), data, person)
            return {"ok": True, "note": f"Picture saved ({r['size'][0]} x {r['size'][1]}).", **r}, 200
        if path == "/api/models/v1/status":
            if person != "Vincent":
                return {"ok": False, "error": "Only Vincent launches or retires a model."}, 403
            mid, st = str(body.get("model") or ""), str(body.get("status") or "")
            if M.get(mid).get("offer_source") == "business_state":
                return {"ok": False, "error": "The first model's status is not changed here."}, 400
            if st in ("launching", "live") and not M.setup(mid)["ready"]:
                return {"ok": False, "error": "Her setup is not finished: " + "; ".join(x["label"] for x in M.setup(mid)["steps"] if not x["ok"])}, 400
            extra = {}
            if st in ("launching", "live") and M.get(mid).get("status") == "draft":
                rule = launch_rule()   # R-NICHE stays: a new model waits for a confirmed position; Vincent may launch anyway, recorded
                if not rule["open"]:
                    why = str(body.get("override_reason") or "").strip()
                    if len(why) < 8:
                        return {"ok": False, "needs_override": True, "error": "The launch rule says wait: " + rule["why"] + ". You can launch anyway: give your reason (it is recorded)."}, 409
                    extra["launch_override"] = {"by": person, "at": M._now(), "why": why[:500], "rule_said": rule["why"][:300]}
            M.save_model(mid, person, status=st, **extra)
            return {"ok": True, "note": "Launched anyway. Your reason is recorded." if extra else "Saved."}, 200
    except M.UnknownModel as exc:
        return {"ok": False, "error": str(exc).strip("'\"")[:200]}, 404
    except (ValueError, KeyError, PermissionError) as exc:
        return {"ok": False, "error": str(exc).strip("'\"")[:300]}, 400
    return {"error": "not found"}, 404
