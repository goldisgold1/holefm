"""fitladder-1123: the PMF fit ladder (R-FIT-LADDER).

Vincent 2026-11-23 (PC Claude chat): "i think pmf is measure in every steps", "we dont judge the plumbing stuff or make iteration on
plumbing, ppv and shit until we got a Validated Positioning on Cluster fit", "this is charlie rules where we fix the upstream 1 by 1",
then "Ok i approve" (mockup pmf-loop-mockup-v1) and "build a-d and implement all now".

Seven gates (ladsplit-1124; was five), top-down, each judged at its own funnel step and only after every gate above it passed:
  1 cluster  Stage A attention (road step stage_a)                          variable: the cluster
  2 pos      profile visits 2.5% on 2 confirmed clusters (road step position) variables: outfit, hair (face/body fixed)
  3 profile  bio-link taps / profile visits 30%, 200 visits (KPI_SPECS)      variables: grid > highlights > bio CTA > avatar, Stories
     plumbing bridge visit / card / Stacked arrival: shown, never judges her; locked until gate 3 passes, a broken-link restore
              is always allowed (R-CHANGE-GATE a)
  4 desire   subscribers / platform visits 12%, 500 visits                    variables: face/body + persona (read), offer
  5 money    R-MONEY-FIT (road step money)                                    variables: chat
HERE = the first gate not passed. Only HERE and upstream may be changed; everything downstream is measured but frozen.
Pure functions; no I/O. Numbers that were not read stay "not measured" (red, judge-1203), never 0. The ladder keeps score; it
decides nothing (Vincent Dec 3 "ok"): decisions belong to the Strategist through the verdict cards (core/judge.py)."""
from __future__ import annotations

# ladsplit-1124 (Vincent Nov 24 "Yes": the funnel doc's Gate 8 split + playbook R-FUNNEL marks): Money fit became 3 gates, and
# Desire fit's variables are the Stacked page (face/body/persona are judged at POS fit, never twice).
ORDER = ("cluster", "pos", "profile", "plumbing", "desire", "first_ppv", "repeat", "money")
JUDGED = ("cluster", "pos", "profile", "desire", "first_ppv", "repeat", "money")
NAMES = {"cluster": "Cluster fit", "pos": "POS fit", "profile": "Profile fit", "plumbing": "Bridge plumbing",
         "desire": "Desire fit", "first_ppv": "First PPV fit", "repeat": "Repeat fit", "money": "Money fit"}
QUESTION = {"cluster": "Does a cluster get attention?", "pos": "Do they visit her profile?", "profile": "Do visitors tap the bio link?",
            "plumbing": "Tap → bridge → card → Stacked", "desire": "Do they subscribe?", "first_ppv": "Do new fans buy a first PPV?",
            "repeat": "Do first buyers buy again?", "money": "Is it worth it? (whales, $ per fan, 30 days)"}
VARIABLES = {"cluster": ["Cluster"], "pos": ["Face/body · fixed", "Outfit", "Hair"],
             "profile": ["1 Grid", "2 Highlights", "3 Bio CTA", "4 Avatar", "Stories", "Pinned Reels"],
             "plumbing": ["Link", "Bridge page", "Card"],
             "desire": ["Banner", "Bio copy", "Profile picture", "Content quantity", "Model consistency", "Free-page positioning", "Promise match"],
             "first_ppv": ["Welcome sequence", "First PPV timing", "Teaser", "Price", "Curiosity gap", "Chat script", "Free content count"],
             "repeat": ["PPV quality", "Follow-up", "Segmentation", "Relationship", "Second offer", "Continuity", "Teaser matches delivery"],
             "money": ["Price", "Offer mix", "Direct cost"]}
CHANGE = {"cluster": ["Pick or swap the Stage A cluster"],
          "pos": ["New outfit wardrobe", "New hair (ref pic)", "Same clusters, same face"],
          "profile": ["Profile grid first", "Then highlights", "Then bio CTA", "Then avatar, Stories, pinned Reels"],
          "desire": ["Her Stacked page: banner, bio, picture", "Content quantity, free-page positioning", "Instagram-to-Stacked promise match"],
          "first_ppv": ["Welcome sequence, first PPV timing", "Teaser, price, curiosity gap", "Chat script, free content (one at a time)"],
          "repeat": ["Follow-up, second offer", "PPV quality, continuity, teaser matches delivery"],
          "money": ["Price, offer mix, direct cost"]}
FROZEN = {"profile": "Grid, highlights, bio CTA, avatar", "plumbing": "Bridge page, cards", "desire": "Stacked page",
          "first_ppv": "Welcome + first PPV", "repeat": "Follow-ups, second offer", "money": "Price, offer mix"}
BUYER_MARK = {"first_ppv": 12.0, "repeat": 30.0}   # R-FUNNEL: first buyers 12% of new subscribers, repeat 30% of first buyers
# funnel_period KPI_SPECS (pinned module, values copied as numbers so this stays pure): mark %, numerator, denominator, sample
MARKS = {"profile": (30.0, "link_taps", "profile_visits", 200, "visits"),
         "desire": (12.0, "subscribers", "stacked_visitors", 500, "platform visits")}


# judge-1203 part 3: gate 2 (profile visits per reach) is a BAND, not a hard 2.5% (Vincent Dec 3: "it should be at 2.5% but if its
# around 2% its fine ... if it drop below like 1.5% then theres a problem"), and a vertical read counts only with 3,000+ reach (his "ok",
# Dec 3). The one home of these numbers; persona_reads, market_desire and pmf_ladder read them from here.
VISIT_BAND = {"target": 2.5, "fine": 2.0, "watch": 1.5}   # % of reach: 2.5+ target, 2-2.5 fine, 1.5-2 watch, under 1.5 problem
MIN_READ_REACH = 3000
BAND_WORDS = {"target": "on target (2.5%+)", "fine": "fine (about 2%)", "watch": "watch (1.5-2%)",
              "problem": "problem (under 1.5%): persona visits test", "not_measured": "not measured"}


def visits_band(pvr_pct, reach=None, min_reach: int = MIN_READ_REACH) -> dict:
    """Pure. pvr_pct = profile visits per reach in % (2.5 = 2.5%). counts = the read may judge (3,000+ reach); ok = target or fine;
    problem = under 1.5% (the persona visits test). A missing number or reach under the floor is "not_measured", never a band."""
    p, r = _n(pvr_pct), _n(reach)
    if p is None or r is None or r < min_reach:
        why = "no visits number" if p is None else ("reach unknown" if r is None else f"reach {int(r):,} under {min_reach:,}")
        return {"band": "not_measured", "counts": False, "ok": False, "problem": False, "label": f"not measured ({why})"}
    band = ("target" if p >= VISIT_BAND["target"] else "fine" if p >= VISIT_BAND["fine"] else
            "watch" if p >= VISIT_BAND["watch"] else "problem")
    return {"band": band, "counts": True, "ok": band in ("target", "fine"), "problem": band == "problem", "label": BAND_WORDS[band]}


def _n(v):
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _rate_gate(key, f, upstream_ok):
    mark, num, den, sample, unit = MARKS[key]
    a, b = _n((f or {}).get(num)), _n((f or {}).get(den))
    if a is None or b is None:
        return False, "not measured", "numbers not on record yet", None   # judge-1203 part 4: red, never 0
    pct = 100 * a / b if b else 0.0
    passed = upstream_ok and b >= sample and pct >= mark
    sub = f"{int(a)} of {int(b)} · need {mark:g}%"
    if b < sample:
        sub += f" · {int(b)} of {sample} {unit}"
    if not upstream_ok:
        sub += " · watch only"
    return passed, f"{pct:.0f}%", sub, pct


def gates(road: dict, funnel: dict | None, funnel_note: str = "") -> dict:
    """road: {step key: {state, value, sub}} from pmf_ladder (stage_a, position, money). funnel: summed funnel_period values for
    this model's live position window, or None."""
    road = road or {}
    st = lambda k: str((road.get(k) or {}).get("state") or "todo")  # noqa: E731
    started = st("stage_a") != "todo"
    f = funnel or {}
    out, upstream_ok = [], started
    passed = {}
    # 1 cluster
    sa = road.get("stage_a") or {}
    passed["cluster"] = started and st("stage_a") == "done"
    out.append({"key": "cluster", "value": sa.get("value") or "-", "sub": sa.get("sub") or "", "pct": None})
    # 2 pos
    po = road.get("position") or {}
    passed["pos"] = passed["cluster"] and st("position") == "done"
    out.append({"key": "pos", "value": po.get("value") or "-", "sub": po.get("sub") or "", "pct": None})
    # 3 profile
    ok, val, sub, pct = _rate_gate("profile", f, passed["pos"])
    passed["profile"] = ok
    out.append({"key": "profile", "value": val, "sub": sub, "pct": pct})
    # plumbing (shown, never judged)
    t, bv, bc, sv = (_n(f.get(k)) for k in ("link_taps", "bridge_visits", "bridge_clicks", "stacked_visitors"))
    pv = f"{int(bv)} of {int(t)} land" if bv is not None and t is not None else "not measured"
    ps = " · ".join(x for x in (f"cards {int(bc)} of {int(bv)}" if bc is not None and bv is not None else "",
                                f"Stacked {int(sv)} of {int(bc)}" if sv is not None and bc is not None else "", "never judges her") if x)
    out.append({"key": "plumbing", "value": pv, "sub": ps, "pct": None})
    # 4 desire
    ok, val, sub, pct = _rate_gate("desire", f, passed["profile"])
    passed["desire"] = ok
    out.append({"key": "desire", "value": val, "sub": sub, "pct": pct})
    # 5 first PPV / 6 repeat (ladsplit-1124): the chat app's per-position read (chat_loop_view.money_fit), sample = its own need
    up = passed["desire"]
    for k in ("first_ppv", "repeat"):
        r = road.get(k) or {}
        n, d, rate = r.get("n"), r.get("d"), r.get("rate")
        if d is None:
            val, sub, pct, ok = "not measured", "no chat app read for this position yet", None, False
        else:
            pct = None if rate is None else round(100 * float(rate), 1)
            val = f"{n} of {d}" + (f" · {pct:g}%" if pct is not None else "")
            sub = f"need {BUYER_MARK[k]:g}%" + (f" · collecting {d}/{r.get('need')}" if r.get("state") == "collecting" else "")
            ok = up and r.get("state") == "read" and pct is not None and pct >= BUYER_MARK[k]
        if not up:
            sub += " · watch only"
        passed[k] = ok
        out.append({"key": k, "value": val, "sub": sub, "pct": pct})
        up = ok
    # 7 money: R-MONEY-FIT (whales, $ per fan, 30 days)
    mo = road.get("money") or {}
    passed["money"] = passed["repeat"] and st("money") == "done"
    out.append({"key": "money", "value": mo.get("value") or "-", "sub": mo.get("sub") or "", "pct": None})

    here = next((k for k in JUDGED if not passed[k]), None) if started else None
    for gt in out:
        k = gt["key"]
        gt.update(name=NAMES[k], question=QUESTION[k], variables=VARIABLES[k])
        gt["measured"] = gt.get("value") not in ("not measured", "not read")   # judge-1203 part 4: a missing read shows red
        if not gt["measured"]:
            gt["value"], gt["tone"] = "not measured", "red"
        if k == "plumbing":
            gt["state"] = "plumbing"
            gt["lock"] = "open" if passed["profile"] else "broken link only"
        elif passed[k]:
            gt["state"] = "done"
        elif k == here:
            gt["state"] = "here"
            if k == "pos" and st("position") == "ask":
                gt["sub"] = (gt["sub"] + " · draft the next POS").strip(" ·")
        else:
            gt["state"] = "locked"
            prev = JUDGED[JUDGED.index(k) - 1] if k in JUDGED and JUDGED.index(k) else None
            gt["lock"] = f"after {NAMES[prev]}" if prev else "after Stage A"
    frozen = [FROZEN[k] for k in ORDER if k in FROZEN and (k == "plumbing" and not passed["profile"] or
                                                          k != "plumbing" and here and ORDER.index(k) > ORDER.index(here))]
    return {"here": here, "started": started, "gates": out, "change_now": CHANGE.get(here, []) if here else [],
            "frozen": frozen, "funnel_note": funnel_note}


def allowed(fit: dict, gate: str, restore: bool = False) -> tuple[bool, str]:
    """R-FIT-LADDER: may a change to `gate` start now? Only the HERE gate and upstream; plumbing after Profile fit; a broken-link
    restore always (R-CHANGE-GATE a)."""
    if gate not in ORDER:
        return False, f"unknown gate {gate!r}"
    if restore:
        return True, "restoring a broken instrument is always allowed (R-CHANGE-GATE a)"
    here = (fit or {}).get("here")
    if not (fit or {}).get("started") or here is None:
        return (False, "the fit ladder has not started (Stage A first)") if (fit or {}).get("started") is False else (True, "every gate passed")
    upstream = [k for k in JUDGED if JUDGED.index(k) < JUDGED.index(here)]
    if gate == "plumbing":
        ok = "profile" in upstream or here in ("desire", "first_ppv", "repeat", "money")
    else:
        ok = JUDGED.index(gate) <= JUDGED.index(here)
    return (True, f"{NAMES[gate]} is open") if ok else (False, f"{NAMES[gate]} is frozen until {NAMES[here]} passes (R-FIT-LADDER)")
