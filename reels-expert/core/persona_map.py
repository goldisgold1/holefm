"""persona_map (posmap-1202; Nov 26 plan Tasks 12 + 14; R-PERSONA-OPEN). SHADOW: nothing outside this module and
core/persona_exam reads it while the switch persona_open is off (upstream_switches; absent = off).

Vincent, Dec 2 2026: "The current persona need to be scraps, like it suppose to look at every creator at once and map out posotioning
and labeling it like sorting intk group not sort into a prewritten list dont be lazy"; "it suppose to look at the market as a human
a nd thi k about what to call them and if they exist it merge"; "Face/body also include ehtnicity as wlel like latina , asian , white
etc , waysian". Position = face/body x persona x content; persona = a Reel half (outfit + hair) and a profile half (bio + call to
action, avatar, highlights, grid, pins, Stories).

  1 read      one open read per watched creator (Gemini, hand-started test pass only: GEMINI_TEST_RUN / GEMINI_TEST_CAP_USD, the
              route enforces the cap). The reader sees her Reels' words, her frames, her grid frames and her profile, sees NO persona
              list, writes evidence (cites) FIRST, then who she is to him, her role, her presentation, her outfit + hair, what her
              profile does, her look family in open words ("unclear" allowed, never a nationality), an adult age band, a plain name and
              "same as <existing name>" or "new". Code checks every cite against her pack; under 2 real cites the read is unsure and
              is never placed.
  2 piles     every read creator at once: MiniLM over her read's words (the content fingerprint method, text half) -> agglomerative
              cosine grouping at two levels (group, family). Cuts are chosen WITHOUT the answer key: the biggest pile may hold at most
              GROUP_MAX_SHARE / FAMILY_MAX_SHARE of the creators (spread alarm; MEASURED Dec 1: one family held 39 of 63).
              Live at 3+ creators, else forming. Ids stable by member overlap (core/market_space._match).
  3 names     one reader call sees every pile at once with its members' names; it names each pile in plain words and says
              "same as <pile>" or "new"; same = merge (the older id stays, the other is an alias). Vincent's names are never overwritten.
  4 looks     look families are an open list: the readers' words, merged when they are the same words; "unclear" kept apart.
  5 scores    options are weighted by market proof (outlier rate of the members' Reels, with counts) plus our own result when it
              has its sample (A66); views only score, they never define a pile.
  + analyst_notes  his picks (source queue person_pick) the Analyst fails on ICP / positioning: a note for the exam, never a block (A28).
  + seed_v1  her persona version 1 from what is live (look record, brand-core hair, profile as the daily read saw it), STAGED here,
             never written to models.json by this module (A38; applying it changes Studio / Bird's-eye reads: release round).
Owner of state/persona_map.json. Runs from .venv-embed (scikit-learn + MiniLM).
CLI: .venv-embed/bin/python -m core.persona_map dry|run|exam|notes|seed"""
from __future__ import annotations

import base64
import fcntl
import hashlib
import io
import json
import math
import os
import re
import statistics
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for _p in (str(HERE), str(ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
STATE = Path(os.environ.get("PERSONA_MAP_STATE_DIR") or ROOT / "state")
LIVE = Path(os.environ.get("PERSONA_MAP_LIVE_STATE") or ROOT / "state")   # read-only inputs (sourcing, reads, labels)
FRAMES_ROOT = Path(os.environ.get("PROOF_FRAMES_ROOT") or ROOT / "competitors")
READ_V = "posmap-read-2"   # rulebook v2 (Dec 2) from reading all 56 posmap-read-1 reads: look family = style words 45/56, names on
#                            the shared trait 38/56, business words 34/56. Built, not run: the next allowed test run re-reads all.
MODEL_READ = "gemini-3.1-flash-lite"       # cheap per-creator reads (priced in clients/gemini_route.TEST_PRICE)
MODEL_NAME = "gemini-3.1-pro-preview"      # the one all-at-once naming call and the all-at-once sort
PRICE = {"gemini-3.1-pro-preview": (2.0, 12.0), "gemini-3.1-flash-lite": (0.25, 1.5)}   # USD per 1M in / out (route's table)
IMG_TOKENS = 1100                          # GUESS per picture (core/face_gemini uses the same guess); measured on the first call
OUT_TOKENS = 1500                          # GUESS answer + thinking per read
MAX_REELS, MAX_IMAGES, GRID_IMAGES = 12, 6, 3
IMG_EDGE = 512                             # pictures are shrunk to this longest edge before sending
AGE_BANDS = ("early 20s look", "late 20s look", "30s+ mature look", "unclear")
CREATOR_BIRTH = 3                          # a persona pile is live at 3+ creators (R-PERSONA-OPEN)
GROUP_MAX_SHARE, FAMILY_MAX_SHARE = 0.20, 0.40   # GUESS spread alarms: the biggest pile at most this share of read creators
OUR_MIN = 3000                             # R-KPI-GUIDE: our result counts only from 3,000 views in its window
TIMEOUT_S = 120
SORT_MAX_OUT = 32768                       # sourcing2-1202: posmap-2's sort answer was cut at 8,192 (thinking shares the budget)
CALL_HOOK = None                           # tests: fn(parts, model, schema) -> (text, usage)
EMBED_HOOK = None                          # tests: fn(texts) -> ndarray


class NoCredit(RuntimeError):
    """Gemini refused on money or the test run's cap (402): the run stops; unread creators stay unread."""


# ------------------------------------------------------------------ small helpers
def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _s(v, n: int) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def is_on() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("persona_open"))
    except Exception:  # noqa: BLE001 - unreadable switches = off
        return False


def load() -> dict:
    d = _read(STATE / "persona_map.json", {}) or {}
    for k, v in (("reads", {}), ("groups", {}), ("events", []), ("runs", [])):
        d.setdefault(k, v)
    return d


def save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    d["schema"] = "persona-map.v1"
    fd, tmp = tempfile.mkstemp(prefix=".pm-", dir=str(STATE))
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, separators=(",", ":"), default=str)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE / "persona_map.json")


# ------------------------------------------------------------------ 0 the profile half (code reads; C-PS02)
CTA_RULES = (("telegram", r"telegram"), ("highlight", r"highlight"), ("story", r"\bstor(?:y|ies|yy)\b"),
             ("link", r"\blink\b|🔗|⬇|👇|\btap\b|\bclick\b"), ("text_me", r"\btext me\b|\bdm\b"))


def _host(url: str) -> str:
    from urllib.parse import urlparse
    try:
        return (urlparse(str(url or "")).hostname or "").lower().removeprefix("www.")
    except ValueError:
        return ""


def profile_half(hr: dict) -> dict:
    """Pure. Her profile half from what sourcing stores (bio, link, highlights, pinned, grid, Story ring). Code facts only."""
    hr = hr or {}
    side = hr.get("profile_side") or {}
    bio = str(hr.get("bio") or "")
    titles = [str(x.get("title") or "") for x in side.get("highlights") or [] if isinstance(x, dict)]
    text = (bio + " " + " ".join(titles)).lower()
    cta = sorted({k for k, rx in CTA_RULES if re.search(rx, text)} | ({"link"} if hr.get("external_url") else set()))
    grid = [g for g in side.get("grid") or [] if isinstance(g, dict)]
    mix = dict(Counter(str(g.get("type") or "post") for g in grid))
    pinned = side.get("pinned")
    return {"bio": bio, "link_host": _host(hr.get("external_url")), "cta": cta, "highlights": titles,
            "highlights_n": side.get("highlights_count") if side.get("highlights_count") is not None else len(titles),
            "pinned_n": len(pinned) if isinstance(pinned, list) else sum(1 for g in grid if g.get("pinned")),
            "grid_n": len(grid), "grid_mix": mix, "has_story": bool(side.get("has_story")), "avatar": "not captured",
            "captured_at": side.get("at")}


# ------------------------------------------------------------------ 1 the pack and the read
def _frames_of(h: str, code: str) -> list:
    d = FRAMES_ROOT / h / "frames"
    out = []
    try:
        for n in os.listdir(d):
            m = re.match(r"^(.+)_(\d{1,3})\.jpg$", n)
            if m and m.group(1) == code:
                out.append((int(m.group(2)), str(d / n)))
    except OSError:
        return []
    return [p for _, p in sorted(out)]


def _reel_text(code: str, r: dict, svf: dict, labels: dict) -> str:
    a = svf.get(code) or {}
    if a.get("complete"):
        d = a.get("dna") or {}
        parts = [d.get("situation"), d.get("central_action"), a.get("what_happened")]
    else:
        lab = labels.get(code) or {}
        f = lab.get("facts") or {}
        parts = [f.get("what_happened"), _s(lab.get("transcript"), 200)]
    parts = [str(p).strip() for p in parts if p and str(p).strip()]
    cap = _s(r.get("caption"), 140)
    if cap:
        parts.append("caption: " + cap)
    return _s(" | ".join(parts), 420)


def build_pack(handle: str, src: dict, svf: dict, labels: dict, frames_of=_frames_of) -> dict | None:
    """Pure (given frames_of). What the reader sees for one watched creator; None when she is not watched or has nothing to read."""
    h = str(handle or "").strip().lstrip("@").lower()
    hr = (src.get("handles") or {}).get(h)
    if hr is None or (hr or {}).get("removed_at"):
        return None
    mine = sorted(((c, r) for c, r in (src.get("reels") or {}).items() if str((r or {}).get("creator") or "").lower() == h),
                  key=lambda t: (-float(t[1].get("x") or 0), t[0]))
    reels, images, used = [], [], set()
    for code, r in mine:
        t = _reel_text(code, r, svf, labels)
        if t and len(reels) < MAX_REELS:   # biggest first picks WHICH Reels stand for her (a weight); the numbers never reach the read
            reels.append({"code": code, "text": t})
        fr = list(frames_of(h, code) or [])
        if fr and len(images) < MAX_IMAGES:
            images.append({"label": f"REEL {code}", "path": fr[len(fr) // 2]})
            used.add(code)
    for g in ((hr.get("profile_side") or {}).get("grid") or [])[:12]:
        c = str((g or {}).get("code") or "")
        if c and c not in used and sum(1 for i in images if i["label"] == "GRID") < GRID_IMAGES:
            fr = list(frames_of(h, c) or [])
            if fr:
                images.append({"label": "GRID", "path": fr[0]})
    if not reels and not images:
        return None
    prof = profile_half(hr)
    stable = {k: v for k, v in prof.items() if k != "captured_at"}   # doubt pass: a re-capture time alone never triggers a paid re-read
    sig = json.dumps([READ_V, stable, reels, [Path(i["path"]).name for i in images]], sort_keys=True, default=str)
    return {"handle": "@" + h, "profile": prof, "reels": reels, "images": images, "hash": hashlib.sha1(sig.encode()).hexdigest()[:16]}


def prompt(pack: dict, existing: list) -> str:
    p = pack["profile"]
    names = "\n".join(f"- {n}" for n in existing) if existing else "(none yet)"
    reels = "\n".join(f"[{r['code']}] {r['text']}" for r in pack["reels"]) or "(no words read for her Reels)"
    return (
        "You are looking at one Instagram creator the way a sharp marketer studies a market. Describe what you see, in your own "
        "plain words. There is no list to choose from.\n\n"
        "FIRST write your evidence: 3 to 8 items. Each cites where you saw it: \"reel:<code>\" for one of her Reels below, \"bio\", "
        "\"highlight:<title>\" for one of her highlight titles, or \"grid\" for a GRID picture, and says what is seen or said there.\n"
        "THEN, from that evidence only:\n"
        "- who_she_is: one line, who she is to the man watching, in what he experiences (never her business, audience, engagement "
        "or money).\n"
        "- role_to_him: what she does toward the viewer again and again, and what he gets from it (his experience).\n"
        "- presentation: how she presents herself: styling, polish and the world she shows.\n"
        "- outfit_hair: her usual outfit style and her hair.\n"
        "- profile_read: what her profile (bio, highlights, pinned posts, grid) tells him and where it sends him.\n"
        "- look_family: her ethnic look family as a viewer would say it, in up to 3 words, for example Latina, Asian, White, Wasian "
        "(any other words are fine), or \"unclear\" when you cannot tell. NOT her style, hair, body or vibe (those belong in "
        "presentation and outfit_hair). Never a nationality or a country.\n"
        f"- age_band: exactly one of: {', '.join(AGE_BANDS)}.\n"
        "- name: a plain name for her persona position, 3 to 6 words, that says what sets her apart from the other creators in "
        "this market. Every creator here is attractive, flirty and wants men's attention: never build the name on that. Name her "
        "angle instead: the role she plays toward him, her world or her hook.\n"
        "- meaning: one line on what that name means.\n"
        "- same_as: when your name means the same as one of the existing names below, write that existing name exactly; "
        "otherwise write \"new\". Existing names are things to match, never boxes: when none fits, write new.\n\n"
        f"Existing names:\n{names}\n\n"
        f"HER PROFILE\nbio: {p['bio'] or '(empty)'}\nlink: {p['link_host'] or '(none)'}\n"
        f"highlight titles: {', '.join(p['highlights']) or '(none)'}\npinned posts: {p['pinned_n']}; grid: {p['grid_mix'] or '(not captured)'}; "
        f"Story ring: {'yes' if p['has_story'] else 'no'}\n\n"
        f"HER REELS\n{reels}\n\n"
        "Pictures follow, each labelled REEL <code> or GRID.")


SCHEMA_FIELDS = ("evidence", "who_she_is", "role_to_him", "presentation", "outfit_hair", "profile_read", "look_family", "age_band",
                 "name", "meaning", "same_as")
SCHEMA = {"type": "OBJECT", "required": list(SCHEMA_FIELDS), "propertyOrdering": list(SCHEMA_FIELDS), "properties": {
    "evidence": {"type": "ARRAY", "maxItems": 8, "items": {"type": "OBJECT", "required": ["cite", "saw"], "propertyOrdering": ["cite", "saw"],
                                                           "properties": {"cite": {"type": "STRING"}, "saw": {"type": "STRING"}}}},
    **{k: {"type": "STRING"} for k in SCHEMA_FIELDS if k not in ("evidence", "age_band")},
    "age_band": {"type": "STRING", "enum": list(AGE_BANDS)}}}


# Never a nationality or a country (look-codebook rule, Nov 26). A guard, not a list to sort into: the look family stays open words.
NATIONALITY = re.compile(
    r"\b(american|canadian|mexican|brazilian|colombian|argentin\w*|venezuelan|cuban|dominican|puerto rican|peruvian|chilean|"
    r"korean|japanese|chinese|taiwanese|vietnamese|thai|filipin[oa]|indonesian|malaysian|singaporean|cambodian|khmer|laotian|"
    r"indian|pakistani|bangladeshi|russian|ukrainian|polish|german|french|italian|spanish|portuguese|british|english|irish|"
    r"scottish|swedish|norwegian|danish|finnish|dutch|greek|turkish|iranian|persian|arab\w*|lebanese|egyptian|israeli|nigerian|"
    r"kenyan|ethiopian|ghanaian|australian|kiwi|new zealander|european|scandinavian|nordic|slavic)\b", re.I)


# Persona age bands are adult only (R-POSITIONING-CODEBOOK); a name keeps to that wording (sourcing2-1202: one posmap-2 pile name
# carried a youth word). The word is dropped from the name; nothing else changes.
_YOUTH = re.compile(r"\b(teen\w*|school\s?girl\w*|high[- ]school\w*|underage|minor)\b", re.I)


def adult_name(name: str) -> str:
    # realpersona-1210: reject ChatGPT AI-slop abstractions
    clean = " ".join(_YOUTH.sub(" ", str(name or "")).split())
    try:
        import real_personas as _RP
        if clean and _RP.is_slop_name(clean):
            return "Girl Next Door"
    except Exception:
        pass
    return clean


def checked(ans: dict, pack: dict) -> dict:
    """Pure. Code checks on one read: every cite must exist in her pack (else dropped); under 2 real cites the read is unsure and is
    never placed; age band adult bands only (else 'unclear', silently); look family open words or 'unclear'; name at most 6 words."""
    ans = ans if isinstance(ans, dict) else {}
    codes = {r["code"] for r in pack.get("reels") or []} | {i["label"][5:] for i in pack.get("images") or [] if i["label"].startswith("REEL ")}
    titles = {t.strip().lower() for t in pack["profile"].get("highlights") or []}
    grid = any(i["label"] == "GRID" for i in pack.get("images") or [])   # doubt pass: only a GRID picture that was sent
    ev, seen = [], set()
    for e in ans.get("evidence") or []:
        if not isinstance(e, dict):
            continue
        cite, saw = _s(e.get("cite"), 80), _s(e.get("saw"), 200)
        c = cite.lower()
        ok = bool(saw) and ((c.startswith("reel:") and cite[5:].strip() in codes) or (c == "bio" and pack["profile"].get("bio"))
                            or (c.startswith("highlight:") and c[10:].strip() in titles) or (c == "grid" and grid))
        if ok and c not in seen:   # doubt pass: the same cite twice counts once
            seen.add(c)
            ev.append({"cite": cite, "saw": saw})
    name = adult_name(" ".join(_s(ans.get("name"), 60).split()[:6]))
    age = _s(ans.get("age_band"), 40)
    look = _s(ans.get("look_family"), 40) or "unclear"
    if len(look.split()) > 4 or NATIONALITY.search(look):   # rulebook v2: a long phrase is style; a nationality is never a look family
        look = "unclear"
    out = {k: _s(ans.get(k), 300) for k in ("who_she_is", "role_to_him", "presentation", "outfit_hair", "profile_read", "meaning")}
    out.update(evidence=ev, evidence_n=len(ev), name=name, same_as=_s(ans.get("same_as"), 80) or "new",
               age_band=age if age in AGE_BANDS else "unclear", look_family=look)
    out["usable"] = len(ev) >= 2 and bool(name)
    out["why"] = "" if out["usable"] else f"{len(ev)} real cites (need 2) or no name: unsure, not placed"
    return out


def _img_part(path: str) -> dict | None:
    try:
        from PIL import Image
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((IMG_EDGE, IMG_EDGE))
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=85)
        return {"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}
    except Exception:  # noqa: BLE001 - a missing or broken frame is skipped, never fatal
        return None


def _parts(text: str, images: list) -> list:
    parts = [{"text": text}]
    for i in images or []:
        ip = _img_part(i["path"])
        if ip:
            parts += [{"text": i["label"] + ":"}, ip]
    return parts


def usd(model: str, usage: dict) -> float:
    if (usage or {}).get("costUsd") is not None:
        return round(float(usage["costUsd"]), 6)
    p_in, p_out = PRICE.get(model, PRICE[MODEL_NAME])
    out = int((usage or {}).get("candidatesTokenCount") or 0) + int((usage or {}).get("thoughtsTokenCount") or 0)
    return round((int((usage or {}).get("promptTokenCount") or 0) * p_in + out * p_out) / 1e6, 6)


def _call(parts: list, model: str, schema: dict, max_out: int = 8192) -> tuple:
    if CALL_HOOK:
        return CALL_HOOK(parts, model, schema)
    from clients.gemini_client import GeminiClient
    cfg = {"responseMimeType": "application/json", "responseSchema": schema, "maxOutputTokens": max_out, "temperature": 0.2}
    r = GeminiClient(model=model).post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=TIMEOUT_S)
    data = r.json() if str(r.headers.get("content-type", "")).startswith("application/json") else {}
    if not r.ok:
        msg = _s(((data.get("error") or {}) if isinstance(data.get("error"), dict) else {}).get("message") or r.text, 200)
        if r.status_code == 402 or re.search(r"billing|credit|quota|cap", msg, re.I) and r.status_code in (403, 429):
            raise NoCredit(f"Gemini {r.status_code}: {msg}")
        raise RuntimeError(f"Gemini {r.status_code}: {msg}")
    cand = (data.get("candidates") or [{}])[0]
    out = "".join(p.get("text", "") for p in ((cand.get("content") or {}).get("parts") or []) if not p.get("thought"))
    return out, data.get("usageMetadata") or {}


def estimate(packs: dict, model: str = MODEL_READ) -> dict:
    tin = sum(len(prompt(p, [])) // 4 + len(p["images"]) * IMG_TOKENS for p in packs.values())
    p_in, p_out = PRICE.get(model, PRICE[MODEL_NAME])
    return {"tokens_in": tin, "images": sum(len(p["images"]) for p in packs.values()),
            "est_usd": round((tin * p_in + len(packs) * OUT_TOKENS * p_out) / 1e6, 4)}


def run_cap() -> float:
    """The run's own cap (doubt pass Dec 2): GEMINI_TEST_CAP_USD, default 2.50, never above 10. Kept even if the owner's pause (and
    with it the route's test-pass cap) is lifted."""
    try:
        v = float(os.environ.get("GEMINI_TEST_CAP_USD") or 2.5)
    except ValueError:
        v = 2.5
    return v if 0 < v <= 10 else 2.5


def read_all(packs: dict, existing: list, passno: str, real: bool = False, model: str = MODEL_READ, cap: float | None = None) -> dict:
    """One read per creator for this pass. Once only: the same pack hash in the same pass is not read again. Saved after every read
    (a paid read is never lost). A money / cap refusal stops the run, and so does this run's own cap; failed or unsure reads are
    never placed."""
    d = load()
    done = d["reads"].setdefault(str(passno), {})
    todo = {h.lstrip("@"): p for h, p in packs.items() if (done.get(h.lstrip("@")) or {}).get("hash") != p["hash"]}
    skipped = len(packs) - len(todo)
    if not real:
        return {"dry": True, "pass": str(passno), "todo": len(todo), "skipped": skipped, "model": model, **estimate(todo, model)}
    cap = run_cap() if cap is None else cap
    n, spent, failed, stopped = 0, 0.0, [], None
    for h, p in todo.items():
        if spent >= cap:
            stopped = f"this run's own cap reached (${spent:.4f} of ${cap:.2f})"
            break
        try:
            txt, usage = _call(_parts(prompt(p, existing), p["images"]), model, SCHEMA)
        except NoCredit as exc:
            stopped = str(exc)[:200]
            break
        except Exception as exc:  # noqa: BLE001 - one creator's failure never stops the others; she stays unread
            failed.append({"handle": h, "why": f"{type(exc).__name__}: {str(exc)[:160]}"})
            continue
        cost = usd(model, usage)
        spent += cost
        try:
            ans = json.loads(txt)
        except ValueError:
            failed.append({"handle": h, "why": "answer is not JSON", "usd": cost})
            continue
        rec = dict(checked(ans, p), hash=p["hash"], model=model, read_v=READ_V, at=_now(), usd=cost,
                   usage={k: usage.get(k) for k in ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount") if k in usage})
        d = load()
        d["reads"].setdefault(str(passno), {})[h] = rec
        save(d)
        n += 1
    return {"read": n, "skipped": skipped, "failed": failed, "stopped": stopped, "usd": round(spent, 4), "pass": str(passno)}


# ------------------------------------------------------------------ 2 piles of every creator at once
def persona_text(read: dict) -> str | None:
    if not (read or {}).get("usable"):
        return None
    return ". ".join(x for x in (read.get("name"), read.get("meaning"), read.get("who_she_is"), read.get("role_to_him"),
                                 read.get("presentation")) if x)


def embed(texts: list):
    import numpy as np
    if EMBED_HOOK:
        m = np.asarray(EMBED_HOOK(texts), dtype=np.float32)
    else:
        import fingerprints as FP
        m = FP.embed_texts(texts)
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return m / n


def max_share(m, t: float) -> float:
    import market_space as MS
    lab = MS._group(m, t)
    return max(Counter(int(x) for x in lab).values()) / len(lab) if len(lab) else 0.0


def choose_cut(m, share: float) -> float:
    """The largest distance cut whose biggest pile holds at most `share` of the creators (no answer key involved)."""
    best = 0.05
    t = 0.05
    while t < 1.0:
        if max_share(m, t) <= share:
            best = t
        t = round(t + 0.025, 3)
    return best


def _counter(prev: dict) -> dict:
    nums = [int(re.sub(r"\D", "", g) or 0) for g in prev] + [int(re.sub(r"\D", "", a) or 0) for r in prev.values() for a in r.get("aliases") or []]
    return {"n": max(nums or [0])}


def pile(ids: list, m, prev: dict, now: str, t_group: float | None = None, t_family: float | None = None) -> dict:
    """Every read creator at once -> groups (level group) nested in families (level family), stable ids, born / merged / split events."""
    import market_space as MS
    import numpy as np
    m = np.asarray(m, dtype=np.float32)
    nrm = np.linalg.norm(m, axis=1, keepdims=True)
    nrm[nrm == 0] = 1
    m = m / nrm
    tg = t_group if t_group is not None else choose_cut(m, GROUP_MAX_SHARE)
    tf = t_family if t_family is not None else max(tg, choose_cut(m, FAMILY_MAX_SHARE))
    counter, events = _counter(prev), []
    lab_g, lab_f = MS._group(m, tg), MS._group(m, tf)
    g_new, f_new = {}, {}
    for i, h in enumerate(ids):
        g_new.setdefault(int(lab_g[i]), set()).add(h)
        f_new.setdefault(int(lab_f[i]), set()).add(h)
    prev_g = {g: r for g, r in prev.items() if r.get("level") == "group"}
    prev_f = {g: r for g, r in prev.items() if r.get("level") == "family"}
    fine = MS._match(g_new, prev_g, "MP", counter, events, now)
    fev: list = []
    fam = MS._match(f_new, prev_f, "MPF", counter, fev, now)
    events = [dict(e, level="group") for e in events] + [dict(e, level="family") for e in fev]
    fam_of_h = {h: f for f, r in fam.items() for h in r["members"]}
    groups = {}
    for level, gs in (("group", fine), ("family", fam)):
        for g, r in gs.items():
            row = {k: v for k, v in r.items() if k != "prev_status"}
            st = "live" if len(r["members"]) >= CREATOR_BIRTH else "forming"
            row.update(level=level, status=st, creators=len(r["members"]))
            if level == "group":
                row["parent"] = Counter(fam_of_h.get(h) for h in r["members"]).most_common(1)[0][0]
            if st == "live" and r.get("prev_status") != "live":
                events.append({"type": "born", "gid": g, "level": level, "at": now})
            groups[g] = row
    for g, r in prev.items():
        if r.get("status") == "live" and g not in groups and not any(g in (x.get("aliases") or []) for x in groups.values()):
            events.append({"type": "faded", "gid": g, "at": now})
    return {"groups": groups, "events": events, "t_group": tg, "t_family": tf}


# ------------------------------------------------------------------ 3 names: the reader names every pile at once; same = merge
def _refamily(groups: dict) -> dict:
    """Families hold exactly their child groups' members (nesting kept after merges); an empty family is dropped."""
    out = {g: dict(r) for g, r in groups.items()}
    for f, r in list(out.items()):
        if r.get("level") != "family":
            continue
        mem = sorted({h for g in out.values() if g.get("level") == "group" and g.get("parent") == f for h in g["members"]})
        if not mem:
            del out[f]
            continue
        r.update(members=mem, creators=len(mem), status="live" if len(mem) >= CREATOR_BIRTH else "forming")
    return out


def apply_names(groups: dict, answer: dict, now: str | None = None) -> tuple:
    """Pure. The reader's plain names + 'same as' merges (older id stays, the other becomes an alias). Vincent's names win."""
    now = now or _now()
    out = {g: dict(r, members=list(r.get("members") or []), aliases=list(r.get("aliases") or [])) for g, r in groups.items()}
    events, parent = [], {}

    def root(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x
    items = [x for x in (answer or {}).get("groups") or [] if isinstance(x, dict) and x.get("id") in out]
    for it in items:
        g = it["id"]
        if out[g].get("name_by") != "Vincent" and _s(it.get("name"), 60):
            out[g].update(name=adult_name(" ".join(_s(it.get("name"), 60).split()[:6])), premise=_s(it.get("meaning"), 200) or None, name_by="reader")
    for it in items:
        a, b = it["id"], _s(it.get("same_as"), 40)
        if b in out and b != a and out[a].get("level") == out[b].get("level"):
            ra, rb = root(a), root(b)
            if ra != rb:
                keep, gone = sorted((ra, rb), key=lambda g: (out[g].get("born_at") or "", int(re.sub(r"\D", "", g) or 0)))
                parent[gone] = keep
    sets: dict = {}
    for g in list(parent):
        sets.setdefault(root(g), []).append(g)
    for keep, gone in sets.items():
        gone = sorted(set(gone) - {keep})
        for g in gone:
            r = out.pop(g)
            out[keep]["members"] = sorted(set(out[keep]["members"]) | set(r["members"]))
            out[keep]["aliases"] = sorted(set(out[keep]["aliases"]) | {g} | set(r.get("aliases") or []))
            if r.get("name_by") == "Vincent" and out[keep].get("name_by") != "Vincent":   # doubt pass: his name always survives
                out[keep].update(name=r.get("name"), premise=r.get("premise"), name_by="Vincent")
        out[keep].update(creators=len(out[keep]["members"]),
                         status="live" if len(out[keep]["members"]) >= CREATOR_BIRTH else "forming")
        events.append({"type": "merged", "into": keep, "from": gone, "level": out[keep].get("level"), "at": now,
                       "members": len(out[keep]["members"]), "member_list": list(out[keep]["members"])})
    for g, r in out.items():   # a group whose parent family merged away follows the keeper
        if r.get("level") == "group" and r.get("parent") and r["parent"] not in out:
            r["parent"] = root(r["parent"]) if root(r["parent"]) in out else r["parent"]
    return _refamily(out), events


def reapply_merges(groups: dict, merges: list, now: str | None = None) -> tuple:
    """Pure (doubt pass Dec 2). A merge the reader made is remembered by its members: on the next build, piles of the same level
    whose members sit mostly (>= half) inside one remembered merge are merged again, without a new paid call."""
    ans = []
    for mg in merges or []:
        mem = set(mg.get("members") or mg.get("member_list") or [])
        hit = sorted(g for g, r in groups.items() if r.get("level") == mg.get("level", "group") and r.get("members") and
                     len(set(r["members"]) & mem) / len(r["members"]) >= 0.5)
        for g in hit[1:]:
            ans.append({"id": g, "same_as": hit[0]})
    if not ans:
        return groups, []
    return apply_names(groups, {"groups": ans}, now)


def current_reads(reads: dict, packs: dict) -> dict:
    """Pure (doubt pass Dec 2). Only reads made under THIS rulebook, for creators still watched, on their current pack."""
    return {h: r for h, r in (reads or {}).items()
            if r.get("read_v") == READ_V and h in (packs or {}) and (packs[h] or {}).get("hash") == r.get("hash")}


def draft_name(members: list, reads: dict) -> str | None:
    c = Counter(reads[h]["name"] for h in members if (reads.get(h) or {}).get("usable") and reads[h].get("name"))
    if not c:
        return None
    top = max(c.values())
    return sorted(n for n, k in c.items() if k == top)[0]


NAMER_SCHEMA = {"type": "OBJECT", "required": ["groups"], "properties": {"groups": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["id", "name", "meaning", "same_as"], "propertyOrdering": ["id", "name", "meaning", "same_as"],
    "properties": {"id": {"type": "STRING"}, "name": {"type": "STRING"}, "meaning": {"type": "STRING"}, "same_as": {"type": "STRING"}}}}}}


def namer_prompt(groups: dict, reads: dict) -> str:
    rows = []
    for lvl in ("family", "group"):
        for g, r in sorted(groups.items()):
            if r.get("level") != lvl:
                continue
            mem = "; ".join(f"@{h}: {reads[h]['name']} ({_s(reads[h].get('meaning'), 90)})" for h in r["members"] if (reads.get(h) or {}).get("usable"))
            head = f"{g} [{lvl}{', inside ' + r['parent'] if r.get('parent') else ''}]" + (f" now called \"{r['name']}\"" if r.get("name") else "")
            rows.append(f"{head}: {mem}")
    return ("Below is every pile of creators the machine made from the whole market at once (families, and the groups inside them). "
            "Each creator line is a reader's own plain name for her. Look at all piles together, like a person sorting the market.\n"
            "For EVERY pile id write: name = a plain name, 3 to 6 words, for what its creators share; meaning = one line; same_as = the id "
            "of another pile of the SAME level that is the same thing (they will be merged), or \"new\" when it is its own thing. "
            "There is no list of right names.\n\n" + "\n".join(rows))


def name_piles(groups: dict, reads: dict, real: bool = False, model: str = MODEL_NAME) -> tuple:
    """One call over every pile. Dry or failed: each live pile gets its members' most common reader name (name_by draft)."""
    if real:
        try:
            txt, usage = _call([{"text": namer_prompt(groups, reads)}], model, NAMER_SCHEMA)
            g2, ev = apply_names(groups, json.loads(txt))
            return g2, ev + [{"type": "named", "by": model, "usd": usd(model, usage), "at": _now()}]
        except NoCredit:
            raise
        except Exception as exc:  # noqa: BLE001 - names fall back to drafts, flagged
            ev = [{"type": "namer_failed", "why": f"{type(exc).__name__}: {str(exc)[:120]}", "at": _now()}]
    else:
        ev = []
    out = {g: dict(r) for g, r in groups.items()}
    for g, r in out.items():
        if not r.get("name") and r.get("status") == "live":
            nm = draft_name(r["members"], reads)
            if nm:
                r.update(name=nm, name_by="draft")
    return out, ev


SORT_SCHEMA = {"type": "OBJECT", "required": ["groups"], "properties": {"groups": {"type": "ARRAY", "items": {
    "type": "OBJECT", "required": ["name", "meaning", "family", "members"], "propertyOrdering": ["name", "meaning", "family", "members"],
    "properties": {"name": {"type": "STRING"}, "meaning": {"type": "STRING"}, "family": {"type": "STRING"},
                   "members": {"type": "ARRAY", "items": {"type": "STRING"}}}}}}}


def sort_prompt(reads: dict) -> str:
    rows = [f"@{h}: {r['name']} | {_s(r.get('who_she_is'), 120)} | role: {_s(r.get('role_to_him'), 160)} | presents: {_s(r.get('presentation'), 120)}"
            for h, r in sorted(reads.items()) if r.get("usable")]
    return ("Here is every creator in our market, each read by a reader in plain words. Sort them the way a person sorting the whole "
            "market would: put creators who play the same persona position for the man watching into one group, give each group a "
            "plain name (3 to 6 words) and a one-line meaning, and put related groups under a family named in your own words. "
            "Every creator goes in exactly one group; a creator unlike anyone else is a group of one. There is no list of right "
            "names.\n\n" + "\n".join(rows))


def sort_all(reads: dict, real: bool = False, model: str = MODEL_NAME) -> dict:
    """The comparison method: the reader sorts every creator at once (one call). Unknown handles are dropped; first group wins."""
    if not real:
        return {"dry": True, "creators": sum(1 for r in reads.values() if r.get("usable"))}
    txt, usage = _call([{"text": sort_prompt(reads)}], model, SORT_SCHEMA, max_out=SORT_MAX_OUT)
    ans = json.loads(txt)
    seen, groups, fams = set(), {}, {}
    for i, g in enumerate((ans or {}).get("groups") or [], 1):
        mem = []
        for h in g.get("members") or []:
            h = str(h).strip().lstrip("@").lower()
            if h in reads and h not in seen:
                mem.append(h)
                seen.add(h)
        if not mem:
            continue
        gid = f"S{i}"
        fam = _s(g.get("family"), 60) or gid
        groups[gid] = {"name": adult_name(_s(g.get("name"), 60)), "meaning": _s(g.get("meaning"), 200), "members": mem, "family": fam}
        fams.setdefault(fam, {"members": []})["members"] += mem
    return {"groups": groups, "families": fams, "usd": usd(model, usage), "model": model}


# ------------------------------------------------------------------ 4 look families: an open list that merges
def _norm(v: str) -> str:
    return re.sub(r"\s+", " ", str(v or "").strip().lower())


def look_families(reads: dict) -> dict:
    fams, unclear = {}, []
    for h, r in sorted(reads.items()):
        if not (r or {}).get("usable"):
            continue
        k = _norm(r.get("look_family"))
        if k in ("", "unclear", "unsure"):
            unclear.append(h)
            continue
        fams.setdefault(k, {"name": _s(r.get("look_family"), 40), "members": []})["members"].append(h)
    return {"families": fams, "unclear": unclear}


# ------------------------------------------------------------------ 5 scores (A66): market proof + our proof
def scores(groups: dict, reels_by_creator: dict, ours: dict | None = None) -> dict:
    out = {}
    for g, r in groups.items():
        xs = [float(x) for h in r.get("members") or [] for x in reels_by_creator.get(h, []) if x is not None]
        outl = sum(1 for x in xs if x >= 3)
        rate = round(outl / len(xs), 3) if xs else None
        mk = {"creators": len(r.get("members") or []), "reels": len(xs), "outliers": outl, "outlier_rate": rate,
              "median_x": round(statistics.median(xs), 2) if xs else None}
        o = (ours or {}).get(g)
        o = o if isinstance(o, dict) and (o.get("n") or 0) >= OUR_MIN and o.get("rate") is not None else None
        if rate is None:
            w, basis = None, "no market proof"
        elif o:
            w, basis = round((rate + min(1.0, float(o["rate"]))) / 2, 3), "market + ours"
        else:
            w, basis = rate, "market only"
        out[g] = {"market": mk, "ours": o, "weight": w, "basis": basis}
    return out


# ------------------------------------------------------------------ analyst notes (A28 / C-PS10)
def analyst_notes(items: list, fit: dict) -> dict:
    """Pure. His (or Elle's) picks the Analyst read: agree or disagree on ICP / positioning, with its why. Never a block."""
    out = {}
    for it in items or []:
        pp = (it or {}).get("person_pick")
        if not pp:
            continue
        code = str(it.get("content_id") or "").split(":")[-1]
        f = fit.get(code) or fit.get("ig:" + code) or {}
        res = {k: (f.get(k) or {}).get("pass") for k in ("icp", "positioning")}
        if all(v is None for v in res.values()):
            continue
        bad = [k for k, v in res.items() if v is False]
        out[code] = {"code": code, "pick_by": (pp or {}).get("by"), "pick_at": (pp or {}).get("at"), "cluster": (pp or {}).get("cluster"),
                     "kind": "disagree" if bad else "agree", "fields": bad,
                     "why": "; ".join(f"{k}: {_s((f.get(k) or {}).get('why'), 200)}" for k in bad), "blocks": False}
    return out


# ------------------------------------------------------------------ her persona version 1 from what is live (A38 / C-PS11)
REEL_HALF = ("wardrobe", "hair_ref", "hairstyle")
PROFILE_HALF = ("bio", "bio_cta", "avatar", "highlights", "grid", "pinned", "stories", "bridge_card")
LOCKED = ["face", "build", "chest", "ethnic", "age"]


def seed_v1(mid: str, models_doc: dict, looks_doc: dict, brand_doc: dict, own_doc: dict, now: str | None = None) -> dict:
    """Pure. Version 1 = what is live now; every value is copied from a record (no new text); not on record = ''. STAGED only."""
    now = now or _now()
    m = ((models_doc or {}).get("models") or {}).get(mid) or {}
    pers = ((m.get("workshop") or {}).get("persona") or {})
    lk = (((looks_doc or {}).get("models") or {}).get(mid) or {}).get("codes") or {}
    fx = (((looks_doc or {}).get("fixed") or {}).get(mid) or {})
    hair, hair_src = "", "not on record"
    if m.get("offer_source") == "business_state":
        for c in (brand_doc or {}).get("cores") or []:
            if c.get("id") == "BC-01":
                hair = next((x for x in c.get("never_change_without_instruction") or [] if "hair" in str(x).lower()), "")
                hair_src = "state/brand_cores.json BC-01 never_change_without_instruction" if hair else hair_src
    elif m.get("hair_words"):
        hair, hair_src = str(m["hair_words"]), "state/models.json hair_words"
    accts, by_acc = [], {}
    for h, a in sorted(((own_doc or {}).get("accounts") or {}).items()):
        if a.get("model") != mid or not a.get("snaps"):
            continue
        s = a["snaps"][-1]
        by_acc[h] = {"day": s.get("day"), "bio": s.get("bio") or "", "link": s.get("link") or "",
                     "highlights": [x.get("title") if isinstance(x, dict) else x for x in s.get("highlights") or []],
                     "pinned": list(s.get("pinned") or []), "grid_n": len(s.get("grid") or []),
                     "avatar": (s.get("avatar") or {}).get("file") or "", "has_story": bool(s.get("has_story"))}
        accts.append({"profile_id": a.get("profile_id") or h, "from_day": s.get("day"), "until_day": None})
    bios = {v["bio"] for v in by_acc.values()}
    fields = {k: "" for k in REEL_HALF + PROFILE_HALF}
    fields.update(wardrobe=str(pers.get("wardrobe") or ""), hair_ref=str(pers.get("hair_ref") or ""), hairstyle=hair,
                  bio=bios.pop() if len(bios) == 1 else "")
    return {"n": 1, "half": "first", "changed": [], "fields": fields,
            "look": {k: lk.get(k) for k in ("persona", "face", "build", "chest", "hair_colour", "hair_length")} |
                    {"ethnic": fx.get("ethnic"), "age": fx.get("age")},
            "locked": list(LOCKED), "profile_by_account": by_acc, "accounts": accts, "modeled_after": None,
            "by": "seed: what was live (A38)", "at": now, "from_day": now[:10], "judge": None, "read": None,
            "sources": {"look": "state/model_looks.json", "hair": hair_src, "profile": "state/own_profiles.json (daily read)"},
            "staged": True}


# ------------------------------------------------------------------ exam glue
def exam_input(groups: dict) -> dict:
    out: dict = {}
    for g, r in groups.items():
        lv = r.get("level")
        if lv in ("group", "family"):
            for h in r.get("members") or []:
                out.setdefault(h, {})[lv] = g
    return out


# ------------------------------------------------------------------ the run (shadow)
def _live_inputs() -> tuple:
    src = _read(LIVE / "sourcing.json", {}) or {}
    svf = (_read(LIVE / "source_video_fit.json", {}) or {}).get("records") or {}
    labels = (_read(LIVE / "reel_labels.json", {}) or {}).get("labels") or {}
    return src, svf, labels


def packs_live() -> dict:
    src, svf, labels = _live_inputs()
    out = {}
    for h in sorted(src.get("handles") or {}):
        p = build_pack(h, src, svf, labels)
        if p:
            out[h] = p
    return out


def _reels_by_creator(src: dict) -> dict:
    out: dict = {}
    for r in (src.get("reels") or {}).values():
        h = str((r or {}).get("creator") or "").lower()
        if h and r.get("x") is not None:
            out.setdefault(h, []).append(r["x"])
    return out


def build_map(passno: str, real_names: bool = False, packs: dict | None = None) -> dict:
    """Piles from one pass of reads -> names -> looks -> profile half -> scores. Saved under groups (pass 1) or groups_pass<N>."""
    d = load()
    reads = d["reads"].get(str(passno)) or {}
    if packs is not None:   # doubt pass: only this rulebook's reads, of creators still watched, on their current pack
        reads = current_reads(reads, packs)
    ids = sorted(h for h, r in reads.items() if persona_text(r))
    if len(ids) < 2:
        return {"groups": 0, "why": f"{len(ids)} usable reads"}
    m = embed([persona_text(reads[h]) for h in ids])
    key = "groups" if str(passno) == "1" else f"groups_pass{passno}"
    res = pile(ids, m, d.get(key) or {}, _now())
    remembered = [e for e in d.get("events") or [] if e.get("type") == "merged" and e.get("member_list")]
    piles, ev0 = reapply_merges(res["groups"], remembered) if key == "groups" else (res["groups"], [])
    groups, ev = name_piles(piles, reads, real=real_names)
    ev = ev0 + ev
    src, _, _ = _live_inputs()
    d = load()
    d[key] = groups
    d.setdefault("events", []).extend(res["events"] + ev)
    d["cuts" if key == "groups" else f"cuts_pass{passno}"] = {"group": res["t_group"], "family": res["t_family"]}
    if key == "groups":
        d["looks"] = look_families(reads)
        d["profile"] = {h: profile_half((src.get("handles") or {}).get(h) or {}) for h in ids}
        d["scores"] = scores(groups, _reels_by_creator(src), ours={})
    save(d)
    return {"groups": sum(1 for r in groups.values() if r["level"] == "group"),
            "families": sum(1 for r in groups.values() if r["level"] == "family"), "cut": res["t_group"], "family_cut": res["t_family"]}


def notes_live() -> dict:
    q = (_read(LIVE / "source_filter_queue.json", {}) or {}).get("items") or []
    fit = (_read(LIVE / "source_video_fit.json", {}) or {}).get("records") or {}
    notes = analyst_notes(q, fit)
    d = load()
    d["analyst_notes"] = notes
    save(d)
    return {"notes": len(notes), "disagree": sum(1 for n in notes.values() if n["kind"] == "disagree")}


def seed_live(mid: str = "M1") -> dict:
    e = seed_v1(mid, _read(LIVE / "models.json", {}) or {}, _read(LIVE / "model_looks.json", {}) or {},
                _read(LIVE / "brand_cores.json", {}) or {}, _read(LIVE / "own_profiles.json", {}) or {})
    d = load()
    d.setdefault("seed_v1", {})[mid] = e
    save(d)
    return e


def _lock():
    STATE.mkdir(parents=True, exist_ok=True)
    fh = open(STATE / ".persona_map.lock", "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        return None
    return fh


def main(argv: list) -> int:
    cmd = argv[1] if len(argv) > 1 else "dry"
    packs = packs_live()
    if cmd == "dry":
        plan = {"creators": len(packs), "reads_pass1": read_all(packs, [], "1", real=False),
                "reads_pass2": read_all(packs, [], "2", real=False), "namer": {"model": MODEL_NAME, "calls": 1},
                "sort_all": {"model": MODEL_NAME, "calls": 1},
                "test_run": os.environ.get("GEMINI_TEST_RUN") or "(not set: a real run would be refused 402 paused)",
                "cap_usd": os.environ.get("GEMINI_TEST_CAP_USD") or "2.50 (route default)"}
        p1, p2 = plan["reads_pass1"], plan["reads_pass2"]
        plan["est_total_usd"] = round(p1["est_usd"] + p2["est_usd"] + 0.25, 3)   # namer + sort on Pro: GUESS $0.25 together
        print(json.dumps(plan, indent=1))
        return 0
    if cmd == "run":
        if not (os.environ.get("GEMINI_TEST_RUN") or "").strip():   # doubt pass: a paid run is only ever a hand-started, capped test run
            print(json.dumps({"refused": "set GEMINI_TEST_RUN=<name> (and GEMINI_TEST_CAP_USD); a paid run is a hand-started test run"}))
            return 2
        lk = _lock()
        if lk is None:
            print(json.dumps({"busy": True}))
            return 1
        out = {"cap_usd": run_cap(), "pass1": read_all(packs, [], "1", real=True)}
        if not out["pass1"].get("stopped"):
            out["pass2"] = read_all(packs, [], "2", real=True, cap=max(0.0, run_cap() - out["pass1"]["usd"]))
        stopped = bool(out["pass1"].get("stopped") or (out.get("pass2") or {}).get("stopped"))
        try:   # doubt pass: a stopped pass makes no further paid call (no Pro namer, no sort), and the record is always written
            out["map1"] = build_map("1", real_names=not stopped, packs=packs)
            out["map2"] = build_map("2", real_names=False, packs=packs)
            if stopped:
                out["sort_all"] = "skipped: a read pass stopped on a cap or money refusal"
            else:
                try:
                    d = load()
                    res = sort_all(current_reads(d["reads"].get("1") or {}, packs), real=True)
                    d = load()
                    d["sort_all"] = res
                    save(d)
                    out["sort_all"] = {k: (len(v) if isinstance(v, dict) else v) for k, v in res.items()}
                except NoCredit as exc:
                    out["sort_all_error"] = f"stopped: {str(exc)[:160]}"
                except Exception as exc:  # noqa: BLE001
                    out["sort_all_error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
        except NoCredit as exc:
            out["stopped_late"] = str(exc)[:200]
        out["notes"] = notes_live()
        out["seed"] = {k: seed_live("M1").get(k) for k in ("n", "half", "staged")}
        d = load()
        d["runs"].append({"at": _now(), "test_run": os.environ.get("GEMINI_TEST_RUN"), "result": json.loads(json.dumps(out, default=str))})
        save(d)
        print(json.dumps(out, indent=1, default=str))
        return 0
    if cmd == "notes":
        print(json.dumps(notes_live()))
        return 0
    if cmd == "seed":
        print(json.dumps(seed_live(argv[2] if len(argv) > 2 else "M1"), indent=1, ensure_ascii=False))
        return 0
    print("usage: dry | run | notes | seed [M1]")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
