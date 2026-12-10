"""Observed variables of OUR Reels (owner 2026-10-19: "the analyzer at the start saves the variables; Dot only reads them
back to write the takeaway").

Each finished or published video file is analyzed ONCE (keyed by its sha256):
- ffmpeg frames + local faster-whisper transcript (core/reel_intelligence.inspect_local_video; free, on this host);
- one Gemini video read fills the same Reel Intelligence fields the source Reels use (Fast Viral Reel Strategy
  Extraction SOP: literal Hook, S/T/A/Q, actual Payoff, Format / Persona / suspected mechanism tags) plus the package
  and treatment fields of the 20K guide (O / setting / L / captions / M / CTA, pacing, crop, caption style, edit,
  five-part Format, value drop, loop seam). Every observed value cites a timestamp; "not_shown" is never invented.
- The read is compared with the planned Episode Card and with the source Reel. A field that differs from the plan
  without being declared in the RV's changed_fields is flagged UNDECLARED_CHANGE (playbook: an undeclared change
  invalidates the window); a story field that differs from a direct-copy source is flagged SOURCE_FIDELITY_BREAK.

Records are AI drafts until the owner confirms them. Nothing here scores a Test, edits a read, or posts anything.
It runs ONLY on request (owner 2026-10-19), Stage A / Stage B Tests first: Dot shows estimate_test and asks; on a yes
it calls analyze_test. Store: state/reel_observations.json. CLI:

    python -m core.reel_observation estimate TEST_ID            # Reels to analyze + estimated cost; changes nothing
    python -m core.reel_observation test TEST_ID [--limit 12]   # analyze that Test's Reels without an observation
    python -m core.reel_observation file PATH --ec EC --rv RV   # a finished file before posting (Reels Factory)
    python -m core.reel_observation show SHORTCODE
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows dev copy
    fcntl = None

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "core", ROOT / "clients"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

STORE = ROOT / "state" / "reel_observations.json"
LOCK = ROOT / "state" / ".reel_observations.lock"
MEDIA = ROOT / "state" / "reel_observation_media"
SCHEMA = "reel-observation.v1"
PROMPT_VERSION = "2026-10-19.1"
DEFAULT_MODEL = "gemini-3.1-pro-preview"
_LOCK = threading.RLock()

DNA = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
PACKAGE = ("outfit", "setting_background", "language_voice", "captions", "music", "cta")
TREATMENT = ("pacing", "framing_crop", "caption_style", "edit", "first_frame")
FORMAT5 = ("performer", "viewer_position", "camera_pattern", "beat_delivery", "information_carrier")
EXTRAS = ("value_drop", "loop_seam", "identity_consistency")
FIELDS = DNA + PACKAGE + TREATMENT + FORMAT5 + EXTRAS
TAGS = ("format_tags", "persona_tags", "suspected_viral_mechanisms")
VERDICTS = ("same", "changed", "not_shown", "no_reference")
# Episode Card / RV changed_fields vocabulary -> observed fields it covers.
DECLARED = {
    "hook": ("hook", "first_frame"), "first_frame": ("first_frame", "hook"), "line": ("hook", "language_voice"),
    "caption": ("captions", "caption_style"), "caption_presentation": ("captions", "caption_style"),
    "caption_style": ("caption_style", "captions"), "pacing": ("pacing", "edit"), "crop": ("framing_crop",),
    "framing": ("framing_crop",), "edit": ("edit", "pacing"), "cta": ("cta",), "music": ("music",),
    "outfit": ("outfit",), "setting": ("setting_background",), "background": ("setting_background",),
    "setting/background": ("setting_background",), "language": ("language_voice", "captions"),
    "identity": ("identity_consistency",), "payoff_delivery": ("payoff",), "situation": ("situation", "setting_background"),
    "presentation": ("captions", "caption_style", "pacing", "edit", "framing_crop", "first_frame"),
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def shortcode(url) -> str | None:
    m = re.search(r"instagram\.com/(?:[A-Za-z0-9_.]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]{5,40})", str(url or ""))
    return m.group(1) if m else None


# ---------------------------------------------------------------- store
def _read() -> dict:
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema_version": SCHEMA, "records": {}, "by_post": {}}
    if not isinstance(data, dict) or not isinstance(data.get("records"), dict):
        raise ValueError("reel_observations.json is malformed; nothing was changed")
    data.setdefault("by_post", {})
    return data


def _write(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".reel_observations-", suffix=".tmp", dir=STORE.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=1)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(name, stat.S_IMODE(os.stat(STORE).st_mode))
            os.setxattr(name, "system.posix_acl_access", os.getxattr(STORE, "system.posix_acl_access"))
        except (OSError, AttributeError):
            if not STORE.exists():
                os.chmod(name, 0o640)
        os.replace(name, STORE)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _locked():
    with _LOCK:
        LOCK.parent.mkdir(parents=True, exist_ok=True)
        with LOCK.open("a+b") as handle:
            if fcntl:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                if fcntl:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def get(post_or_id: str) -> dict | None:
    data = _read()
    key = shortcode(post_or_id) or post_or_id
    rid = data["by_post"].get(key) or (key if key in data["records"] else None)
    return data["records"].get(rid) if rid else None


def list_records(test_id: str | None = None, flagged: bool | None = None) -> list[dict]:
    rows = list(_read()["records"].values())
    if test_id:
        rows = [r for r in rows if (r.get("context") or {}).get("test_id") == test_id]
    if flagged is not None:
        rows = [r for r in rows if bool(r.get("flags")) == flagged]
    return sorted(rows, key=lambda r: r.get("analyzed_at") or "", reverse=True)


# ---------------------------------------------------------------- plan / source context
def _json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default


def lineage_for(reel_url: str) -> dict:
    code = shortcode(reel_url)
    for r in (_json(ROOT / "state" / "reel_lineage.json", {}).get("records") or []):
        if code and shortcode(r.get("reel_url")) == code:
            return {"test_id": r.get("test_id"), "test_version": r.get("test_version"), "ec_id": r.get("execution_concept_id"),
                    "rv_id": r.get("reel_variant_id"), "cluster": r.get("strategy_cluster_id"), "format": r.get("format_id"),
                    "account": r.get("account_id"), "lineage_id": r.get("id")}
    return {}


def plan_for(ec_id: str | None, rv_id: str | None) -> dict:
    """The planned Episode Card fields, the RV's declared changes and the source Reel's observed DNA (if linked)."""
    if not ec_id:
        return {}
    cards = (_json(ROOT / "state" / "episode_cards.json", {}).get("cards") or [])
    card = next((c for c in cards if c.get("id") == ec_id), None)
    if not card:
        return {"ec_id": ec_id, "missing": "episode card not found"}
    rv = next((v for v in card.get("variants") or [] if isinstance(v, dict) and v.get("id") == rv_id), None)
    fidelity = card.get("source_fidelity") or {}
    src_id = ((card.get("usr_recipe") or {}).get("source") or {}).get("content_id") or next(
        (s.get("source_reel_id") for s in card.get("source_references") or [] if isinstance(s, dict)), None)
    source = None
    if src_id:
        try:
            import cluster_intelligence as CI
            row = next((r for r in CI.dataset().get("reels", []) if r.get("content_id") == src_id), None)
        except Exception:
            row = None
        if row:
            source = {"content_id": src_id, **{k: row.get(k) for k in DNA}, "what_happens": row.get("what_happens"),
                      "transcript_text": (row.get("transcript_text") or "")[:1500], "persona_tags": row.get("persona_tags"),
                      "format_tags": row.get("format_tags")}
    return {"ec_id": ec_id, "rv_id": rv_id, "dna": card.get("dna") or {}, "format_definition": card.get("format_definition"),
            "story": (card.get("story") or "")[:800], "usr_recipe": card.get("usr_recipe"),
            "dialogue_script": ((card.get("dialogue_plan") or {}).get("script") or "")[:1200],
            "rv_treatment": (rv or {}).get("treatment"), "declared_changes": list((rv or {}).get("changed_fields") or []),
            "adaptation_mode": fidelity.get("adaptation_mode"), "replace_only": list(fidelity.get("replace_only") or []),
            "source": source}


def _covered(names) -> set:
    out = set()
    for n in names or []:
        out.update(DECLARED.get(str(n).strip().lower(), (str(n).strip().lower(),)))
    return out


def flags_for(comparison: dict, plan: dict) -> list[dict]:
    """UNDECLARED_CHANGE: differs from the plan and not covered by the RV's declared changes.
    SOURCE_FIDELITY_BREAK: a direct copy whose story field differs from the source Reel."""
    flags = []
    declared = _covered(plan.get("declared_changes"))
    for field, v in ((comparison or {}).get("vs_plan") or {}).items():
        if isinstance(v, dict) and v.get("verdict") == "changed" and field not in declared:
            flags.append({"code": "UNDECLARED_CHANGE", "field": field, "note": str(v.get("note") or "")[:300]})
    if str(plan.get("adaptation_mode") or "").lower() == "direct_copy":
        allowed = _covered(plan.get("replace_only")) | declared
        for field, v in ((comparison or {}).get("vs_source") or {}).items():
            if field in DNA and isinstance(v, dict) and v.get("verdict") == "changed" and field not in allowed:
                flags.append({"code": "SOURCE_FIDELITY_BREAK", "field": field, "note": str(v.get("note") or "")[:300]})
    return flags


# ---------------------------------------------------------------- analysis
def _prompt(plan: dict, transcript: str, duration) -> str:
    fields = "\n".join(f"- {f}" for f in FIELDS)
    return f"""You are filling an evidence record for ONE of our own Instagram Reels (an AI OFM brand account).
Watch the whole video, with sound. Record only what is shown or heard. Cite timestamps in seconds.

Definitions (Fast Viral Reel Strategy Extraction SOP and 20K guide):
- hook: the literal first 1-3 seconds (image, action, spoken line or on-screen text). Not "curiosity hook".
- situation: who is present, where, starting state. trigger: the event that starts the tension.
- central_action: what she (or someone) does because of the trigger. viewer_question: the open loop (interpretation).
- payoff: the actual outcome/reveal shown by the end; "not_shown" if unresolved. Never invent an ending.
- outfit: visual styling. setting_background: location/background and cultural cues. language_voice: spoken
  language, accent, delivery. captions: on-screen text verbatim (main lines). music: present? type/feel.
  cta: any call to action (spoken/text), where. first_frame: what frame 0 shows.
- pacing: pauses/cuts tempo; edit: cut count and edit style; framing_crop: shot size/angle/crop; caption_style:
  typography/position/density.
- Format in five parts: performer, viewer_position (confidant / in-scene / observer), camera_pattern,
  beat_delivery (narration/dialogue/reenactment/demonstration/text), information_carrier (voice/action/captions/edit).
- value_drop: a subtle second-watch detail, if any. loop_seam: does the ending loop into the start?
- identity_consistency: does the woman look like one consistent person throughout (yes/no + where it breaks)?
Use status "n/a" when a field does not apply to this Reel, "not_shown" when the video does not reveal it.

Video duration (s): {duration}. Local transcript (faster-whisper, may contain errors):
{transcript[:2500] or "(none)"}

PLANNED (Episode Card; empty = no plan linked):
{json.dumps({k: plan.get(k) for k in ("dna", "format_definition", "story", "dialogue_script", "rv_treatment", "declared_changes")}, ensure_ascii=False)[:3500]}

SOURCE REEL we adapted (observed record; empty = none):
{json.dumps(plan.get("source") or {}, ensure_ascii=False)[:3000]}

Return JSON only, exactly this shape:
{{"what_happened": "one sentence",
  "observed": {{"<field>": {{"value": "...", "status": "observed|not_shown|n/a", "evidence": ["0.0-1.5s ..."]}}}},
  "tags": {{"format_tags": [], "persona_tags": [], "suspected_viral_mechanisms": []}},
  "comparison": {{"vs_plan": {{"<field>": {{"verdict": "same|changed|not_shown|no_reference", "note": "..."}}}},
                 "vs_source": {{"<field>": {{"verdict": "same|changed|not_shown|no_reference", "note": "..."}}}}}},
  "uncertainties": ["..."]}}
Fields to fill under "observed" (all of them):
{fields}
Compare every field you can against PLANNED and SOURCE. "changed" means a material difference a viewer would notice,
not wording. Use "no_reference" when the plan/source says nothing about that field."""


def _parse(text: str) -> dict:
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text or "", re.S)
        if not m:
            raise ValueError("model returned no JSON")
        return json.loads(m.group(0))


def _clean(raw: dict) -> dict:
    obs = {}
    for f in FIELDS:
        v = (raw.get("observed") or {}).get(f) or {}
        status = str(v.get("status") or "not_shown").lower()
        obs[f] = {"value": str(v.get("value") or "")[:600], "status": status if status in ("observed", "not_shown", "n/a") else "not_shown",
                  "evidence": [str(e)[:200] for e in (v.get("evidence") or [])][:4]}
    tags = {t: [str(x)[:40] for x in ((raw.get("tags") or {}).get(t) or [])][:10] for t in TAGS}
    comp = {}
    for side in ("vs_plan", "vs_source"):
        comp[side] = {}
        for f, v in ((raw.get("comparison") or {}).get(side) or {}).items():
            if f in FIELDS and isinstance(v, dict):
                verdict = str(v.get("verdict") or "").lower()
                comp[side][f] = {"verdict": verdict if verdict in VERDICTS else "not_shown", "note": str(v.get("note") or "")[:300]}
    return {"what_happened": str(raw.get("what_happened") or "")[:400], "observed": obs, "tags": tags, "comparison": comp,
            "uncertainties": [str(u)[:200] for u in (raw.get("uncertainties") or [])][:8]}


class ClaudeWorkerClient:
    """Fallback reader when Gemini is unavailable (owner 2026-10-19: Gemini credits ran out). Claude Code on the
    vps-worker account reads the extracted still frames plus the local transcript; it cannot see motion between
    frames, so the record says evidence_basis = frames+transcript."""
    model = "claude-code@vps-worker (frames+transcript)"
    evidence_basis = "frames+transcript"
    USER, WORK = "reels", Path("/home/reels/tmp")

    def __init__(self, frames: list[dict]):
        self.frames = frames

    def upload_video(self, path):
        return {"uri": None, "mimeType": None}

    def generate(self, parts, json_out=False):
        raise RuntimeError("v201 (Vincent 2026-10-26 18:48 CDT: 'I thought grokbot watch the vids not codex or claude'): video reads go to the Grok Analyst only (marketing_reel_media_link + marketing_reel_analysis_save); no Codex, Claude or Gemini video reader is left")
        if not shutil.which("claude") or not self.WORK.parent.exists():
            raise RuntimeError("claude CLI / worker account unavailable on this host")
        self.WORK.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="obs-", dir=self.WORK))
        try:
            listing = []
            for i, f in enumerate(self.frames[:60]):
                src = Path(f["image_ref"]) if os.path.isabs(f["image_ref"]) else ROOT / f["image_ref"]
                dst = work / f"frame{i:02d}_t{f['timestamp']}s.jpg"
                shutil.copy2(src, dst)
                listing.append(f"- {dst} (t = {f['timestamp']} s)")
            subprocess.run(["chown", "-R", self.USER, str(work)], check=True)
            text = ("You cannot watch the video. Use the still frames below (Read each image file first, in order) "
                    "and the transcript. Motion, pacing and music between frames are not_shown unless the frames or "
                    "transcript reveal them. Reply with the JSON object only, no prose.\nFrames:\n" + "\n".join(listing)
                    + "\n\n" + parts[-1]["text"])
            r = subprocess.run(["sudo", "-u", self.USER, "-H", "claude", "-p", text, "--output-format", "json",
                                "--allowedTools", "Read", "--add-dir", str(work)],
                               capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL,
                               env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/home/" + self.USER,
                                    "TMPDIR": str(self.WORK), "DISABLE_AUTOUPDATER": "1"})
            if r.returncode:
                raise RuntimeError(f"claude exited {r.returncode}: {(r.stderr or r.stdout)[:200]}")
            out = json.loads(r.stdout)
            if out.get("is_error"):
                raise RuntimeError(str(out.get("result"))[:200])
            return out.get("result") or ""
        finally:
            shutil.rmtree(work, ignore_errors=True)


class CodexWorkerClient(ClaudeWorkerClient):
    """Local Codex CLI on the worker account (owner 2026-10-19: Qualification and Stage A use local Codex with the
    cheap local transcript). Same inputs as the Claude reader: still frames + transcript, no API cost."""
    model = "codex@vps-worker (frames+transcript)"

    def generate(self, parts, json_out=False):
        raise RuntimeError("v201 (Vincent 2026-10-26 18:48 CDT: 'I thought grokbot watch the vids not codex or claude'): video reads go to the Grok Analyst only (marketing_reel_media_link + marketing_reel_analysis_save); no Codex, Claude or Gemini video reader is left")
        if not shutil.which("codex") or not self.WORK.parent.exists():
            raise RuntimeError("codex CLI / worker account unavailable on this host")
        self.WORK.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="obs-", dir=self.WORK))
        try:
            images, listing = [], []
            for i, f in enumerate(self.frames[:60]):
                src = Path(f["image_ref"]) if os.path.isabs(f["image_ref"]) else ROOT / f["image_ref"]
                dst = work / f"frame{i:02d}_t{f['timestamp']}s.jpg"
                shutil.copy2(src, dst)
                images += ["-i", str(dst)]
                listing.append(f"- image {i + 1}: t = {f['timestamp']} s")
            out_file = work / "answer.json"
            subprocess.run(["chown", "-R", self.USER, str(work)], check=True)
            text = ("You cannot watch the video; the attached images are its still frames in order. Motion, pacing and "
                    "music between frames are not_shown unless the frames or transcript reveal them. Reply with the JSON "
                    "object only.\nFrames:\n" + "\n".join(listing) + "\n\n" + parts[-1]["text"])
            r = subprocess.run(["sudo", "-u", self.USER, "-H", "codex", "exec", "--skip-git-repo-check", "-s", "read-only",
                                "--output-last-message", str(out_file), *images, "--", text],
                               capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL, cwd=str(work),
                               env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/home/" + self.USER,
                                    "TMPDIR": str(self.WORK)})
            if r.returncode or not out_file.exists():
                raise RuntimeError(f"codex exited {r.returncode}: {(r.stderr or r.stdout)[-200:]}")
            return out_file.read_text(encoding="utf-8")
        finally:
            shutil.rmtree(work, ignore_errors=True)


def _counted_gemini(model):
    """GeminiClient that keeps the API's usageMetadata, so each record carries its real token count and cost."""
    import requests
    import gemini_client as G

    class Counted(G.GeminiClient):
        usage: dict = {}

        def generate(self, parts, json_out=False):
            payload = {"contents": [{"role": "user", "parts": parts}]}
            if json_out:
                payload["generationConfig"] = {"responseMimeType": "application/json", "maxOutputTokens": 16384}
            r = G.gen_post(self.model, self.key, payload, timeout=300)
            data = r.json()
            if not r.ok:
                raise RuntimeError(f"Gemini failed: {str(data)[:300]}")
            u = data.get("usageMetadata") or {}
            self.usage = {"input_tokens": u.get("promptTokenCount"), "output_tokens":
                          (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)}
            return data["candidates"][0]["content"]["parts"][0]["text"]

    return Counted(model=model)


def cost_usd(usage: dict | None) -> float | None:
    """Gemini Pro list price per 1M tokens (config reel_observation.price_in / price_out, USD)."""
    if not usage or usage.get("input_tokens") is None:
        return None
    import config_loader as C
    pin, pout = float(C.get("reel_observation.price_in", 2.0)), float(C.get("reel_observation.price_out", 12.0))
    return round(usage["input_tokens"] / 1e6 * pin + (usage.get("output_tokens") or 0) / 1e6 * pout, 4)


def _safe_cost(usage):
    try:
        return cost_usd(usage)
    except Exception:
        return None


# Owner 2026-10-19: Qualification and Stage A read locally (Codex, else Claude; frames + local transcript, free);
# Stage B, the expensive and important stage, uses Gemini's full video read (Claude only if Gemini fails).
LOCAL_STAGES = ("account_qualification", "stage_a")
GEMINI_STAGES = ("stage_b",)
ALLOWED_STAGES = LOCAL_STAGES + GEMINI_STAGES


def _clients(model, frames, stage=None):
    raise RuntimeError("v201 (Vincent 2026-10-26 18:48 CDT: 'I thought grokbot watch the vids not codex or claude'): video reads go to the Grok Analyst only (marketing_reel_media_link + marketing_reel_analysis_save); no Codex, Claude or Gemini video reader is left")
    import config_loader as C
    backend = str(C.get("reel_observation.backend", "by_stage")).lower()
    gemini_ok = bool(C.key("GEMINI_API_KEY"))
    local = [CodexWorkerClient(frames), ClaudeWorkerClient(frames)]
    if backend == "local" or (backend == "by_stage" and stage in LOCAL_STAGES):
        return local
    out = [_counted_gemini(model or C.get("reel_observation.model", DEFAULT_MODEL))] if gemini_ok else []
    return out + [ClaudeWorkerClient(frames)]


def _read_with(client, path: Path, prompt: str) -> dict:
    uploaded = client.upload_video(str(path))
    parts = ([{"fileData": {"fileUri": uploaded["uri"], "mimeType": uploaded["mimeType"]}}] if uploaded.get("uri") else [])         + [{"text": prompt}]
    last = None
    for _ in range(2):
        try:
            return _parse(client.generate(parts, json_out=True))
        except ValueError as exc:
            last = exc
    raise ValueError(f"no JSON from {getattr(client, 'model', '?')}: {last}")


def _download(url: str, dest: Path) -> Path:
    if not str(url).startswith("https://"):
        raise ValueError("media url must be https")
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as out:
        out.write(r.read(200 * 1024 * 1024))
    return dest


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def analyze(video: str | Path, *, reel_url: str | None = None, ec_id: str | None = None, rv_id: str | None = None,
            stage: str = "published", model: str | None = None, client=None, inspect=None,
            test_stage: str | None = None) -> dict:
    """Analyze one video file once. Same sha256 again -> the existing record (no model call)."""
    path = Path(video)
    digest = _sha(path)
    code = shortcode(reel_url)
    with _locked():
        data = _read()
        for rec in data["records"].values():
            if rec.get("media_sha256") == digest:
                if code and data["by_post"].get(code) != rec["id"]:
                    data["by_post"][code] = rec["id"]
                    rec.setdefault("posts", [])
                    if code not in rec["posts"]:
                        rec["posts"].append(code)
                    _write(data)
                return rec
    context = lineage_for(reel_url) if reel_url else {}
    ec_id = ec_id or context.get("ec_id")
    rv_id = rv_id or context.get("rv_id")
    plan = plan_for(ec_id, rv_id)
    if context.get("test_id"):  # the Test's own declaration (core/test_variables) also counts as declared
        try:
            import state as S
            import test_variables as TV
            test = S.get_campaign(context["test_id"]) or {}
            plan["declared_changes"] = sorted(set(plan.get("declared_changes") or []) | set(TV.declared_changes(test)))
        except Exception:
            pass
    if inspect is None:
        import reel_intelligence as RI
        inspect = RI.inspect_local_video
    try:
        import research.inspection as RINS
        dur = RINS._duration_seconds(str(path)) or 12.0
    except Exception:
        dur = 12.0
    # Local readers only see stills, so they get as many frames as practical (owner 2026-10-19): every 0.5 s, up to 60
    # (the extractor's cap). Gemini watches the video itself; its frames are evidence for people, every 0.75 s, ~24.
    local = client is None and test_stage in LOCAL_STAGES or isinstance(client, ClaudeWorkerClient)
    interval = max(0.5, float(dur) / 60) if local else max(0.75, float(dur) / 24)
    ins = inspect(str(path), content_id=f"own:{code or digest[:16]}", transcribe=True, dense=True,
                  frame_interval=interval)["inspection"]
    transcript = "\n".join(f"[{s.get('start')}-{s.get('end')}] {s.get('text')}" for s in ins.get("transcript") or [])
    prompt = _prompt(plan, transcript, ins.get("duration_seconds"))
    raw, used, errors = None, None, []
    for cl in ([client] if client is not None else _clients(model, ins.get("storyboard_frames") or [], test_stage)):
        try:
            raw, used = _read_with(cl, path, prompt), cl
            break
        except Exception as exc:  # e.g. Gemini credits depleted -> the Claude worker reads the frames instead
            errors.append(f"{getattr(cl, 'model', '?')}: {str(exc)[:160]}")
    if raw is None:
        raise ValueError("analysis failed: " + " | ".join(errors or ["no reader available"]))
    body = _clean(raw)
    rid = f"OBS-{digest[:16]}"
    record = {
        "id": rid, "schema_version": SCHEMA, "prompt_version": PROMPT_VERSION, "model": getattr(used, "model", None),
        "evidence_basis": getattr(used, "evidence_basis", "video+audio"), "reader_errors": errors,
        "usage": getattr(used, "usage", None) or None, "cost_usd": _safe_cost(getattr(used, "usage", None)),
        "stage": stage, "media_sha256": digest, "reel_url": reel_url, "posts": [code] if code else [],
        "context": {**context, "ec_id": ec_id, "rv_id": rv_id},
        "duration_seconds": ins.get("duration_seconds"), "audio_present": ins.get("audio_present"),
        "frames": ins.get("storyboard_frames") or [], "transcript": ins.get("transcript") or [],
        "transcription_status": ins.get("transcription_status"),
        "plan_linked": bool(plan.get("dna")), "declared_changes": plan.get("declared_changes") or [],
        "adaptation_mode": plan.get("adaptation_mode"), "source_reel": (plan.get("source") or {}).get("content_id"),
        **body, "flags": flags_for(body["comparison"], plan),
        "review": {"status": "ai_draft", "by": None, "at": None, "corrections": {}},
        "analyzed_at": _now(),
    }
    with _locked():
        data = _read()
        data["records"][rid] = record
        if code:
            data["by_post"][code] = rid
        _write(data)
    try:  # owner 2026-10-20: every analyzed Reel records its look in the USR evidence (look loop)
        try:
            from . import look_loop as LL
        except ImportError:
            import look_loop as LL
        LL.feed_from_observation(record)
    except Exception:
        pass
    return record


def confirm(post_or_id: str, *, owner: str, corrections: dict | None = None, note: str = "") -> dict:
    """The owner checked the draft (doc 18: AI drafts, the operator verifies). Corrections replace observed values."""
    if not owner:
        raise ValueError("owner required")
    with _locked():
        data = _read()
        key = shortcode(post_or_id) or post_or_id
        rid = data["by_post"].get(key) or (key if key in data["records"] else None)
        if not rid:
            raise ValueError("no observation for that Reel")
        rec = data["records"][rid]
        for f, value in (corrections or {}).items():
            if f not in FIELDS:
                raise ValueError(f"unknown field {f}")
            rec["review"]["corrections"][f] = {"was": rec["observed"][f]["value"], "now": str(value)[:600]}
            rec["observed"][f] = {"value": str(value)[:600], "status": "observed", "evidence": ["owner correction"]}
        rec["review"].update(status="owner_confirmed", by=owner, at=_now(), note=str(note)[:400])
        _write(data)
        return rec


# ---------------------------------------------------------------- batch over Test Reels
def pending(limit: int = 3, since: str | None = None) -> list[dict]:
    """Test-read Reels with a Zernio video and no observation yet, newest first. Owner 2026-10-19: no backlog; only
    Reels published on/after reel_observation.since (local.config.json) are analyzed."""
    if since is None:
        try:
            import config_loader as C
            since = str(C.get("reel_observation.since", "2026-10-19"))
        except Exception:
            since = "2026-10-19"
    data = _read()
    camps = _json(ROOT / "state" / "campaigns.json", [])
    camps = camps if isinstance(camps, list) else camps.get("campaigns", [])
    out = []
    for c in camps:
        if not isinstance(c, dict):
            continue
        for r in ((c.get("qualification_read") or {}).get("rows") or []):
            code = shortcode(r.get("reel_url"))
            if since and str(r.get("published_at") or "")[:10] < since:
                continue
            if code and r.get("media_url") and r.get("status") != "removed" and code not in data["by_post"]:
                out.append({"test_id": c.get("id"), "reel_url": r["reel_url"], "media_url": r["media_url"],
                            "post_id": r.get("post_id"), "ec_id": r.get("ec_id"), "rv_id": r.get("rv_id"),
                            "published_at": r.get("published_at")})
    out.sort(key=lambda x: str(x.get("published_at") or ""), reverse=True)
    return out[:max(0, int(limit))]


def fresh_media_url(post_id: str | None) -> str | None:
    """Instagram CDN links in a read expire; ask Zernio for the post's current video link."""
    if not post_id:
        return None
    import reel_schedule as RS
    info = RS._provider_get("/analytics?postId=" + str(post_id))
    for item in info.get("mediaItems") or []:
        if str(item.get("url") or "").startswith("https://"):
            return item["url"]
    return None


# ---------------------------------------------------------------- on request only (owner 2026-10-19)
# "Only analyze a video's variables when asked, only for the cluster chosen for Qualification / Stage A / Stage B,
#  one Reel per EC (its RVs share the master, so they are no different), local Codex for Qualification and Stage A,
#  Gemini for Stage B." Nothing runs on a timer: Dot calls estimate_test, asks the owner with the estimate, and only on
#  a yes calls analyze_test.
PRIORITY_STAGES = ALLOWED_STAGES
EST_SECONDS, EST_TOKENS_PER_SECOND, EST_PROMPT_TOKENS, EST_OUTPUT_TOKENS = 15, 300, 3500, 4000


def _test(test_id: str) -> dict:
    camps = _json(ROOT / "state" / "campaigns.json", [])
    camps = camps if isinstance(camps, list) else camps.get("campaigns", [])
    test = next((c for c in camps if isinstance(c, dict) and c.get("id") == test_id), None)
    if not test:
        raise ValueError("test not found")
    return test


def _todo(test: dict) -> tuple[list[dict], list[str], list]:
    """One Reel per EC: the first published RV of each EC. Rows without an EC id cannot be grouped and are listed
    under needs_ec_mapping instead of being analyzed one by one."""
    data = _read()
    todo, done, unmapped, seen = [], [], [], set()
    rows = sorted(((test.get("qualification_read") or {}).get("rows") or []), key=lambda r: str(r.get("published_at") or "~"))
    for r in rows:
        code = shortcode(r.get("reel_url"))
        if not code or r.get("status") == "removed":
            continue
        ec = r.get("ec_id") or lineage_for(r["reel_url"]).get("ec_id")
        if not ec:
            unmapped.append(r.get("n"))
            continue
        if ec in seen:
            continue
        seen.add(ec)
        rid = data["by_post"].get(code)
        already = rid or next((rec["id"] for rec in data["records"].values() if (rec.get("context") or {}).get("ec_id") == ec), None)
        if already:
            done.append(code)
        elif r.get("media_url") or r.get("post_id"):
            todo.append({"test_id": test.get("id"), "reel_url": r["reel_url"], "media_url": r.get("media_url"),
                         "post_id": r.get("post_id"), "ec_id": ec, "rv_id": r.get("rv_id")})
    return todo, done, unmapped


def _check_stage(test: dict, force: bool) -> str:
    stage = test.get("ofm_stage")
    if stage == "production" and auto_reads():   # v186: Stage B / Production reads run on the Analyst too
        return stage
    if stage not in ALLOWED_STAGES and not force:
        raise ValueError(f"variables run only for Qualification / Stage A / Stage B Tests (this one is {stage})")
    return stage


def estimate_test(test_id: str, *, force: bool = False) -> dict:
    """What analyze_test would do for one Test and roughly what it costs, before anyone says yes."""
    test = _test(test_id)
    stage = _check_stage(test, force)
    todo, done, unmapped = _todo(test)
    local = stage in LOCAL_STAGES or auto_reads()
    usage = {"input_tokens": EST_PROMPT_TOKENS + EST_SECONDS * EST_TOKENS_PER_SECOND, "output_tokens": EST_OUTPUT_TOKENS}
    per = 0.0 if local else (_safe_cost(usage) or round(usage["input_tokens"] / 1e6 * 2.0 + usage["output_tokens"] / 1e6 * 12.0, 4))
    measured = [r.get("cost_usd") for r in _read()["records"].values() if r.get("cost_usd")]
    if measured and not local:
        per = round(sum(measured) / len(measured), 4)
    return {"test_id": test_id, "stage": stage, "reader": "Grok Analyst (video, free)" if auto_reads() else
            "local Codex/Claude (frames + local transcript)" if local else "Gemini video",
            "ecs_to_analyze": len(todo), "ecs_already_analyzed": len(done), "needs_ec_mapping": unmapped,
            "estimated_usd_per_ec": per, "estimated_usd_total": round(per * len(todo), 3),
            "basis": "local, no API cost" if local else ("measured average" if measured else "list-price estimate"),
            "note": "One Reel per EC (RVs share the master). Runs only after the owner says yes."}


def analyze_test(test_id: str, *, limit: int = 12, force: bool = False, log=print) -> dict:
    """Analyze one Reel per EC of the Test that has no observation yet (owner-approved call)."""
    test = _test(test_id)
    stage = _check_stage(test, force)
    todo, done, unmapped = _todo(test)
    out = {"test_id": test_id, "stage": stage, "analyzed": [], "failed": [], "skipped_already_done": len(done),
           "needs_ec_mapping": unmapped, "cost_usd": 0.0}
    for item in todo[:max(0, int(limit))]:
        code = shortcode(item["reel_url"])
        dest = MEDIA / f"{code}.mp4"
        try:
            try:
                if not item.get("media_url"):
                    raise ValueError("no stored media link")
                _download(item["media_url"], dest)
            except Exception:
                url = fresh_media_url(item.get("post_id"))
                if not url:
                    raise
                _download(url, dest)
            rec = analyze(dest, reel_url=item["reel_url"], ec_id=item.get("ec_id"), rv_id=item.get("rv_id"), test_stage=stage)
            if not (rec.get("context") or {}).get("test_id"):
                with _locked():
                    data = _read()
                    data["records"][rec["id"]].setdefault("context", {})["test_id"] = test_id
                    _write(data)
            out["analyzed"].append({"post": code, "id": rec["id"], "flags": rec.get("flags") or [], "model": rec.get("model")})
            out["cost_usd"] = round(out["cost_usd"] + (rec.get("cost_usd") or 0), 4)
        except Exception as exc:
            out["failed"].append({"post": code, "error": str(exc)[:200]})
            log(f"reel observation {code} failed: {str(exc)[:200]}")
    return out


# ---------------------------------------------------------------- owner-approved request queue
# The hole.fm connector's write worker is sandboxed (no sudo, no local CLIs), so Dot only QUEUES an owner-approved
# request here; reels-observe.path on the host runs run_requests() as soon as the file changes.
REQUESTS = ROOT / "state" / "reel_observation_requests.json"
COST_CAP_USD = 30.0  # the US$30-per-task rule


def _requests() -> dict:
    try:
        data = json.loads(REQUESTS.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema_version": "reel-observation-requests.v1", "requests": []}
    if not isinstance(data, dict) or not isinstance(data.get("requests"), list):
        raise ValueError("reel_observation_requests.json is malformed; nothing was changed")
    return data


def _write_requests(data: dict) -> None:
    tmp = REQUESTS.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    try:
        os.chmod(tmp, stat.S_IMODE(os.stat(REQUESTS).st_mode))
        os.setxattr(tmp, "system.posix_acl_access", os.getxattr(REQUESTS, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass
    os.replace(tmp, REQUESTS)


def request_test(test_id: str, *, owner: str, approved_usd: float, note: str = "", force: bool = False) -> dict:
    """Queue an analysis the owner approved at the quoted cost. Refused above the approval or the US$30 cap."""
    if not owner:
        raise ValueError("owner approval required")
    est = estimate_test(test_id, force=force)
    if est["ecs_to_analyze"] == 0:
        raise ValueError("nothing to analyze for this Test (already analyzed, or Reels need EC mapping first)")
    approved = float(approved_usd)
    if est["estimated_usd_total"] > approved + 1e-9:
        raise ValueError(f"estimate US${est['estimated_usd_total']} is above the approved US${approved}")
    if approved > COST_CAP_USD:
        raise ValueError(f"approval above the US${COST_CAP_USD} per-task cap")
    with _locked():
        data = _requests()
        if any(r.get("test_id") == test_id and r.get("status") in ("queued", "running") for r in data["requests"]):
            raise ValueError("this Test already has a queued analysis")
        req = {"id": f"ROR-{hashlib.sha256((test_id + _now()).encode()).hexdigest()[:10]}", "test_id": test_id,
               "stage": est["stage"], "ecs": est["ecs_to_analyze"], "estimated_usd": est["estimated_usd_total"],
               "approved_usd": approved, "force": bool(force), "by": owner, "note": str(note)[:300], "at": _now(),
               "status": "queued"}
        data["requests"] = (data["requests"] + [req])[-200:]
        _write_requests(data)
    return req


EC_READ_USD = 0.064            # Gemini read per Reel outside the free local stages (owner cost rules)


def _ec_targets(ec_id: str, test_id: str) -> tuple[list[dict], str]:
    """The EC's source Reel (competitor, local cached video) and our posted Reel of that EC in that Test."""
    try:
        from . import ec_board as B
    except ImportError:
        import ec_board as B
    test = _test(test_id)
    stage = test.get("ofm_stage") or ""
    card = B._card(ec_id)
    if not card:
        raise ValueError("EC not found")
    out = []
    src = B._source_of(card)
    ci = B._ci_row(src["code"]) or {}
    m = re.match(r"^/videos/([^/]+)/(.+)$", str(ci.get("video") or ""))
    vid = ROOT / "competitors" / m.group(1) / "videos" / m.group(2) if m else None
    if not (vid and vid.is_file()) and src.get("code"):
        # owner 2026-10-21: source Reels on EC cards are downloaded by the fetcher into /var/lib/reel-sources
        try:
            item = (json.loads(Path("/var/lib/reel-sources/manifest.json").read_text(encoding="utf-8")).get("items") or {}).get("ig:" + src["code"]) or {}
            if item.get("path") and Path(item["path"]).is_file():
                vid = Path(item["path"])
        except (OSError, ValueError):
            pass
    data = _read()
    done_src = any(r.get("stage") == "source" and src["code"] in (r.get("posts") or []) for r in data["records"].values())
    if vid and vid.is_file() and not done_src:
        out.append({"kind": "source", "path": str(vid), "url": src["url"]})
    variant, url = B._our_reel(card, test_id)
    code = shortcode(url)
    if url and not data["by_post"].get(code):
        out.append({"kind": "ours", "url": url, "rv": (variant or {}).get("id"), "code": code})
    return out, stage


def estimate_ec(ec_id: str, test_id: str) -> dict:
    targets, stage = _ec_targets(ec_id, test_id)
    local = stage in LOCAL_STAGES or auto_reads()
    return {"ec_id": ec_id, "test_id": test_id, "stage": stage, "reels": [t["kind"] for t in targets],
            "reader": "Grok Analyst (video, free)" if auto_reads() else "local frames + transcript (free)" if local else "Gemini video",
            "estimated_usd_total": 0.0 if local else round(EC_READ_USD * len(targets), 3)}


def request_ec(ec_id: str, test_id: str, *, owner: str, approved_usd: float = 0.0, note: str = "") -> dict:
    """Queue one EC's reads (its competitor source Reel + our posted Reel). Free for Qualification / Stage A; paid
    stages need the quoted amount approved. Never on a timer; capped at US$30."""
    if not owner:
        raise ValueError("owner approval required")
    est = estimate_ec(ec_id, test_id)
    if not est["reels"]:
        raise ValueError("nothing to read: the source and our Reel are already analyzed (or not available yet)")
    if est["estimated_usd_total"] > float(approved_usd) + 1e-9:
        raise ValueError(f"estimate US${est['estimated_usd_total']} is above the approved US${approved_usd}")
    if float(approved_usd) > COST_CAP_USD:
        raise ValueError(f"approval above the US${COST_CAP_USD} per-task cap")
    with _locked():
        data = _requests()
        if any(r.get("ec_id") == ec_id and r.get("status") in ("queued", "running") for r in data["requests"]):
            raise ValueError("this EC already has a queued read")
        req = {"id": f"ROR-{hashlib.sha256((ec_id + _now()).encode()).hexdigest()[:10]}", "kind": "ec", "ec_id": ec_id,
               "test_id": test_id, "stage": est["stage"], "reels": est["reels"], "estimated_usd": est["estimated_usd_total"],
               "approved_usd": float(approved_usd), "by": owner, "note": str(note)[:300], "at": _now(), "status": "queued"}
        data["requests"] = (data["requests"] + [req])[-200:]
        _write_requests(data)
    return req


def _run_ec(r, log=print) -> dict:
    targets, stage = _ec_targets(r["ec_id"], r["test_id"])
    done, failed, cost = [], [], 0.0
    for t in targets:
        try:
            if t["kind"] == "source":
                rec = analyze(t["path"], reel_url=t["url"], stage="source", test_stage=stage)
            else:
                row = next((x for x in ((_test(r["test_id"]).get("qualification_read") or {}).get("rows") or [])
                            if shortcode(x.get("reel_url")) == t["code"]), {})
                dest = MEDIA / f"{t['code']}.mp4"
                if not dest.is_file():
                    try:
                        if not row.get("media_url"):
                            raise ValueError("no stored media link")
                        _download(row["media_url"], dest)
                    except Exception:
                        url = fresh_media_url(row.get("post_id"))
                        if not url:
                            raise ValueError("no media for our Reel yet (not in the Test's read with a Zernio post)")
                        _download(url, dest)
                rec = analyze(dest, reel_url=t["url"], rv_id=t.get("rv"), ec_id=r["ec_id"], stage="published", test_stage=stage)
            done.append({"kind": t["kind"], "id": rec["id"]})
            cost += float(rec.get("cost_usd") or 0)
        except Exception as exc:
            failed.append({"kind": t["kind"], "error": str(exc)[:200]})
            log(f"EC read {r['ec_id']} {t['kind']} failed: {exc}")
    return {"analyzed": done, "failed": failed, "cost_usd": round(cost, 4)}


def run_requests(log=print) -> list[dict]:
    """Host runner (reels-observe.service): process queued requests, never above the approved amount."""
    done = []
    with _locked():
        data = _requests()
        queued = [r for r in data["requests"] if r.get("status") == "queued"]
        for r in queued:
            r["status"], r["started_at"] = "running", _now()
        if queued:
            _write_requests(data)
    grok = True   # v201: always the Grok Analyst (no local / Gemini reader any more)
    for r in queued:
        try:
            if grok:
                status, summary = _grok_request(r, log=log)
            elif r.get("kind") == "ec":
                out = _run_ec(r, log=log)
                status = "done" if not out["failed"] else ("partial" if out["analyzed"] else "failed")
                summary = {"analyzed": len(out["analyzed"]), "failed": out["failed"][:5], "cost_usd": out["cost_usd"]}
            else:
                out = analyze_test(r["test_id"], force=r.get("force", False), log=log)
                status = "done" if not out["failed"] else ("partial" if out["analyzed"] else "failed")
                summary = {"analyzed": len(out["analyzed"]), "failed": out["failed"][:5], "cost_usd": out["cost_usd"],
                           "flags": sum(len(x["flags"]) for x in out["analyzed"])}
        except Exception as exc:
            status, summary = "failed", {"error": str(exc)[:300]}
        with _locked():
            data = _requests()
            for x in data["requests"]:
                if x.get("id") == r["id"]:
                    x.update(status=status, finished_at=_now(), result=summary)
            _write_requests(data)
        done.append({"id": r["id"], "status": status, **summary})
    return done


# ---------------------------------------------------------------- v186: the Grok Analyst bot (video reads)
# Vincent 2026-10-26 19:34 ICT: Reel analysis moves off the Codex/Claude CLI to the Analyst Grok bot. The bot downloads the
# video through a 15-minute signed link (marketing_reel_media_link), watches it, and saves its read with
# marketing_reel_analysis_save. Reads are AI drafts; nothing here makes a Reel usable (the Strategist's
# marketing_cluster_reel_add does). backend "grok": observe / EC read requests become Analyst cards (no CLI, no cost).
LINK_KEY = ROOT / "state" / ".reel_media_link.key"
LINK_TTL_S = 900
MEDIA_HOST = "https://dashboard.holeacquisition.com"
REEL_SOURCES = Path("/var/lib/reel-sources")
_VIDEO = (".mp4", ".mov", ".webm", ".m4v")
_WORKER_ROOT = "/opt/hole-mcp/marketing-native"
HOOK_ALIASES = {"action": "central_action", "question": "viewer_question", "s": "situation", "t": "trigger",
                "a": "central_action", "q": "viewer_question", "on_screen_text": "captions"}


def auto_reads() -> bool:
    import config_loader as C
    return str(C.get("reel_observation.backend", "by_stage")).lower() == "grok"


def _code_of(content_id) -> str | None:
    s = str(content_id or "").strip()
    if s.startswith("/") and "/reel" in s:
        s = "https://www.instagram.com" + s
    code = shortcode(s)
    if code:
        return code
    if s.startswith("ig:"):
        s = s[3:]
    return s if re.fullmatch(r"[A-Za-z0-9_-]{5,40}", s) else None


def media_roots() -> list:
    return [REEL_SOURCES, ROOT / "competitors", ROOT / "state" / "research" / "cache", MEDIA, ROOT / "state" / "usr_media"]


def _research_cache(code: str):
    """v199 addendum 2: the research scrape's own copies (competitors/<handle>/videos/<code>.mp4, state/research/cache)."""
    for f in sorted((ROOT / "competitors").glob(f"*/videos/{code}.*")):
        if f.suffix.lower() in _VIDEO and f.is_file():
            return f
    base = ROOT / "state" / "research" / "cache" / code
    if base.is_dir():
        for f in sorted(base.rglob("*")):
            if f.suffix.lower() in _VIDEO and f.is_file():
                return f
    return None


def need_pattern(checks: dict | None, a: dict) -> None:
    """facts-1113: a source_filter read where no cluster reaches 60 must carry new_pattern {key or premise}; else refused."""
    _cf = [v for v in ((checks or {}).get("cluster_fit") or {}).values() if isinstance(v, (int, float))]
    _np = a.get("new_pattern") if isinstance(a.get("new_pattern"), dict) else {}
    if _cf and max(_cf) < 60 and not (str(_np.get("key") or "").strip() or str(_np.get("premise") or "").strip()):
        raise ValueError("facts-1113: no cluster reaches 60, so new_pattern {key, premise} is required: name this Reel's own "
                         "structure (reuse a key from judge_pattern_keys when it is the same structure)")
    if _cf and max(_cf) < 60:   # clusterdef-1115 (Vincent: clusters follow the definition, no free styling)
        _hs = {HOOK_ALIASES.get(str(k).lower(), str(k).lower()): v for k, v in (a.get("hook_structure") or {}).items()}
        _val = lambda v: str((v.get("value") if isinstance(v, dict) else v) or "").strip()
        if not (_val(_hs.get("situation")) and _val(_hs.get("central_action"))):
            raise ValueError("clusterdef-1115: no cluster reaches 60, so hook_structure must give this Reel's DNA: at least situation "
                             "(where she is, what is going on) and central_action (what she DOES). A cluster is a repeatable "
                             "structure, never a look, an outfit, a brand, a trend script or a filming setup.")


def find_media(content_id):
    """The Reel's video on this server, or None. Order (v199): research cache (competitors/<handle>/videos,
    state/research/cache), source-fetch downloads, our own Reels, usr_media."""
    code = _code_of(content_id)
    if not code:
        raise ValueError("content_id must be ig:SHORTCODE, the shortcode or an Instagram Reel URL")
    hit = _research_cache(code)
    if hit:
        return hit
    try:
        item = (json.loads((REEL_SOURCES / "manifest.json").read_text(encoding="utf-8")).get("items") or {}).get("ig:" + code) or {}
        if item.get("path") and Path(item["path"]).is_file():
            return Path(item["path"])
    except (OSError, ValueError):
        pass
    if (MEDIA / f"{code}.mp4").is_file():
        return MEDIA / f"{code}.mp4"
    for base, pattern in ((ROOT / "state" / "usr_media", f"*{code}*"),):
        if base.is_dir():
            for f in sorted(base.rglob(pattern)):
                if f.suffix.lower() in _VIDEO and f.is_file():
                    return f
    return None


def _key() -> bytes:
    k = LINK_KEY.read_text(encoding="utf-8").strip()
    if len(k) < 32:
        raise ValueError("media link key is not set up")
    return k.encode()


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _sign(payload: str) -> str:
    return _b64(hmac.new(_key(), payload.encode(), hashlib.sha256).digest())


def media_link(content_id, ttl: int = LINK_TTL_S, now: float | None = None) -> dict:
    """A short-lived signed https link to the Reel's video (served by reels-dash /media/r/<token>, no login)."""
    path = find_media(content_id)
    if not path:
        raise LookupError("this Reel's video is not on the server yet (source-fetch downloads pending filter-queue Reels "
                          "of any age, best priority first, 8 every 10 minutes)")
    exp = int((now or time.time()) + max(60, min(int(ttl), LINK_TTL_S)))
    payload = _b64(json.dumps({"p": str(path), "e": exp}, separators=(",", ":")).encode())
    return {"content_id": "ig:" + _code_of(content_id), "url": f"{MEDIA_HOST}/media/r/{payload}.{_sign(payload)}",
            "expires_at": datetime.fromtimestamp(exp, timezone.utc).isoformat(timespec="seconds"),
            "bytes": path.stat().st_size, "file": path.name}


def media_verify(token: str, now: float | None = None):
    """The file a signed token points at, or None (bad signature, expired, outside the media folders, not a video)."""
    try:
        payload, sig = str(token).split(".", 1)
        if not hmac.compare_digest(_sign(payload), sig):
            return None
        d = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(d["e"]) < (now or time.time()):
            return None
        raw = str(d["p"])
        if raw.startswith(_WORKER_ROOT + "/"):   # v199: links signed inside the Marketing worker (its bind mount of ROOT)
            raw = str(ROOT) + raw[len(_WORKER_ROOT):]
        p = Path(raw).resolve()
        if p.suffix.lower() not in _VIDEO or not p.is_file():
            return None
        if not any(str(p).startswith(str(r.resolve()) + os.sep) for r in media_roots() if r.exists()):
            return None
        return p
    except Exception:
        return None


def save_analysis(a: dict, *, by: str, request_id: str) -> dict:
    """The Analyst bot's video read of one Reel, stored as an AI draft (model grok-analyst (video)). Never usable=true."""
    kind = a.get("kind")
    if kind not in ("source_filter", "observation", "ec_source"):
        raise ValueError("kind must be source_filter, observation or ec_source")
    code = _code_of(a.get("content_id"))
    if not code:
        raise ValueError("content_id must be ig:SHORTCODE, the shortcode or an Instagram Reel URL")
    hs = {HOOK_ALIASES.get(str(k).lower(), str(k).lower()): v for k, v in (a.get("hook_structure") or {}).items()}
    unknown = sorted(k for k in hs if k not in FIELDS)
    if unknown:
        raise ValueError("unknown hook_structure fields " + ", ".join(unknown[:6]) + "; allowed: " + ", ".join(FIELDS))
    if kind == "source_filter" and not hs.get("hook"):   # R-PERSON-PICK: a person's pick is read for its Reel DNA, so its read must carry it
        row = next((i for i in (_json(ROOT / "state" / "source_filter_queue.json", {}).get("items") or []) if str(i.get("content_id") or "").split(":")[-1] == code), None)
        if (row or {}).get("person_pick"):
            raise ValueError("R-PERSON-PICK: Vincent or Elle sent this Reel, so your job is its Reel DNA: add hook_structure with hook, situation, trigger,"
                             " central_action, viewer_question and payoff, each {value, status, evidence}. Your scores on it are notes, never pass or fail.")
    if kind in ("observation", "ec_source") and not hs.get("hook"):
        raise ValueError("an observation read needs at least hook_structure.hook (value + evidence timestamp)")
    body = _clean({"what_happened": a.get("what_happened"), "observed": hs, "tags": {"format_tags": a.get("format_tags") or []},
                   "comparison": a.get("comparison") or {}, "uncertainties": a.get("uncertainties") or []})
    checks = None
    if kind == "source_filter":
        # v201 (task_v201, Vincent 2026-10-26 CDT): ONE Grok Analyst read decides the source Reel. It scores EVERY
        # cluster in the judge's list, the US score from language + cultural specificity + non-primitive hook only
        # (/75 -> 0-100; no look, persona or penalties), ICP-01 desire fit and POS-01 positioning fit. No "She is NOT"
        # check (18:05 CDT: "No one do that since we doing direct copy").
        import source_video_fit as SVF
        missing = [k for k in ("cluster_fit", "us_rubric") if not a.get(k)]   # noicp-1202: ICP / positioning optional labels
        if missing:
            raise ValueError("a source_filter read needs " + ", ".join(missing) + " (v201)")
        fits = {str(k).upper(): int(v) for k, v in a["cluster_fit"].items()}
        ids = SVF.judge_ids()
        lack = [i for i in ids if i not in fits]
        if lack:
            raise ValueError("v201: score EVERY cluster in one read; cluster_fit is missing " + ", ".join(lack)
                             + " (judge clusters: " + ", ".join(ids) + ")")
        us = a["us_rubric"]
        us_new, parts = SVF.us_score(us.get("breakdown"))
        if us_new is None:
            raise ValueError("us_rubric.breakdown needs language (0-30), cultural_specificity (0-25) and non_primitive_hook"
                             " (0-20); v201: look and persona are not scored and there are no penalties")

        def _pf(x, name):
            if not isinstance(x, dict) or not isinstance(x.get("pass"), bool) or not str(x.get("why") or "").strip():
                raise ValueError(name + " needs pass (true/false) and why")
            return {"pass": x["pass"], "why": str(x["why"])[:400]}
        icp = _pf(a["icp_fit"], "icp_fit") if a.get("icp_fit") is not None else None   # noicp-1202: a label when given
        pos = _pf(a["positioning_fit"], "positioning_fit") if a.get("positioning_fit") is not None else None
        checks = {"cluster_fit": fits, "suggested_cluster": a.get("suggested_cluster"), "confidence": a.get("confidence"),
                  "us_rubric": {"score": us_new, "parts": parts, "analyst_total": us.get("score"),
                                "breakdown": {str(k): int(v) for k, v in (us.get("breakdown") or {}).items()},
                                "formula": "(language + cultural_specificity + non_primitive_hook) / 75 x 100",
                                "note": str(us.get("note") or "")[:400]},
                  "icp_fit": icp, "positioning_fit": pos, "rule": "v201"}
        if a.get("brand_she_is_not"):
            checks["brand_she_is_not_note"] = "sent but not checked (v201: no She is NOT check on source Reels)"
    ec_id, rv_id, test_id = a.get("ec_id"), a.get("rv_id"), a.get("test_id")
    prepub = None
    if kind in ("observation", "ec_source") and isinstance(a.get("us_rubric"), dict):
        # v244 (task_v244, COS 2026-10-29): the Analyst's pre-publish US-fit score of OUR produced Reel (same source rubric,
        # (language + cultural_specificity + non_primitive_hook) / 75 x 100). Before v244 an observation save dropped
        # us_rubric, so the post gate never saw it. reel_post._post_gate reads the newest one per RV.
        import source_video_fit as SVF
        us = a["us_rubric"]
        score, parts = SVF.us_score(us.get("breakdown"))
        basis = "rubric breakdown"
        if score is None and isinstance(us.get("score"), (int, float)):
            score, basis = int(us["score"]), "analyst score (no full breakdown)"
        if score is not None:
            prepub = {"score": int(score), "parts": parts, "analyst_total": us.get("score"),
                      "breakdown": {str(k): int(v) for k, v in (us.get("breakdown") or {}).items()},
                      "basis": basis,
                      "note": str(us.get("note") or "")[:400], "request_id": request_id, "at": _now(), "rule": "v244"}
    url = f"https://www.instagram.com/reel/{code}/"
    context = lineage_for(url) if kind == "observation" else {}
    ec_id, rv_id = ec_id or context.get("ec_id"), rv_id or context.get("rv_id")
    plan = plan_for(ec_id, rv_id) if kind == "observation" else {}
    digest = None
    try:
        p = find_media(code)
        digest = _sha(p) if p else None
    except Exception:
        pass
    # v199 addendum 3 (COS 2026-10-27 02:01 ICT): "video" only with frames + transcript attached. The Analyst's own
    # (frames [{at, seen}], transcript [{start, end, text}] or transcription_status no_speech) or else the server's
    # v199 watch of the same Reel (core/source_video_fit: dense frames + faster-whisper). Without both the read is
    # saved as "unverified" and can never reject (or pass) a queue item.
    frames = [{"at": str(f.get("at") or "")[:20], "seen": str(f.get("seen") or "")[:300]}
              for f in (a.get("frames") or []) if isinstance(f, dict) and f.get("seen")][:40]
    transcript = [{"start": t.get("start"), "end": t.get("end"), "text": str(t.get("text") or "")[:300]}
                  for t in (a.get("transcript") or []) if isinstance(t, dict) and str(t.get("text") or "").strip()][:80]
    tstatus = "completed" if transcript else ("no_speech" if a.get("transcription_status") == "no_speech" else None)
    basis = "video: frames+transcript (analyst)"
    if not (frames and tstatus):
        # v201: no server-side watch any more (that was a Codex/Claude read); the Analyst attaches what it watched
        if kind == "source_filter":
            raise ValueError("v201: a source_filter read needs your frames [{at, seen}] and transcript [{start, end, text}]"
                             " (or transcription_status no_speech) from watching the Reel")
        frames, transcript, tstatus = [], [], None
        basis = "unverified: no frames/transcript attached (not counted by the filter queue)"
    if checks is not None:
        checks["counts"] = basis.startswith("video")
    if kind == "source_filter":   # facts-1113: a no-fit read must name the Reel's own structure
        need_pattern(checks, a)
    rid = f"GRA-{code}"
    record = {
        "id": rid, "schema_version": SCHEMA, "prompt_version": "grok-analyst.v1", "model": "grok-analyst (video)",
        "evidence_basis": basis, "reader_errors": [], "usage": None, "cost_usd": 0.0,
        "stage": "published" if kind == "observation" else "source", "analysis_kind": kind, "media_sha256": digest,
        "reel_url": url, "posts": [code], "context": {**context, "test_id": test_id or context.get("test_id"), "ec_id": ec_id, "rv_id": rv_id},
        "duration_seconds": a.get("duration_seconds"), "audio_present": None, "frames": frames, "transcript": transcript,
        "transcription_status": tstatus or "missing", "plan_linked": bool(plan.get("dna")),
        "declared_changes": plan.get("declared_changes") or [], "adaptation_mode": plan.get("adaptation_mode"),
        "source_reel": (plan.get("source") or {}).get("content_id"),
        **body, "flags": flags_for(body["comparison"], plan) if kind == "observation" else [],
        "filter_checks": checks, "usable": False,
        **({"prepub_us_fit": prepub} if prepub else {}),
        "review": {"status": "ai_draft", "by": None, "at": None, "corrections": {}},
        "analyzed_at": _now(), "analyzed_by": {"bot": "analyst", "request_id": request_id, "by": by},
    }
    with _locked():
        data = _read()
        prev = data["records"].get(rid)
        if prev:
            record["history"] = (prev.get("history") or [])[-4:] + [{"at": prev.get("analyzed_at"), "model": prev.get("model")}]
            if not prepub and prev.get("prepub_us_fit"):   # v244: a re-save without us_rubric keeps the last score
                record["prepub_us_fit"] = prev["prepub_us_fit"]
        data["records"][rid] = record
        data["by_post"][code] = rid
        _write(data)
    if kind == "source_filter" and checks and checks.get("counts"):
        import source_video_fit as SVF
        qc = next((str(i.get("cluster")) for i in (_json(ROOT / "state" / "source_filter_queue.json", {}).get("items") or [])
                   if str(i.get("content_id") or "").split(":")[-1] == code), None)
        clean = lambda xs, keys, n: [{k: str(x.get(k) or "")[:300] for k in keys} for x in (xs or []) if isinstance(x, dict)][:n]
        SVF.record_analyst(code, fits=checks["cluster_fit"], us=checks["us_rubric"], icp=checks["icp_fit"],
                           positioning=checks["positioning_fit"], analysis_id=rid, what_happened=body.get("what_happened"),
                           actions=clean(a.get("actions"), ("at", "who", "does"), 16),
                           on_screen_text=clean(a.get("on_screen_text"), ("at", "text"), 10),
                           reasons=clean(a.get("cluster_reasons"), ("cluster", "kind", "at", "quote", "why"), 16),
                           transcript=transcript, frames=len(frames), transcription_status=tstatus,
                           new_pattern=a.get("new_pattern") if isinstance(a.get("new_pattern"), dict) else None,
                           queue_cluster=qc, duration=a.get("duration_seconds"),
                           dna={k: str(hs[k].get("value"))[:600] for k in DNA if isinstance(hs.get(k), dict) and hs[k].get("value")})
    return record


def _analyst_card(title: str, details: str, request_id: str, test_id: str | None = None) -> str:
    """An Analyst work card (owner analyst) on the Weekly work board."""
    import work_planning as WP
    patch = {"kind": "custom", "owner": "analyst", "title": title[:200], "details": details[:2000],
             "links": {"test_id": test_id} if test_id and str(test_id).startswith("camp_") else {}}
    rid = re.sub(r"[^A-Za-z0-9_.:-]", "-", request_id)[:120]
    for attempt in range(3):
        try:
            rev = WP.view(include_all=True)["revision"]
            r = WP.apply("create", patch=patch, expected_revision=rev, request_id=rid,
                         reason="v186: Analyst video read (Vincent 2026-10-26 rule 2: automatic, no per-read approval)")
            return r["task"]["id"]
        except WP.WorkPlanningError as exc:
            code = getattr(exc, "code", "")
            if code == "revision_conflict" and attempt < 2:
                continue
            if code == "request_conflict":
                return "already on the board"
            if patch["links"] and "Unknown" in str(exc):
                patch["links"] = {}
                continue
            raise
    raise ValueError("could not save the Analyst card")


def _fetch_ours(item: dict) -> None:
    code = shortcode(item["reel_url"])
    dest = MEDIA / f"{code}.mp4"
    if dest.is_file():
        return
    try:
        if not item.get("media_url"):
            raise ValueError("no stored media link")
        _download(item["media_url"], dest)
    except Exception:
        url = fresh_media_url(item.get("post_id"))
        if not url:
            raise
        _download(url, dest)


def _grok_request(r: dict, log=print) -> tuple[str, dict]:
    """backend grok: put the videos where marketing_reel_media_link finds them, then hand the read to the Analyst."""
    lines, failed = [], []
    if r.get("kind") == "ec":
        targets, stage = _ec_targets(r["ec_id"], r["test_id"])
        rows = (_test(r["test_id"]).get("qualification_read") or {}).get("rows") or []
        for t in targets:
            try:
                if t["kind"] == "ours":
                    row = next((x for x in rows if shortcode(x.get("reel_url")) == t["code"]), {})
                    _fetch_ours({"reel_url": t["url"], "media_url": row.get("media_url"), "post_id": row.get("post_id")})
                    lines.append(f"- ig:{t['code']} (our Reel, RV {t.get('rv') or '?'}): kind observation, test_id {r['test_id']},"
                                 f" ec_id {r['ec_id']}, rv_id {t.get('rv') or '?'}")
                else:
                    lines.append(f"- ig:{shortcode(t['url'])} (competitor source of {r['ec_id']}): kind ec_source, ec_id {r['ec_id']}")
            except Exception as exc:
                failed.append(f"{t['kind']}: {str(exc)[:160]}")
        title = f"Analyze Reel: EC {r['ec_id']} ({r['test_id']})"
    else:
        test = _test(r["test_id"])
        todo, done, unmapped = _todo(test)
        for item in todo:
            code = shortcode(item["reel_url"])
            try:
                _fetch_ours(item)
                lines.append(f"- ig:{code}: kind observation, test_id {r['test_id']}, ec_id {item.get('ec_id')}, rv_id {item.get('rv_id')}")
            except Exception as exc:
                failed.append(f"{code}: {str(exc)[:160]}")
        if unmapped:
            failed.append(f"Reels {unmapped} have no EC id yet (match them to an ad angle first)")
        title = f"Analyze Reel: {r['test_id']} ({len(lines)} Reel{'s' if len(lines) != 1 else ''}, one per EC)"
    if not lines:
        return "failed", {"error": "; ".join(failed)[:300] or "nothing to read"}
    details = ("Watch each Reel (marketing_reel_media_link content_id, then download the 15-minute link) and save your read with"
               " marketing_reel_analysis_save (request_id grok-analyst-..., the fields below). Hook with timestamp, S/T/A/Q,"
               " payoff, pacing, captions, music, CTA, loop seam; compare vs_plan / vs_source. Draft only.\n"
               + "\n".join(lines) + (("\nNot ready: " + "; ".join(failed)) if failed else ""))
    card = _analyst_card(title, details, f"v186-read-{r['id']}", r.get("test_id"))
    log(f"{r['id']}: Analyst card {card}")
    return "handed_to_analyst", {"card": card, "reels": len(lines), "not_ready": failed[:5], "cost_usd": 0.0}


def compact(rec: dict) -> dict:
    """What Dot reads back: the observed fields, tags, comparison and flags (frames/transcript trimmed)."""
    keep = ("id", "posts", "reel_url", "context", "stage", "model", "evidence_basis", "duration_seconds", "what_happened",
            "observed", "tags", "comparison", "flags", "uncertainties", "plan_linked", "declared_changes",
            "adaptation_mode", "source_reel", "review", "analyzed_at", "cost_usd")
    out = {k: rec.get(k) for k in keep}
    out["transcript"] = " ".join(s.get("text", "") for s in rec.get("transcript") or [])[:1200]
    out["frame_count"] = len(rec.get("frames") or [])
    return out


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="reel_observation")
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("estimate"); e.add_argument("test_id"); e.add_argument("--force", action="store_true")
    t = sub.add_parser("test"); t.add_argument("test_id"); t.add_argument("--limit", type=int, default=12)
    t.add_argument("--force", action="store_true")
    f = sub.add_parser("file"); f.add_argument("path"); f.add_argument("--ec"); f.add_argument("--rv"); f.add_argument("--url")
    s = sub.add_parser("show"); s.add_argument("post")
    sub.add_parser("run-requests")
    a = ap.parse_args(argv)
    if a.cmd == "estimate":
        print(json.dumps(estimate_test(a.test_id, force=a.force), indent=1))
    elif a.cmd == "test":
        print(json.dumps(analyze_test(a.test_id, limit=a.limit, force=a.force), ensure_ascii=False, indent=1))
    elif a.cmd == "file":
        rec = analyze(a.path, reel_url=a.url, ec_id=a.ec, rv_id=a.rv, stage="finished_before_posting" if not a.url else "published")
        print(json.dumps({k: rec[k] for k in ("id", "flags", "what_happened")}, ensure_ascii=False, indent=1))
        return 2 if rec.get("flags") else 0
    elif a.cmd == "run-requests":
        print(json.dumps(run_requests(), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(get(a.post), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
