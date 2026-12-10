"""offer_read (models-1111 Phase 3): per model, the offer in force and ONE line on which layer to work on.

Vincent 2026-11-10: positioning and ICP are the offer; content carries most of it, so the cluster tests ARE the positioning
test; what content does not decide is changed in this order: profile, persona cues, persona world, face (a new model). Nobody
rolled the cluster results up into that reading: this does, hourly, inside core/back_plan.run ("offers" in state/back_plan.json).

Read-only. Every source already exists:
  the offer        core/models.offer + state/parent_cards.json (names only; the cards are never copied)
  per account      core/account_funnel.build, joined with the account's model and role (core/models.accounts)
  per cluster      core/market_desire.cluster_evidence on THIS model's Tests, the desire tag, core/pos_confirm
  position, niche  core/market_desire.pos_rows / model_check on this model's Tests
verdict() is pure (no reads), so it can be tested on made-up numbers. Fixed order, child before parent:
  money on target -> leave it | too little data -> say so | content | US cues | profile | persona cues | persona world | face
A number that cannot be read makes the answer "not enough data", never "fine".
Run: python -m core.offer_read"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USR_MIN = 30.0             # TARGET (rule of record): US share 30%+
PVR_TARGET = 2.5           # TARGET (rule of record, market_desire.POS): profile visits per reach
LINK_RATE_TARGET = 0.5     # GUESS, % link visits per view: the 2.5% profile-visit target x a guessed 1 in 5 going on to the link.
                           # Replace with a measured number once profile visits are read.
PERSONA_ORDER = ("persona:profile", "persona:cues", "persona:world")
LAYER_WORDS = {"persona:profile": "the profile (bio, pins, highlights)", "persona:cues": "the persona cues (Brand Core cues on every Reel)",
               "persona:world": "the persona world (her job, hobby, kind of girl: a new Brand Core version)"}


def verdict(clusters: list[dict], accounts: list[dict], money_on_pace: bool | None, niche_suspected: bool, persona_done: list[str]) -> dict:
    """clusters: {id, counted, attention_pass, usr}; accounts: {role, platform, visit_rate_pct}; persona_done: persona test
    kinds already run without helping. Returns {layer, text, why[]}."""
    why = []
    if money_on_pace:
        return {"layer": "leave it", "text": "Money is on target: do not touch the offer.", "why": ["the top number is in target"]}
    counted = [c for c in clusters if c.get("counted")]
    if not counted:
        return {"layer": "not enough data", "text": "No cluster has enough reach yet to judge anything (3,000+ needed).", "why": []}
    good = [c for c in counted if c.get("attention_pass")]
    for c in counted:
        if not c.get("attention_pass"):
            why.append(f"{c['id']}: attention not passed (content)")
        elif c.get("usr") is None:
            why.append(f"{c['id']}: gets attention; US share not read")
        elif c["usr"] < USR_MIN:
            why.append(f"{c['id']}: gets attention, US share {c['usr']:.0f}% under {USR_MIN:.0f}% (US cues of its Reels)")
        else:
            why.append(f"{c['id']}: works (attention passed, US share {c['usr']:.0f}%)")
    if not good:
        return {"layer": "content", "text": "No cluster gets attention yet: work on content (cluster, source, hook). The offer is not the suspect.", "why": why}
    us_read = [c for c in good if c.get("usr") is not None]
    if not us_read:
        return {"layer": "not enough data", "text": "Clusters get attention but no US share is read yet.", "why": why}
    us_ok = [c for c in us_read if c["usr"] >= USR_MIN]
    if not us_ok:
        return {"layer": "US cues", "text": "Clusters get attention but not from the US: fix the US cues on the Reels. The offer is not the suspect.", "why": why}
    if len(us_ok) < 2:
        return {"layer": "content", "text": f"One cluster works ({us_ok[0]['id']}). A second one must work before the persona can be judged: keep testing clusters"
                                           + (" and fix the US cues where noted." if len(us_read) > len(us_ok) else "."), "why": why}
    # pvr-judge-1111 (Vincent 2026-11-11): "men go on to her" = profile visits per reach on the WORKING clusters, the rule of
    # record (2.5%, two clusters either way). Link visits per view are shown for information only and never judge the offer.
    rates = [a["visit_rate_pct"] for a in accounts if a.get("visit_rate_pct") is not None and a.get("role") in ("tester", "money")]
    if rates:
        why.append(f"for information only: best account {max(rates)}% link visits per view (not the judge)")
    read = [c for c in us_ok if c.get("pvr") is not None]
    for c in us_ok:
        why.append(f"{c['id']}: profile visits " + (f"{c['pvr']:.1f}% of reach (line {PVR_TARGET}%)" if c.get("pvr") is not None else "not read yet"))
    hi = [c for c in read if c["pvr"] >= PVR_TARGET]
    lo = [c for c in read if c["pvr"] < PVR_TARGET]
    if len(hi) >= 2:
        return {"layer": "leave it", "text": "Two clusters work and men go on to her profile: the offer holds. Keep feeding content.", "why": why}
    if len(lo) < 2:
        return {"layer": "not enough data", "text": f"Two clusters work, but profile visits are read on {len(read)} of them"
                                                    + (f" ({len(hi)} over the line, {len(lo)} under)" if read else "")
                                                    + ". The offer is judged when two read the same way (the Pixel read).", "why": why}
    nxt = next((k for k in PERSONA_ORDER if k not in persona_done), None)
    if nxt and not niche_suspected:
        return {"layer": nxt, "text": "Two clusters work but men do not go on to her: they liked the Reel, not her (profile visits under the line on two working clusters). Test "
                                      + LAYER_WORDS[nxt] + " on ONE tester account, same clusters.", "why": why}
    return {"layer": "face", "text": "Content works and the persona changes did not help: the face is the question. Your call (a new model).", "why": why}


def _load(name: str, default):
    try:
        return json.loads((ROOT / "state" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _card_name(cards: dict, cid) -> str | None:
    c = cards.get(str(cid or "")) or {}
    return c.get("name")


def build(now: datetime | None = None, funnel: dict | None = None, net_on_pace: bool | None = None) -> dict:
    import account_funnel as AF
    import market_desire as MD
    import models as M
    now = now or datetime.now(timezone.utc)
    d = M.load()
    funnel = funnel if funnel is not None else AF.build(now)
    frows = {a["account_id"]: a for a in funnel.get("accounts") or []}
    cards = (_load("parent_cards.json", {}) or {}).get("cards") or {}
    tests, verdicts = MD._tests_verdicts(None, None)
    camps = {t.get("id"): t for t in tests}
    md = MD.load()
    try:
        import pos_confirm as PC
    except Exception:  # noqa: BLE001
        PC = None
    out = []
    for m in M.all_models(d):
        mid = m["id"]
        o = M.offer(mid, d)
        mine = [t for t in tests if M.of_test(t.get("id"), d) == mid]
        accs = []
        for a in M.accounts(d):
            if a["model"] != mid:
                continue
            f = frows.get(a["profile_id"]) or {}
            accs.append({**a, **{k: f.get(k) for k in ("reels", "views", "link_visits", "link_taps", "visit_rate_pct", "us_share_pct",
                                                        "profile_visits_pct", "net_all_time", "why")}, "offer": o["version"]})
        try:
            ev = MD.cluster_evidence(mine, verdicts) if mine else {}
        except Exception:  # noqa: BLE001
            ev = None
        clusters = []
        for cid, c in sorted((ev or {}).items()):
            if not c.get("tested"):
                continue
            tag = ((md.get("cluster_tags") or {}).get(cid) or {}).get("desire") or {}
            label = next((((camps.get(t) or {}).get("strategy_cluster") or {}).get("label") for t in c.get("tests") or []
                          if ((camps.get(t) or {}).get("strategy_cluster") or {}).get("label")), None)
            conf = None
            if PC:
                try:
                    conf = PC.status(cid)
                except Exception:  # noqa: BLE001
                    conf = None
            clusters.append({"id": cid, "label": label, "desire": tag.get("confirmed_label") or tag.get("proposed_label"),
                             "reach": c.get("reach"), "counted": bool(c.get("counted")), "attention_pass": bool(c.get("attention_pass")),
                             "usr": c.get("usr"), "pvr": c.get("pvr"), "passed_stage_a": bool(c.get("passed_stage_a")), "production": conf})
        try:
            mc = MD.model_check(mine, verdicts, now.timestamp()) if mine else {}
            pos = MD.pos_rows(md, ev or {}) if ev else {}
        except Exception:  # noqa: BLE001
            mc, pos = {}, {}
        done = []
        for t in mine:
            for k in M.changed_variables(t):
                v = verdicts.get(t.get("id")) if isinstance(verdicts, dict) else None
                if k in PERSONA_ORDER and v and "PASS" not in json.dumps(v).upper():
                    done.append(k)
        if ev is None:
            vd = {"layer": "not enough data", "text": "The cluster results could not be read this hour.", "why": []}
        else:
            vd = verdict(clusters, accs, net_on_pace if mid == M.default(d) else None, bool(mc.get("suspected")), done)
        works = [c for c in clusters if c["counted"] and c["attention_pass"] and (c["usr"] or 0) >= USR_MIN]
        out.append({"id": mid, "name": m.get("name"), "status": m.get("status"), "team": (m.get("team") or {}).get("executor"),
                    "paid_page": m.get("destination"),
                    "offer": {"version": o["version"], "icp": {"id": o.get("icp"), "name": _card_name(cards, o.get("icp"))},
                              "position": {"id": o.get("position"), "name": _card_name(cards, o.get("position"))},
                              "brand_core": {"id": o.get("brand_core"), "name": _card_name(cards, o.get("brand_core"))}},
                    "accounts": accs, "clusters": clusters,
                    "winning": ("The story that works so far: " + "; ".join(f"{c['id']} ({c['desire'] or c['label'] or 'no tag'})" for c in works))
                               if works else "No cluster works end to end yet (attention and US share).",
                    "position_status": (pos.get("POS-01") or {}).get("plain") if pos else None,
                    "niche_check": {"status": mc.get("status"), "days": mc.get("days"), "met": mc.get("conditions_met")} if mc else None,
                    "verdict": vd, "persona_tests_done": done})
    return {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "link_rate_target_pct": None, "link_rate_target_is": "not a target: information only",
            "profile_visit_target_pct": PVR_TARGET,
            "models": out, "unassigned_accounts": [a["handle"] for a in M.accounts(d) if not a["model"]]}


if __name__ == "__main__":
    r = build()
    for m in r["models"]:
        print(f"{m['id']} {m['name']} [{m['status']}] offer {m['offer']['version']}: {m['offer']['position']['name']} for {m['offer']['icp']['name']}")
        print("  ", m["winning"])
        print("   VERDICT:", m["verdict"]["layer"], "|", m["verdict"]["text"])
        for w in m["verdict"]["why"]:
            print("      -", w)
        print("   position:", m["position_status"], "| niche check:", (m["niche_check"] or {}).get("status"))
