"""group_namer (Market Machine Plan 4; Vincent Nov 26: "isn't this data for the bots to use and finally name them?").

The labelling bot (Gemini, already on the server; no connector, no new spend line) names every live group that only has a draft name:
content groups and persona groups on the map (core/market_space) and new desires the reader found by itself (core/desire_map). It gets
the group's most typical Reels (up to 6 first frames + their scene and desire reads) and writes a plain name (2-5 words, how a man
would describe it) and one line on the desire it sells. Vincent's name always wins; bot names are never overwritten by drafts.
Budget: inside the labeller's daily spend cap (whatever the labels left today), at most max_n groups a run.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
STATE = Path(os.environ.get("MARKET_SPACE_STATE_DIR") or ROOT / "state")
GEMINI = TEXT_HOOK = SPEND_LEFT_HOOK = None   # tests
SCHEMA = {"type": "OBJECT", "properties": {"name": {"type": "STRING"}, "sells": {"type": "STRING"}}, "required": ["name", "sells"]}
PROMPT = """You name one group of Instagram Reels for an adult-creator agency's market map. The Reels below were grouped because they
look and play out alike. Give the group:
- name: 2 to 5 plain words a man scrolling would use for this kind of Reel or girl (no hashtags, no quotes, no codes);
- sells: one short line on the desire it sells the viewer (what he gets from it).
Never name ethnicity, nationality or age. The Reels ({kind}):
{items}"""

DESIRE_PROMPT = """You name ONE recurring male Latent Condition (desire) discovered from Instagram Reels for an adult-creator agency.
Describe what the MALE VIEWER FEELS and escapes — NEVER what she does on camera or the video format.
Give this desire:
- name: 3 to 6 plain guy-perspective words for his Latent Condition / feeling (no hashtags, no quotes, no codes).
  BANNED: starting with "She ..." / "Her ...", surface actions ("she dances", "she poses"), format gimmicks ("lip-sync", "skit", "outfit rating", "thirst trap"), or academic slop ("candour", "double-meaning", "validation framework").
- sells: one short line in the form "Escapes <what hurts / what he is tired of> — <what he feels when watching her>".
Never name ethnicity, nationality or age. The Reels (desire):
{items}"""


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, doc) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".gn-", dir=str(p.parent))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.chmod(tmp, 0o644)
    os.replace(tmp, p)


def _text(code: str) -> str:
    if TEXT_HOOK:
        return TEXT_HOOK(code)
    try:
        import fingerprints as FP
        return FP.reel_inputs(code).get("text") or ""
    except Exception:  # noqa: BLE001
        return ""


def _frame(code: str) -> bytes | None:
    try:
        src = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
        h = str((src.get(code) or {}).get("creator") or "").lower()
        f = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors") / h / "frames" / f"{code}_0.jpg"
        return f.read_bytes() if f.exists() else None
    except Exception:  # noqa: BLE001
        return None


def _spend_left() -> float:
    if SPEND_LEFT_HOOK:
        return SPEND_LEFT_HOOK()
    import reel_labels as RL
    import market_trends as MT
    d = RL.load()
    day = RL._day(datetime.now(timezone.utc))
    return float(MT.settings()["label_spend_cap_usd_day"]) - float((d.get("spend") or {}).get(day) or 0.0)


def _ask(codes: list, kind: str) -> tuple[dict, float]:
    items = "\n".join(f"- {(_text(c) or '(no read yet)')[:300]}" for c in codes[:6])
    imgs = [b for b in (_frame(c) for c in codes[:6]) if b]
    prompt = DESIRE_PROMPT.format(items=items) if kind == "desire" else PROMPT.format(kind=kind, items=items)
    if GEMINI:
        txt, usage = GEMINI(prompt, imgs)
    else:
        import reel_labels as RL
        import market_trends as MT
        s = MT.settings()
        txt, usage = RL.gemini(prompt, imgs, s.get("label_model") or "gemini-3.1-flash-lite", SCHEMA)
    out = json.loads(txt)
    tin, tout = int(usage.get("promptTokenCount") or 0), int(usage.get("candidatesTokenCount") or 0)
    return out, round(tin / 1e6 * 0.10 + tout / 1e6 * 0.40, 6)   # flash-lite list price (GUESS); counted against the day's budget


def _members_reels(kind: str, members: list) -> list:
    if kind != "creator":
        return members
    src = (_read(ROOT / "state" / "sourcing.json", {}) or {}).get("reels") or {}
    out = []
    for h in members[:6]:
        mine = sorted((c for c, r in src.items() if str((r or {}).get("creator") or "").lower() == h), key=lambda c: -float(src[c].get("x") or 0))
        out += mine[:1]
    return out


def run(max_n: int = 20) -> dict:
    left = _spend_left()
    if left <= 0.01:
        return {"named": 0, "why": "today's reading budget is used up"}
    spent, named = 0.0, 0
    p = STATE / "market_space.json"
    doc = _read(p, {}) or {}
    for kind in ("reel", "creator"):
        for g, r in ((doc.get(kind) or {}).get("groups") or {}).items():
            if named >= max_n or spent >= left:
                break
            if r.get("level") != "fine" or r.get("status") != "live" or r.get("name_by") in ("Vincent", "bot"):
                continue
            try:
                ans, cost = _ask(_members_reels(kind, r.get("members") or []), "persona group" if kind == "creator" else "content group")
            except Exception:  # noqa: BLE001
                continue
            r.update(name=str(ans.get("name") or "").strip()[:60] or r.get("name"), name_by="bot", sells=str(ans.get("sells") or "")[:160])
            spent += cost
            named += 1
    _write(p, doc)
    dn_p = STATE / "desire_names.json"
    dn = _read(dn_p, {}) or {}
    for d in (_read(STATE / "desire_map.json", {}) or {}).get("desires") or []:
        if named >= max_n or spent >= left:
            break
        if d.get("status") not in ("new", "approved") or (dn.get(d["key"]) or {}).get("by") in ("Vincent", "bot"):   # C-SL12
            continue
        try:
            ans, cost = _ask(d.get("members") or [], "desire")
        except Exception:  # noqa: BLE001
            continue
        dn[d["key"]] = {"name": str(ans.get("name") or "")[:60], "sells": str(ans.get("sells") or "")[:160], "by": "bot"}
        spent += cost
        named += 1
    _write(dn_p, dn)
    return {"named": named, "usd": round(spent, 5)}


if __name__ == "__main__":
    print(json.dumps(run(int(sys.argv[1]) if len(sys.argv) > 1 else 20)))
