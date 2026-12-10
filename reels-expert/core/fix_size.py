"""Size the fix to the size of the miss (Vincent 2026-11-06, PC Claude chat: "the rest is good idea" after A = size the fix to the
miss; IDA rule T18 "the size of a change matches the size of the gap").

When a Stage A test misses the US-share bar with attention passed, the autopilot used to open the same full USR repair every time.
Now the reach-weighted US share of the test's measured Reels picks the size:
  one_part  US share within 20% of the bar (24-29.9% vs 30%): under the score rules the scene stays and one more US cue goes in; 6 Reels.
  full      US share 12-24%: full USR repair (outfit + background + cues; Vincent 2026-11-09); 6 Reels.
  close     US share under 12% (the story type itself doesn't reach US viewers; Test 10 at 14.5% sat just above this): no repair,
            close the cluster as FAIL and the next cluster card follows.
The repair cap (rules of record R-REPAIR, 12 Reels) stays the outer limit; one repair per KPI per test is unchanged.
Thresholds live in state/fix_size.json with their reason; every choice is written on the test (campaign field "fix_size").
Qualification (accounts) is advisory only: its V2 / REPLACE rule (one V2, then replace the account) is unchanged.
Run: python -m core.fix_size [TEST_ID ...]   (dry run: prints the size each test gets)"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
SETTINGS = ROOT / "state" / "fix_size.json"
DEFAULTS = {
    "bar": 30.0, "one_part_from": 24.0, "close_below": 12.0, "default_part": "setting_background",
    "reason": ("Vincent 2026-11-06 ('the rest is good idea'): a near miss (within 20% of the 30% bar) changes one USR part so the lesson "
               "is precise; a clear miss changes the whole package; a miss under 12% means the story type doesn't reach US viewers, so a "
               "repair would waste 6 Reels and the next cluster starts instead. Background is the default part because the setting is the "
               "strongest US cue the package controls (US-culture rubric)."),
}
PARTS = ("outfit", "setting_background", "presentation")


def settings() -> dict:
    try:
        s = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return {**DEFAULTS, **{k: v for k, v in s.items() if k in DEFAULTS}}
    except (OSError, ValueError):
        return dict(DEFAULTS)


def us_share(test: dict) -> tuple[float | None, float]:
    """Reach-weighted US share of the measured Reels (rows with a US share and reach), and the measured reach."""
    num = den = 0.0
    for r in ((test.get("qualification_read") or {}).get("rows") or []):
        if r.get("status") == "removed":
            continue
        try:
            us, reach = float(r.get("us_pct")), float(r.get("reach"))
        except (TypeError, ValueError):
            continue
        num += us * reach
        den += reach
    return (round(num / den, 1) if den else None), den


def _part(test: dict, s: dict) -> tuple[str, str]:
    """The one part to change: the part the USR evidence credits least for this cluster, else the default (background)."""
    try:
        credit = json.loads((ROOT / "state" / "usr_part_credit.json").read_text(encoding="utf-8"))
        credited = {c.get("part") for c in credit.get("credited") or []}
        for p in ("background", "outfit", "presentation"):
            key = "setting_background" if p == "background" else p
            if credited and p not in credited:
                return key, f"the USR evidence credits {', '.join(sorted(credited))}; {p} has no credit, so it changes"
    except (OSError, ValueError):
        pass
    return s["default_part"], "default part (no isolated USR evidence yet)"


def decide(test: dict, *, repairs_used: int = 0) -> dict:
    s = settings()
    usr, reach = us_share(test)
    base = {"us_share": usr, "measured_reach": round(reach), "bar": s["bar"], "settings": {k: s[k] for k in ("one_part_from", "close_below")}}
    if usr is None:
        return {**base, "size": "full", "why": "no measured US share on this test: today's full USR repair (unchanged)"}
    if repairs_used:
        return {**base, "size": "close", "why": f"a USR repair already ran on this cluster here (US share {usr}%): close and start the next cluster"}
    if usr >= s["bar"]:
        return {**base, "size": "none", "why": f"US share {usr}% meets the {s['bar']:g}% bar: no USR fix"}
    if usr < s["close_below"]:
        return {**base, "size": "close", "why": (f"US share {usr}% is under {s['close_below']:g}%: the story type doesn't reach US viewers; "
                                                  "no repair, close as FAIL, next cluster")}
    if usr >= s["one_part_from"]:
        part, pwhy = _part(test, s)
        return {**base, "size": "one_part", "part": part,
                "why": f"US share {usr}%, close to the bar: cue repair, scene kept, one more US cue"}
    return {**base, "size": "full", "why": f"US share {usr}% (between {s['close_below']:g}% and {s['one_part_from']:g}%): full USR repair"}


def one_part_draft(draft: dict, part: str) -> dict:
    """Narrow a full USR repair draft to one changed part (everything else kept as in the original test's RVs)."""
    import copy
    d = copy.deepcopy(draft or {})
    for rv in d.get("rvs") or []:
        ch = rv.get("change") or {}
        rv["change"] = {"us_cues": "one more US cue from Brand Core"}   # Vincent 2026-11-09: a close miss adds a cue, the look stays
        rv["keep"] = list(dict.fromkeys(list(rv.get("keep") or []) + list(PARTS)))
    decl = d.get("declaration") or {}
    if decl:
        decl["changed"] = ["us_cues"]
        decl["hypothesis"] = "Same ECs and the same look; one more US cue lifts organic US share."
    job = ((d.get("job") or {}).get("args") or {})
    if job.get("brief_text"):
        job["brief_text"] += " CUE REPAIR (fix size: near miss): keep the scene and outfit exactly, add one more US cue from Brand Core. The first-frame row carries them."
    d["fix_size"] = "one_part"
    return d


if __name__ == "__main__":
    import state as S
    ids = sys.argv[1:]
    for t in S.get_campaigns():
        if not isinstance(t, dict) or (ids and t.get("id") not in ids):
            continue
        if not ids and t.get("ofm_stage") not in ("stage_a", "usr_repair", "account_qualification"):
            continue
        dec = ((t.get("qualification_read") or {}).get("decision") or {}).get("value")
        r = decide(t)
        print(json.dumps({"test": t["id"], "stage": t.get("ofm_stage"), "decision": dec, **{k: r.get(k) for k in ("us_share", "size", "part", "why")}},
                         ensure_ascii=False))
