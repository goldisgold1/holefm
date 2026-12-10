"""Positioning so far (pos-widget-1111, PC Claude 2026-11-11).

Vincent: "where is the positioning check? we need to upgrade the positioning check, design 1 widget based on what we approved so
we can see the positioning so far".

ONE widget per model, drawn from what core/offer_read already stores hourly in state/back_plan.json "offers" (no new read, no
second home for a number). It shows the approved ladder, child before parent, and where she stands on it:

  1 reach        a cluster with 3,000+ reach
  2 attention    a cluster gets attention
  3 us           that cluster's US share is 30%+
  4 second       a second cluster works too
  5 profile      profile visits read on two working clusters (line 2.5% of reach)
  6 persona      profile -> persona cues -> persona world, on ONE tester account, same clusters
  7 face         a new face = a new model (Vincent's call)

view() is pure (made-up rows in, widget out), so it is tested on stubs. A number that is not read is "not read", never a pass.
"""
from __future__ import annotations

USR_MIN = 30.0     # TARGET, rule of record
PVR_LINE = 2.5     # TARGET, rule of record (market_desire.POS)
REACH_MIN = 3000   # TARGET, rule of record
STEPS = (("reach", "Reach", "A cluster with 3,000+ reach"),
         ("attention", "Attention", "A cluster gets attention"),
         ("us", "US share", "It reaches the US (30%+)"),
         ("second", "Second cluster", "A second cluster works too"),
         ("profile", "Profile visits", "Men go on to her profile (2.5%+ of reach, two clusters)"),
         ("persona", "Persona", "Profile, then persona cues, then persona world"),
         ("face", "Face", "A new face is a new model: your call"))
PERSONA_WORDS = {"persona:profile": "the profile (bio, pins, highlights)", "persona:cues": "the persona cues",
                 "persona:world": "the persona world"}


def _cluster(c: dict) -> dict:
    counted, att, usr, pvr = bool(c.get("counted")), bool(c.get("attention_pass")), c.get("usr"), c.get("pvr")
    works = counted and att and usr is not None and usr >= USR_MIN
    if not counted:
        res, tone = "Too little reach", "grey"
    elif not att:
        res, tone = "No attention", "bad"
    elif usr is None:
        res, tone = "US share not read", "grey"
    elif usr < USR_MIN:
        res, tone = "Fix US cues", "warn"
    else:
        res, tone = "Works", "ok"
    return {"id": c.get("id"), "label": c.get("label"), "desire": c.get("desire"), "reach": c.get("reach"), "counted": counted,
            "attention": att if counted else None, "usr": usr, "usr_ok": (usr >= USR_MIN) if usr is not None else None,
            "pvr": pvr, "pvr_ok": (pvr >= PVR_LINE) if pvr is not None else None, "works": works, "result": res, "tone": tone}


def view(m: dict) -> dict:
    """m = one model row of offer_read.build(). Returns the widget for her."""
    launched = m.get("status") in ("live", "launching") or bool(m.get("clusters"))
    off = m.get("offer") or {}
    out = {"id": m.get("id"), "name": m.get("name"), "launched": launched,
           "position": (off.get("position") or {}).get("name"), "icp": (off.get("icp") or {}).get("name"),
           "lines": {"usr": USR_MIN, "pvr": PVR_LINE, "reach": REACH_MIN}}
    if not launched:
        return {**out, "state": "off", "word": "Not launched", "tone": "grey",
                "text": "Positioning starts with her first cluster after launch.", "steps": [], "clusters": [], "why": []}
    cl = [_cluster(c) for c in m.get("clusters") or []]
    vd = m.get("verdict") or {}
    layer = str(vd.get("layer") or "")
    counted = [c for c in cl if c["counted"]]
    good = [c for c in counted if c["attention"]]
    works = [c for c in cl if c["works"]]
    read = [c for c in works if c["pvr"] is not None]
    hi = [c for c in read if c["pvr_ok"]]
    lo = [c for c in read if not c["pvr_ok"]]
    # where she stands: the first step that is not proven
    if not counted:
        now = "reach"
    elif not good:
        now = "attention"
    elif not works:
        now = "us"
    elif len(works) < 2:
        now = "second"
    elif len(hi) >= 2:
        now = None                      # the offer holds
    elif len(lo) < 2:
        now = "profile"
    elif layer == "face":
        now = "face"
    else:
        now = "persona"
    keys = [k for k, _, _ in STEPS]
    at = keys.index(now) if now else len(keys)
    notes = {"reach": f"{len(counted)} of {len(cl)} clusters counted" if cl else "no cluster tested yet",
             "attention": f"{len(good)} of {len(counted)} get attention" if counted else "",
             "us": f"{len(works)} of {len(good)} at {USR_MIN:.0f}%+" if good else "",
             "second": f"{len(works)} of 2 work",
             "profile": (f"read on {len(read)} of {len(works)} working: {len(hi)} over, {len(lo)} under" if works else "not judged yet"),
             "persona": ("next: " + PERSONA_WORDS[layer]) if layer in PERSONA_WORDS else "only after profile visits fail on two clusters",
             "face": "only after the persona steps did not help"}
    steps = []
    for i, (k, label, what) in enumerate(STEPS):
        if now is None:
            st = "done" if i < 5 else "skip"          # holds: persona and face are not needed
        else:
            st = "done" if i < at else "now" if i == at else "todo"
        steps.append({"key": k, "n": i + 1, "label": label, "what": what, "state": st, "note": notes[k]})
    if layer == "leave it" and now is not None:      # money on target: nothing is touched, whatever the ladder says
        word, tone = "Leave it", "ok"
    elif now is None:
        word, tone = "Holds", "ok"
    elif now in ("persona", "face"):
        word, tone = ("Change the persona" if now == "persona" else "Face: your call"), "bad"
    elif now == "profile":
        word, tone = "Waiting on profile visits", "grey"
    elif now == "reach":
        word, tone = "Not enough data", "grey"
    else:
        word, tone = {"attention": "Work on content", "us": "Fix US cues", "second": "Work on content"}[now], "warn"
    nc = m.get("niche_check") or {}
    return {**out, "state": "on", "now": now, "word": word, "tone": tone, "text": vd.get("text") or "", "why": list(vd.get("why") or []),
            "steps": steps, "clusters": cl, "winning": m.get("winning"),
            "check": {"days": nc.get("days"), "days_needed": 30, "clusters": len(counted), "clusters_needed": 3, "status": nc.get("status")}}


def build(offers: dict | None) -> dict | None:
    """All models, launched first. None when the hourly read is missing (the page says so; it never shows an old guess as new)."""
    ms = (offers or {}).get("models")
    if not ms:
        return None
    rows = [view(m) for m in ms]
    rows.sort(key=lambda r: not r["launched"])
    return {"at": (offers or {}).get("at"), "models": rows}
