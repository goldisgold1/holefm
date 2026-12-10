"""workerprompt-1202: the Reel Worker writes the first-frame image prompt and the video prompt itself; the server only checks them.

Vincent, Dec 2 2026: "we should turn that off and i told u to move the video prompter to the reel worker itself bruh, so are the first
frame prompt" / "Then it need a smart first frame prompter as well ... think about how a human would replicate a reel".
Decision Dec 2 (PC Claude, on "do we need hard rules at all"): the server checks ONLY money, identity (her pictures in the legend, face
and body never change), the source video, no captions, and that the checked prompt is the rendered prompt (sha). Nothing here judges
how the worker writes (no take_check, no fixed template wording, no length cap): quality lives in the worker skill and its self-check.

The worker writes, with bridge_grok_write_output, into its job's output/ folder:
  plan.<EC>.json          what it saw when it watched the source (beats, action clothing, start frame ...): one plan for both prompts
  frame_prompt.<EC>.txt   the first-frame image prompt (starts with the legend lines the |ff row gives)
  video_prompt.<EC>.txt   the video prompt (starts with the 4-image + Video 1 legend the video row gives)
  selfcheck.<EC>.json     its self-check verdicts (frame and render), stored for scoring against Elle's decisions later
Every file version is stored once, by sha (state/worker_prompts.json, the one home). A failed check counts; the 2nd failed check of
a kind holds that Reel (sticky): no server template is ever used instead. Switch: config.on in the same store (default false).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("WP_STATE_DIR") or ROOT / "state")
STORE = STATE / "worker_prompts.json"
LOCK = STATE / ".worker_prompts.lock"
WORK = Path(os.environ.get("WP_WORK_DIR") or "/home/reels/.dot-bridge/work")   # the bridge job folders (write_output lands in <job>/output)
MAX_FAILS = 2          # one retry by the worker, then the Reel is held (Dec 2 brief)
FILE_MAX = 65536       # a prompt or plan file over this is not read (and the row waits)
PROMPTS_KEEP = 3000    # prompts index (sha -> text) for attempts and audits
FILES = {"plan": "plan.{ec}.json", "frame": "frame_prompt.{ec}.txt", "video": "video_prompt.{ec}.txt", "selfcheck": "selfcheck.{ec}.json",
         "image": "image_prompt.{ec}.txt"}   # storycar-1203: the Image Producer / Carousel Maker picture prompt
KIND_WORDS = {"frame": "first-frame image", "video": "video", "image": "picture"}
NO_TEXT_IMAGE = "No captions, no subtitles, no on-screen text, no watermarks."
WAIT_PLAN, WAIT_PROMPT, HELD = "awaiting_worker_plan", "awaiting_worker_prompt", "held_worker_prompt"
SKILL = "skill 'Reel face swap + wan 3.0 render', worker routine"

PICK_NEXT = ("awaiting_frame_pick: pick the START frame your plan names (plan.<EC>.json start_frame_t: the opening beat, the earliest"
             " frame there where her whole face is in shot; never a frame from a later beat). Cut it with ffmpeg -ss <t> -vframes 1 into"
             " the job folder (input|work|output), then call marketing_usr_frame_audit(action=start, ec_id, job_id, frame_path=<that"
             " file>) again. No plan yet: watch the source and write the plan first (" + SKILL + ").")

_BODY = r"(?:breasts?|boobs?|chest|bust|cleavage|butt|bum|hips?|waist|thighs?|legs?|body|figure|physique|face|nose|lips|jaw|cheeks?|eyes)"
_MORE = r"(?:bigger|larger|smaller|slimmer|thinner|skinnier|curvier|fuller|fatter|wider|narrower|perkier|rounder)"
_VERB = r"(?:enlarge[ds]?|enhance[ds]?|augment(?:ed|s)?|reshape[ds]?|shrink(?:s)?|change[ds]?|alter(?:ed|s)?|modif(?:y|ies|ied)|morph(?:ed|s)?)"
_LOCK_HIT = re.compile(rf"\b{_MORE}(?:\s+[\w-]+){{0,2}}\s+{_BODY}\b"            # "bigger breasts", "a slimmer natural waist"
                       rf"|\b{_BODY}(?:\s+[\w-]+){{0,3}}\s+{_MORE}\b"           # "her breasts bigger", "chest a bit larger"
                       rf"|\b{_VERB}\s+(?:her\s+|the\s+|his\s+)?{_BODY}\b", re.I)   # "change her face", "enhance the chest"
_NEG = re.compile(r"\b(?:never|not|no|don'?t|do not|without|keep|keeps|stays?|exactly as)\b", re.I)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha16(text: str) -> str:
    """The same 16 hex the video row's prompt_check.sha has always used (higgsfield_step)."""
    return hashlib.sha256(str(text).encode("utf-8")).hexdigest()[:16]


def load() -> dict:
    try:
        d = json.loads(STORE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("config", {})
            d.setdefault("reels", {})
            d.setdefault("prompts", {})
            return d
    except (OSError, ValueError):
        pass
    return {"config": {}, "reels": {}, "prompts": {}}


def _save(d: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=str(STATE), prefix=".worker_prompts.")
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        json.dump(d, h, ensure_ascii=False, indent=1)
    os.chmod(name, 0o644)   # the MCP status reader (user hole-mcp) reads the plan for the final-check words; no secrets in here
    os.replace(name, STORE)


@contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with LOCK.open("a+b") as h:
        fcntl.flock(h.fileno(), fcntl.LOCK_EX)
        yield


def on() -> bool:
    """The cutover switch (one home). Unreadable store = off (today's path)."""
    return bool(load()["config"].get("on"))


def _file(job_id: str, ec_id: str, kind: str) -> Path:
    safe = lambda s: re.sub(r"[^A-Za-z0-9._-]", "_", str(s or ""))[:160]   # noqa: E731
    return WORK / safe(job_id) / "output" / FILES[kind].format(ec=safe(ec_id))


def read_file(job_id: str, ec_id: str, kind: str) -> str | None:
    try:
        p = _file(job_id, ec_id, kind)
        if not p.is_file() or p.stat().st_size > FILE_MAX:
            return None
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


# ------------------------------------------------------------------------------------------------------------------ checks
_ORIGINAL_DRAFT_KEYS = ("script_plan", "script_draft", "original_script")
_ORIGINAL_INLINE_KEYS = ("hook", "body", "spoken", "dialogue", "text")


def _extract_original_script_draft(plan: dict) -> dict | None:
    """Return the Original script draft dict if this plan carries one, else None (source-backed plans return None)."""
    for k in _ORIGINAL_DRAFT_KEYS:
        val = plan.get(k)
        if isinstance(val, dict):
            return val
    is_orig = bool(
        plan.get("is_original")
        or plan.get("original")
        or str(plan.get("origin") or "").strip().lower() == "original"
        or str(plan.get("script_mode") or "").strip().lower() == "original"
    )
    has_inline = bool(plan.get("format")) and any(k in plan for k in _ORIGINAL_INLINE_KEYS)
    if is_orig or has_inline:
        return plan
    return None


def validate_original_script_plan(
    plan: dict,
    *,
    premise_bank_path: Path | None = None,
    lexicon_path: Path | None = None,
) -> tuple[bool, str | None, dict]:
    """Validate an Original script plan (gen_mode='prompt_only') through core/script_translator_gate.py.

    Enforces Anti-Bot Realism and zero banned AI cliché slop with actionable fix messages.
    """
    import sys as _sys
    _cdir = str(Path(__file__).resolve().parent)
    if _cdir not in _sys.path:
        _sys.path.insert(0, _cdir)
    import script_translator_gate as _STG

    draft = _extract_original_script_draft(plan)
    if draft is None:
        return False, "original script plan is missing script_plan/format/dialogue fields", {"ok": False, "violations": []}
    bank_p = premise_bank_path if premise_bank_path is not None else (STATE / "premise_bank.json" if (STATE / "premise_bank.json").exists() else None)
    res = _STG.validate_draft(
        draft,
        premise_bank_path=bank_p,
        lexicon_path=lexicon_path,
    )
    if res.get("ok"):
        return True, None, res
    parts = []
    for v in res.get("violations") or []:
        code = v.get("code") or "violation"
        detail = v.get("detail") or ""
        parts.append(f"[{code}] {detail}".strip())
    msg = (
        "original script plan failed script_translator_gate: "
        + "; ".join(parts[:6])
        + (" ..." if len(parts) > 6 else "")
        + " — fix Anti-Bot Realism violations and remove banned AI cliché slop."
    )
    return False, msg, res


def plan_check(
    text: str,
    *,
    gen_mode: str = "source",
    premise_bank_path: Path | None = None,
    lexicon_path: Path | None = None,
) -> tuple[dict | None, str | None]:
    """The plan is the record the frame gate and the later scoring read: it must parse and carry the two fields they use.

    In gen_mode='prompt_only', if the plan carries an Original script plan (script_plan / original_script / inline script fields),
    it is deterministically validated by core/script_translator_gate.py (Anti-Bot Realism + zero banned cliché slop).
    Source-mode plans are never altered.
    """
    try:
        p = json.loads(text)
    except ValueError as exc:
        return None, f"plan.<EC>.json is not JSON ({str(exc)[:80]})"
    if not isinstance(p, dict):
        return None, "plan.<EC>.json must be one JSON object"
    t = p.get("start_frame_t")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0:
        return None, "the plan needs start_frame_t: the second of the start frame (the opening beat), a number"
    ac = p.get("action_clothing")
    if not isinstance(ac, list):
        return None, "the plan needs action_clothing: a list (empty when the action uses no clothing) of every piece the action removes, lifts or shows"
    if gen_mode == "prompt_only" and _extract_original_script_draft(p) is not None:
        ok, why, _res = validate_original_script_plan(
            p,
            premise_bank_path=premise_bank_path,
            lexicon_path=lexicon_path,
        )
        if not ok:
            return None, why
    return p, None


def lock_check(prompt: str) -> str | None:
    """Face/body lock: no instruction to change her face or body (a negated or 'keep' sentence is fine)."""
    for sent in re.split(r"(?<=[.!?])\s+|\n", str(prompt or "")):
        m = _LOCK_HIT.search(sent)
        if m and not _NEG.search(sent):
            return (f"the prompt changes her face or body ('{m.group(0)[:60]}'): her face and body never change; they come from her"
                    " reference pictures")
    return None


_NO = re.compile(r"\b(?:never|not|no|don'?t|do not|without)\b", re.I)
_ADD_TEXT = re.compile(r"\b(?:add|adds|put|puts|show|shows|write|writes|display|displays|overlay|overlays|type|types|place|places|"
                       r"include|includes)\b[^.!?\n]{0,40}\b(?:captions?|subtitles?|on-screen text|text overlays?|title card|watermarks?)\b", re.I)


def caption_check(prompt: str) -> str | None:
    """NO CAPTIONS (Vincent Nov 9): beside the required no-text line, no sentence may ask for text, captions or a watermark."""
    for sent in re.split(r"(?<=[.!?])\s+|\n", re.sub(r'["“][^"”]*["”]', " ", str(prompt or ""))):
        m = _ADD_TEXT.search(sent)
        if m and not _NO.search(sent):
            return f"the prompt asks for on-screen text ('{m.group(0)[:60]}'): NO CAPTIONS, the post copy goes only in the post caption"
    return None


def _hs():
    import higgsfield_step as HS
    return HS


def video_legend(bc: dict, gen_mode: str = "source") -> str:
    """The identity legend every video prompt starts with (Image 1-4 + Video 1 in source mode; Image 1-4 only in prompt_only mode)."""
    return _hs().prompt_template(bc, gen_mode=gen_mode).split("\n\n")[0]



AUDIO_VOICE_DNA_TAG = "AUDIO / VOICE DNA (LOCKED)"
AUDIO_MIX_TAG = "AUDIO MIX (REAL iPHONE MIC)"


def audio_blocks_check(prompt: str) -> list[str]:
    """Check whether a video prompt includes the verbatim Scarlett BC-01 audio blocks.

    Returns a list of warning strings (empty when both verbatim blocks are present).
    """
    norm = _norm(prompt)
    warnings: list[str] = []
    if _norm(AUDIO_VOICE_DNA_TAG) not in norm:
        warnings.append(f"missing verbatim '{AUDIO_VOICE_DNA_TAG}' block from scarlett_bc01.md Section 3")
    if _norm(AUDIO_MIX_TAG) not in norm:
        warnings.append(f"missing verbatim '{AUDIO_MIX_TAG}' block from scarlett_bc01.md Section 3")
    return warnings


def video_check(prompt: str, bc: dict, gen_mode: str = "source") -> str | None:
    HS = _hs()
    return HS.legend_check(prompt, bc=bc, gen_mode=gen_mode) or HS.no_text_check(prompt) or caption_check(prompt) or lock_check(prompt)


def frame_legend(refs: list, bc: dict) -> list[str]:
    """One identity-safe legend line per image reference of the |ff row, in upload order."""
    name, idn = str(bc.get("name") or "her").upper(), f"(Brand Core {bc.get('id')}: her face, {bc.get('hair')})"
    out = []
    for i, r in enumerate(refs or [], 1):
        role = str(r.get("role") or "")
        if role in ("frame", "source_frame"):
            out.append(f"Image {i} = the source frame: the scene, her pose, hands and framing, and the clothes the action needs."
                       " Never take the source woman's face or hair from it.")
        elif role == "face_close":
            out.append(f"Image {i} = {name} IDENTITY, face close-up {idn}. Identity only.")
        elif role == "identity":
            out.append(f"Image {i} = {name} IDENTITY, identity photo {idn}. Identity only, never its clothes or body size.")
        else:
            out.append(f"Image {i} = the {role.replace('_', ' ')}: {str(r.get('what') or '').strip()[:160]}.")
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def frame_check(prompt: str, refs: list, bc: dict) -> str | None:
    text = str(prompt or "")
    legend = frame_legend(refs, bc)
    head = [ln for ln in text.strip().splitlines() if ln.strip()][:len(legend)]
    if not legend or [_norm(x) for x in head] != [_norm(x) for x in legend]:
        return (f"the prompt must START with the {len(legend)} legend lines the row gives (write.legend), word for word, one per uploaded"
                " image in upload order: they tie her face and hair to her identity pictures")
    if _norm(NO_TEXT_IMAGE).rstrip(".") not in _norm(re.sub(r'["“][^"”]*["”]', " ", text)):
        return f"the prompt must contain this exact line: '{NO_TEXT_IMAGE}'"
    return _hs().hair_check(text, bc) or caption_check(text) or lock_check(text)


# ------------------------------------------------------------------------------------------------------------------ store
def _reel(d: dict, key: str) -> dict:
    r = d["reels"].setdefault(key, {"plans": [], "frame": [], "video": [], "selfchecks": [], "held": {}})
    r.setdefault("image", [])   # storycar-1203
    return r


def _remember(d: dict, text: str, kind: str, key: str, by: str) -> str:
    s = sha16(text)
    if s not in d["prompts"]:
        d["prompts"][s] = {"text": text, "kind": kind, "key": key, "by": by, "at": _now()}
        if len(d["prompts"]) > PROMPTS_KEEP:
            for old in sorted(d["prompts"], key=lambda k: d["prompts"][k].get("at") or "")[:len(d["prompts"]) - PROMPTS_KEEP]:
                d["prompts"].pop(old, None)
    return s


def remember(text: str, kind: str, key: str, by: str = "server") -> str:
    """A prompt that goes out on a ready row (server or worker): kept by sha so each first-frame attempt can show its words."""
    s = sha16(text)
    try:
        if s in load()["prompts"]:
            return s
        with _locked():
            d = load()
            if s not in d["prompts"]:
                _remember(d, text, kind, key, by)
                _save(d)
    except OSError:
        pass
    return s


def prompt_text(sha: str) -> str | None:
    return ((load()["prompts"].get(str(sha or "")) or {}).get("text")) if sha else None


def _lessons_version() -> str | None:
    try:
        import maker_lessons as ML
        return ML.current_version()
    except Exception:  # noqa: BLE001
        return None



_LEGACY_VERT_DESIRE = {
    "C1": "chosen_by_a_woman_who_makes_the_first_move",
    "C2": "chosen_by_a_woman_who_makes_the_first_move",
    "C3": "uninhibited_sexual_candour",
    "C5": "singled_out_a_personal_invitation_to_him",
}


def _vertical_to_desire(vert_id: str | None) -> str:
    """Resolve vertical/cluster ID to desire key from state/verticals.json or state/market_desire.json. Never raises."""
    vid = str(vert_id or "").strip().upper()
    if not vid:
        return ""
    try:
        vp = STATE / "verticals.json"
        if vp.is_file():
            approved = (json.loads(vp.read_text(encoding="utf-8")) or {}).get("approved") or {}
            for k, v in approved.items():
                if str(k).strip().upper() == vid and isinstance(v, dict) and v.get("desire"):
                    return str(v["desire"]).strip()
    except Exception:  # noqa: BLE001
        pass
    try:
        mp = STATE / "market_desire.json"
        if mp.is_file():
            ctags = (json.loads(mp.read_text(encoding="utf-8")) or {}).get("cluster_tags") or {}
            t = ctags.get(vid) or ctags.get(vid.lower())
            if isinstance(t, dict):
                d = t.get("desire")
                if isinstance(d, dict):
                    dk = d.get("confirmed") or d.get("proposed") or d.get("key")
                    if dk:
                        return str(dk).strip()
                elif isinstance(d, str) and d.strip():
                    return d.strip()
                elif t.get("key"):
                    return str(t["key"]).strip()
    except Exception:  # noqa: BLE001
        pass
    return _LEGACY_VERT_DESIRE.get(vid, "")


def _extract_desire_str(val) -> str:
    if isinstance(val, dict):
        return str(val.get("key") or val.get("confirmed") or val.get("proposed") or "").strip()
    return str(val or "").strip()


def stamp_stimulus_dna(entry: dict, plan_doc: dict | None = None, job_meta: dict | None = None) -> dict:
    """Non-blocking deterministic stimulus_dna stamper for worker_prompts.json entries.

    Calls stimulus_dna.encode_genotype(...) with whatever fields are available across
    plan_doc, job_meta, entry, and the vertical desire map. Never raises or blocks.
    """
    if not isinstance(entry, dict):
        return entry
    try:
        import sys as _sys
        _cdir = str(Path(__file__).resolve().parent)
        if _cdir not in _sys.path:
            _sys.path.insert(0, _cdir)
        import stimulus_dna as _SDNA

        pdoc = plan_doc if isinstance(plan_doc, dict) else {}
        jmeta = job_meta if isinstance(job_meta, dict) else {}
        draft = _extract_original_script_draft(pdoc) or {}

        fmt = (
            pdoc.get("format")
            or draft.get("format")
            or jmeta.get("format")
            or entry.get("format")
            or jmeta.get("kind")
            or ""
        )
        desire = (
            _extract_desire_str(pdoc.get("desire"))
            or _extract_desire_str(draft.get("desire"))
            or _extract_desire_str(jmeta.get("desire"))
            or _extract_desire_str(entry.get("desire"))
        )
        if not desire:
            vert = (
                pdoc.get("vertical")
                or pdoc.get("cluster_id")
                or pdoc.get("cluster")
                or jmeta.get("vertical")
                or jmeta.get("cluster_id")
                or jmeta.get("cluster")
                or ""
            )
            if not vert:
                ec = str(jmeta.get("ec_id") or pdoc.get("ec_id") or "").strip()
                m = re.match(r"^([A-Za-z]+-?\d+)-", ec)
                if m:
                    vert = m.group(1).upper()
            if vert:
                desire = _vertical_to_desire(str(vert))

        us_scene = (
            pdoc.get("us_scene")
            or pdoc.get("scene")
            or pdoc.get("scene_id")
            or pdoc.get("setting")
            or draft.get("us_scene")
            or jmeta.get("us_scene")
            or jmeta.get("scene")
            or ""
        )
        outfit = (
            pdoc.get("outfit")
            or pdoc.get("outfit_look_id")
            or pdoc.get("wardrobe")
            or draft.get("outfit")
            or jmeta.get("outfit")
            or jmeta.get("outfit_look_id")
            or ""
        )
        if not outfit and isinstance(pdoc.get("action_clothing"), list) and pdoc["action_clothing"]:
            first_ac = pdoc["action_clothing"][0]
            outfit = str(first_ac.get("piece") if isinstance(first_ac, dict) else first_ac or "")

        geno = _SDNA.encode_genotype(
            str(fmt or ""),
            str(desire or ""),
            us_scene=str(us_scene or ""),
            outfit=str(outfit or ""),
        )
        genes = geno.get("genes") or {}
        entry["stimulus_dna"] = {
            "dna_id": geno.get("dna_id"),
            "format": genes.get("format") or "",
            "desire": genes.get("desire") or "",
            "us_scene": genes.get("us_scene") or "",
            "outfit": genes.get("outfit") or "",
            "valid_genotype": bool(geno.get("valid_genotype")),
        }
    except Exception:  # noqa: BLE001  never raises or blocks worker prompt checks
        pass
    return entry


def _ingest(d: dict, key: str, job_id: str, ec_id: str, *, gen_mode: str = "source") -> bool:
    """Plan + self-check files: each new version stored once. True = the store changed."""
    r, dirty = _reel(d, key), False
    if not r.get("lessons_version"):
        lv = _lessons_version()
        if lv:
            r["lessons_version"] = lv
            dirty = True
    t = read_file(job_id, ec_id, "plan")
    if t is not None and not any(p["sha"] == sha16(t) for p in r["plans"]):
        data, why = plan_check(t, gen_mode=gen_mode)
        plan_entry = {"sha": sha16(t), "at": _now(), "ok": why is None, "why": why, "data": data, "raw": None if data else t[:4000]}
        stamp_stimulus_dna(plan_entry, plan_doc=data, job_meta={"job_id": job_id, "ec_id": ec_id, "gen_mode": gen_mode})
        if plan_entry.get("stimulus_dna"):
            r["stimulus_dna"] = dict(plan_entry["stimulus_dna"])
        r["plans"].append(plan_entry)
        dirty = True
    t = read_file(job_id, ec_id, "selfcheck")
    if t is not None and not any(s["sha"] == sha16(t) for s in r["selfchecks"]):
        try:
            data, raw = json.loads(t), None
        except ValueError:
            data, raw = None, t[:4000]
        r["selfchecks"].append({"sha": sha16(t), "at": _now(), "data": data, "raw": raw})
        dirty = True
    return dirty


def _plan(r: dict) -> dict | None:
    ok = [p for p in r.get("plans") or [] if p.get("ok")]
    return ok[-1] if ok else None


def plan_of(job_id: str, ec_id: str) -> dict | None:
    p = _plan(load()["reels"].get(f"{job_id}|{ec_id}") or {})
    return (p or {}).get("data")


def state(job_id: str, ec_id: str, kind: str, *, bc: dict, refs: list | None = None, gen_mode: str = "source") -> dict:
    """Read + check the worker's newest file of this kind. status: no_plan | missing | failed | held | ok. Never raises."""
    key = f"{job_id}|{ec_id}"
    try:
        with _locked():
            d = load()
            dirty = _ingest(d, key, job_id, ec_id, gen_mode=gen_mode)
            r = _reel(d, key)
            plan = _plan(r)
            out = {"kind": kind, "key": key, "plan_sha": (plan or {}).get("sha"), "file": FILES[kind].format(ec=ec_id)}
            held = r["held"].get(kind)
            subs = r[kind]
            t = read_file(job_id, ec_id, kind)
            if held:
                if t is not None and not any(s["sha"] == sha16(t) for s in subs):
                    subs.append({"sha": sha16(t), "at": _now(), "text": t, "ok": None, "why": "after the hold: not checked"})
                    dirty = True
                out.update(status="held", why=held.get("why"), sha=held.get("sha"), tries_left=0)
            elif not plan:
                bad = (r["plans"][-1] if r["plans"] else {}).get("why")
                out.update(status="no_plan", why=bad or "no plan yet", tries_left=MAX_FAILS)
            elif t is None:
                fails = sum(1 for s in subs if s.get("ok") is False)
                out.update(status="missing", why="no prompt file yet", tries_left=MAX_FAILS - fails)
            else:
                s = sha16(t)
                sub = next((x for x in subs if x["sha"] == s), None)
                audio_warnings = audio_blocks_check(t) if kind == "video" else []
                if sub is None:
                    why = video_check(t, bc, gen_mode=gen_mode) if kind == "video" else frame_check(t, refs or [], bc)
                    if why is None and kind == "video" and audio_warnings and bool((d.get("config") or {}).get("require_audio_blocks")):
                        why = "verbatim audio blocks required: " + "; ".join(audio_warnings)
                    sub = {"sha": s, "at": _now(), "text": t, "ok": why is None, "why": why, "plan_sha": plan["sha"]}
                    if kind == "video":
                        sub["audio_warnings"] = audio_warnings
                    stamp_stimulus_dna(sub, plan_doc=(plan or {}).get("data"), job_meta={"job_id": job_id, "ec_id": ec_id, "kind": kind, "gen_mode": gen_mode})
                    if sub.get("stimulus_dna") and not r.get("stimulus_dna"):
                        r["stimulus_dna"] = dict(sub["stimulus_dna"])
                    subs.append(sub)
                    _remember(d, t, kind, key, "worker")
                    dirty = True
                elif kind == "video" and "audio_warnings" not in sub:
                    sub["audio_warnings"] = audio_warnings
                    dirty = True
                fails = sum(1 for x in subs if x.get("ok") is False)
                if kind == "video":
                    out["audio_warnings"] = list(sub.get("audio_warnings") or audio_warnings)
                    out["audio_blocks_ok"] = not out["audio_warnings"]
                if sub["ok"]:
                    out.update(status="ok", prompt=t, sha=s, why=None, tries_left=MAX_FAILS - fails)
                elif fails >= MAX_FAILS:
                    r["held"][kind] = {"at": _now(), "sha": s, "why": sub["why"], "fails": fails}
                    dirty = True
                    out.update(status="held", why=sub["why"], sha=s, tries_left=0)
                else:
                    out.update(status="failed", why=sub["why"], sha=s, tries_left=MAX_FAILS - fails)
            if dirty:
                _save(d)
            return out
    except Exception as exc:  # noqa: BLE001  a broken store never opens a row
        return {"kind": kind, "key": key, "status": "missing", "why": f"store error {type(exc).__name__}: {str(exc)[:160]}",
                "tries_left": 0, "plan_sha": None, "file": FILES[kind].format(ec=ec_id)}


def row_fields(st: dict, kind: str, ec_id: str, *, legend, watch: dict) -> dict:
    """What a waiting row tells the worker (status, message, what to write, what to watch). Nothing to render."""
    f = FILES[kind].format(ec=ec_id)
    words = KIND_WORDS[kind]
    if st["status"] == "held":
        status, msg = HELD, (f"HELD: {MAX_FAILS} {words} prompts failed the server check (last: {st.get('why')}). 0 credits spent; no"
                             " server prompt is used instead. Do not render. End your turn and say in your summary that this Reel is held.")
    elif st["status"] == "no_plan":
        status, msg = WAIT_PLAN, ("WATCH the source first (the plan row's watch.source_video) end to end and write your plan with"
                                  f" bridge_grok_write_output name {FILES['plan'].format(ec=ec_id)} ({SKILL}). Plan check: {st.get('why')}."
                                  " 0 credits: nothing is made until the plan is stored.")
    elif st["status"] == "failed":
        status, msg = WAIT_PROMPT, (f"your {words} prompt (sha {st.get('sha')}) failed the server check: {st.get('why')}. Fix only that"
                                    f" and save {f} again: {st.get('tries_left')} try left, then this Reel is held.")
    else:
        status, msg = WAIT_PROMPT, (f"write the {words} prompt yourself from your plan and save it with bridge_grok_write_output name {f}."
                                    " Start it with write.legend word for word; the rest is yours. The server checks only her identity"
                                    " legend, the face/body lock and the no-captions line; the row opens about 2 min after it passes.")
    write_meta = {"file": f, "legend": legend if isinstance(legend, str) else "\n".join(legend),
                  "must_contain": ("No subtitles, no on-screen text, no captions anywhere in the video; clean frame."
                                   if kind == "video" else NO_TEXT_IMAGE)}
    if kind == "video":
        write_meta["recommended_audio_blocks"] = [AUDIO_VOICE_DNA_TAG, AUDIO_MIX_TAG]
        if st["status"] == "missing":
            msg += f" Paste verbatim '{AUDIO_VOICE_DNA_TAG}' and '{AUDIO_MIX_TAG}' from scarlett_bc01.md Section 3."
    return {"status": status, "message": msg, "watch": watch,
            "write": write_meta,
            "worker_check": {k: st.get(k) for k in ("status", "why", "sha", "tries_left", "plan_sha", "audio_warnings", "audio_blocks_ok") if k in st or k in ("status", "why", "sha", "tries_left", "plan_sha")}}


def changed(cur: dict) -> bool:
    """A ready video row must be prepared again: the switch moved, or the worker's file is not the checked one any more."""
    pc = (cur or {}).get("prompt_check") or {}
    if not on():
        return pc.get("by") == "worker"
    if pc.get("by") != "worker":
        return True
    t = read_file(cur.get("job_id"), cur.get("ec_id"), "video")
    return t is None or sha16(t) != pc.get("sha")


# ------------------------------------------------------------------------------------------------------------------ frame gate
_AC_OK = re.compile(r"\bACTION\s+CLOTHING\s*:?\s*OK\b", re.I)
_AC_MISS = re.compile(r"\bACTION\s+CLOTHING\s*:?\s*MISSING\b", re.I)


def final_words(job_id: str, ec_id: str) -> str:
    """The plan's checklist for the independent final frame check (the Analyst), with the action-clothing question."""
    p = plan_of(job_id, ec_id) or {}
    pieces = [str(x.get("piece") if isinstance(x, dict) else x)[:80] for x in p.get("action_clothing") or []][:6]
    stay = [str(x)[:80] for x in (p.get("must_stay") or [])][:6]
    return (" WORKER PLAN CHECK: compare the frame with the source frame and the worker's plan"
            + (f" (must stay: {'; '.join(stay)})" if stay else "")
            + ". ACTION CLOTHING: every piece of clothing the source action removes, lifts or shows must be in the frame and reachable"
            " (not covered by another piece, e.g. jeans over a bikini bottom), and nothing invented"
            + (f"; the plan lists: {'; '.join(pieces)}" if pieces else "; the plan lists none, so check the source action yourself")
            + ". Start the feedback with 'ACTION CLOTHING: OK' or 'ACTION CLOTHING: MISSING <piece>'. MISSING, or no answer, stops the video.")


def action_clothing(feedback: str) -> str | None:
    f = str(feedback or "")
    if _AC_MISS.search(f):
        return "missing"
    if _AC_OK.search(f):
        return "ok"
    return None


# ------------------------------------------------------------------------------------------------------------------ pictures
# storycar-1203 (Vincent Dec 3 2026: "the Image Producer writes its own prompt", same concept as the Reel Worker). The picture maker
# writes image_prompt.<IMG-NN>.txt into its job's output/; the server checks only the hard limits: her identity legend (one line
# per uploaded picture, upload order), the no-text line, no ask for text, no change to her face or body. No plan file, no template.
def image_legend(refs: list, name: str) -> list[str]:
    """One identity-safe line per uploaded picture of a Story / carousel image row, in upload order."""
    nm = str(name or "her").upper()
    out = []
    for i, r in enumerate(refs or [], 1):
        role = str(r.get("role") or "")
        if role == "identity":
            out.append(f"Image {i} = {nm} IDENTITY, identity photo. Identity only: her face, hair, skin tone and body; never its"
                       " clothes, jewellery or room.")
        elif role in ("face", "face_close"):
            out.append(f"Image {i} = {nm} IDENTITY, face close-up. Identity only.")
        elif role == "source":
            out.append(f"Image {i} = the source picture: the scene, pose, outfit and framing to follow. Never take the source"
                       " woman's face, hair or body from it.")
        else:
            out.append(f"Image {i} = the {role.replace('_', ' ')}: {str(r.get('what') or '').strip()[:160]}.")
    return out


def image_check(prompt: str, refs: list, name: str) -> str | None:
    text = str(prompt or "")
    legend = image_legend(refs, name)
    head = [ln for ln in text.strip().splitlines() if ln.strip()][:len(legend)]
    if not legend or [_norm(x) for x in head] != [_norm(x) for x in legend]:
        return (f"the prompt must START with the {len(legend)} legend lines the row gives (write.legend), word for word, one per"
                " uploaded picture in upload order: they tie her face and body to her identity pictures")
    if _norm(NO_TEXT_IMAGE).rstrip(".") not in _norm(re.sub(r'["“][^"”]*["”]', " ", text)):
        return f"the prompt must contain this exact line: '{NO_TEXT_IMAGE}'"
    return caption_check(text) or lock_check(text)


def image_state(job_id: str, ec_id: str, refs: list, name: str) -> dict:
    """Read + check the picture maker's newest image_prompt.<EC>.txt. status: missing | failed | held | ok. Never raises.
    Two failed checks hold the picture (sticky); no server prompt is ever used instead."""
    key, kind = f"{job_id}|{ec_id}", "image"
    base = {"kind": kind, "key": key, "file": FILES[kind].format(ec=ec_id)}
    try:
        with _locked():
            d = load()
            r, dirty = _reel(d, key), False
            subs, held = r["image"], r["held"].get(kind)
            t = read_file(job_id, ec_id, kind)
            out = dict(base)
            if held:
                out.update(status="held", why=held.get("why"), sha=held.get("sha"), tries_left=0)
            elif t is None:
                out.update(status="missing", why="no prompt file yet", tries_left=MAX_FAILS - sum(1 for s in subs if s.get("ok") is False))
            else:
                s = sha16(t)
                sub = next((x for x in subs if x["sha"] == s), None)
                if sub is None:
                    why = image_check(t, refs, name)
                    sub = {"sha": s, "at": _now(), "text": t, "ok": why is None, "why": why}
                    stamp_stimulus_dna(sub, plan_doc=None, job_meta={"job_id": job_id, "ec_id": ec_id, "kind": kind, "format": "story_image"})
                    if sub.get("stimulus_dna") and not r.get("stimulus_dna"):
                        r["stimulus_dna"] = dict(sub["stimulus_dna"])
                    subs.append(sub)
                    _remember(d, t, kind, key, "worker")
                    dirty = True
                fails = sum(1 for x in subs if x.get("ok") is False)
                if sub["ok"]:
                    out.update(status="ok", prompt=t, sha=s, why=None, tries_left=MAX_FAILS - fails)
                elif fails >= MAX_FAILS:
                    r["held"][kind] = {"at": _now(), "sha": s, "why": sub["why"], "fails": fails}
                    dirty = True
                    out.update(status="held", why=sub["why"], sha=s, tries_left=0)
                else:
                    out.update(status="failed", why=sub["why"], sha=s, tries_left=MAX_FAILS - fails)
            if dirty:
                _save(d)
            return out
    except Exception as exc:  # noqa: BLE001  a broken store never opens a row
        return {**base, "status": "missing", "why": f"store error {type(exc).__name__}: {str(exc)[:160]}", "tries_left": 0}
