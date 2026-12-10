"""v213 (task_v213, Vincent 2026-10-28 01:xx-02:28 ICT): USR first-frame audit + ref pic, the USR frame vault, low-USR
Reel remakes and the weekly USR lessons. Production stays a 100% direct copy: motion, script, timing and the source
choice come from the source Reel; this module only changes FIRST-FRAME / ref-pic details (outfit, background, US cues).

Vincent (exact): "Production stays direct copy" / "Hmm should we still apply the USR stuff cause at the end of the day we
need to print USr" / "Or we still keep the USR firstframe we make or any new ref pics for the USR stuff" / "if it get low
usr we remake the reel with a good USR pacakges" / "with Kling 4.0 we can add subtle details like US flag in the
backgroujnd , us streets ... whenever we make reels it need to audit the current USR pacakages agains our USR lessons and
see what we can add / replace" / "we can make all those details as an gpt image 2.5 or nano banana 2.1 ... make a ref pic
so Kling 4.0 omni can references it" / "we still have to learn from the market like the 61% US stuff overtime".

Flow per Reel (EC), a required Producer step before Kling once `enabled` (marketing_usr_frame_config, owner words):
  1. audit  - marketing_usr_frame_audit(start): the source first frame (or the Producer's swapped first frame) + the EC's
              USR package are compared with the vault (best measured frames, winners first) and the current lessons
              (state/usr_lessons.json) -> ADD / REPLACE / KEEP per family (outfit, background, us_cue) with reasons.
              (v213 C2 add-only was dropped in v215: see below.)
              Discovery: every 5th audit per account tests untested lesson elements; the rest use the best vault package.
  2. ref pic - the host runner (usr-frame.path/.service, root, has network) edits the frame with the image adapter
              (generate_edit(source_frame, instructions, face_ref)): WaveSpeed Nano Banana 2.1 -> GPT Image 2.5 Sunburst
              (WAVESPEED_API_KEY, the key the server already has); OpenAI / Google direct providers need OPENAI_API_KEY /
              GEMINI_API_KEY; `mock` for tests. No provider -> skip + flag usr_frame_skipped (Production never waits).
  3. gate   - the Grok Analyst scores the ref pic with the existing US-culture rubric (skill us-culture-rubric, the
              still-frame axes: cultural specificity 25 + Western amateur aesthetic 15 + persona 10, rescaled to 0-100
              like v201's /75 rescale) via marketing_usr_frame_score_save. >= 70 pass; < 70 redo with the Analyst's
              feedback (max 2 redos); after 2 redos the best-scoring frame goes on, flagged usr_frame_flagged. No score
              within score_wait_min -> the best/latest frame goes on, flagged (volume never waits).
  4. vault  - every source frame / ref pic is a vault entry in state/usr_library.json["frame_vault"] (USR library),
              image under /var/lib/reel-sources/usr-vault (the Producer's read root, so bridge_grok_kling_upload takes it).
              48h US% reads (usr_evidence readings / Test read rows of the same EC, Reels published after the frame)
              attach to the chosen frame; >= 50% US = winner (like De2nBsFDReD 61%).
  5. remake - a 48h read under the guide's USR line (iterative_ofm RULES usr 30.0; docs/testing-flow.md:110 USR repair)
              queues a remake of that Reel with the best vault frame/package (queue only: no Kling spend from here).
  6. lessons - weekly (Analyst Routine C, Mondays; server backstop timer): rank details by USR lift from our 48h reads +
              US-heavy market Reels the Analyst flags; keep top performers, retire weak ones (history kept), min sample 3.

v215 (task_v215, Vincent 2026-10-28 07:59 ICT, exact: "Yes, build it: one edit, keep original if 75+, vault 4/5, discovery
1/5, drop C2 add-only"). Replaces steps 1-2 above:
  0. source score - the host runner extracts the SOURCE Reel's own first frame (attempt 0, kept in the vault); the Grok
              Analyst scores it (outfit + background, same still-frame US-fit rubric) via marketing_usr_frame_score_save
              (attempt=0). >= 70 -> KEEP mode: the source outfit and background stay, only small US cues are ADDED.
              < 70 -> VAULT mode on about 4 of every 5 Reels per account (outfit/background of the best vault winner by real
              48h US%) or DISCOVERY mode on about 1 of every 5 (config discovery_every, default 5: an outfit/background idea
              not yet in the vault, so the vault keeps learning). No source score within score_wait_min -> KEEP, flagged
              usr_source_unscored. C2 add-only is gone; motion, script, timing and source choice still never change.
  1. ONE edit - the ref pic is made from the source first frame + Scarlett's identity ref (OWNER_OVERRIDES point 14 order:
              image 1 = identity photo, image 2 = source frame): face swap AND the chosen changes in a single image edit,
              neutral face, source pose/crop/lighting. frame_path is optional: a Producer frame that already has her
              swapped in (job folder, incl. the bridge work dir) is edited alone, as in v213.
  The 70 gate, up to 2 redos then flagged, the vault + 48h reads, 50% winner, 30% remake and weekly lessons are unchanged.

v246 (task_v246, Vincent 2026-10-29 18:54 ICT "Nah score above 70 is cool"): the bar of this audit is 70 (was 75) for the
  source frame (attempt 0, KEEP_ORIGINAL_MIN) and the edited / swapped frame (attempt >= 1, US_FIT_MIN). A score that lands after
  the 30-min timeout is no longer dropped (EC03's 80 on Oct 29): when the timeout flagged the audit, a late score >= 70 for the
  frame that went on (chosen_attempt), with every must-keep object present, turns it into a pass (flag usr_frame_late_pass);
  a late source score >= 70 clears usr_source_unscored on a kept look. reconcile_late() re-applies recorded late scores.
2026-11-07 (Vincent "Yes, fix all", rule R-FRAME-BAR "frame score 75+ and US fit 75+ before any paid render"): the bar is 75
  again (US_FIT_MIN, KEEP_ORIGINAL_MIN; the 70s in the older notes here read as 75), and a ref pic still unscored after
  score_wait_min is BLOCKED: the audit stays awaiting_score (no Higgsfield video row, the Analyst card stays open), flag
  usr_frame_unscored_blocked, never released to the paid render (it was released 3 of 5 times on Nov 7, 8 times since Nov 1).
  A score that lands later resolves it as usual (75+ pass; under 75 redo). The source-frame timeout (attempt 0) still keeps the
  source look: the edited frame is scored and gated before any render.
v220 (task_v220, Vincent 2026-10-28 19:44-20:06 ICT; words in core/reel_factory.py OWNER_V220): source frame < 70 ->
  mode "swap" (config swap_first_frame, default on): no server edit; core/reel_factory.py preps a Higgsfield IMAGE job for the
  Grok Producer (Nano Banana 2.1; GPT Image 2.5 only when swap_image_model picks it) - Scarlett standing in a new outfit + new
  background from the look library (untested first), refs identity + outfit + background (+ key-object crops from the Reel
  brief), prompt from the brief (keep MUST KEEP, change only CAN CHANGE). Status awaiting_image_generation until
  bridge_higgsfield_attach(step=first_frame); the Analyst scores it (70 + must-keep objects present). One retry per pick,
  then the next library pick (swap_max_picks, default 3); then the best frame goes on flagged. >= 70 keep is unchanged.

v229 (task_v229, Vincent 2026-10-29 06:52 ICT 'Yes put the plan in, and launch the Higgsfield-first with WaveSpeed fallback build'; earlier 'does the nano banana 2.1 / gpt image 2.5 call higgsfield or wavespeed, wavespeed should be fall back now'):
  every image edit follows config provider_order (default higgsfield, then wavespeed). higgsfield = the Grok Producer makes
  the edit on its user-Higgsfield connector from the bridge_higgsfield_jobs step=first_frame row (swap AND keep / vault /
  discovery; the server never calls Higgsfield); wavespeed = the server's WAVESPEED_API_KEY (provider, then
  fallback_provider). A Higgsfield failure (auth, low credits, error, timeout = no image within higgsfield_wait_min while
  the job is live) gets ONE WaveSpeed try of the same edit (a swap sends the same refs + prompt), recorded on the audit
  (higgsfield_failures, flag usr_frame_higgsfield_fallback, attempt fallback_from); then the normal failed-try accounting.
  nsfw (a content flag) never falls back.

Run: python -m core.usr_frame run | status | lessons [--dry] [--backstop] | selftest
"""
from __future__ import annotations

try:   # [models-1111 part 9] the first model's name comes from the model record, not from this file
    try:   # [coder-1112] as core.X (python -m core.X) the bare name is not on sys.path yet
        from . import models as _M0
    except ImportError:
        import models as _M0
    _N1 = str(_M0.SEED["M1"]["name"])
except Exception:  # noqa: BLE001
    _N1 = "the model"
_N1U = _N1.upper()

import base64
import copy
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
STORE = STATE / "usr_frame.json"
KICK = STATE / "usr_frame_kick.json"
SOURCE_READS = STATE / "source_video_fit.json"   # R-SWAP: the Analyst's read of the source Reel
CAMPAIGNS = STATE / "campaigns.json"              # R-FIX-SIZE: what a USR repair changes
LESSONS = STATE / "usr_lessons.json"
LOCK = STATE / ".usr_frame.lock"
LESSONS_LOCK = STATE / ".usr_lessons.lock"
VAULT_DIR = Path(os.environ.get("USR_VAULT_DIR") or "/var/lib/reel-sources/usr-vault")
GATE_FILE = VAULT_DIR / "gate.json"
SCHEMA, VAULT_SCHEMA, LESSONS_SCHEMA = "usr-frame.v1", "usr-frame-vault.v1", "usr-lessons.v1"

# Rule values (task_v213; not owner-editable through the config tool - a change is a release):
US_FIT_MIN = 75            # R-FRAME-BAR 75+ (rules of record; Vincent 2026-11-07 "Yes, fix all"). v246 had 70 ('Nah score above 70 is cool')
MAX_REDOS = 2              # 1 attempt + 2 redos = max_attempts 3
WINNER_US_PCT = 50.0       # Vincent: 50%+ US at 48h = winner (De2nBsFDReD 61%)
READ_AGE_H = 48            # reel_schedule READ_AGE_HOURS (Tests); a 48h read
LESSONS_MIN_SAMPLE = 3     # a detail is never ranked/retired on 1-2 Reels
LESSONS_RETIRE_LIFT = -5.0  # points of US% under the average of all measured Reels
LESSONS_TOP_K = 5          # kept per family
DISCOVERY_EVERY = 5        # Vincent: ~1 in 5 Reels test new packages (default of config discovery_every since v215)
KEEP_ORIGINAL_MIN = 75     # R-FRAME-BAR 75 (2026-11-07; v215 "keep original if 75+", v246 had 70): source first frame >= 75 -> keep its look
OWNER_V246 = 'Vincent 2026-10-29 18:54 ICT: "Nah score above 70 is cool" (task_v246 item 3: the source-frame / first-frame audit bar is 70 everywhere)'
LATE_FLAG_PREFIX = "no Analyst score within"   # v246 item 5: a flag the 30-min timeout set (not a real low score)
MODES = ("keep", "vault", "discovery", "swap")
FAMILIES = ("outfit", "background", "us_cue")
STATUSES = ("pass", "flagged", "skipped")          # gate resolved: the Producer may go to Kling
OWNER_V215 = ('"Yes, build it: one edit, keep original if 75+, vault 4/5, discovery 1/5, drop C2 add-only"'
              " (Vincent, Oct 28 2026 07:59 ICT / Oct 27 7:59 PM CDT)")
STILL_AXES = {"cultural_specificity": 25, "western_aesthetic": 15, "persona": 10}   # us-culture-rubric axes 2, 4, 5
_AX_ALIAS = {"cultural_specificity": "cultural_specificity", "cultural": "cultural_specificity", "culture": "cultural_specificity",
             "specificity": "cultural_specificity", "western_aesthetic": "western_aesthetic", "aesthetic": "western_aesthetic",
             "western_amateur_aesthetic": "western_aesthetic", "persona": "persona", "persona_congruence": "persona"}

DEFAULTS = {
    "enabled": False,                       # off until COS turns it on with Vincent's words (marketing_usr_frame_config)
    "provider": "wavespeed_nano_banana",    # owner rule 2026-10-21: Nano Banana 2.1 default first-frame model
    "fallback_provider": "wavespeed_gpt_image",   # GPT Image 2.5 Sunburst = backup
    "face_ref": "/var/lib/story-images/refs/face_close.jpg",
    "send_face_ref": True,                  # [Coder 2026-11-03] skill "Reel face swap + wan 3.0 render": face close-up + identity ALWAYS sent
    "send_face_ref_old": False,                 # v213 real test: with the identity photo as image 2, Nano Banana edited the PHOTO
                                            # (same as the 2026-10-21 body-match finding) -> a swapped frame is edited ALONE
    # v215 one edit: identity photo FIRST, source frame second (OWNER_OVERRIDES point 14 swap order; job-20261028-usraudit-ec01d
    # scored 78 this way, about $0.06)
    "identity_ref": "/var/lib/story-images/refs/identity.jpg",
    "score_wait_min": 30,
    "discovery_every": DISCOVERY_EVERY,
    "max_cues": 3,                          # Vincent 2026-11-09: "choose 2-3 cues"
    "analyst_cards": True,
    "swap_first_frame": True,               # v220: source < 70 -> Higgsfield swap first frame (False = the v215 vault/discovery edit)
    "swap_image_model": "nano_banana_2_1",  # v220: nano_banana_2_1 (default) | gpt_image_2_5 (backup, only when picked here)
    "swap_max_picks": 3,                    # v220: look-library picks per Reel (2 tries each) before the best frame goes on flagged
    # v229 (Vincent 2026-10-29 06:52 ICT "launch the Higgsfield-first with WaveSpeed fallback build"): image edits run in this
    # order. higgsfield = the Producer's user-Higgsfield connector (step=first_frame row); wavespeed = the server key.
    "provider_order": ["higgsfield"],       # [Coder 2026-11-03] generation is Higgsfield only (WaveSpeed retired for generation)
    "skill_flow": True,                     # [Coder 2026-11-03] owner-approved skill: Producer-picked frame -> swap -> body match -> owner OK -> video
    "bands_live": False,                    # USR rework bands: keep the scene + cues; background swap only under 50, static, not a story; 3 frames, then skip the source. Nobody is asked.
    "always_outfit": True,                  # outfit-1123 (Vincent Nov 23 "Swap starts now"): every kept frame wears a persona-wardrobe outfit (image 4); cues stay
    "body_match": True,                     # [seedream-200-1208 / pipefix-1209] Seedream 5.0 Pro calibrated ~200%-300% natural-gravity parity matching body_front.png (explicit BODY NONE skip on oversized hoodies / strapped plot_costume)
    "final_check": True,                    # USR rework (Vincent 2026-11-09 "Yes, start"): the frame that goes to the video is the frame that gets checked
    "face_check": True,
    "face_max_distance": 0.40,              # GUESS from Nov 9 frames (hers 0.21-0.37, most source women 0.43+): catches a different person, not subtle drift
    "look_library": False,                  # [Coder 2026-11-03] library outfit/background swap only for variants Vincent asks for
    "higgsfield_wait_min": 30,              # v229: no Higgsfield image this long after the row is ready -> one WaveSpeed try
}
CONFIG_KEYS = {"enabled", "provider", "fallback_provider", "face_ref", "identity_ref", "score_wait_min", "analyst_cards", "discovery_every",
               "swap_first_frame", "swap_image_model", "swap_max_picks", "provider_order", "higgsfield_wait_min", "skill_flow", "look_library",
               "final_check", "face_check", "face_max_distance", "bands_live", "body_match", "always_outfit"}
SWAP_MODELS = ("nano_banana_2_1", "gpt_image_2_5")
SWAP_TRIES = 2                              # v220 speed rule: one retry per frame scoring < 70, then the next library pick
ORDER_NAMES = ("higgsfield", "wavespeed")    # v229 provider_order values
HF_TO_WAVESPEED = {"nano_banana_2_1": "wavespeed_nano_banana", "gpt_image_2_5": "wavespeed_gpt_image"}
HF_FALLBACK_KINDS = ("auth", "low_credits", "other", "error", "timeout")   # v229: one WaveSpeed try; nsfw never
OWNER_V229 = ('Vincent 2026-10-29 06:52 ICT "Yes put the plan in, and launch the Higgsfield-first with WaveSpeed fallback build"; earlier "does the nano banana 2.1 / gpt image 2.5 call higgsfield or wavespeed, wavespeed should be fall back now"')

PROVIDER_MODELS = {"wavespeed_nano_banana": "google/nano-banana-2.1/edit",
                   "wavespeed_gpt_image": "openai/gpt-image-2.5-sunburst/edit",
                   "openai_gpt_image": "gpt-image-2.5",                  # OPENAI_API_KEY (POST /v1/images/edits)
                   "google_nano_banana": "gemini-3.1-flash-image",       # GEMINI_API_KEY (generateContent); model id to confirm
                   "mock": "mock"}
PROVIDER_COST = {"wavespeed_nano_banana": 0.04, "wavespeed_gpt_image": 0.07, "openai_gpt_image": 0.07,
                 "google_nano_banana": 0.04, "mock": 0.0}
PROVIDER_ENV = {"wavespeed_nano_banana": "WAVESPEED_API_KEY", "wavespeed_gpt_image": "WAVESPEED_API_KEY",
                "openai_gpt_image": "OPENAI_API_KEY", "google_nano_banana": "GEMINI_API_KEY", "mock": None}

# Subtle US cues Vincent named (flag, US streets, storefronts, plates) + the cues on the camp_0015 cards; candidates until measured.
SEED_CUES = [
    ("us_flag", "small American flag in the background (porch, pole or window), subtle, not patriotic kitsch"),
    ("us_street_signs", "green US street-name sign / US-style stop sign in the background"),
    ("us_storefronts", "American storefronts or chain signage in the background (e.g. Target, CVS, Starbucks), slightly out of focus"),
    ("us_plates", "a parked car with a US license plate (e.g. California / Texas / Florida plate), not readable up close"),
    ("us_residential_block", "American residential block: detached houses, lawns, sidewalks, mature trees"),
    ("us_street_lamps", "American street lamps and power lines along the street"),
    ("us_pickup_truck", "an American pickup truck parked on the street or driveway"),
]
_IMG = (".jpg", ".jpeg", ".png", ".webp")
FRAME_ROOTS = ("/home/reels/Documents/Reel-Production-Claude/jobs", "/home/reels/Documents/dot-claude-bridge",
               "/var/lib/reel-sources", "/var/lib/story-images",
               "/home/reels/.dot-bridge/work",   # v215: the bridge job folder (<job>/output|work|input)
               ) + tuple(x for x in os.environ.get("USR_FRAME_ROOTS_EXTRA", "").split(":") if x)


class Refused(ValueError):
    pass


# ---------------------------------------------------------------- time + io
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ict(ts: str | None = None) -> str:
    from zoneinfo import ZoneInfo
    d = _parse(ts) if ts else datetime.now(timezone.utc)
    return d.astimezone(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d %H:%M ICT")


def _parse(ts) -> datetime:
    s = str(ts or "").replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return datetime(1970, 1, 1, tzinfo=timezone.utc)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _read(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _keep_access(target: Path, temp: str) -> None:
    ref = target if target.exists() else STATE / "usr_library.json"
    try:
        st = os.stat(ref)
        os.chmod(temp, stat.S_IMODE(st.st_mode))
        if os.geteuid() == 0:
            os.chown(temp, st.st_uid, st.st_gid)
    except OSError:
        return
    try:
        os.setxattr(temp, "system.posix_acl_access", os.getxattr(ref, "system.posix_acl_access"))
    except (OSError, AttributeError):
        pass


def _dump(path: Path, data) -> None:
    # temp ".<stem>-XXXX.tmp" so the write worker's usr_frame grant accepts it (v203 rule)
    fd, name = tempfile.mkstemp(prefix="." + path.stem + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as h:
            json.dump(data, h, ensure_ascii=False, indent=1)
            h.flush()
            os.fsync(h.fileno())
        _keep_access(path, name)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


@contextmanager
def _flock(path: Path):
    with path.open("a+b") as h:
        fcntl.flock(h.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(h.fileno(), fcntl.LOCK_UN)


@contextmanager
def _nolock():
    yield


def _empty() -> dict:
    return {"schema": SCHEMA, "config": {}, "config_history": [], "audits": {}, "remakes": {}, "counters": {},
            "analyst_card": {"open": None, "history": []}, "log": []}


def load() -> dict:
    d = _read(STORE, _empty())
    for k, v in _empty().items():
        d.setdefault(k, copy.deepcopy(v))
    return d


def _save(d: dict) -> None:
    d["updated_at"] = _now()
    d["log"] = d.get("log", [])[-400:]
    _dump(STORE, d)


def kick(reason: str) -> None:
    """Wake the host runner (usr-frame.path watches this file)."""
    _dump(KICK, {"at": _now(), "reason": str(reason)[:200], "nonce": secrets.token_hex(4)})


def config(d: dict | None = None) -> dict:
    d = d if d is not None else load()
    c = {**DEFAULTS, **{k: v for k, v in (d.get("config") or {}).items() if k in DEFAULTS}}
    c.update({"us_fit_min": US_FIT_MIN, "max_redos": MAX_REDOS, "winner_us_pct": WINNER_US_PCT, "low_usr_pct": low_usr_threshold()[0],
              "lessons_min_sample": LESSONS_MIN_SAMPLE, "keep_original_min": KEEP_ORIGINAL_MIN, "one_edit": True,
              "modes": "source >= %d keep; else vault, discovery every %sth Reel per account" % (KEEP_ORIGINAL_MIN, c["discovery_every"])})
    return c


def low_usr_threshold() -> tuple[float, str]:
    """The guide's existing USR line (a Test/Reel passes USR at >= 30% US): iterative_ofm RULES['stage_a']['usr']."""
    try:
        import iterative_ofm as IO
        v = float((IO.RULES.get("stage_a") or {}).get("usr"))
        return v, "core/iterative_ofm.py RULES['stage_a']['usr'] (Stage A/B/C2/Production USR line 30%; docs/testing-flow.md:110 USR repair: USR < 30%)"
    except Exception:
        return 30.0, "docs/testing-flow.md USR repair (USR < 30%) - iterative_ofm not importable here"


# ---------------------------------------------------------------- image adapter
class Provider:
    """generate_edit(source_frame, instructions, face_ref) -> image (the edited frame saved at out_path)."""
    name = "base"

    def __init__(self, name: str):
        self.name, self.model = name, PROVIDER_MODELS.get(name, name)

    def available(self) -> tuple[bool, str]:
        env = PROVIDER_ENV.get(self.name)
        if env and not _key(env):
            return False, f"{env} is not set (put it in /home/admin/reels-expert/.env as {env}=...)"
        return True, "ok"

    def generate_edit(self, source_frame: str, instructions: str, face_ref: str | None, out_path: Path, identity_ref: str | None = None) -> dict:
        raise NotImplementedError

    def generate_refs(self, images: list, instructions: str, out_path: Path) -> dict:
        """v229: one edit from an ordered image list (the swap refs: identity, outfit, background, key objects)."""
        raise RuntimeError(f"{self.name} has no multi-reference edit")


def _key(name: str) -> str:
    v = os.environ.get(name, "")
    if v:
        return v
    try:
        import config_loader as C
        return C.key(name) or ""
    except Exception:
        return ""


def _download(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "reels-expert-usr-frame/1"})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    if len(data) < 1000:
        raise RuntimeError("provider output too small")
    dest.write_bytes(data)


class MockProvider(Provider):
    """Tests: the frame itself with a small marker band (no network, no spend)."""

    def generate_edit(self, source_frame, instructions, face_ref, out_path, identity_ref=None):
        try:
            from PIL import Image, ImageDraw
            im = Image.open(source_frame).convert("RGB")
            dr = ImageDraw.Draw(im)
            dr.rectangle([0, 0, im.width, max(8, im.height // 40)], fill=(178, 34, 52))
            dr.text((4, 0), "MOCK " + hashlib.sha1(instructions.encode()).hexdigest()[:8], fill=(255, 255, 255))
            im.save(out_path)
        except Exception:
            shutil.copyfile(source_frame, out_path)
        return {"provider": self.name, "model": "mock", "cost_usd": 0.0}

    def generate_refs(self, images, instructions, out_path):
        return self.generate_edit(images[-1], instructions, None, out_path)


class WaveSpeedProvider(Provider):
    """Nano Banana 2.1 / GPT Image 2.5 Sunburst edit on WaveSpeed (gen_cli upload + run, the server's existing key)."""

    def generate_edit(self, source_frame, instructions, face_ref, out_path, identity_ref=None):
        images = ([identity_ref] if identity_ref else []) + [source_frame] + ([face_ref] if face_ref else [])
        return self.generate_refs(images, instructions, out_path)

    def generate_refs(self, images, instructions, out_path):
        import gen_cli as G
        urls = [G.ws_upload(str(p)) for p in images]
        if any(not u or str(u).startswith("DRYRUN") for u in urls):
            raise RuntimeError("WaveSpeed upload gave no usable URL")
        if self.name == "wavespeed_gpt_image":
            payload = G.image_edit_payload(self.model, instructions, urls, purpose="reel")
        else:
            # v215: aspect_ratio explicit (NANO_BANANA_GUIDE: empty follows the input, and image 1 is now the identity photo)
            payload = {"prompt": instructions, "images": urls, "resolution": "2k", "aspect_ratio": "9:16", "output_format": "png"}
        res = G.ws_run(self.model, payload, timeout=600)
        outs = res.get("outputs") or []
        if not outs:
            raise RuntimeError("WaveSpeed returned no image")
        _download(outs[0], out_path)
        return {"provider": self.name, "model": self.model, "cost_usd": PROVIDER_COST[self.name], "output_url": outs[0]}


class OpenAIProvider(Provider):
    """OpenAI Images edit (needs OPENAI_API_KEY; none on this server today)."""

    def generate_edit(self, source_frame, instructions, face_ref, out_path, identity_ref=None):
        boundary = "----usrframe" + secrets.token_hex(8)
        parts = []
        def field(n, v):
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{n}\"\r\n\r\n{v}\r\n".encode())
        def file(n, p):
            p = Path(p)
            ct = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
            parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{n}\"; filename=\"{p.name}\"\r\nContent-Type: {ct}\r\n\r\n".encode()
                         + p.read_bytes() + b"\r\n")
        field("model", self.model); field("prompt", instructions); field("size", "1024x1536")
        if identity_ref:
            file("image[]", identity_ref)
        file("image[]", source_frame)
        if face_ref:
            file("image[]", face_ref)
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        req = urllib.request.Request("https://api.openai.com/v1/images/edits", data=body, method="POST", headers={
            "Authorization": "Bearer " + _key("OPENAI_API_KEY"), "Content-Type": f"multipart/form-data; boundary={boundary}"})
        with urllib.request.urlopen(req, timeout=300) as r:
            out = json.loads(r.read())
        b64 = ((out.get("data") or [{}])[0]).get("b64_json")
        if not b64:
            raise RuntimeError("OpenAI returned no image")
        out_path.write_bytes(base64.b64decode(b64))
        return {"provider": self.name, "model": self.model, "cost_usd": PROVIDER_COST[self.name]}


class GoogleProvider(Provider):
    """Nano Banana on the Gemini API (GEMINI_API_KEY is set, but its prepaid credits ran out 2026-10-19)."""

    def generate_edit(self, source_frame, instructions, face_ref, out_path, identity_ref=None):
        # safetyfix-1203: enforce clients/gemini_route.py pause + $5/day spend cap before any Google AI Studio POST
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from clients import gemini_route as _GR
        _run = _GR.test_run()
        if _GR.paused() and not _run:
            raise Refused("Gemini paused by the owner (state/.gemini_paused): nothing was sent")
        if _run:
            _sp, _cap = _GR.test_spent(_run), _GR.test_cap()
            if _sp >= _cap:
                raise Refused(f"Gemini test run {_run!r} reached its cap ${_cap:.2f} (spent ${_sp:.4f}): nothing was sent")
        else:
            _sp, _cap = _GR.prod_spent_today(), _GR.prod_cap()
            if _sp >= _cap:
                raise Refused(f"Gemini daily cap ${_cap:.2f} reached (spent ${_sp:.4f} today, UTC): nothing was sent")
        def part(p):
            p = Path(p)
            return {"inline_data": {"mime_type": "image/png" if p.suffix.lower() == ".png" else "image/jpeg",
                                    "data": base64.b64encode(p.read_bytes()).decode()}}
        body = {"contents": [{"parts": ([part(identity_ref)] if identity_ref else []) + [part(source_frame)] + ([part(face_ref)] if face_ref else []) + [{"text": instructions}]}]}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                     headers={"x-goog-api-key": _key("GEMINI_API_KEY"), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                _status = getattr(r, "status", 200)
                out = json.loads(r.read())
        except Exception as exc:
            _row = {"model": self.model, "status": f"error: {type(exc).__name__}", "cost_usd": 0.0}
            (_GR._test_log({"run": _run, **_row}) if _run else _GR._spend_log(_row))
            raise
        _cost = PROVIDER_COST[self.name] if 200 <= int(_status or 200) < 300 else 0.0
        _row = {"model": self.model, "status": int(_status or 200), "cost_usd": _cost}
        (_GR._test_log({"run": _run, **_row}) if _run else _GR._spend_log(_row))
        for c in out.get("candidates") or []:
            for p in (c.get("content") or {}).get("parts") or []:
                data = (p.get("inline_data") or p.get("inlineData") or {}).get("data")
                if data:
                    out_path.write_bytes(base64.b64decode(data))
                    return {"provider": self.name, "model": self.model, "cost_usd": PROVIDER_COST[self.name]}
        raise RuntimeError("Gemini returned no image")


PROVIDERS = {"mock": MockProvider, "wavespeed_nano_banana": WaveSpeedProvider, "wavespeed_gpt_image": WaveSpeedProvider,
             "openai_gpt_image": OpenAIProvider, "google_nano_banana": GoogleProvider}


def provider(name: str) -> Provider:
    if name not in PROVIDERS:
        raise Refused(f"unknown provider {name!r}; one of {sorted(PROVIDERS)}")
    return PROVIDERS[name](name)


def providers_status() -> dict:
    out = {}
    for n in PROVIDERS:
        ok, why = provider(n).available()
        out[n] = {"available": ok, "model": PROVIDER_MODELS[n], "needs": PROVIDER_ENV[n], "note": why}
    out["google_nano_banana"]["note"] += "; Gemini prepaid credits ran out 2026-10-19 (not a default)"
    return out


# ---------------------------------------------------------------- inputs (EC card, package, source frame)
_CARDS_MEMO: dict = {}   # [load1202] the parsed EC cards, keyed on the file's (mtime_ns, size, inode); see _ec_cards()


def _ec_cards():
    """[load1202, 2026-12-02] The EC cards, parsed once per change of episode_cards.json and at most 30 s old.
    Why: _card() parsed the whole 11 MB file on every call and callers ask once per audit or card (higgsfield-step spent
    81% of its CPU here, about 1,000 CPU-s an hour, on a 6-core server at load 20+). The key is taken before the read, so
    a file replaced during the read is read again next time; a missing file is never kept. Callers get copies (_card)."""
    p = STATE / "episode_cards.json"
    try:
        st = os.stat(p)
        key = (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        key = None
    m = _CARDS_MEMO.get("cards")
    if key is not None and m is not None and m[0] == key and time.monotonic() - m[2] < 30:
        return m[1]
    cards = (_read(p, {}).get("cards") or {})
    if key is not None:
        _CARDS_MEMO["cards"] = (key, cards, time.monotonic())
    else:
        _CARDS_MEMO.pop("cards", None)
    return cards


def _card(ec_id: str) -> dict:
    cards = _ec_cards()   # [load1202] was: a full parse of episode_cards.json on every call
    c = cards.get(ec_id) if isinstance(cards, dict) else next((x for x in cards if isinstance(x, dict) and x.get("id") == ec_id), None)
    if not isinstance(c, dict):
        raise Refused(f"EC card not found: {ec_id}")
    return copy.deepcopy(c)


def _code(url: str) -> str | None:
    m = re.search(r"/(?:reel|reels|p)/([A-Za-z0-9_-]{5,40})", str(url or ""))
    return m.group(1) if m else (str(url)[3:] if str(url).startswith("ig:") else None)


def _source_cues(card: dict) -> list[str]:
    """The cues the Strategist wrote on the card ('US-fit first-frame: US night sidewalk, US street lamps, ...')."""
    text = " ".join(str(card.get(k) or "") for k in ("story", "brief_ref"))
    m = re.search(r"US-fit first-frame[^:]*:\s*([^.;()]+)", text)
    return [x.strip() for x in m.group(1).split(",") if x.strip()][:6] if m else []


def _package(card: dict) -> dict:
    """The EC's USR package version + its mapped outfit/background (usr_library mappings), or {} = the source's look."""
    pkg = card.get("usr_package") if isinstance(card.get("usr_package"), dict) else {}
    pid, ver = pkg.get("package_id") or pkg.get("id"), pkg.get("version")
    if not pid:
        return {}
    out = {"id": pid, "version": ver, "picks": {}}
    try:
        lib = (_read(STATE / "usr_library.json", {}).get("libraries") or {}).get(pid) or {}
        sel = ((lib.get("mappings") or {}).get(str(ver)) or {}).get(card.get("id")) or {}
        sel = sel.get("selections") if isinstance(sel.get("selections"), dict) else sel
        items = {i["id"]: i for f in (lib.get("families") or {}).values() for i in f.get("items") or [] if isinstance(i, dict) and i.get("id")}
        for fam in ("outfit", "background"):
            iid = sel.get(fam) if isinstance(sel.get(fam), str) else (sel.get(fam) or {}).get("item_id") if isinstance(sel.get(fam), dict) else None
            if iid and iid in items:
                out["picks"][fam] = {"item_id": iid, "label": items[iid].get("label"), "description": items[iid].get("description")}
    except Exception:
        pass
    return out


def _allowed_frame(p: str) -> Path:
    path = Path(str(p)).resolve()
    if path.suffix.lower() not in _IMG or not path.is_file():
        raise Refused("frame_path must be an existing .jpg/.png/.webp")
    if not any(str(path).startswith(r + os.sep) for r in FRAME_ROOTS):
        raise Refused("frame_path must be in the job folder or /var/lib/reel-sources")
    return path


def _frame_pick_here(p: str) -> bool:
    """[Coder 2026-11-09] False in the sandboxed MCP write worker (ProtectHome=tmpfs hides the job folder, ProtectSystem=strict makes the vault read-only):
    the host runner (usr-frame.service) then takes the pick."""
    try:
        return Path(str(p)).resolve().is_file() and VAULT_DIR.is_dir() and os.access(VAULT_DIR, os.W_OK)
    except OSError:
        return False


def _queue_frame_pick(au: dict, d: dict, frame_path: str, by: str) -> None:
    au["frame_pick_pending"] = {"path": str(frame_path), "at": _now(), "by": by}
    au.pop("frame_pick_error", None)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "frame_pick_queued", "frame_path": str(frame_path)[:300], "by": by})


# ---------------------------------------------------------------- raw-frame check ([Coder 2026-11-09] job-20261109-rawframe)
# R-FRAME-BAR: the Analyst's final check compares against attempt 0, so attempt 0 must be a raw frame of the source video.
RAW_FPS = 12            # TARGET: sample rate of the one ffmpeg scan (4 fps left raw picks 5-14 off on moving shots)
RAW_MAX_DIFF = 11.5     # mean abs grey difference (0-255) at 90x160 under which a pick counts as a raw frame (calibration in coder-changes.log)
RAW_SCAN_TIMEOUT = 45   # seconds, the one scan
RAW_SCAN_MAX_S = 31     # sources are 30 s or shorter (R-SOURCE-US)
_RAW_W, _RAW_H = 90, 160
_RAW_CACHE: dict = {}
RAW_REFUSAL = ("this is not a frame of the source video: send the raw frame cut from the source Reel "
               "(not a swapped, edited or re-generated image), or the time in seconds")


def _raw_grey(args: list) -> bytes:
    r = subprocess.run(["ffmpeg", "-loglevel", "error", *args, "-f", "rawvideo", "-"],
                       capture_output=True, timeout=RAW_SCAN_TIMEOUT, stdin=subprocess.DEVNULL)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("ffmpeg: " + (r.stderr or b"").decode("utf8", "replace")[:150])
    return r.stdout


def _raw_key(video, pick: str):
    try:
        st = Path(pick).stat()
        return (str(video), str(Path(pick).resolve()), st.st_size, int(st.st_mtime))
    except OSError:
        return None


RAW_MANIFEST = Path("/var/lib/reel-sources/manifest.json")


def _raw_videos(code) -> list:
    """[Coder 2026-12-01 rawsrc-1201] Every copy of the source on this server: the source-fetch copy first (the file the Producer
    is handed and cuts from), then RO.find_media (research cache). They can be different encodes of the same Reel (VP9 1080p vs
    h264 720p): judged only against the research copy, true raw frames read 15-17 off (DedGccehULh, DeaeJZ4h1jl, Nov 30)."""
    if not code:
        return []
    out = []
    try:
        import json as _j
        item = (_j.loads(RAW_MANIFEST.read_text(encoding="utf-8")).get("items") or {}).get("ig:" + code) or {}
        if item.get("path") and Path(item["path"]).is_file():
            out.append(Path(item["path"]))
    except (OSError, ValueError):
        pass
    import reel_observation as RO
    v = RO.find_media("ig:" + code)
    if v and all(str(v) != str(o) for o in out):
        out.append(Path(v))
    return out[:3]


def raw_match(code, pick: str) -> dict:
    """Find the time in the source video that the picked image matches: one ffmpeg scan per copy of the source (_raw_videos, max 3;
    the next copy only while the pick is not raw yet) at RAW_FPS, first RAW_SCAN_MAX_S seconds, RAW_SCAN_TIMEOUT cap each.
    Returns {status: raw|not_raw|no_video|error, t, diff, why}. raw/not_raw are cached per (videos, pick file, size, mtime) so a re-run does not scan twice."""
    key = None
    try:
        videos = _raw_videos(code)
        video = videos[0] if videos else None
        key = _raw_key("|".join(map(str, videos)) or None, pick)
        if key and key in _RAW_CACHE:
            return _RAW_CACHE[key]
        if not code:
            out = {"status": "no_video", "why": "the EC card has no source Reel URL"}
        else:
            if not video:
                out = {"status": "no_video", "why": f"the source Reel ig:{code} is not on the server"}
            else:
                import numpy as np
                n_px = _RAW_W * _RAW_H
                grey = f"scale={_RAW_W}:{_RAW_H}:flags=area,format=gray"
                t0 = time.time()
                pick_px = np.frombuffer(_raw_grey(["-i", str(pick), "-vf", grey]), np.uint8)[:n_px].astype(np.float32)
                if len(pick_px) < n_px:
                    raise RuntimeError("no pixels to compare")
                out = None
                for vid in videos:
                    raw = _raw_grey(["-t", str(RAW_SCAN_MAX_S), "-i", str(vid), "-vf", f"fps={RAW_FPS},{grey}"])
                    n = len(raw) // n_px
                    if n < 1:
                        continue
                    frames = np.frombuffer(raw[:n * n_px], np.uint8).reshape(n, n_px).astype(np.float32)
                    diffs = np.abs(frames - pick_px).mean(axis=1)
                    i = int(diffs.argmin())
                    best = float(diffs[i])
                    if out is None or best < out["diff"]:
                        out = {"status": "raw" if best <= RAW_MAX_DIFF else "not_raw", "t": round(i / RAW_FPS, 2), "diff": round(best, 1),
                               "frames": n, "secs": round(time.time() - t0, 1), "video": str(vid)}
                    if out["status"] == "raw":
                        break
                if out is None:
                    raise RuntimeError("no pixels to compare")
    except Exception as exc:  # noqa: BLE001
        out = {"status": "error", "why": str(exc)[:200]}
    if key and out["status"] in ("raw", "not_raw"):
        _RAW_CACHE[key] = out
    return out


def _raw_cached(code, pick: str) -> bool:
    try:
        videos = _raw_videos(code)
        return _raw_key("|".join(map(str, videos)) or None, pick) in _RAW_CACHE
    except Exception:  # noqa: BLE001
        return True   # a bad path or a lookup error fails properly right away


def _recut(video: str, t: float, dest: Path) -> Path:
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(dest)],
                       capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    if r.returncode != 0 or not dest.is_file() or dest.stat().st_size < 1000:
        raise RuntimeError("ffmpeg could not cut the frame: " + (r.stderr or "")[:150])
    return dest


def _take_frame_picks(log=print) -> int:
    """Host runner: start the picks the write worker queued. Under the lock, and the pending mark goes in the same save, so a pick runs once.
    A bad pick is not retried: the error shows on the audit until the Producer sends a new frame_path."""
    done = 0
    deadline = time.time() + 150   # [Coder 2026-11-09 rawframe] the scans (about 3-15 s each) run before the lock; what is not scanned in time stays pending
    for a in sorted([a for a in load()["audits"].values() if a.get("frame_pick_pending") and a.get("status") == "awaiting_frame_pick"],
                    key=lambda a: a["frame_pick_pending"].get("at") or "")[:20]:
        if time.time() > deadline:
            break
        try:
            raw_match((a.get("source") or {}).get("code"), str(_allowed_frame(a["frame_pick_pending"]["path"])))
        except Exception:  # noqa: BLE001
            pass   # a bad path fails properly inside the lock
    with _flock(LOCK):
        d = load()
        todo = [a for a in d["audits"].values() if a.get("frame_pick_pending")]
        for au in sorted(todo, key=lambda a: a["frame_pick_pending"].get("at") or "")[:20]:
            pick = au["frame_pick_pending"]
            if au.get("status") == "awaiting_frame_pick" and time.time() > deadline and not _raw_cached((au.get("source") or {}).get("code"), pick["path"]):
                continue   # not scanned yet: stays pending for the next run
            au.pop("frame_pick_pending")
            if au.get("status") != "awaiting_frame_pick":
                continue
            before = copy.deepcopy(au)
            try:
                _skill_begin(au, d, pick["path"])
                au.pop("frame_pick_error", None)
                done += 1
            except Exception as exc:  # noqa: BLE001
                au.clear()
                au.update(before)
                au["frame_pick_error"] = str(exc)[:300]
                d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "frame_pick_failed", "why": str(exc)[:300]})
                log(f"frame pick failed {au['audit_id']}: {exc}")
        if todo:
            _save(d)
    return done


def _extract_frame(code: str, dest: Path) -> Path:
    import reel_observation as RO
    video = RO.find_media("ig:" + code)
    if not video:
        raise Refused(f"the source Reel ig:{code} is not on the server")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "0.10", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(dest)],
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0 or not dest.is_file():
        raise RuntimeError("ffmpeg could not extract the first frame: " + (r.stderr or "")[:200])
    return dest


# ---------------------------------------------------------------- vault (usr_library.json["frame_vault"])
def _L():
    import usr_library as L
    return L


def vault_entries() -> dict:
    return ((_read(STATE / "usr_library.json", {}).get("frame_vault") or {}).get("entries") or {})


def _vault_update(fn) -> object:
    L = _L()
    with L._locked():
        data = L._read()
        v = data.setdefault("frame_vault", {"schema": VAULT_SCHEMA, "entries": {}, "history": []})
        v.setdefault("entries", {}); v.setdefault("history", [])
        out = fn(v)
        v["history"] = v["history"][-500:]
        v["updated_at"] = _now()
        L._write(data)
        return out


def best_vault(cluster: str | None = None, exclude: set | None = None, by_us: bool = False) -> dict | None:
    """Best measured vault entry: winners first, then highest 48h US%, same cluster first.
    by_us (v215 vault mode, "the best vault winner by real 48h US %"): winners first, then US%, cluster only breaks ties."""
    pool = [e for e in vault_entries().values() if e.get("us_pct") is not None and e.get("vault_id") not in (exclude or set())]
    if not pool:
        return None
    if by_us:
        pool.sort(key=lambda e: (bool(e.get("winner")), float(e.get("us_pct") or 0), e.get("cluster") == cluster), reverse=True)
    else:
        pool.sort(key=lambda e: (e.get("cluster") == cluster, bool(e.get("winner")), float(e.get("us_pct") or 0)), reverse=True)
    return pool[0]


# ---------------------------------------------------------------- lessons
def _lessons_empty() -> dict:
    return {"schema": LESSONS_SCHEMA, "version": 0, "elements": {}, "market_reels": {}, "runs": [], "history": []}


def lessons() -> dict:
    d = _read(LESSONS, _lessons_empty())
    for k, v in _lessons_empty().items():
        d.setdefault(k, copy.deepcopy(v))
    if not d["elements"]:
        _seed(d)
    return d


def _seed(d: dict) -> None:
    for lid, prompt in SEED_CUES:
        d["elements"].setdefault("cue:" + lid, {"id": "cue:" + lid, "family": "us_cue", "label": lid.replace("us_", "US ").replace("_", " "),
                                                "prompt": prompt, "status": "candidate", "origin": "seed (Vincent 2026-10-28 cues)",
                                                "stats": {}, "history": []})
    ev = (_read(STATE / "usr_library.json", {}).get("evidence") or {}).get("reels") or {}
    for e in ev.values():
        for fam in ("outfit", "background"):
            el = (e.get("elements") or {}).get(fam) or {}
            if el.get("known") and el.get("item_id"):
                lid = f"ev:{el['item_id']}"
                d["elements"].setdefault(lid, {"id": lid, "family": fam, "label": str(el.get("value") or el["item_id"])[:120],
                                               "prompt": str(el.get("value") or "")[:400], "status": "candidate",
                                               "origin": "usr evidence (recorded element)", "item_id": el["item_id"], "stats": {}, "history": []})


def _points() -> list[dict]:
    """Our measured Reels: (us_pct, lesson ids). Vault frames with a 48h read + USR evidence Reels with their recorded elements."""
    pts, seen = [], set()
    for e in vault_entries().values():
        if e.get("us_pct") is None or not e.get("chosen", e.get("kind") == "evidence_reel"):
            continue
        ids = set(e.get("lesson_ids") or [])
        if e.get("reel_keys"):
            seen.update(e["reel_keys"])
        pts.append({"us_pct": float(e["us_pct"]), "ids": ids, "ref": e["vault_id"]})
    ev = (_read(STATE / "usr_library.json", {}).get("evidence") or {}).get("reels") or {}
    for key, e in ev.items():
        if key in seen:
            continue
        r = _current_reading(e)
        if not r:
            continue
        ids = {f"ev:{el['item_id']}" for fam in ("outfit", "background")
               for el in [(e.get("elements") or {}).get(fam) or {}] if el.get("known") and el.get("item_id")}
        pts.append({"us_pct": float(r["us_pct"]), "ids": ids, "ref": e.get("id") or key})
    return pts


def _current_reading(e: dict) -> dict | None:
    rs = [r for r in e.get("readings") or [] if r.get("us_pct") is not None and r.get("status", "current") == "current"]
    cur = next((r for r in rs if r.get("id") == e.get("current_reading_id")), None) or (rs[-1] if rs else None)
    return cur


def lessons_update(*, dry_run: bool, by: str, request_id: str, overrides: list | None = None,
                   owner_instruction: str = "", reason: str = "") -> dict:
    """Rank details by USR lift; keep the top, retire the weak (history kept); never on fewer than LESSONS_MIN_SAMPLE Reels."""
    if overrides and not str(owner_instruction or "").strip():
        raise Refused("lesson overrides are the owner's call: pass owner_instruction with the owner's own words")
    with (_flock(LESSONS_LOCK) if not dry_run else _nolock()):
        d = lessons()
        pts = _points()
        avg = round(sum(p["us_pct"] for p in pts) / len(pts), 2) if pts else None
        market = [m for m in d["market_reels"].values() if m.get("us_heavy")]
        rows, changes = [], []
        for lid, el in d["elements"].items():
            vals = [p["us_pct"] for p in pts if lid in p["ids"]]
            n = len(vals)
            mean = round(sum(vals) / n, 2) if n else None
            lift = round(mean - avg, 2) if n and avg is not None else None
            n_mkt = sum(1 for m in market if lid in (m.get("lesson_ids") or []))
            if n < LESSONS_MIN_SAMPLE:
                decision = "needs_more_data" if not n_mkt else "market_supported"
            elif lift is not None and (lift <= LESSONS_RETIRE_LIFT or mean < low_usr_threshold()[0]):
                decision = "retire"
            elif lift is not None and lift >= 0:
                decision = "keep"
            else:
                decision = "hold"
            rows.append({"id": lid, "family": el["family"], "label": el["label"], "status": el["status"], "n": n, "mean_us": mean,
                         "lift": lift, "market_n": n_mkt, "decision": decision})
        for fam in FAMILIES:   # top K keep per family; the rest of the keeps hold
            keeps = sorted((r for r in rows if r["family"] == fam and r["decision"] == "keep"), key=lambda r: (r["lift"], r["n"]), reverse=True)
            for r in keeps[LESSONS_TOP_K:]:
                r["decision"] = "hold"
        ov = {o["lesson_id"]: o["status"] for o in overrides or []}
        for r in rows:
            el = d["elements"][r["id"]]
            new = {"keep": "keep", "retire": "retired"}.get(r["decision"], el["status"])
            if r["id"] in ov:
                if ov[r["id"]] not in ("keep", "candidate", "retired"):
                    raise Refused("override status must be keep, candidate or retired")
                new = ov[r["id"]]
                r["decision"] = "owner_override"
            r["new_status"] = new
            if new != el["status"]:
                changes.append({"id": r["id"], "from": el["status"], "to": new, "n": r["n"], "lift": r["lift"], "why": r["decision"]})
        rows.sort(key=lambda r: (r["family"], r["lift"] if r["lift"] is not None else -999, r["market_n"]), reverse=True)
        out = {"dry_run": dry_run, "measured_reels": len(pts), "average_us": avg, "min_sample": LESSONS_MIN_SAMPLE,
               "retire_lift": LESSONS_RETIRE_LIFT, "top_k": LESSONS_TOP_K, "us_heavy_market_reels": len(market),
               "ranking": rows, "changes": changes, "version": d["version"]}
        if dry_run:
            return out
        at = _now()
        for c in changes:
            el = d["elements"][c["id"]]
            el["history"] = (el.get("history") or []) + [{"at": at, "from": c["from"], "to": c["to"], "n": c["n"], "lift": c["lift"],
                                                           "why": c["why"], "by": by, "request_id": request_id}]
            el["status"] = c["to"]
        for r in rows:
            d["elements"][r["id"]]["stats"] = {"n": r["n"], "mean_us": r["mean_us"], "lift": r["lift"], "market_n": r["market_n"], "at": at}
        d["version"] += 1
        run = {"at": at, "by": by, "request_id": request_id, "reason": reason, "changes": len(changes), "measured_reels": len(pts),
               "average_us": avg, "version": d["version"]}
        if overrides:
            run["owner_instruction"] = owner_instruction
            run["overrides"] = overrides
        d["runs"] = (d["runs"] + [run])[-100:]
        d["history"] = (d["history"] + [{"at": at, "event": "lessons_updated", **run}])[-300:]
        d["updated_at"] = at
        _dump(LESSONS, d)
        return {**out, "version": d["version"], "written": True}


def market_flag(content_id: str, *, us_signal: dict, tags: dict, by: str, request_id: str, note: str = "") -> dict:
    """The Analyst flags a market Reel with a clearly US audience (US-heavy comments / US creator) and its first-frame details."""
    code = _code(content_id) or (content_id if re.fullmatch(r"[A-Za-z0-9_-]{5,40}", str(content_id)) else None)
    if not code:
        raise Refused("content_id must be ig:SHORTCODE, the shortcode or the Reel URL")
    share = us_signal.get("us_comment_share")
    heavy = bool(us_signal.get("us_creator")) or (share is not None and float(share) >= WINNER_US_PCT)
    if not str(us_signal.get("evidence") or "").strip():
        raise Refused("us_signal.evidence is required (what shows the audience is US: comments, creator location ...)")
    with _flock(LESSONS_LOCK):
        d = lessons()
        ids = []
        for fam, key in (("outfit", "outfit"), ("background", "background"), ("us_cue", "us_cues")):
            for label in (tags.get(key) or [])[:8]:
                lab = str(label).strip()[:120]
                if not lab:
                    continue
                lid = next((k for k, e in d["elements"].items() if e["family"] == fam and (e["label"].lower() == lab.lower() or k == lab)), None)
                if not lid:
                    lid = f"mkt:{fam}:{re.sub(r'[^a-z0-9]+', '_', lab.lower())[:50]}"
                    d["elements"][lid] = {"id": lid, "family": fam, "label": lab, "prompt": lab, "status": "candidate",
                                          "origin": f"market Reel ig:{code}", "stats": {}, "history": []}
                ids.append(lid)
        d["market_reels"][code] = {"content_id": "ig:" + code, "us_heavy": heavy, "us_signal": us_signal, "lesson_ids": ids,
                                   "note": str(note)[:500], "by": by, "request_id": request_id, "at": _now()}
        d["history"] = (d["history"] + [{"at": _now(), "event": "market_reel_flagged", "content_id": "ig:" + code, "us_heavy": heavy,
                                         "by": by, "request_id": request_id}])[-300:]
        _dump(LESSONS, d)
    return {"content_id": "ig:" + code, "us_heavy": heavy, "lesson_ids": ids}


# ---------------------------------------------------------------- audit (Build 1)
def below_mode(d: dict, profile: str) -> tuple[str, int]:
    """v215: the source scored < 70 -> vault on about 4 of every 5 Reels per account, discovery on every discovery_every-th."""
    every = int(config(d)["discovery_every"])
    n = int((d.get("counters") or {}).get(profile or "-", 0)) + 1
    return ("discovery" if every > 0 and n % every == 0 else "vault"), n


def _vault_lesson_ids() -> set:
    return {i for e in vault_entries().values() for i in e.get("lesson_ids") or []}


def build_audit(card: dict, d: dict, *, mode: str = "keep", source_score: int | None = None, note: str = "", avoid_cues=(), max_cues: int | None = None) -> dict:
    """v215 modes: keep (source first frame >= 70: keep outfit + background, ADD small US cues), vault (outfit/background of
    the best vault winner by real 48h US%), discovery (an outfit/background idea not yet in the vault). Every mode adds up to
    max_cues US cues. Motion, script, timing and source choice are never touched (first frame only)."""
    assert mode in MODES, mode
    cfg = config(d)
    cluster = str(card.get("strategy_cluster") or "")
    profile = str(card.get("profile_id") or "")
    L = lessons()
    els = L["elements"]
    present = " ".join(_source_cues(card)).lower()
    pkg = _package(card)
    best = best_vault(cluster, by_us=True)
    notes = [note] if note else []
    changes, keep = [], []

    def ranked(fam, statuses):
        pool = [e for e in els.values() if e["family"] == fam and e["status"] in statuses]
        return sorted(pool, key=lambda e: ((e.get("stats") or {}).get("lift") or 0, (e.get("stats") or {}).get("market_n") or 0), reverse=True)
    # outfit / background targets
    targets = {}
    if mode == "discovery":
        tried = _vault_lesson_ids()
        for fam in ("outfit", "background"):
            t = next((e for e in ranked(fam, ("candidate",)) if e["id"] not in tried), None)
            if t:
                targets[fam] = (t, f"discovery: {t['id']} is not in the vault yet (new idea, so the vault keeps learning)")
        if not targets:
            notes.append("discovery had no untried outfit/background idea -> vault mode")
            mode = "vault"
    if mode == "vault":
        if best:
            for fam in ("outfit", "background"):
                cand = [els[i] for i in best.get("lesson_ids") or [] if i in els and els[i]["family"] == fam and els[i]["status"] != "retired"]
                label = str(((best.get("tags") or {}).get(fam) or [""])[0] or "")
                t = cand[0] if cand else ({"id": None, "label": label[:120], "prompt": label} if label and label != "source" else None)
                if t:
                    targets[fam] = (t, f"best vault winner {best['vault_id']} ({best.get('us_pct')}% US at 48h, winner={bool(best.get('winner'))})")
        if not targets:
            notes.append("no measured vault frame with an outfit/background yet -> source look kept, US cues only")
    for fam in ("outfit", "background"):
        cur = (pkg.get("picks") or {}).get(fam)
        if fam in targets:
            t, why = targets[fam]
            changes.append({"family": fam, "action": "replace", "from": (cur or {}).get("label") or "the source's own " + fam, "label": t["label"],
                            "prompt": t["prompt"], "reason": why,
                            "refs": [x for x in [t.get("id")] if x] + ([best["vault_id"]] if mode == "vault" and best else [])})
        else:
            why = (f"the source scene stays (R-SWAP): its first frame scored {source_score}" if mode == "keep" and source_score is not None
                   else "keep-original: no Analyst score for the source frame in time (flag usr_source_unscored)" if mode == "keep"
                   else f"no {mode} {fam} available")
            keep.append({"family": fam, "label": "the source's own " + fam, "reason": why, "refs": []})
    # US cues (all modes, add only): discovery = untested candidates; else kept lessons + the best vault frame's cues
    # R-SWAP (Vincent 2026-11-09 "Yeah fix the gap"): they rotate. A measured winner holds one slot; the rest go to the candidates used least so far, so all 7 get tested.
    # (Every Reel used to get the first 2: US flag + US street signs, and nothing could be learned.)
    uses: dict = {}
    for x in (d.get("audits") or {}).values():
        if x.get("status") != "skipped":
            for c in (x.get("audit") or {}).get("changes") or []:
                if c.get("family") == "us_cue":
                    for ref in c.get("refs") or []:
                        uses[ref] = uses.get(ref, 0) + 1
    try:   # Vincent 2026-11-09 "Make the US cues be in the brandcore": Brand Core is the list; the old seed list only if it is empty, never a hold
        import reel_factory as RF
        store = [{"id": e["id"], "family": "us_cue", "label": e["tag"], "prompt": e.get("description") or e["tag"], "status": "candidate", "stats": {}} for e in RF.us_cues()]
    except Exception:  # noqa: BLE001
        store = []
    least_used = sorted(store or ranked("us_cue", ("candidate",)), key=lambda e: (e["id"] in set(avoid_cues), uses.get(e["id"], 0)))
    cue_pool = least_used if mode == "discovery" else ranked("us_cue", ("keep",))[:1] + least_used
    used = set()
    for e in cue_pool:
        if len(used) >= (max_cues or cfg["max_cues"]) or e["id"] in used:
            continue
        words = [w for w in re.findall(r"[a-z]+", e["label"].lower()) if w not in ("us", "the", "a")]
        if words and all(w in present for w in words):
            keep.append({"family": "us_cue", "label": e["label"], "reason": "already in the source frame (card cues)", "refs": [e["id"]]})
            continue
        st = e.get("stats") or {}
        why = (f"lesson {e['id']} kept: +{st.get('lift')} pts US over {st.get('n')} Reels" if e["status"] == "keep"
               else f"discovery test of lesson {e['id']} (untested, {st.get('market_n') or 0} US-heavy market Reels)" if mode == "discovery"
               else f"in the best vault frame {best['vault_id']} ({best.get('us_pct')}% US)" if best and e["id"] in (best.get("lesson_ids") or [])
               else f"lesson {e['id']} candidate (no measured winner yet)")
        changes.append({"family": "us_cue", "action": "add", "label": e["label"], "prompt": e["prompt"], "reason": why,
                        "refs": [e["id"]] + ([best["vault_id"]] if best and e["id"] in (best.get("lesson_ids") or []) else [])})
        used.add(e["id"])
    return {"mode": mode, "policy": "keep_original_add_cues" if mode == "keep" else mode + "_package", "cluster": cluster,
            "profile_id": profile, "package": pkg or None, "source_score": source_score, "source_cues": _source_cues(card),
            "changes": changes, "keep": keep, "suggested_not_applied": [], "notes": notes,
            "best_vault": ({k: best.get(k) for k in ("vault_id", "us_pct", "winner", "ec_id")} if best else None),
            "lessons_version": L["version"], "owner_rule": OWNER_V215}


def instructions(*a, **k):
    import models as _MD   # [models-1111] the fixed lines carry the name and hair of the model being worked for
    return _MD.renamed(_instructions_m1(*a, **k))


def _instructions_m1(audit: dict, feedback: list[str], swapped: bool) -> str:
    """v215 ONE edit. Not swapped: image 1 = identity photo, image 2 = source first frame (OWNER_OVERRIDES point 14 prompt)
    -> face swap + the audit's changes in a single edit. Swapped (a Producer frame_path): edit that frame alone (v213)."""
    ch = audit["changes"]
    outfit = next((c for c in ch if c["family"] == "outfit"), None)
    bg = next((c for c in ch if c["family"] == "background"), None)
    cues = [c for c in ch if c["family"] == "us_cue"]
    if swapped:
        sc = "image 1"
        lines = ["Edit this exact photo (image 1). Keep the camera angle, framing, crop, pose, body, hands, lighting and every other detail identical.",
                 "Her face and hair must stay exactly as in image 1."]
    else:
        sc = "image 2"
        lines = ["Replace the person in image 2 entirely with the person from image 1. The person from image 1 must appear exactly as they"
                 " look — same face, same hair, same skin tone, same body. Recreate the scene" + (" and pose" if outfit else ", pose, and outfit")
                 + " from image 2 but with the person from image 1. No blending or mixing of features between the two people."]
    lines.append("She has a neutral facial expression: relaxed face, no smile, lips closed.")
    lines.append(f"Her face has the same lighting, brightness and color as the scene in {sc}; no extra light on her face.")
    if outfit:
        lines.append(f"She wears this outfit instead of the one in {sc} (only the garments that fit inside its crop): {outfit['prompt'].rstrip(' .')}.")
    if bg:
        lines.append(f"Change the setting behind her to: {bg['prompt'].rstrip(' .')}. Keep the camera angle, framing, crop, pose and light direction of {sc}.")
    if cues:
        lines.append("Add only these small background details, subtle and photoreal (iPhone snapshot, not staged):")
        lines += [f"- US cue: {c['prompt']}" for c in cues]
    lines.append("Change nothing else.")
    if feedback:
        lines.append("The previous attempt was rated not American enough; fix this: " + " | ".join(f[:300] for f in feedback[-2:]))
    if not swapped:
        lines.append("Output one photorealistic frame at 2K resolution, vertical 9:16, with exactly the framing, crop and camera of image 2.")
    lines.append("No text overlays, no watermarks, no added people, no kitsch patriotism.")
    return "\n".join(lines)


SKILL_SCORE_NEXT = ("Score the source frame you picked now: look at it and call marketing_usr_frame_score_save(audit_id={aid}, attempt=0, breakdown cultural_specificity 0-25 + western_aesthetic 0-15 +"
                    " persona 0-10, feedback, request_id grok-analyst-ufs-{aid}-a0, reason). It judges the source's outfit and location. 75+ keeps them and adds 2 small US details; under 75 the server swaps in"
                    " our package. The first-frame row then says what to make; follow it (R-SWAP). No score in 30 min: the source look stays.")
SKILL_PICK_NEXT = ("awaiting_frame_pick: pick the frame (skill 'Reel face swap + wan 3.0 render' step 1): make a 1 fps contact sheet of the source,"
                   " choose the frame where she stands straight, faces the camera, whole face large and clear (never frame 0 / half out of shot /"
                   " turned away), cut it with ffmpeg -ss <t> -vframes 1 into the job folder (input|work|output), then call"
                   " marketing_usr_frame_audit(action=start, ec_id, job_id, frame_path=<that file>) again.")


def skill_swap_prompt(*a, **k):
    import models as _MD   # [models-1111] the fixed lines carry the name and hair of the model being worked for
    return _MD.renamed(_skill_swap_prompt_m1(*a, **k))


def _skill_swap_prompt_m1(audit: dict, feedback: list[str]) -> str:
    """[Coder 2026-11-03] The owner-approved swap prompt (skill step 2). Image 1 = the picked source frame, 2 = face close-up, 3 = identity."""
    cues = [c for c in audit.get("changes") or [] if c.get("family") == "us_cue"]
    part = next((c for c in audit.get("changes") or [] if c.get("family") in ("background", "outfit")), None)   # R-FIX-SIZE one part: image 4
    num = {eid: i for i, (_k, eid, _e) in enumerate(pick_images(audit), 4)}   # personalooks-1123: the numbers the row sends
    pn = num.get((part or {}).get("library_id"), 4)
    hair = next((c for c in audit.get("changes") or [] if c.get("family") == "hair" and c.get("library_id") in num), None)
    keep_line = ("Keep the pose, hands, framing and the source outfit exactly as in image 1. Replace the place behind her with the place from image 4 (" + str(part.get("label")) + "), with its light on her. Remove any subtitle text."
                 if part and part["family"] == "background" else
                 "Keep the pose, hands, framing, scene and lighting exactly as in image 1. Dress her in the outfit from image " + str(pn) + " (" + str(part.get("label")) + "), exactly as shown. Remove any subtitle text."
                 if part else "Keep the pose, hands, framing, scene, lighting and the source outfit exactly as in image 1. Remove any subtitle text.")
    L = ["Character swap: replace the woman in image 1 with the woman from images 2 and 3, matching her exact face, eyes, nose, lips, face shape,"
         " skin tone and hair. Image 2 is her face close-up, image 3 her identity photo. It must clearly be her, not the source woman with her hair.",
         ("Style her hair exactly like image " + str(num[hair["library_id"]]) + " (" + str(hair.get("prompt") or hair.get("label")) + "): cut, length, bangs and colour."
          if hair else "Copy the hair colour of image 2 exactly: cool ash honey-brown, even all over, never orange, copper, ginger or red."),
         "Neutral relaxed expression, lips closed, no smile, looking at the camera.",
         keep_line,
         "Photorealistic iPhone frame with a sharp, detailed face, vertical 9:16."]
    if cues and audit.get("cue_repair"):   # Owner answer 8: a repair makes the US cues obvious in the EXISTING background
        L.append("USR repair: add these US details clearly visible in the existing background (keep the scene; make them obvious at a glance: "
                 "large enough to read on a phone, in focus, not hidden behind her); a brand logo stays real and readable, and no cue blocks the main action:")
        L += [f"- {c['prompt']}" + (f" (as shown in image {num[c['library_id']]})" if c.get("library_id") in num else "") for c in cues[:4]]
    elif cues:
        L.append("Add only these small, natural US details where they fit the scene, without pulling focus; a brand logo stays real and readable, and no cue blocks a window view or the main action (everything else stays):")
        L += [f"- {c['prompt']}" + (f" (as shown in image {num[c['library_id']]})" if c.get("library_id") in num else "") for c in cues[:4]]
    if feedback:
        L.append("Fix from the last try: " + " | ".join(str(f)[:300] for f in feedback[-2:]))
    L.append("No text overlays, no watermarks, no added people.")
    return "\n".join(L)


def _chmod_soft(p, mode):
    """[Coder 2026-11-05] chmod only when needed; inside the hole-mcp write worker chmod is refused by the write guard
    (PermissionError), which made every Producer frame pick (marketing_usr_frame_audit start, skill flow) fail."""
    try:
        if (os.stat(p).st_mode & 0o777) != mode:
            os.chmod(p, mode)
    except PermissionError:
        pass


def _source_us(card: dict) -> tuple:
    """R-SWAP: (the Analyst's US score of this card's source Reel, the cluster's US bar). (None, bar) = no read yet."""
    cluster = str(card.get("strategy_cluster") or "").upper()
    bar = US_FIT_MIN
    try:
        import source_supply as SS
        bar = int((SS.config().get(cluster) or {}).get("us_fit_min") or SS.US_MIN_BY_CLUSTER.get(cluster) or SS.DEFAULTS["us_fit_min"])
    except Exception:  # noqa: BLE001
        pass
    rec = (_read(SOURCE_READS, {}).get("records") or {}).get(_code(card.get("source_url") or "") or "") or {}
    score = (rec.get("us") or {}).get("score")
    return (int(score) if isinstance(score, (int, float)) else None), bar


def _skill_swap(au: dict, d: dict, card: dict, score, why: str, policy: str, **extra) -> bool:
    """R-SWAP: our package on this Reel's first frame. False = not possible (store empty, or a failure): the caller keeps the source look, never a hold."""
    try:
        import reel_factory as RF
        a = RF.swap_plan(card, pick_no=1, source_score=score)
    except Exception as exc:  # noqa: BLE001
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": f"{type(exc).__name__}: {str(exc)[:200]}"})
        return False
    if not (a["picks"].get("outfit") or a["picks"].get("background")):
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": "no ready outfit or background in the Brand Core store"})
        return False
    a.update(policy=policy, counter=None, **extra)
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "swap", "source_score": score, "why": why[:200],
                     "changes": [c["label"] for c in a["changes"]], "picks": a.get("picks")})
    return True


SWAP_BELOW = 50    # Vincent 2026-11-09: "lets lower swap the background score to 50<"
CAMERA = STATE / "source_camera.json"


def _person_pick(card: dict) -> dict | None:
    """R-PERSON-PICK: Vincent's or Elle's send. Vincent 2026-11-09: "anything elle approves goes straight to productions and it doesnt ask again"."""
    try:
        import source_supply as SS
        return SS.person_picks().get(_code(card.get("source_url") or "") or "")
    except Exception:  # noqa: BLE001
        return None


def _camera_kind(card: dict) -> str | None:
    """static | moving | unknown from the host's measure of the source video. Nothing yet = None, which never swaps."""
    code = _code(card.get("source_url") or "")
    return ((_read(CAMERA, {}) or {}).get(code) or {}).get("kind") if code else None


def _story_scene(card: dict) -> bool:
    """A story scene keeps its setting. Anything the Reel brief must keep counts; no brief counts too, so a mistake keeps the source (Vincent: "the skits video with the flower is not suppose to be replace")."""
    try:
        import reel_factory as RF
        b = RF.brief(_code(card.get("source_url") or ""))
    except Exception:  # noqa: BLE001
        return True
    return not b or bool(((b.get("must_keep") or {}).get("objects")))


def _skill_background(au: dict, d: dict, card: dict, score) -> bool:
    """Under 50, static camera, not a story: only the background changes, plus the cues. False = keep the scene instead."""
    try:
        import reel_factory as RF
        e = RF.pick("background")
    except Exception as exc:  # noqa: BLE001
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": f"{type(exc).__name__}: {str(exc)[:200]}"})
        return False
    if not e:
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": "no ready background in the Brand Core store"})
        return False
    a = build_audit(card, d, mode="keep", source_score=score)
    a["keep"] = [k for k in a["keep"] if k.get("family") != "background"]
    a["changes"].insert(0, {"family": "background", "action": "replace", "from": "the source's own background", "label": e["tag"], "prompt": e.get("description") or e["tag"],
                            "library_id": e["id"], "reason": f"source {score} under {SWAP_BELOW}, static camera, not a story (R-SWAP)", "refs": [e["id"]]})
    a.update(policy="under_50_static_background", counter=None, picks={"background": e["id"]})
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "background", "source_score": score, "changes": [e["tag"]], "picks": a["picks"]})
    return True


def _rotate_cues(au: dict, d: dict) -> None:
    """A retry tries different cues, not the same ones harder."""
    a = au.get("audit") or {}
    try:
        tried = au.setdefault("cues_tried", [])
        tried += [r for c in a.get("changes") or [] if c.get("family") == "us_cue" for r in (c.get("refs") or [])[:1] if r not in tried]
        fresh = build_audit(_card(au["ec_id"]), d, mode="keep", source_score=au.get("source_score"), avoid_cues=tried, max_cues=max(1, sum(c.get("family") == "us_cue" for c in a.get("changes") or [])))
    except Exception:  # noqa: BLE001
        return
    new = [c for c in fresh.get("changes") or [] if c.get("family") == "us_cue"]
    if new:
        a["changes"] = [c for c in a.get("changes") or [] if c.get("family") != "us_cue"] + new
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "cues_rotated", "cues": [c.get("label") for c in new]})


def _camera_checks(log=print, limit: int = 5) -> int:
    """Host runner: measure the camera of sources in the flow, once per Reel code. Uses the system python (cv2)."""
    import subprocess
    known = _read(CAMERA, {}) or {}
    n = 0
    for au in load()["audits"].values():
        if n >= limit:
            break
        if au.get("status") not in ("queued_source", "preparing_source", "awaiting_source_score", "awaiting_frame_pick"):
            continue
        try:
            card = _card(au["ec_id"])
            code = _code(card.get("source_url") or "")
            if not code or code in known:
                continue
            import higgsfield_step as HS
            f = HS._ro().find_media("ig:" + code)
            if not f:
                continue
            out = subprocess.run(["/usr/bin/python3", str(ROOT / "core" / "camera_motion.py"), str(f)], capture_output=True, text=True, timeout=90)
            known[code] = {**json.loads(out.stdout), "at": _now()}
            n += 1
        except Exception as exc:  # noqa: BLE001  not measured = it never swaps
            log(f"camera check failed {au.get('audit_id')}: {type(exc).__name__}: {str(exc)[:160]}")
    if n:
        tmp = CAMERA.with_suffix(".tmp")
        tmp.write_text(json.dumps(known), encoding="utf-8")
        os.chmod(tmp, 0o644)
        os.replace(tmp, CAMERA)
    return n


def _persona(card: dict) -> dict:
    """personalooks-1123: the persona record (models.json workshop.persona) of the card's account's model; {} if unreadable."""
    try:
        reg = json.loads((ROOT / "state" / "models.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    models = reg.get("models") or {}
    first = next((k for k, m in models.items() if m.get("offer_source") == "business_state"), None)
    mid = ((reg.get("accounts") or {}).get(str(card.get("profile_id") or "")) or {}).get("model") or first
    try:   # upbank-1125 Task 5.1: the persona VERSION stamped on this account (a new Reel look reaches only its accounts)
        import market_workshop as _MW
        base = dict(_MW.persona_for_account(models.get(mid) or {}, str(card.get("profile_id") or "")))
        if (card.get("_look") or {}).get("fields"):   # Owner answer 5 (switch look_arm): this Reel's arm look (new / current)
            base.update({k: v for k, v in card["_look"]["fields"].items() if k in ("wardrobe", "hair_ref", "hairstyle")})
        return base
    except Exception:  # noqa: BLE001
        return dict(((models.get(mid) or {}).get("workshop") or {}).get("persona") or {})


def _look_ids(txt) -> list:
    return re.findall(r"LK-[0-9a-f]{6,}", str(txt or ""))


def _wardrobe_ids(card: dict) -> list:
    """outfit-1123: look ids (LK-...) in her persona wardrobe (models.json workshop.persona.wardrobe) for the card's account's model."""
    return _look_ids(_persona(card).get("wardrobe"))


def pick_images(a: dict) -> list:
    """personalooks-1123: [(key, look id, entry)] for the audit's picks that have a ready picture, in picks order. The first-frame row
    sends them as images 4, 5, ... (core/reel_factory) and the prompt names the same numbers: one order for both."""
    try:
        import reel_factory as RF
        lib = RF._lib()["entries"]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for key, eid in (a.get("picks") or {}).items():
        e = lib.get(eid) if eid else None
        p = ((e or {}).get("image") or {}).get("path")
        if e and p and Path(str(p)).is_file():
            out.append((key, eid, e))
    return out


def _wardrobe_pick(card: dict) -> dict | None:
    """outfit-1123: the outfit for this frame: from her persona wardrobe when it lists look ids (the picker's order: untested first,
    then best USR), else any ready outfit in the look store. None = no ready outfit (the source outfit stays, flagged)."""
    import reel_factory as RF
    ids = _wardrobe_ids(card)
    if ids:
        lib = RF._lib()["entries"]
        e = RF.pick("outfit", exclude=[k for k, v in lib.items() if v.get("family") == "outfit" and k not in ids])
        if e:
            return e
    return RF.pick("outfit")


def _arm(card: dict, au: dict) -> None:
    """upbank-1125 Owner answer 5 (switch look_arm, default OFF): choose + stamp this Reel's look once (core/persona_reads.arm_for):
    main-posting Reels alternate the new look and the current look; Stage A Reels wear the current look. Off = nothing changes."""
    if "_look" in card:
        return
    try:
        import persona_reads as _PRD
        r = _PRD.arm_for(au) or {}
    except Exception:  # noqa: BLE001  a stamp is never worth a failed frame
        r = {}
    card["_look"] = r
    if r and isinstance(au, dict):
        au["look"] = {"version": r.get("version"), "arm": r.get("arm")}


def _with_outfit(a: dict, card: dict, au: dict, d: dict) -> dict:
    """outfit-1123: the scene stays, her persona outfit replaces the source outfit (image 4), the US cues stay."""
    _arm(card, au)
    if not config(d).get("always_outfit"):
        return a
    try:
        e = _wardrobe_pick(card)
    except Exception as exc:  # noqa: BLE001
        e = None
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "outfit_not_possible", "why": f"{type(exc).__name__}: {str(exc)[:160]}"})
    if not e:
        if "usr_no_persona_outfit" not in au["flags"]:
            au["flags"].append("usr_no_persona_outfit")
        return a
    a["keep"] = [k for k in a.get("keep") or [] if k.get("family") != "outfit"]
    a["changes"] = [{"family": "outfit", "action": "replace", "from": "the source's own outfit", "label": e["tag"],
                     "prompt": e.get("description") or e["tag"], "library_id": e["id"],
                     "reason": "persona wardrobe (Vincent Nov 23: always switch the outfit)", "refs": [e["id"]]}] + \
                   [c for c in a.get("changes") or [] if c.get("family") != "outfit"]
    a["picks"] = {**(a.get("picks") or {}), "outfit": e["id"]}
    return a


def _with_persona_looks(a: dict, card: dict, d: dict) -> dict:
    """personalooks-1123: her persona hairstyle picture and her persona US cues (2-3, least used first) on this frame."""
    try:
        import reel_factory as RF
        lib = RF._lib()["entries"]
    except Exception:  # noqa: BLE001
        return a
    pe = _persona(card)
    ok = lambda e, fam: e and e.get("family") == fam and e.get("status") == "active"  # noqa: E731
    hid = next((i for i in _look_ids(pe.get("hair_ref")) if ok(lib.get(i), "hair")), None)
    if hid:
        h = lib[hid]
        a["picks"] = {**(a.get("picks") or {}), "hair": hid}
        a["changes"] = [c for c in a.get("changes") or [] if c.get("family") != "hair"] + [
            {"family": "hair", "action": "replace", "from": "her usual hairstyle", "label": h["tag"], "prompt": h.get("description") or h["tag"],
             "library_id": hid, "reason": "persona hairstyle (Vincent Nov 23)", "refs": [hid]}]
    cids = [i for i in _look_ids(pe.get("cues")) if ok(lib.get(i), "us_item")]
    if cids:
        n = max(2, min(int(config(d).get("max_cues") or 3), sum(1 for c in a.get("changes") or [] if c.get("family") == "us_cue") or 2))
        pick = sorted(cids, key=lambda i: len(((lib[i].get("usr") or {}).get("uses") or [])))[:n]
        a["changes"] = [c for c in a.get("changes") or [] if c.get("family") != "us_cue"] + [
            {"family": "us_cue", "action": "add", "label": lib[i]["tag"], "prompt": lib[i].get("description") or lib[i]["tag"],
             "library_id": i, "reason": "persona US cue (Vincent Nov 23)", "refs": [i]} for i in pick]
        picks = {k: v for k, v in (a.get("picks") or {}).items() if not k.startswith("cue")}
        for j, i in enumerate(pick, 1):
            if (lib[i].get("image") or {}).get("path"):
                picks[f"cue{j}"] = i
        a["picks"] = picks
    return a


def _skill_keep(au: dict, d: dict, card: dict, score) -> None:
    """R-SWAP: the source location stays, Scarlett goes in, up to 2 small US details; outfit-1123: in her persona-wardrobe outfit."""
    a = build_audit(card, d, mode="keep", source_score=score)
    a = _with_persona_looks(_with_outfit(a, card, au, d), card, d)   # personalooks-1123
    a = _with_cue_repair(a, card, au, d)   # Owner answer 8: a persona-test cue repair rides on this Reel (switch repair_recipe_v2)
    us, bar = _source_us(card)
    a["us_read"] = {"score": us, "bar": bar}
    for k in a["keep"]:
        if str(k.get("reason", "")).startswith("keep-original") and score is None:
            k["reason"] = "no frame score: the source outfit and scene stay, only US cues are added"
    a["policy"], a["counter"] = ("persona_outfit_keep_scene_add_cues" if (a.get("picks") or {}).get("outfit") else "skill_flow_keep_add_cues"), None
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "keep", "source_score": score, "changes": [c["label"] for c in a["changes"]]})


_STRAIGHT_RX = re.compile(r"\bstraight[- ]cop(y|ies)\b", re.I)


def _straight_copy(au: dict, card: dict) -> bool:
    """[Coder 2026-11-10 straight] A straight copy (Vincent Nov 10 "C1 is straight copy"): only the identity changes, so no look-library
    package and no added cues are listed on the audit (USR records must not credit picks the frame never used). Marked by the card
    (copy_mode "straight", or "straight copy" in its title) or by its job brief ("STRAIGHT COPY"). Unreadable = not straight."""
    if str(card.get("copy_mode") or "").lower() == "straight" or _STRAIGHT_RX.search(str(card.get("title") or "")):
        return True
    jid = str(au.get("job_id") or "")
    if not jid:
        return False
    try:
        import sqlite3
        db = sqlite3.connect("file:/var/lib/dot-bridge/queue.sqlite?mode=ro", uri=True, timeout=5)
        try:
            row = db.execute("select payload from jobs where job_id=?", (jid,)).fetchone()
        finally:
            db.close()
        brief = ((json.loads(row[0]) or {}).get("brief") or {}).get("text") if row else ""
        return bool(_STRAIGHT_RX.search(str(brief or "")))
    except Exception:  # noqa: BLE001
        return False


def _skill_straight(au: dict, d: dict, card: dict, score) -> None:
    """[Coder 2026-11-10 straight] Source outfit, setting and look kept; Scarlett goes in; no package, no cues."""
    a = build_audit(card, d, mode="keep", source_score=score)
    a["changes"] = [c for c in a.get("changes") or [] if c.get("family") not in ("outfit", "background", "us_cue", "presentation")]
    a.pop("picks", None)
    a["policy"], a["counter"] = "straight_copy", None
    a.setdefault("notes", []).append("straight copy: only the identity changes (no look-library package, no added cues)")
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "straight_copy", "source_score": score, "changes": [c["label"] for c in a["changes"]]})


def repair_route(plan: dict | None, v2: bool) -> str | None:
    """Pure. Owner answer 8 (Vincent Nov 25: "I don't think we should do background changes at all, just add new outfits (rated) and add
    US cues to the background and make it obvious"); v2 = switch repair_recipe_v2 (R-FIX-SIZE amendment live):
    full -> outfit_cues (a rated outfit from her store + obvious US cues, scene kept); one part background -> more_cues (cue repair).
    Off: today's routes (full = the whole package incl. background; one part = that part)."""
    if not plan:
        return None
    if plan.get("size") == "one_part":
        return "more_cues" if v2 and plan.get("family") != "outfit" else "one_part"
    return "outfit_cues" if v2 else "full"


def _recipe_v2() -> bool:
    try:
        import upstream_switches as US
        return bool(US.on("repair_recipe_v2"))
    except Exception:  # noqa: BLE001
        return False


def _with_cue_repair(a: dict, card: dict, au: dict, d: dict) -> dict:
    """Owner answer 8: a main-posting Reel of a persona test that carries a listed cue repair gets obvious US cues (outfit and hair kept)."""
    try:
        import persona_reads as _PRD
        under = _PRD.claim_cue_repair(au)
    except Exception as exc:  # noqa: BLE001  a repair is never worth a failed frame
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "cue_repair_not_possible", "why": f"{type(exc).__name__}: {str(exc)[:160]}"})
        return a
    if under:
        a["cue_repair"] = {"kind": "cue", "for": under}
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "cue_repair", "for": under,
                         "cues": [c.get("label") for c in a.get("changes") or [] if c.get("family") == "us_cue"]})
    return a


def _skill_outfit_cues(au: dict, d: dict, card: dict) -> None:
    """Owner answer 8 full USR repair: the scene stays, a rated outfit from her store, obvious US cues (never a background swap)."""
    a = build_audit(card, d, mode="keep", source_score=None, max_cues=int(config(d).get("max_cues") or 3) + 1)
    a = _with_persona_looks(_with_outfit(a, card, au, dict(d, config=dict(config(d), always_outfit=True))), card, d)
    a["changes"] = [c for c in a.get("changes") or [] if c.get("family") not in ("background", "setting_background")]
    a.update(policy="usr_repair_outfit_cues", counter=None, cue_repair={"kind": "full"})
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "repair_outfit_cues", "changes": [c["label"] for c in a["changes"]]})


def _repair_plan(au: dict, card: dict) -> dict | None:
    """R-FIX-SIZE: None = not a USR repair Reel. Else {"size": "full"} or {"size": "one_part", "family": ...} from the repair test's draft (fix_size, or one changed part), or the test's own fix_size. No size recorded = full."""
    if "usr_repair" not in " ".join(str(card.get(k) or "") for k in ("stage", "target_stage")).lower():
        return None
    tid = au.get("test_id") or (card.get("assignment") or {}).get("test_id") or next(
        (t.get("test_id") for t in (card.get("workspace") or {}).get("test_assignments") or [] if isinstance(t, dict) and t.get("test_id")), None)
    rows = _read(CAMPAIGNS, {})
    rows = rows.get("campaigns", rows) if isinstance(rows, dict) else rows
    rows = rows.values() if isinstance(rows, dict) else rows or []
    t = next((x for x in rows if isinstance(x, dict) and x.get("id") == tid), {})
    draft = t.get("auto_repair_draft") or {}
    parts = {k for rv in draft.get("rvs") or [] if isinstance(rv, dict) for k in (rv.get("change") or {}) if k in ("setting_background", "background", "outfit", "presentation")}
    # wrapup-1202 C-VD11: the draft's own contract. US cues WITH a new outfit = R-FIX-SIZE's full repair (background kept); US cues
    # alone = the cue repair (core/fix_size.one_part_draft; its "fix_size" key is not stored on the repair Test, so the cues say it).
    cues = any("us_cues" in (rv.get("change") or {}) for rv in draft.get("rvs") or [] if isinstance(rv, dict))
    fs = t.get("fix_size") if isinstance(t.get("fix_size"), dict) else {}
    if draft.get("fix_size") == "one_part" or fs.get("size") == "one_part" or (len(parts) == 1 and not cues) or (cues and not parts):
        part = next(iter(parts), None) if len(parts) == 1 and not cues else fs.get("part")
        return {"size": "one_part", "family": "outfit" if part == "outfit" else "background", "part": part or "setting_background"}
    return {"size": "full"}


def _skill_one_part(au: dict, d: dict, card: dict, plan: dict) -> bool:
    """R-FIX-SIZE near miss: the picked source frame with ONE part replaced from the Brand Core store, everything else kept and no added details, so the lesson is precise."""
    fam = plan["family"]
    try:
        import reel_factory as RF
        e = RF.pick(fam)
    except Exception as exc:  # noqa: BLE001
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": f"{type(exc).__name__}: {str(exc)[:200]}"})
        return False
    if not e:
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_not_possible", "why": f"no ready {fam} in the Brand Core store"})
        return False
    a = build_audit(card, d, mode="keep", source_score=None)
    a["keep"] = [k for k in a["keep"] if k.get("family") not in (fam, "us_cue")]
    a["changes"] = [{"family": fam, "action": "replace", "from": "the source's own " + fam, "label": e["tag"], "prompt": e.get("description") or e["tag"],
                     "library_id": e["id"], "reason": "USR repair, one part (R-FIX-SIZE)", "refs": [e["id"]]}]
    a.update(policy="usr_repair_one_part", counter=None, picks={fam: e["id"]})
    au["audit"] = a
    au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
    _queue_edit(au, d)
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "one_part", "why": f"USR repair, one part: {fam} (R-FIX-SIZE)", "changes": [e["tag"]], "picks": a["picks"]})
    return True


def _score_waiting(audits) -> list:
    """Frames waiting on the Analyst's card. The Producer scores the source frame it picks in the live flow, so those stay off the Analyst's card (R-SWAP)."""
    return [a for a in audits if a["status"] == "awaiting_score" or (a["status"] == "awaiting_source_score" and not a.get("skill_flow"))]


def _skill_begin(au: dict, d: dict, frame_path: str) -> None:
    """[Coder 2026-11-03] Producer picked the SOURCE frame: copy it to the vault, build the keep audit (source outfit + scene, up to 2 US cues),
    queue the Higgsfield swap row. R-SWAP (Vincent 2026-11-08 "if it below us score it swap in our package"; 2026-11-09 "Yeah fix the gap"): a USR repair changes the package (R-FIX-SIZE); a source whose
    read is under its cluster's US bar swaps at once; otherwise the Producer scores this frame (attempt 0) and _decide fixes the look: 75+ keeps it, under 75 swaps, no score in time keeps it. Never a hold."""
    src = _allowed_frame(frame_path)
    folder = VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au["ec_id"])
    folder.mkdir(parents=True, exist_ok=True)
    _chmod_soft(VAULT_DIR, 0o755); _chmod_soft(folder, 0o755)   # [Coder 2026-11-05] MCP write guard forbids chmod
    # [Coder 2026-11-09 rawframe] attempt 0 must be a raw frame of the source video (R-FRAME-BAR: the final check compares against it)
    rm = raw_match((au.get("source") or {}).get("code"), str(src))
    if rm["status"] == "not_raw":
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "frame_pick_not_raw", "diff": rm["diff"], "best_t": rm["t"], "frame": str(frame_path)[-120:]})
        raise Refused(f"{RAW_REFUSAL} (closest match to the source video: {rm['diff']} off at {rm['t']} s; a raw frame is under {RAW_MAX_DIFF:g})")
    if rm["status"] == "raw":
        dst = folder / f"{au['audit_id']}-frame.jpg"
        try:
            _recut(rm["video"], rm["t"], dst)
        except Exception as exc:  # noqa: BLE001
            rm = {"status": "error", "why": "re-cut failed: " + str(exc)[:150]}
    if rm["status"] != "raw":   # no source video / could not check: today's behaviour, flagged
        dst = folder / f"{au['audit_id']}-frame{src.suffix.lower()}"
        shutil.copyfile(src, dst)
    _chmod_soft(dst, 0o644)
    au.update(frame_path=str(frame_path), swapped_input=False, source_frame=str(dst), skill_flow=True, version="skill")
    au["source_frame_check"] = {k: v for k, v in rm.items() if k != "video"} | {"at": _now(), "pick": str(frame_path)[-200:]}
    if rm["status"] == "raw":
        au["source_frame_t"] = rm["t"]
    elif "usr_frame_source_unverified" not in au["flags"]:
        au["flags"].append("usr_frame_source_unverified")
    if "usr_frame_producer_pick" not in au["flags"]:
        au["flags"].append("usr_frame_producer_pick")
    card = _card(au["ec_id"])
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "frame_picked", "frame": dst.name, "raw_check": au["source_frame_check"].get("status"),
                     "t": au.get("source_frame_t"), "diff": au["source_frame_check"].get("diff")})
    plan = _repair_plan(au, card)
    if _straight_copy(au, card):   # [Coder 2026-11-10 straight] no package on a straight copy, repair or not
        _skill_straight(au, d, card, None)
        return
    route = repair_route(plan, _recipe_v2())   # Owner answer 8 (switch repair_recipe_v2)
    if route == "outfit_cues":
        _skill_outfit_cues(au, d, card)
        return
    if plan and ((config(d).get("bands_live") and plan["size"] == "one_part") or route == "more_cues"):   # R-FIX-SIZE close miss: the scene stays, one more US cue than a normal frame
        a = build_audit(card, d, mode="keep", source_score=None, max_cues=int(config(d)["max_cues"]) + 1)
        a["policy"], a["counter"] = "usr_repair_more_cues", None
        if route == "more_cues":
            a["cue_repair"] = {"kind": "cue"}
        au["audit"] = a
        au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
        _queue_edit(au, d)
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "repair_more_cues", "changes": [c["label"] for c in a["changes"]]})
        return
    if plan:   # R-FIX-SIZE: a USR repair always changes the package; no frame score needed
        done = _skill_one_part(au, d, card, plan) if plan["size"] == "one_part" else _skill_swap(au, d, card, None, "USR repair: the whole package (R-FIX-SIZE)", "usr_repair_full")
        if not done:
            _skill_keep(au, d, card, None)
        return
    score, bar = _source_us(card)
    if score is not None and score < bar and config(d).get("swap_first_frame") and not config(d).get("bands_live"):
        if not _skill_swap(au, d, card, score, f"source read US {score} < {bar} (R-SWAP)", "us_under_bar_swap", us_bar=bar):
            _skill_keep(au, d, card, None)
        return
    au.update(status="awaiting_source_score", awaiting_since=_now())   # R-SWAP: the Producer scores the frame it just picked; _decide then fixes the look
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "awaiting_source_score", "frame": dst.name})


def start(ec_id: str, *, by: str, request_id: str, job_id: str = "", frame_path: str = "", test_id: str = "",
          dry_run: bool = False, force: bool = False) -> dict:
    """v215: frame_path optional. The audit first gets the SOURCE first frame scored (attempt 0, keep-original gate), then
    picks keep / vault / discovery and makes ONE edit (face swap + changes) from the source frame + identity ref."""
    card = _card(ec_id)
    if frame_path and (not str(frame_path).lower().endswith(_IMG) or not any(os.path.normpath(str(frame_path)).startswith(r + os.sep) for r in FRAME_ROOTS)):
        raise Refused("frame_path must be a .jpg/.png/.webp in the job folder (/home/reels/.dot-bridge/work/<job>/output|work|input),"
                      " /var/lib/reel-sources or the jobs folder; or leave it out (v215: the audit makes ONE edit from the source"
                      " first frame + her identity photo)")
    if dry_run:   # read-only: no lock, nothing written
        d = load()
        cfg = config(d)
        bm, n = below_mode(d, str(card.get("profile_id") or ""))
        k = build_audit(card, d, mode="keep", source_score=KEEP_ORIGINAL_MIN)
        b = build_audit(card, d, mode=bm)
        sw = bool(frame_path)
        if cfg.get("skill_flow"):
            return {"dry_run": True, "enabled": cfg["enabled"], "ec_id": ec_id, "skill_flow": True,
                    "flow": "1) Producer-picked source frame (frame_path; none -> awaiting_frame_pick, never frame 0), scored by the Producer (attempt 0; a USR repair or a read under the US bar skips this);"
                            " 2) Nano Banana 2.1: the source scene + 2-3 US cues; under 50, static, not a story: the background too (R-SWAP); 3) frame score 75, up to 3 frames, then the source is skipped; a person's pick goes on (R-FRAME-BAR, R-PERSON-PICK); 4) body step: BODY NONE or one level;"
                            " 5) the Analyst clears the final frame + free face check; first-frame OK except a person's pick; 6) video row",
                    "status_if_started": "awaiting_frame_pick" if not sw else "awaiting_source_score",
                    "audit": k, "prompt_preview": skill_swap_prompt(k, [])}
        return {"dry_run": True, "enabled": cfg["enabled"], "ec_id": ec_id, "one_edit": not sw,
                "flow": (f"1) the Analyst scores the source's own first frame (attempt 0); 2) >= {KEEP_ORIGINAL_MIN} -> keep, else"
                         f" {b['mode']} (under-70 Reel {n} on this account; discovery every {cfg['discovery_every']}); 3) ONE edit"
                         f" ({'her swapped frame alone' if sw else 'identity photo + source frame'}); 4) the 70 gate, max {MAX_REDOS} redos"),
                "if_source_75_plus": k, "if_source_under_75": b, "audit": b,
                "instructions_if_75_plus": instructions(k, [], sw), "instructions": instructions(b, [], sw)}
    with _flock(LOCK):
        d = load()
        cfg = config(d)
        if not cfg["enabled"]:
            return {"status": "off", "ec_id": ec_id, "next": "The USR first-frame audit is off (marketing_usr_frame_config enabled=false):"
                    " make the first frame and go to Kling exactly as before."}
        skill = bool(cfg.get("skill_flow"))
        for au in d["audits"].values():
            if au["ec_id"] == ec_id and au.get("job_id", "") == job_id and not force:
                if skill and frame_path and au.get("status") == "awaiting_frame_pick":
                    if not _frame_pick_here(frame_path):
                        _queue_frame_pick(au, d, frame_path, by)
                        _save(d)
                        kick("frame pick queued " + au["audit_id"])
                        return {"frame_pick_queued": True, **compact(au)}
                    _skill_begin(au, d, frame_path)
                    _save(d)
                    kick("frame picked " + au["audit_id"])
                    return {"frame_picked": True, **compact(au)}
                return {"existing": True, **compact(au)}
        import remake_ok as RO   # R-REMAKE-OK (Vincent 2026-11-07 "No i will approve them in review")
        ok_r, why_r = RO.check(ec_id, "first_frame", source_url=str(card.get("source_url") or ""), job_id=str(job_id or ""))   # newversion-1110
        if not ok_r:
            raise Refused(why_r)
        aid = "UFA-" + secrets.token_hex(6)
        code = _code(card.get("source_url") or "")
        au = {"audit_id": aid, "ec_id": ec_id, "job_id": job_id, "test_id": test_id or str((card.get("assignment") or {}).get("test_id") or ""),
              "profile_id": str(card.get("profile_id") or ""), "cluster": str(card.get("strategy_cluster") or ""), "stage": card.get("stage"),
              "source": {"url": card.get("source_url"), "code": code}, "frame_path": frame_path or "", "swapped_input": bool(frame_path),
              "audit": None, "source_frame": None, "source_score": None, "attempts": [], "feedback": [], "version": "v215",
              "status": "queued_source", "flags": [], "created_at": _now(), "by": by, "request_id": request_id}
        if skill and not frame_path:     # [Coder 2026-11-03] never frame 0: wait for the Producer's pick
            au.update(status="awaiting_frame_pick", skill_flow=True, swapped_input=False, awaiting_since=_now(), version="skill")
            d["audits"][aid] = au
            d["log"].append({"at": _now(), "audit_id": aid, "event": "awaiting_frame_pick", "ec_id": ec_id, "by": by})
            _save(d)
            return {**compact(au), "next": _pick_next()}   # workerprompt-1202: the plan's start frame when worker prompts are on
        if skill and frame_path and not _frame_pick_here(frame_path):
            au.update(status="awaiting_frame_pick", skill_flow=True, swapped_input=False, awaiting_since=_now(), version="skill")
            d["audits"][aid] = au
            d["log"].append({"at": _now(), "audit_id": aid, "event": "awaiting_frame_pick", "ec_id": ec_id, "by": by})
            _queue_frame_pick(au, d, frame_path, by)
            _save(d)
            kick("frame pick queued " + aid)
            return {"frame_pick_queued": True, **compact(au)}
        d["audits"][aid] = au
        if skill:
            _skill_begin(au, d, frame_path)
            d["log"].append({"at": _now(), "audit_id": aid, "event": "audit_started", "ec_id": ec_id, "phase": "skill_swap", "by": by})
            _save(d)
            kick("audit " + aid)
            return compact(au)
        d["log"].append({"at": _now(), "audit_id": aid, "event": "audit_started", "ec_id": ec_id, "phase": "source_score", "by": by})
        _save(d)
    kick("audit " + aid)
    return compact(au)


def _decide(au: dict, d: dict, score: int | None, why: str) -> None:
    """After the source score (or its timeout): fix the mode, build the changes, queue the ONE edit."""
    card = _card(au["ec_id"])
    if au.get("skill_flow"):   # R-SWAP: the live flow (the Coder's Nov 3 skill flow skipped this step until Vincent's "Yeah fix the gap", 2026-11-09)
        if score is None and "usr_source_unscored" not in au["flags"]:
            au["flags"].append("usr_source_unscored")
        pp = _person_pick(card) if config(d).get("bands_live") else None
        if pp:   # R-PERSON-PICK: set before any branch, so a story-background pick also skips the tick and the 75 stop
            au["person_pick"] = {"by": pp.get("by"), "at": pp.get("at")}
        if _straight_copy(au, card):   # [Coder 2026-11-10 straight]
            _skill_straight(au, d, card, score)
            return
        if au.get("story_background"):   # R-SWAP (Vincent 2026-11-09 ~13:20 ICT): a skit's story background stays at any score: Scarlett in, up to 2 subtle US props
            d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "story_background_keep", "source_score": score})
            _skill_keep(au, d, card, score)
            return
        if config(d).get("bands_live"):   # nobody is asked: keep + cues, a background swap only when it cannot break the scene
            if score is not None and score < SWAP_BELOW and _camera_kind(card) == "static" and not _story_scene(card) and _skill_background(au, d, card, score):
                return
            _skill_keep(au, d, card, score)
            return
        if score is not None and score < KEEP_ORIGINAL_MIN and config(d).get("swap_first_frame") and _skill_swap(au, d, card, score, why, "frame_under_bar_swap"):
            return
        _skill_keep(au, d, card, score)
        return
    n = None
    if score is not None and score >= KEEP_ORIGINAL_MIN:
        mode = "keep"
    elif score is None:
        mode = "keep"
        if "usr_source_unscored" not in au["flags"]:
            au["flags"].append("usr_source_unscored")
    elif config(d).get("swap_first_frame") and config(d).get("look_library"):
        # v220: under 70 -> swap first frame on the Grok Producer's Higgsfield (image job prepped by core/reel_factory.py)
        import reel_factory as RF
        a = RF.swap_plan(card, pick_no=1, source_score=score)
        a["counter"] = None
        au["audit"] = a
        au["swap_image_model"] = config(d).get("swap_image_model") or "nano_banana_2_1"
        au["version"] = "v220"
        _queue_edit(au, d)     # v229: provider_order (Higgsfield first -> awaiting_image_generation)
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": "swap", "source_score": score, "why": why[:200],
                         "changes": [c["label"] for c in a["changes"]], "picks": a.get("picks")})
        return
    elif config(d).get("look_library"):
        mode, n = below_mode(d, au.get("profile_id") or "")
        d.setdefault("counters", {})[au.get("profile_id") or "-"] = n
    else:   # [Coder 2026-11-03] no look-library outfit/background swap by default: source look kept, US cues added
        mode = "keep"
    a = build_audit(card, d, mode=mode, source_score=score)
    a["counter"] = n
    au["audit"] = a
    au.setdefault("swap_image_model", config(d).get("swap_image_model") or "nano_banana_2_1")   # v229: the Higgsfield image model
    _queue_edit(au, d)     # v229: Higgsfield first (awaiting_image_generation); WaveSpeed after a failure / timeout
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "mode", "mode": a["mode"], "source_score": score, "why": why[:200],
                     "changes": [c["label"] for c in a["changes"]]})


SKIP_OK_WORD = "owner-approved-skip"
SKIP_REFUSED = ("R-FRAME-BAR (Vincent 2026-11-07 \"Yes, fix all\"): the USR first-frame audit runs BEFORE any paid video. Do not skip it: "
                "start it with your swapped frame (marketing_usr_frame_audit action=start, ec_id, job_id, frame_path) and save its score "
                "(marketing_usr_frame_score_save, 75+). The Higgsfield video row opens only after that. A skipped audit leaves the row at "
                "awaiting_ref and the attach is refused (EC32, Nov 5: 126 credits, never attached). Owner override: "
                + SKIP_OK_WORD + " in the reason.")


def skip(ec_id: str, *, reason: str, by: str, request_id: str, job_id: str = "") -> dict:
    """The Producer declares the audit skipped (image model unavailable ...): flag usr_frame_skipped, Kling goes on.
    2026-11-07: refused on a Reel job (job_id) unless the reason carries the owner's override word (SKIP_REFUSED says why)."""
    if job_id and SKIP_OK_WORD not in str(reason or "").lower():
        raise Refused(SKIP_REFUSED)
    with _flock(LOCK):
        d = load()
        au = next((x for x in d["audits"].values() if x["ec_id"] == ec_id and x.get("job_id", "") == job_id
                   and x["status"] not in STATUSES), None)
        if not au:
            aid = "UFA-" + secrets.token_hex(6)
            au = d["audits"][aid] = {"audit_id": aid, "ec_id": ec_id, "job_id": job_id, "attempts": [], "feedback": [], "flags": [],
                                     "created_at": _now(), "by": by, "request_id": request_id, "audit": None, "source": {}}
        _resolve(au, "skipped", "usr_frame_skipped", reason or "skipped by the Producer", d)
        _save(d)
    kick("skip " + au["audit_id"])
    return compact(au)


def _resolve(au: dict, status: str, flag: str | None, why: str, d: dict) -> None:
    if status in ("pass", "flagged") and au.get("skill_flow") and not au.get("body_image") and config(d).get("body_match"):   # [Coder 2026-11-10] config body_match, default off
        # [Coder 2026-11-03] skill step 3: the accepted swap frame gets the Seedream 5.0 Pro body match before it is the ref pic
        imaged = [x for x in au["attempts"] if x.get("image")]
        scored = [x for x in imaged if x.get("score") is not None]
        if imaged:
            pick = max(scored, key=lambda x: x["score"]) if scored else imaged[-1]
            au.update(status="awaiting_body_generation", awaiting_since=_now(), swap_pick=pick["n"], body_final={"status": status, "flag": flag, "why": why[:400]})
            d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "awaiting_body_match", "swap_attempt": pick["n"], "why": why[:200]})
            return
    au["status"], au["resolved_at"], au["resolution"] = status, _now(), why[:500]
    if "usr_frame_unscored_blocked" in (au.get("flags") or []):   # 2026-11-07: the block ends with a real score
        au["flags"] = [f for f in au["flags"] if f != "usr_frame_unscored_blocked"]
        au["was_unscored_blocked"] = au.get("blocked_unscored_at") or True
    if flag and flag not in au["flags"]:
        au["flags"].append(flag)
    scored = [x for x in au["attempts"] if x.get("score") is not None and x.get("image")]
    imaged = [x for x in au["attempts"] if x.get("image")]          # v220: a failed Higgsfield try has no image
    if status in ("pass", "flagged") and imaged:
        pick = max(scored, key=lambda x: x["score"]) if scored else imaged[-1]
        au["chosen_attempt"] = pick["n"]
        au["ref_pic"] = pick["image"]
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": status, "flag": flag, "why": why[:300],
                     "scores": [x.get("score") for x in au["attempts"]]})


FINAL_NEXT = (f"FINAL CHECK (Analyst ONLY — Producer/Reel Worker NEVER scores final_check) of the frame that goes to the paid video: compare scene/pose/framing with the source frame (attempt 0), and compare face/hair/body strictly with {_N1}'s Brand Core references (locked body_front.png is the SOLE body-size truth — NEVER compare bust size against the source woman in attempt 0). Score it as usual and list every"
              f" problem in must_keep_missing, in these words: 'face not {_N1}', 'body too small' whenever her bust/chest is visibly smaller or flatter than {_N1}'s locked Brand Core ref picture (body_front.png) — even if the source woman was flat-chested, 'body too big' ONLY when clearly cartoonish, unnatural, or distorted far beyond {_N1}'s locked ref picture (body_front.png) — calibrated ~200%-300% natural-gravity parity matching body_front.png PASSES even if fuller than attempt 0; on oversized hoodies/baggy crewneck sweatshirts or strapped/structured plot_costume outfits where loose fabric hides contour or inpainting would warp straps, BODY NONE / natural loose-garment drape PASSES, 'wrong hair' only when plainly another colour (red, ginger, black, platinum); warmer, cooler, lighter or golden honey-brown from the light passes: note it, don't fail it, 'setting changed', 'no US cue'. Any entry, a feedback starting FINAL CHECK FAIL, or a score under 75 (not on a person's pick) stops the video.")


def _begin_final(au: dict, d: dict, image: str, *, edited: bool, hid: str = "", model: str = "") -> int:
    """USR rework: the final frame (after the body step, or the same frame when no edit was needed) is a new attempt the Analyst must clear; no links until then."""
    n = max([int(x.get("n") or 0) for x in au.get("attempts") or []] + [0]) + 1
    au["attempts"].append({"n": n, "image": str(image), "provider": "final_check", "model": model, "created_at": _now(), "higgsfield_job_id": hid or f"final-{au['audit_id']}-{n}"})
    au.update(status="awaiting_score", final_attempt=n, final_edited=bool(edited), awaiting_since=_now())
    au.pop("face_check", None)
    au["flags"] = [f for f in au.get("flags") or [] if f != "usr_frame_unscored_blocked"]
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "final_check_started", "attempt": n, "edited": bool(edited)})
    return n


def _final_fail(au: dict, d: dict, at: dict, why: str) -> None:
    pre = next((x for x in au["attempts"] if x.get("n") == au.get("swap_pick") and x.get("image")), None)
    if au.get("final_edited") and pre and not au.get("final_fallback"):   # one way back: the frame before the body edit, already paid for
        au["final_fallback"] = True
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "final_fallback", "why": why[:300]})
        _begin_final(au, d, pre["image"], edited=False)
        return
    n = at["n"]
    _resolve(au, "flagged", "usr_frame_final_failed", f"final frame {n} failed: {why}"[:480], d)
    au["chosen_attempt"], au["ref_pic"] = n, at["image"]


FINAL_FAIL_WORDS = re.compile(r"\bFINAL\s+CHECK\s*:?\s*FAIL", re.I)   # Coder 2026-11-09: a fail written in the feedback passed on a person's pick (UFA-3ffbf171e1dc)


def _final_maybe(au: dict, d: dict) -> bool:
    """Needs the face result and the Analyst's answer. A face fail decides at once; everything else waits. Refuses when unsure: money."""
    n = au.get("final_attempt")
    at = next((x for x in au["attempts"] if x.get("n") == n), None)
    if not at or au.get("status") != "awaiting_score":
        return False
    cfg = config(d)
    fc = au.get("face_check") if (au.get("face_check") or {}).get("attempt") == n else None
    if fc and not fc.get("ok"):
        _final_fail(au, d, at, str(fc.get("why") or "face check failed"))
        return True
    if at.get("score") is None or (cfg.get("face_check") and not fc):
        return False
    miss = at.get("must_keep_missing") or []
    if FINAL_FAIL_WORDS.search(str(at.get("feedback") or "")):   # the Analyst's written verdict stops the video for every Reel, also a person's pick
        _final_fail(au, d, at, "the Analyst's verdict: " + str(at.get("feedback") or "")[:300])
        return True
    _ac = _action_clothing_miss(au, at)   # workerprompt-1202: the clothing the action uses must be in the frame, also on a person's pick
    if _ac:
        _final_fail(au, d, at, _ac)
        return True
    pick = au.get("person_pick")
    if pick:   # the score and the cue never stop a person's pick; face, body and setting still do
        miss = [m for m in miss if "cue" not in str(m).lower()]
    if (pick or int(at["score"]) >= US_FIT_MIN) and not miss:
        _resolve(au, "pass", None, f"final frame {n} scored {at['score']}, face distance {(fc or {}).get('distance')}, nothing missing", d)
        au["chosen_attempt"], au["ref_pic"] = n, at["image"]
        return True
    _final_fail(au, d, at, (f"score {at['score']}" if int(at["score"]) < US_FIT_MIN else "") + (" ".join(["; missing:"] + [str(x) for x in miss]) if miss else ""))
    return True


FINAL_FROM = "2026-11-08"   # older audits belong to Reels already made; only live jobs are touched


def _live_jobs_by_ec() -> dict:
    """[coder-1112 rebind] {ec_id: [live job ids]} from the bridge queue (read-only). Empty on any error."""
    try:
        import higgsfield_step as HF
        out = {}
        for j in HF._live_jobs():
            for c in j["cards"]:
                out.setdefault(str(c["ec_id"]), []).append(j["job_id"])
        return out
    except Exception:  # noqa: BLE001
        return {}


def _rebind_live(au: dict, d: dict, live_by_ec: dict, log=print) -> bool:
    """[coder-1112 rebind] A passed frame whose own job ended (the -ff frame job) follows the ONE live job of the same EC (the
    -render job), so its free final check runs. Hand rebinds were needed Nov 9 x2, Nov 10, Nov 12. More than one live job = left alone."""
    jobs = [j for j in live_by_ec.get(str(au.get("ec_id") or ""), []) if j != au.get("job_id")]
    if len(jobs) != 1:
        return False
    old = au.get("job_id")
    au["job_id"] = jobs[0]
    au.setdefault("rebinds", []).append({"from": old, "to": jobs[0], "at": _now(), "by": "final_backfill"})
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "rebind_live_job", "from": old, "to": jobs[0]})
    log(f"rebind {au['audit_id']} {au['ec_id']}: {old} -> {jobs[0]}")
    return True


def _final_backfill(cfg: dict, log=print, limit: int = 10) -> int:
    """A frame passed before the final check existed goes through it before any video, automatically. No person is asked. One pass per audit."""
    if not cfg.get("final_check"):
        return 0
    n = 0
    live_by_ec = _live_jobs_by_ec()
    with _flock(LOCK):
        d = load()
        for au in d["audits"].values():
            if n >= limit:
                break
            if (au.get("status") != "pass" or not au.get("skill_flow") or au.get("final_attempt") or not au.get("ref_pic")
                    or str(au.get("created_at") or "") < FINAL_FROM or not Path(str(au["ref_pic"])).is_file()):
                continue
            if not _job_live(au.get("job_id") or "") and not _rebind_live(au, d, live_by_ec, log):
                continue
            try:
                pp = _person_pick(_card(au["ec_id"]))
            except Exception:  # noqa: BLE001
                pp = None
            if pp:
                au["person_pick"] = {"by": pp.get("by"), "at": pp.get("at")}
            au["body_image"] = au.get("body_image") or str(au["ref_pic"])   # this frame is final as it is: no body step after the check
            _begin_final(au, d, str(au["ref_pic"]), edited=False)
            d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "final_backfill"})
            log(f"final check backfill {au['audit_id']} {au['ec_id']}")
            n += 1
        if n:
            _save(d)
    return n


def _face_checks(cfg: dict, log=print) -> int:
    """Host runner. A check that cannot run leaves the audit waiting and flagged: no links."""
    if not cfg.get("face_check"):
        return 0
    n = 0
    for au in [a for a in load()["audits"].values() if a.get("status") == "awaiting_score" and a.get("final_attempt") and (a.get("face_check") or {}).get("attempt") != a.get("final_attempt")]:
        at = next((x for x in au["attempts"] if x.get("n") == au["final_attempt"]), {})
        try:
            import face_check as FC
            import models as _MD
            with _MD.working_for(_MD.for_audit(au, _card_safe(au))):   # [models-1111] against HER references
                dist = FC.distance(str(at.get("image")))
                _nm = _MD.name_now()
            res = {"attempt": at.get("n"), "distance": dist, "at": _now(), "ok": dist is not None and dist <= float(cfg["face_max_distance"])}
            if not res["ok"]:
                res["why"] = "no clear face in the frame" if dist is None else f"face is not {_nm} (distance {dist} > {cfg['face_max_distance']})"
        except Exception as exc:  # noqa: BLE001
            with _flock(LOCK):
                d = load()
                cur = d["audits"][au["audit_id"]]
                if "usr_face_check_down" not in cur["flags"]:
                    cur["flags"].append("usr_face_check_down")
                    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "face_check_down", "why": f"{type(exc).__name__}: {str(exc)[:200]}"})
                    _save(d)
            log(f"face check down {au['audit_id']}: {exc}")
            continue
        with _flock(LOCK):
            d = load()
            cur = d["audits"][au["audit_id"]]
            if cur.get("final_attempt") != at.get("n") or cur.get("status") != "awaiting_score":
                continue
            cur["face_check"] = res
            cur["flags"] = [f for f in cur["flags"] if f != "usr_face_check_down"]
            d["log"].append({"at": _now(), "audit_id": cur["audit_id"], "event": "face_checked", **{k: res.get(k) for k in ("attempt", "distance", "ok")}})
            _final_maybe(cur, d)
            _save(d)
        n += 1
    return n


def _late_apply(au: dict, d: dict) -> bool:
    """v246 item 5: apply recorded late scores. (a) Timeout-flagged audit (resolution 'no Analyst score within ...'): a late score
    >= US_FIT_MIN for the frame that went on (chosen_attempt), every must-keep object present -> status pass, flag
    usr_frame_flagged -> usr_frame_late_pass. Never re-routes: a late score of another frame is only recorded. (b) A kept look whose
    source score timed out (usr_source_unscored): a late source score >= KEEP_ORIGINAL_MIN clears that flag (keep confirmed); under
    the bar the flag stays and the note says so. Returns True when something changed."""
    changed = False
    for ls in au.get("late_scores") or []:
        if ls.get("applied"):
            continue
        n, v = int(ls.get("attempt") or 0), int(ls.get("score") or 0)
        if n == 0:
            if "usr_source_unscored" in (au.get("flags") or []):
                if v >= KEEP_ORIGINAL_MIN and (au.get("audit") or {}).get("mode") == "keep":
                    au["flags"] = [f for f in au["flags"] if f != "usr_source_unscored"]
                    ls["applied"] = f"source scored {v} >= {KEEP_ORIGINAL_MIN} after the timeout: kept look confirmed"
                else:
                    ls["applied"] = f"source scored {v} after the timeout ({'>=' if v >= KEEP_ORIGINAL_MIN else '<'} {KEEP_ORIGINAL_MIN}): recorded, look unchanged"
            else:
                ls["applied"] = "recorded"
        elif au.get("status") == "flagged" and str(au.get("resolution") or "").startswith(LATE_FLAG_PREFIX):
            at = next((x for x in au["attempts"] if x["n"] == n), {})
            if n == au.get("chosen_attempt") and v >= US_FIT_MIN and not at.get("must_keep_missing"):
                au["status"] = "pass"
                au["flags"] = [f for f in au["flags"] if f != "usr_frame_flagged"] + ["usr_frame_late_pass"]
                au["resolution"] = (f"attempt {n} scored {v} >= {US_FIT_MIN} after the {au.get('resolution', '')[:60]} flag:"
                                    " late score kept (v246), the frame that went on passes")[:500]
                au["late_resolved_at"] = _now()
                ls["applied"] = "pass"
                d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "late_pass", "attempt": n, "score": v})
            else:
                why = ("another frame than the one that went on" if n != au.get("chosen_attempt") else
                       f"{v} < {US_FIT_MIN}" if v < US_FIT_MIN else "must-keep objects missing")
                ls["applied"] = f"recorded, still flagged ({why})"
        else:
            ls["applied"] = "recorded"
        changed = True
    return changed


def reconcile_late(log=print) -> list:
    """v246: re-apply recorded late scores (EC03's 80 of Oct 29 and any other dropped one). Idempotent (late_scores[].applied)."""
    done = []
    with _flock(LOCK):
        d = load()
        for au in d["audits"].values():
            before = au.get("status")
            if au.get("late_scores") and any(not x.get("applied") for x in au["late_scores"]) and _late_apply(au, d):
                done.append({"audit_id": au["audit_id"], "ec_id": au.get("ec_id"), "before": before, "after": au.get("status"),
                             "late": [{k: x.get(k) for k in ("attempt", "score", "applied")} for x in au["late_scores"]]})
        if done:
            _save(d)
    for x in done:
        log(f"late score applied {x['audit_id']} {x['ec_id']}: {x['before']} -> {x['after']}")
    return done


def score(audit_id: str, attempt: int, *, value: int | None, breakdown: dict | None, feedback: str, by: str, request_id: str,
          must_keep_missing: list | None = None) -> dict:
    """Analyst US-fit score of one ref pic (us-culture-rubric, still-frame axes). Gate: >= US_FIT_MIN (75) pass; under it redo (max 2); then best + flag."""
    parts = {}
    if breakdown:
        for k, v in breakdown.items():
            ax = _AX_ALIAS.get(str(k).lower())
            if not ax:
                raise Refused("breakdown keys: cultural_specificity (0-25), western_aesthetic (0-15), persona (0-10)")
            parts[ax] = max(0, min(int(v), STILL_AXES[ax]))
    if value is None:
        if set(parts) != set(STILL_AXES):
            raise Refused("pass score (0-100) or all three breakdown axes")
        value = round(sum(parts.values()) * 100 / sum(STILL_AXES.values()))
    value = int(value)
    if not 0 <= value <= 100:
        raise Refused("score must be 0-100")
    with _flock(LOCK):
        d = load()
        au = d["audits"].get(audit_id)
        if not au:
            raise Refused(f"unknown audit {audit_id}")
        if int(attempt) == 0:   # v215 keep-original gate: the source's own first frame (outfit + background)
            if not au.get("source_frame"):
                raise Refused(f"audit {audit_id} has no source frame to score (attempt 0); status {au.get('status')}")
            if au.get("source_score") is not None:
                return {"replayed": True, **compact(au)}
            au["source_score"] = value
            au["source_scoring"] = {"breakdown": parts or None, "feedback": str(feedback or "")[:1000], "scored_by": by,
                                    "scored_at": _now(), "score_request_id": request_id}
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "source_scored", "attempt": 0, "score": value, "by": by})
            if au["status"] == "awaiting_source_score":
                _decide(au, d, value, f"source first frame scored {value} ({'>=' if value >= KEEP_ORIGINAL_MIN else '<'} {KEEP_ORIGINAL_MIN})")
            else:
                au.setdefault("late_scores", []).append({"attempt": 0, "score": value, "at": _now()})
                _late_apply(au, d)                 # v246: a late source score is kept
            _save(d)
            kick("source score " + audit_id)
            return compact(au)
        at = next((x for x in au["attempts"] if x["n"] == int(attempt)), None)
        if not at:
            raise Refused(f"audit {audit_id} has no attempt {attempt}")
        if au.get("status") == "awaiting_body_generation" and str(feedback or "").strip().upper().startswith("BODY NONE"):
            if at["n"] != au.get("swap_pick") or not at.get("image"):
                raise Refused(f"BODY NONE is for the accepted frame, attempt {au.get('swap_pick')}")
            au.update(body_image=at["image"], body_skipped=str(feedback)[:300], body_pick=at["n"])
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "body_none", "by": by, "why": str(feedback)[:300]})
            _begin_final(au, d, at["image"], edited=False)
            _save(d)
            kick("body none " + audit_id)
            return compact(au)
        if at.get("score") is not None:
            return {"replayed": True, **compact(au)}
        if au.get("final_attempt") == at["n"] and au.get("status") == "awaiting_score" and _worker_on():
            import worker_prompt as WP
            if WP.action_clothing(feedback) is None:
                raise Refused(
                    f"final_check (attempt {at['n']}) is for the Analyst only and must include "
                    "'ACTION CLOTHING: OK' or 'ACTION CLOTHING: MISSING <piece>' in feedback "
                    "(Producer/Reel Worker must never call marketing_usr_frame_score_save on final_check)"
                )
        missing = [str(x)[:80] for x in (must_keep_missing or []) if str(x).strip()][:12]
        at.update({"score": value, "breakdown": parts or None, "feedback": str(feedback or "")[:1000], "scored_by": by,
                   "scored_at": _now(), "score_request_id": request_id, "must_keep_missing": missing})
        d["log"].append({"at": _now(), "audit_id": audit_id, "event": "scored", "attempt": at["n"], "score": value, "by": by,
                         "must_keep_missing": missing})
        if au.get("final_attempt") == at["n"] and au["status"] == "awaiting_score":
            _final_maybe(au, d)
        elif au["status"] in STATUSES:
            au.setdefault("late_scores", []).append({"attempt": at["n"], "score": value, "at": _now()})
            _late_apply(au, d)                     # v246: a score after the 30-min flag is kept (never dropped)
        elif (au.get("audit") or {}).get("mode") == "swap" and (au["status"] != "awaiting_score" or at["n"] != len(au["attempts"])):
            au.setdefault("late_scores", []).append({"attempt": at["n"], "score": value, "at": _now()})   # v220: an older try
        elif (au.get("audit") or {}).get("mode") == "swap":     # v220: 70 + must-keep objects; 1 retry per pick, then next pick
            if value >= US_FIT_MIN and not missing:
                _resolve(au, "pass", None, f"swap attempt {at['n']} scored {value} >= {US_FIT_MIN}, must-keep objects present", d)
            else:
                fb = str(feedback or f"score {value} < {US_FIT_MIN}")
                if missing:
                    fb += " | MISSING must-keep objects: " + ", ".join(missing)
                _swap_next(au, d, fb)
        elif value >= US_FIT_MIN:
            _resolve(au, "pass", None, f"attempt {at['n']} scored {value} >= {US_FIT_MIN}", d)
        elif len(au["attempts"]) - 1 < MAX_REDOS:
            au["feedback"].append(str(feedback or f"score {value} < {US_FIT_MIN}: make the US cues clearer"))
            if config(d).get("bands_live"):
                _rotate_cues(au, d)
            _queue_edit(au, d)     # v229: the redo follows provider_order too
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "redo", "attempt": at["n"] + 1, "after_score": value})
        else:
            best = max((x for x in au["attempts"] if x.get("score") is not None), key=lambda x: x["score"])
            if config(d).get("bands_live") and au.get("person_pick"):   # a person's pick is not skipped and nobody is asked again; face and body still get checked
                _resolve(au, "flagged", "usr_frame_person_pick_under_bar", f"person's pick: best of {len(au['attempts'])} frames {best['score']}, goes on", d)
            elif config(d).get("bands_live"):   # no question, no video: the source is skipped and production moves on
                _resolve(au, "skipped", "usr_frame_under_bar_skip", f"{len(au['attempts'])} frames all < {US_FIT_MIN}; best {best['score']}: source skipped, 0 video credits", d)
            else:
                _resolve(au, "flagged", "usr_frame_flagged",
                         f"{len(au['attempts'])} attempts all < {US_FIT_MIN} (max {MAX_REDOS} redos); best attempt {best['n']} = {best['score']}", d)
        _save(d)
    kick("score " + audit_id)
    return compact(au)


def compact(au: dict, link: bool = False) -> dict:
    out = {k: au.get(k) for k in ("audit_id", "ec_id", "job_id", "test_id", "status", "flags", "resolution", "chosen_attempt", "ref_pic",
                                  "created_at", "resolved_at", "version", "swapped_input", "source_score", "edit_provider",
                                  "higgsfield_failures", "final_attempt", "face_check")}
    out["source_frame"] = {"attempt": 0, "image": au.get("source_frame"), "score": au.get("source_score"),
                           "feedback": (au.get("source_scoring") or {}).get("feedback"), "vault_id": au.get("source_vault_id")} if au.get("source_frame") else None
    out["attempts"] = [{k: x.get(k) for k in ("n", "image", "provider", "model", "score", "feedback", "cost_usd", "created_at", "vault_id", "error",
                                              "pick_no", "picks", "higgsfield_job_id", "must_keep_missing", "fallback_from",
                                              "higgsfield_failure")}
                       for x in au.get("attempts") or []]
    if au.get("status") == "awaiting_source_score" and au.get("skill_flow"):
        out["next"] = SKILL_SCORE_NEXT.format(aid=au.get("audit_id"))
    if au.get("status") == "awaiting_score" and au.get("final_attempt"):
        out["next"] = _final_next_for(au)
    if (au.get("audit") or {}).get("mode") == "swap":     # v220
        try:
            import reel_factory as RF
            out["test_label"] = RF.test_label(au.get("test_id"))
            out["must_keep"] = RF.must_keep_names((au.get("audit") or {}).get("brief_code"))
        except Exception:
            pass
        out["swap_image_model"] = au.get("swap_image_model")
    if au.get("audit"):
        a = au["audit"]
        out["audit"] = {k: a.get(k) for k in ("mode", "policy", "cluster", "source_score", "changes", "keep", "notes", "best_vault", "lessons_version")}
    out.setdefault("next", {"awaiting_image_generation": "v229 Higgsfield first: Grok Producer - bridge_higgsfield_jobs(job_id) has the"
                                                " step=first_frame row (swap: refs identity + outfit + background + key objects,"
                                                " prompt from the Reel brief; keep / vault / discovery: identity photo + source frame"
                                                " and the one-edit prompt; Nano Banana 2.1 params): generate it on your Higgsfield"
                                                " connector and bridge_higgsfield_attach(step=first_frame); the Analyst then scores it."
                                                " Higgsfield fails: attach failed=true + reason, then make it again. No WaveSpeed fallback: Reels are Higgsfield only.",
                   "queued_source": "the server is taking the source Reel's own first frame (about 1 min): check marketing_usr_frame_status again",
                   "awaiting_source_score": "waiting for the US-fit score of the SOURCE frame (the Producer scores the frame it picked: score_save attempt=0): the scene stays"
                                            " with 2-3 US cues at any score; under 50 on a static camera and not a story: background swap only; nobody is asked; no score"
                                            " within score_wait_min = keep, flagged usr_source_unscored",
                   "queued_generation": "the server makes the ref pic on WaveSpeed (about 1 min; the Higgsfield fallback, or"
                                        " provider_order with wavespeed first): check marketing_usr_frame_status again",
                   "generating": "the ref pic is being made: check again in 30-60 s",
                   "awaiting_score": "waiting for the Analyst's US-fit score (marketing_usr_frame_score_save); still unscored after score_wait_min"
                                     " = BLOCKED (R-FRAME-BAR 75, flag usr_frame_unscored_blocked): no paid video until it is scored",
                   "pass": "use ref_pic as the first frame: bridge_grok_kling_upload(path=ref_pic) -> image_1 of Kling 4.0 Omni (pass ec_id to bridge_grok_kling)",
                   "flagged": "go on with ref_pic (best-scoring frame, flagged usr_frame_flagged): bridge_grok_kling_upload(path=ref_pic) -> image_1",
                   "skipped": "skipped (flag usr_frame_skipped): there is no ref pic, so the Higgsfield video row stays awaiting_ref;"
                              " start a new audit with your frame (action=start, frame_path) before any paid video"}.get(au.get("status")))
    if link and au.get("ref_pic"):
        try:
            out["ref_pic_link"] = media_link(au["ref_pic"])["url"]
        except Exception as exc:
            out["ref_pic_link_error"] = str(exc)[:200]
    if link and out["source_frame"]:
        try:
            out["source_frame"]["link"] = media_link(au["source_frame"])["url"]
        except Exception:
            out["source_frame"]["link"] = None
    if au.get("frame_pick_pending"):   # [Coder 2026-11-09]
        out["frame_pick_pending"] = au["frame_pick_pending"]
        out["next"] = "The frame pick is queued for the host runner (under a minute). Poll marketing_usr_frame_status(ec_id); do not call start again."
    elif au.get("frame_pick_error") and au.get("status") == "awaiting_frame_pick":
        out["frame_pick_error"] = au["frame_pick_error"]
        out["next"] = "The last frame pick failed (frame_pick_error). Fix the file and call marketing_usr_frame_audit(action=start, ec_id, job_id, frame_path=<file>) again."
    if link:
        for x, y in zip(out["attempts"], au.get("attempts") or []):
            try:
                x["link"] = media_link(y["image"])["url"] if y.get("image") else None
            except Exception:
                x["link"] = None
    return out


def status(ec_id: str = "", audit_id: str = "", job_id: str = "") -> dict:
    d = load()
    cfg = config(d)
    if audit_id or ec_id:
        hits = [a for a in d["audits"].values() if (audit_id and a["audit_id"] == audit_id) or
                (ec_id and a["ec_id"] == ec_id and (not job_id or a.get("job_id") == job_id))]
        hits.sort(key=lambda a: a["created_at"])
        if not hits:
            return {"enabled": cfg["enabled"], "status": "none" if cfg["enabled"] else "off", "ec_id": ec_id,
                    "next": ("call marketing_usr_frame_audit(action=start, ec_id, job_id) before Kling (frame_path optional)" if cfg["enabled"]
                             else "the audit is off: make the first frame and go to Kling exactly as before")}
        return {"enabled": cfg["enabled"], **compact(hits[-1], link=True), "earlier": [h["audit_id"] for h in hits[:-1]]}
    waiting = [compact(a) for a in d["audits"].values() if a["status"] in ("awaiting_source_score", "awaiting_score")]
    hp = d.get("host_providers")
    return {"enabled": cfg["enabled"], "config": cfg,
            "providers": (hp or {}).get("providers") or providers_status(),
            "providers_checked": ("on the host runner (where ref pics are made) " + str((hp or {}).get("at"))) if hp else
                                 "in the connector (no key access here); the host runner reports on its next run",
            "waiting_for_score": waiting,
            "counts": {s: sum(1 for a in d["audits"].values() if a["status"] == s) for s in
                       ("queued_source", "awaiting_source_score", "queued_generation", "generating", "awaiting_image_generation",
                        "awaiting_score", "pass", "flagged", "skipped")},
            "remakes_queued": sum(1 for r in d["remakes"].values() if r["status"] == "queued"),
            "analyst_card": (d.get("analyst_card") or {}).get("open"), "log_tail": d["log"][-10:]}


def set_config(patch: dict, *, owner_instruction: str, by: str, request_id: str, reason: str) -> dict:
    if not str(owner_instruction or "").strip():
        raise Refused("owner_instruction (the owner's own words) is required")
    bad = sorted(set(patch) - CONFIG_KEYS)
    if bad:
        raise Refused("only " + ", ".join(sorted(CONFIG_KEYS)) + " can be set here (70 / keep-original 70 / 2 redos / 50% / 30% are rule values: a release)")
    import ref_lock as RL   # facelock-1201 (owner rule: a live model's face and body never change): her pictures are the locked files only
    for k in ("face_ref", "identity_ref"):
        if k in patch and RL.config_refusal(k, patch[k]):
            raise Refused(RL.config_refusal(k, patch[k]))
    for k in ("provider", "fallback_provider"):
        if k in patch and patch[k] not in PROVIDERS and not (k == "fallback_provider" and patch[k] in ("", None)):
            raise Refused(f"{k} must be one of {sorted(PROVIDERS)}")
    if "score_wait_min" in patch and not 5 <= int(patch["score_wait_min"]) <= 240:
        raise Refused("score_wait_min must be 5-240")
    if "discovery_every" in patch and not 2 <= int(patch["discovery_every"]) <= 20:
        raise Refused("discovery_every must be 2-20 (discovery on every Nth under-70 Reel per account)")
    if "swap_image_model" in patch and patch["swap_image_model"] not in SWAP_MODELS:
        raise Refused(f"swap_image_model must be one of {SWAP_MODELS}")
    if "swap_max_picks" in patch and not 1 <= int(patch["swap_max_picks"]) <= 5:
        raise Refused("swap_max_picks must be 1-5")
    if "provider_order" in patch:   # v229
        po = patch["provider_order"]
        if not isinstance(po, list) or not po or len(set(po)) != len(po) or any(x not in ORDER_NAMES for x in po):
            raise Refused("provider_order must be a list of distinct higgsfield / wavespeed, e.g. [\"higgsfield\", \"wavespeed\"]")
    if "higgsfield_wait_min" in patch and not 10 <= int(patch["higgsfield_wait_min"]) <= 240:
        raise Refused("higgsfield_wait_min must be 10-240")
    with _flock(LOCK):
        d = load()
        before = config(d)
        d["config"].update(patch)
        d["config_history"] = (d["config_history"] + [{"at": _now(), "by": by, "request_id": request_id, "patch": patch, "reason": reason,
                                                       "owner_instruction": owner_instruction,
                                                       "before": {k: before.get(k) for k in patch}}])[-100:]
        _save(d)
    kick("config")
    return {"config": config(), "changed": {k: [before.get(k), patch[k]] for k in patch}}


# ---------------------------------------------------------------- media link (/media/u/<token>, reels-dash)
def media_link(path: str, ttl: int = 900) -> dict:
    import reel_observation as RO
    p = Path(str(path))
    exp = int(time.time() + max(60, min(int(ttl), 900)))
    payload = RO._b64(json.dumps({"p": str(p), "e": exp}, separators=(",", ":")).encode())
    sig = RO._b64(hmac.new(RO._key(), b"usr-vault:" + payload.encode(), hashlib.sha256).digest())
    return {"url": f"{RO.MEDIA_HOST}/media/u/{payload}.{sig}", "expires_in_s": exp - int(time.time())}


def media_verify(token: str):
    try:
        import reel_observation as RO
        payload, sig = str(token).split(".", 1)
        good = RO._b64(hmac.new(RO._key(), b"usr-vault:" + payload.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, sig):
            return None
        dd = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if int(dd["e"]) < time.time():
            return None
        p = Path(dd["p"]).resolve()
        if p.suffix.lower() not in _IMG or not p.is_file() or not str(p).startswith(str(VAULT_DIR.resolve()) + os.sep):
            return None
        return p
    except Exception:
        return None


# ---------------------------------------------------------------- host runner
def _tags(audit: dict) -> dict:
    t = {"outfit": [], "background": [], "us_cues": []}
    for c in (audit or {}).get("changes") or []:
        t["us_cues" if c["family"] == "us_cue" else c["family"]].append(c["label"])
    for k in (audit or {}).get("keep") or []:
        t["us_cues" if k["family"] == "us_cue" else k["family"]].append(k["label"])
    return t


def _lesson_ids(audit: dict) -> list:
    ids = []
    for c in ((audit or {}).get("changes") or []) + ((audit or {}).get("keep") or []):
        ids += [r for r in c.get("refs") or [] if r and not str(r).startswith("UFV-")]
    return sorted(set(ids))


def _prepare_source(au: dict, cfg: dict, log=print) -> None:
    """v215 step 0 (host runner): the source Reel's own first frame -> vault (kind source_frame) -> awaiting_source_score.
    No source video on the server: the Producer's frame_path stands in (it shows the same outfit/background); neither -> skip."""
    folder = VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au["ec_id"])
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(VAULT_DIR, 0o755); os.chmod(folder, 0o755)
    ref, why = folder / f"{au['audit_id']}-source.jpg", ""
    try:
        code = (au.get("source") or {}).get("code")
        if not code:
            raise Refused("the EC card has no source Reel URL")
        _extract_frame(code, ref)
        os.chmod(ref, 0o644)
    except Exception as exc:
        why = str(exc)[:200]
        if au.get("frame_path"):
            try:
                src = _allowed_frame(au["frame_path"])
                shutil.copyfile(src, ref.with_suffix(src.suffix))
                ref = ref.with_suffix(src.suffix)
                os.chmod(ref, 0o644)
                why = ""
            except Exception as exc2:
                why += " | frame_path: " + str(exc2)[:200]
    if why or not ref.is_file():
        log(f"{au['audit_id']}: no source first frame: {why}")
        return _resolve_now(au, "skipped", "usr_frame_skipped", f"no source first frame to score/edit: {why}")
    vid = _vault_add(au, None, ref, kind="source_frame")
    with _flock(LOCK):
        d = load()
        cur = d["audits"][au["audit_id"]]
        if cur["status"] != "preparing_source":
            return
        cur.update({"source_frame": str(ref), "source_vault_id": vid, "status": "awaiting_source_score", "awaiting_since": _now()})
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "source_frame", "vault_id": vid})
        _save(d)
    log(f"{au['audit_id']}: source first frame -> {ref.name} (awaiting the Analyst's attempt-0 score)")


def _card_safe(au: dict):
    try:
        return _card(au["ec_id"])
    except Exception:  # noqa: BLE001
        return None


def _generate(au: dict, cfg: dict, log=print) -> None:
    """[models-1111] The edit is made for the audit's own model: her identity photo and face close-up, her name and hair."""
    import models as _MD
    try:
        with _MD.working_for(_MD.for_audit(au, _card_safe(au))):
            cfg2 = dict(cfg, identity_ref=_MD.ref_path("identity", cfg.get("identity_ref")), face_ref=_MD.ref_path("face_close", cfg.get("face_ref")))
            return _generate_m1(au, cfg2, log)
    except _MD.NoModel as exc:
        log(f"{au.get('audit_id')}: {exc}")
        return None


def _generate_m1(au: dict, cfg: dict, log=print) -> None:
    """v215 ONE edit: identity photo (image 1) + source first frame (image 2) -> face swap + the audit's changes.
    A Producer frame_path (her already swapped in) is edited alone (v213 path).
    v229: this is the WaveSpeed step of provider_order - the ONE fallback try after a Higgsfield failure / timeout (the same
    edit; a swap sends the same refs + prompt as its Higgsfield row), or the first try when wavespeed comes first."""
    folder = VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au["ec_id"])
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(VAULT_DIR, 0o755); os.chmod(folder, 0o755)
    n = len(au["attempts"]) + 1
    a = au.get("audit") or {}
    swap = a.get("mode") == "swap"
    fb = au.get("hf_fallback_pending")
    swapped = bool(au.get("swapped_input") and au.get("frame_path"))
    identity, images, refs = None, None, None
    try:
        if swap:
            import reel_factory as RF
            refs = RF.swap_refs(a)
            missing = [r["path"] for r in refs if not Path(r["path"]).is_file()]
            if missing:
                raise Refused("missing swap ref(s): " + ", ".join(missing)[:300])
            images = [r["path"] for r in refs]
            src = Path(images[0])
        elif swapped:
            src = _allowed_frame(au["frame_path"])
        else:
            src = Path(str(au.get("source_frame") or ""))
            if not src.is_file():
                raise Refused("the source first frame is missing from the vault")
            identity = str(cfg.get("identity_ref") or "")
            if not Path(identity).is_file():
                raise Refused(f"identity photo not found: {identity}")
    except Exception as exc:
        log(f"{au['audit_id']}: no first frame: {exc}")
        if swap:
            return _failed_now(au, f"no swap refs: {exc}")
        return _resolve_now(au, "skipped", "usr_frame_skipped", f"no first frame to edit: {exc}")
    face = cfg["face_ref"] if swapped and not swap and cfg.get("send_face_ref") and cfg.get("face_ref") and Path(cfg["face_ref"]).is_file() else None
    text = RF.swap_prompt(a, refs, au.get("feedback")) if swap else instructions(a, au.get("feedback") or [], swapped)
    names = [cfg["provider"], cfg.get("fallback_provider")]
    if "mock" in names:
        names = ["mock"]                     # tests: never a paid call
    elif swap and HF_TO_WAVESPEED.get(au.get("swap_image_model") or ""):
        first = HF_TO_WAVESPEED[au["swap_image_model"]]   # the same model family as the Higgsfield row first
        names = [first] + [x for x in names if x != first]
    errors = []
    for name in dict.fromkeys(x for x in names if x):
        prov = provider(name)
        ok, why = prov.available()
        if not ok:
            errors.append(f"{name}: {why}")
            continue
        out = folder / f"{au['audit_id']}-a{n}.png"
        try:
            meta = prov.generate_refs(images, text, out) if swap else prov.generate_edit(str(src), text, face, out, identity_ref=identity)
            os.chmod(out, 0o644)
        except Exception as exc:
            errors.append(f"{name}: {str(exc)[:300]}")
            continue
        att = {"n": n, "image": str(out), "provider": name, "model": meta.get("model"), "cost_usd": meta.get("cost_usd"),
               "instructions": text, "one_edit": not swapped and not swap,
               "inputs": images if swap else ([identity] if identity else []) + [str(src)],
               "created_at": _now(), "score": None}
        if swap:
            att.update(pick_no=a.get("pick_no"), picks=a.get("picks"))
        if fb:
            att.update(fallback_from="higgsfield", higgsfield_failure={k: fb.get(k) for k in ("at", "kind", "reason", "higgsfield_job_id")})
        vid = _vault_add(au, att, out, kind="ref_pic")
        att["vault_id"] = vid
        with _flock(LOCK):
            d = load()
            cur = d["audits"][au["audit_id"]]
            cur["attempts"].append(att)
            cur.pop("hf_fallback_pending", None)
            cur["status"], cur["awaiting_since"] = "awaiting_score", _now()
            d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "ref_pic", "attempt": n, "provider": name, "vault_id": vid,
                             "one_edit": not swapped and not swap, "fallback_from": "higgsfield" if fb else None})
            _save(d)
        log(f"{au['audit_id']}: attempt {n} by {name}" + (" (WaveSpeed fallback after Higgsfield " + str(fb.get("kind")) + ")" if fb else "")
            + f" -> {out.name}")
        return
    why = "image model unavailable: " + " | ".join(errors)[:450]
    order = _order(cfg)
    if not fb and "higgsfield" in order[1:]:          # wavespeed first, Higgsfield second
        with _flock(LOCK):
            d = load()
            cur = d["audits"][au["audit_id"]]
            if cur["status"] not in STATUSES:
                cur["status"], cur["awaiting_since"], cur["edit_provider"] = "awaiting_image_generation", _now(), "higgsfield"
                d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "wavespeed_failed_to_higgsfield", "why": why[:200]})
                _save(d)
        return
    if fb or swap:
        return _failed_now(au, why)
    return _resolve_now(au, "skipped", "usr_frame_skipped", why)


def _resolve_now(au: dict, status: str, flag: str, why: str) -> None:
    with _flock(LOCK):
        d = load()
        cur = d["audits"][au["audit_id"]]
        if cur["status"] not in STATUSES:
            _resolve(cur, status, flag, why, d)
            _save(d)


# ---------------------------------------------------------------- v229 provider order (Higgsfield first, WaveSpeed fallback)
def _order(cfg: dict) -> list:
    o = [x for x in (cfg.get("provider_order") or []) if x in ORDER_NAMES]
    return list(dict.fromkeys(o)) or ["wavespeed"]


def _queue_edit(au: dict, d: dict) -> None:
    """The next image edit of this audit goes to the first provider of provider_order."""
    try:   # R-REMAKE-OK: a remake's image edit waits for Vincent's Review Approve (remake_ok requeues it then)
        import remake_ok as RO
        ok_r, why_r = RO.check(au["ec_id"], "first_frame", job_id=str(au.get("job_id") or ""))   # newversion-1110
    except Exception as exc:  # noqa: BLE001
        ok_r, why_r = False, f"R-REMAKE-OK check failed ({type(exc).__name__}): nothing is generated"
    if not ok_r:
        au["status"], au["awaiting_since"], au["remake_ok"] = "awaiting_review_ok", _now(), why_r
        return
    if _order(config(d))[0] == "higgsfield":
        au["status"], au["awaiting_since"], au["edit_provider"] = "awaiting_image_generation", _now(), "higgsfield"
    else:
        au["status"], au["edit_provider"] = "queued_generation", "wavespeed"


def _hf_fallback(au: dict, d: dict, kind: str, reason: str, higgsfield_job_id: str = "") -> bool:
    """A Higgsfield image failure -> ONE WaveSpeed try of the same edit, recorded on the audit (higgsfield_failures, flag
    usr_frame_higgsfield_fallback, log). False = no fallback (nsfw, wavespeed not in the order, already falling back)."""
    if kind not in HF_FALLBACK_KINDS or "wavespeed" not in _order(config(d)) or au.get("hf_fallback_pending"):
        return False
    row = {"at": _now(), "kind": kind, "reason": str(reason)[:300], "higgsfield_job_id": higgsfield_job_id or None,
           "try": len(au.get("attempts") or []) + 1, "pick_no": (au.get("audit") or {}).get("pick_no"), "fallback": "wavespeed"}
    au.setdefault("higgsfield_failures", []).append(row)
    au["hf_fallback_pending"] = row
    if "usr_frame_higgsfield_fallback" not in au["flags"]:
        au["flags"].append("usr_frame_higgsfield_fallback")
    au["status"], au["edit_provider"] = "queued_generation", "wavespeed"
    d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "higgsfield_fallback", "kind": kind,
                     "reason": str(reason)[:200], "to": "wavespeed"})
    return True


def _hf_wait(au: dict, cfg: dict) -> int:
    w = int(cfg.get("higgsfield_wait_min") or 30)
    if (au.get("audit") or {}).get("mode") == "swap":   # a swap row first waits for the Analyst's Reel brief
        try:
            import reel_factory as RF
            w += int(float(RF.config().get("brief_wait_min") or 0))
        except Exception:
            pass
    return w


def _hf_late(au: dict, cfg: dict) -> bool:
    return _parse(au.get("awaiting_since")) < datetime.now(timezone.utc) - timedelta(minutes=_hf_wait(au, cfg))


def _job_live(job_id: str) -> bool:
    """No WaveSpeed spend for a job that already ended (nobody would use the frame)."""
    if not job_id:
        return True
    try:
        import higgsfield_step as HF
        return HF._job_states([job_id]).get(job_id) in HF.LIVE_JOB_STATES
    except Exception:
        return False


def _failed_try(au: dict, d: dict, why: str) -> None:
    """The normal failed-try accounting: a swap moves on (retry / next pick); a keep / vault / discovery edit is skipped."""
    if (au.get("audit") or {}).get("mode") == "swap":
        return _swap_next(au, d, why)
    return _resolve(au, "skipped", "usr_frame_skipped", "image edit failed: " + str(why)[:400], d)


def _failed_now(au: dict, why: str) -> None:
    with _flock(LOCK):
        d = load()
        cur = d["audits"][au["audit_id"]]
        if cur["status"] in STATUSES:
            return
        a = cur.get("audit") or {}
        fb = cur.pop("hf_fallback_pending", None)
        cur["attempts"].append({"n": len(cur["attempts"]) + 1, "image": None, "provider": "wavespeed", "error": str(why)[:300],
                                "pick_no": a.get("pick_no"), "picks": a.get("picks"), "created_at": _now(), "score": None,
                                **({"fallback_from": "higgsfield", "higgsfield_failure": fb} if fb else {})})
        d["log"].append({"at": _now(), "audit_id": cur["audit_id"], "event": "wavespeed_failed", "why": str(why)[:200],
                         "fallback": bool(fb)})
        _failed_try(cur, d, ("WaveSpeed fallback failed: " if fb else "") + str(why)[:300])
        _save(d)
    kick("wavespeed failed " + au["audit_id"])


def _swap_next(au: dict, d: dict, feedback: str) -> None:
    """v220: the current swap frame failed (score < 70 / must-keep missing / Higgsfield failure): one retry on the same
    library pick, then the next pick (untested first), then the best frame goes on flagged."""
    import reel_factory as RF
    a = au.get("audit") or {}
    pno = int(a.get("pick_no") or 1)
    tries = sum(1 for x in au["attempts"] if int(x.get("pick_no") or 1) == pno)
    au["feedback"].append(str(feedback)[:1000])
    if tries < SWAP_TRIES:
        _queue_edit(au, d)     # v229
        d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_retry", "pick_no": pno, "try": tries + 1})
        return
    if pno < int(config(d).get("swap_max_picks") or 3):
        ex = au.setdefault("swap_excluded", {"outfit": [], "background": []})
        for fam, eid in (a.get("picks") or {}).items():
            if eid and eid not in ex.setdefault(fam, []):
                ex[fam].append(eid)
        new = RF.swap_plan(_card(au["ec_id"]), pick_no=pno + 1, exclude=ex, source_score=a.get("source_score"))
        if any(new["picks"].get(f) for f in ("outfit", "background")) and new["picks"] != a.get("picks"):
            new["counter"] = None
            au["audit"], au["feedback"] = new, []
            _queue_edit(au, d)     # v229
            d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "swap_next_pick", "pick_no": pno + 1, "picks": new["picks"]})
            return
    scored = [x for x in au["attempts"] if x.get("score") is not None and x.get("image")]
    if not any(x.get("image") for x in au["attempts"]):
        return _resolve(au, "skipped", "usr_frame_skipped", "swap first frame: no usable image after all tries / library picks", d)
    best = max(scored, key=lambda x: x["score"]) if scored else None
    _resolve(au, "flagged", "usr_frame_flagged", f"swap: {len(au['attempts'])} tries over {pno} library pick(s) all failed"
             + (f"; best attempt {best['n']} = {best['score']}" if best else ""), d)


def _attempt_prompt(att: dict, prompt_sha: str) -> None:
    """workerprompt-1202: the attempt keeps the exact words it was made with (attempts[].prompt was never stored before)."""
    if not prompt_sha:
        return
    att["prompt_sha"] = prompt_sha
    try:
        import worker_prompt as WP
        att["prompt"] = WP.prompt_text(prompt_sha)
    except Exception:  # noqa: BLE001
        att["prompt"] = None


def attach_image(audit_id: str, path: str, *, model: str = "", higgsfield_job_id: str = "", credits=None, picks=None, prompt_sha: str = "", log=print) -> dict:
    """v220 host runner: the Producer's Higgsfield first frame (job folder, bridge_higgsfield_attach) -> vault -> awaiting_score."""
    src = _allowed_frame(path)
    d0 = load()
    au0 = d0["audits"].get(audit_id)
    if not au0:
        raise Refused(f"unknown audit {audit_id}")
    if any(x.get("higgsfield_job_id") == higgsfield_job_id for x in au0["attempts"]) or au0.get("body_higgsfield_job_id") == higgsfield_job_id:
        return {"replayed": True}
    if au0.get("status") == "awaiting_body_generation":     # [Coder 2026-11-03] the Seedream body-match image
        folder = VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au0["ec_id"])
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / f"{audit_id}-body{src.suffix.lower()}"
        shutil.copyfile(src, out)
        os.chmod(out, 0o644)
        with _flock(LOCK):
            d = load()
            cur = d["audits"][audit_id]
            if cur.get("status") != "awaiting_body_generation":
                return {"replayed": True}
            cur.update(body_image=str(out), body_higgsfield_job_id=higgsfield_job_id, body_credits=credits, body_model=model)
            cur["flags"] = [f for f in cur["flags"] if f != "usr_frame_body_failed"]
            if config(d).get("final_check", True):
                cur["body_pick"] = cur.get("swap_pick")
                _begin_final(cur, d, str(out), edited=True, hid=higgsfield_job_id, model=model)
            else:
                fin = cur.get("body_final") or {"status": "pass", "flag": None, "why": "body match attached"}
                _resolve(cur, fin["status"], fin["flag"], (fin["why"] + " | body match attached")[:480], d)
                cur["ref_pic"] = str(out)
                cur["body_pick"] = cur.get("chosen_attempt")
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "body_match_attached", "higgsfield_job_id": higgsfield_job_id})
            _save(d)
        log(f"{audit_id}: body-match frame attached from Higgsfield {higgsfield_job_id} -> final check next")
        kick("body match " + audit_id)
        return {"body_match": True}
    folder = VAULT_DIR / re.sub(r"[^A-Za-z0-9._-]", "_", au0["ec_id"])
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(VAULT_DIR, 0o755); os.chmod(folder, 0o755)
    n = len(au0["attempts"]) + 1
    out = folder / f"{audit_id}-a{n}{src.suffix.lower()}"
    shutil.copyfile(src, out)
    os.chmod(out, 0o644)
    a = au0.get("audit") or {}
    att = {"n": n, "image": str(out), "provider": "higgsfield", "model": model, "cost_usd": None, "credits_used": credits,
           "higgsfield_job_id": higgsfield_job_id, "pick_no": a.get("pick_no"), "picks": a.get("picks"), "one_edit": False,
           "inputs": ["higgsfield:" + str(higgsfield_job_id)], "created_at": _now(), "score": None}
    _attempt_prompt(att, prompt_sha)
    vid = _vault_add(au0, att, out, kind="ref_pic")
    att["vault_id"] = vid
    with _flock(LOCK):
        d = load()
        cur = d["audits"][audit_id]
        if any(x.get("higgsfield_job_id") == higgsfield_job_id for x in cur["attempts"]):
            return {"replayed": True}
        att["n"] = len(cur["attempts"]) + 1
        cur["attempts"].append(att)
        if cur["status"] == "awaiting_image_generation":
            cur["status"], cur["awaiting_since"] = "awaiting_score", _now()
        else:
            cur.setdefault("late_images", []).append({"attempt": att["n"], "at": _now()})
        d["log"].append({"at": _now(), "audit_id": audit_id, "event": "swap_image", "attempt": att["n"], "model": model,
                         "higgsfield_job_id": higgsfield_job_id, "vault_id": vid})
        _save(d)
    log(f"{audit_id}: swap first frame {att['n']} from Higgsfield {higgsfield_job_id} -> awaiting the Analyst's score")
    kick("swap image " + audit_id)
    return {"attempt": att["n"], "vault_id": vid}


def image_failed(audit_id: str, *, kind: str = "", reason: str = "", higgsfield_job_id: str = "", log=print) -> dict:
    """v229: a failed Higgsfield image (credits, auth, error, timeout) -> ONE WaveSpeed try of the same edit (recorded on the
    audit). No fallback (nsfw, or wavespeed not in provider_order): v220 - auth / low credits = the Reel waits (alert already
    raised); else it counts as a failed try."""
    fell = False
    with _flock(LOCK):
        d = load()
        au = d["audits"].get(audit_id)
        if au and au.get("status") == "awaiting_body_generation":   # [Coder 2026-11-03] body match failed: flag, the Producer retries the row
            if "usr_frame_body_failed" not in au["flags"]:
                au["flags"].append("usr_frame_body_failed")
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "body_match_failed", "kind": kind, "reason": str(reason)[:200]})
            _save(d)
            return {"ok": True, "body_match_failed": True}
        if not au or au["status"] != "awaiting_image_generation":
            return {"ignored": True}
        if _hf_fallback(au, d, kind or "other", reason, higgsfield_job_id):
            fell = True
        elif kind in ("auth", "low_credits"):
            if "usr_frame_image_blocked" not in au["flags"]:
                au["flags"].append("usr_frame_image_blocked")
            d["log"].append({"at": _now(), "audit_id": audit_id, "event": "swap_image_blocked", "kind": kind, "reason": str(reason)[:200]})
        else:
            a = au.get("audit") or {}
            au["attempts"].append({"n": len(au["attempts"]) + 1, "image": None, "provider": "higgsfield", "error": f"{kind}: {str(reason)[:300]}",
                                   "pick_no": a.get("pick_no"), "picks": a.get("picks"), "created_at": _now(), "score": None})
            _failed_try(au, d, f"Higgsfield {kind or 'failure'}: {str(reason)[:200]}")
        _save(d)
    log(f"{audit_id}: Higgsfield image failed ({kind})" + (" -> one WaveSpeed try" if fell else ""))
    if fell:
        kick("higgsfield fallback " + audit_id)
    return {"ok": True, "fallback": "wavespeed" if fell else None}


def _vault_add(au: dict, att: dict | None, image: Path, *, kind: str) -> str:
    vid = "UFV-" + secrets.token_hex(6)
    a = au.get("audit") or {}
    entry = {"vault_id": vid, "kind": kind, "audit_id": au["audit_id"], "attempt": (att or {}).get("n"), "ec_id": au["ec_id"],
             "job_id": au.get("job_id"), "test_id": au.get("test_id"), "profile_id": au.get("profile_id"), "cluster": au.get("cluster"),
             "source_url": (au.get("source") or {}).get("url"), "package": a.get("package"),
             "tags": _tags(a) if kind == "ref_pic" else {"outfit": ["source"], "background": ["source"], "us_cues": a.get("source_cues") or []},
             "lesson_ids": _lesson_ids(a) if kind == "ref_pic" else [], "mode": a.get("mode"),
             "image": {"path": str(image), "sha256": hashlib.sha256(image.read_bytes()).hexdigest(), "bytes": image.stat().st_size},
             "provider": (att or {}).get("provider"), "model": (att or {}).get("model"), "score": None, "chosen": False,
             "us_reads": [], "us_pct": None, "winner": False, "created_at": _now()}

    def fn(v):
        v["entries"][vid] = entry
        v["history"].append({"at": _now(), "event": "added", "vault_id": vid, "kind": kind, "ec_id": au["ec_id"]})
        return vid
    return _vault_update(fn)


def _mirror_vault(d: dict) -> int:
    """Scores + chosen frame of every audit onto its vault entries (the vault keeps every attempt)."""
    want = {}
    for au in d["audits"].values():
        for x in au["attempts"]:
            if x.get("vault_id"):
                want[x["vault_id"]] = {"score": x.get("score"), "chosen": au.get("chosen_attempt") == x["n"] and au["status"] in ("pass", "flagged"),
                                       "flags": list(au.get("flags") or []), "gate": au["status"]}
        if au.get("source_vault_id") and au.get("source_score") is not None:   # v215: the source frame's keep-original score
            want[au["source_vault_id"]] = {"score": au["source_score"], "mode": (au.get("audit") or {}).get("mode")}
    if not want:
        return 0

    def fn(v):
        n = 0
        for vid, w in want.items():
            e = v["entries"].get(vid)
            if e and any(e.get(k) != w[k] for k in w):
                e.update(w); n += 1
        return n
    cur = vault_entries()
    if all(cur.get(vid, {}).get(k) == w[k] for vid, w in want.items() for k in w):
        return 0
    return _vault_update(fn)


def _ec_reads() -> dict:
    """ec_id -> [{key, reel_url, us_pct, read_age_hours, published_at, reading_id, source}] (48h reads only)."""
    out = {}
    ev = (_read(STATE / "usr_library.json", {}).get("evidence") or {}).get("reels") or {}
    for key, e in ev.items():
        ec = (e.get("context") or {}).get("ec_id")
        r = _current_reading(e)
        if not ec or not r or float(r.get("read_age_hours") or 0) < READ_AGE_H:
            continue
        out.setdefault(ec, []).append({"key": key, "reel_url": e.get("reel_url"), "us_pct": float(r["us_pct"]),
                                       "read_age_hours": r.get("read_age_hours"), "published_at": e.get("published_at"),
                                       "reading_id": r.get("id"), "read_at": r.get("captured_at"), "test_id": (e.get("context") or {}).get("test_id"),
                                       "source": "usr_evidence"})
    camps = _read(STATE / "campaigns.json", {})
    camps = camps.get("campaigns") if isinstance(camps, dict) and isinstance(camps.get("campaigns"), (list, dict)) else camps
    rows = camps.values() if isinstance(camps, dict) else camps if isinstance(camps, list) else []
    for c in rows:
        if not isinstance(c, dict):
            continue
        for row in ((c.get("qualification_read") or {}).get("rows") or []):
            ec, us = row.get("ec_id"), row.get("us_pct")
            if not ec or us is None or any(x["reel_url"] == row.get("reel_url") for x in out.get(ec, [])):
                continue
            out.setdefault(ec, []).append({"key": f"{c.get('id')}::{row.get('reel_url')}", "reel_url": row.get("reel_url"), "us_pct": float(us),
                                           "read_age_hours": READ_AGE_H, "published_at": row.get("published_at") or row.get("posted_at"),
                                           "reading_id": f"{c.get('id')}:row{row.get('n')}", "read_at": row.get("read_at") or row.get("saved_at"),
                                           "test_id": c.get("id"), "source": "test read row (frozen at 48h)"})
    return out


def sync_reads(log=print) -> dict:
    """Attach 48h US% to the chosen frames, mark winners (>= 50%), seed evidence winners, queue low-USR remakes (< 30%)."""
    reads = _ec_reads()
    low, low_src = low_usr_threshold()
    ev = (_read(STATE / "usr_library.json", {}).get("evidence") or {}).get("reels") or {}
    attached, winners, seeded = 0, 0, 0
    entries = vault_entries()
    # (a) evidence Reels at or over the positive line become vault references (De2nBsFDReD 61% = winner)
    have = {k for e in entries.values() for k in e.get("reel_keys") or []}
    new_refs = []
    for key, e in ev.items():
        r = _current_reading(e)
        if key in have or not r or float(r["us_pct"]) <= low:
            continue
        ctx = e.get("context") or {}
        ids = sorted({f"ev:{el['item_id']}" for fam in ("outfit", "background") for el in [(e.get("elements") or {}).get(fam) or {}]
                      if el.get("known") and el.get("item_id")})
        new_refs.append({"vault_id": "UFV-" + secrets.token_hex(6), "kind": "evidence_reel", "ec_id": ctx.get("ec_id"), "test_id": ctx.get("test_id"),
                         "profile_id": e.get("profile_id"), "cluster": ctx.get("cluster"), "source_url": ctx.get("source_reel"),
                         "package": ctx.get("package"), "reel_keys": [key], "reel_url": e.get("reel_url"),
                         "tags": {"outfit": [str(((e.get("elements") or {}).get("outfit") or {}).get("value") or "")[:160]],
                                  "background": [str(((e.get("elements") or {}).get("background") or {}).get("value") or "")[:160]], "us_cues": []},
                         "lesson_ids": ids, "image": None, "chosen": True, "score": None, "evidence_id": e.get("id"),
                         "us_reads": [{"us_pct": float(r["us_pct"]), "read_age_hours": r.get("read_age_hours"), "reading_id": r.get("id"),
                                       "read_at": r.get("captured_at"), "source": "usr_evidence"}],
                         "us_pct": float(r["us_pct"]), "winner": float(r["us_pct"]) >= WINNER_US_PCT, "created_at": _now()})
    d = load()
    plan = {}
    for au in d["audits"].values():
        if au["status"] not in ("pass", "flagged") or not au.get("chosen_attempt"):
            continue
        att = next((x for x in au["attempts"] if x["n"] == au["chosen_attempt"]), None)
        rs = [r for r in reads.get(au["ec_id"], []) if _parse(r.get("published_at") or r.get("read_at")) >= _parse(au["created_at"])]
        if att and att.get("vault_id") and rs:
            plan[att["vault_id"]] = (au, rs)

    def fn(v):
        nonlocal attached, winners, seeded
        for ref in new_refs:
            v["entries"][ref["vault_id"]] = ref
            v["history"].append({"at": _now(), "event": "evidence_reference", "vault_id": ref["vault_id"], "us_pct": ref["us_pct"], "winner": ref["winner"]})
            seeded += 1
        for vid, (au, rs) in plan.items():
            e = v["entries"].get(vid)
            if not e:
                continue
            known = {r["reading_id"] for r in e.get("us_reads") or []}
            add = [r for r in rs if r["reading_id"] not in known]
            if not add:
                continue
            e["us_reads"] = (e.get("us_reads") or []) + add
            e["reel_keys"] = sorted(set((e.get("reel_keys") or []) + [r["key"] for r in add]))
            e["us_pct"] = round(sum(r["us_pct"] for r in e["us_reads"]) / len(e["us_reads"]), 2)
            was = e.get("winner")
            e["winner"] = e["us_pct"] >= WINNER_US_PCT
            v["history"].append({"at": _now(), "event": "us_read_attached", "vault_id": vid, "us_pct": e["us_pct"], "winner": e["winner"]})
            attached += len(add)
            winners += int(e["winner"] and not was)
    if new_refs or plan:
        _vault_update(fn)
    # (b) low-USR remakes, queue only (one per Reel)
    queued = 0
    entries = vault_entries()
    with _flock(LOCK):
        d = load()
        for vid, (au, rs) in plan.items():
            for r in rs:
                rid = "URM-" + hashlib.sha1(str(r["key"]).encode()).hexdigest()[:10]
                if r["us_pct"] >= low or rid in d["remakes"]:
                    continue
                best = best_vault(au.get("cluster"), exclude={vid})
                hold = _held(au.get("test_id") or r.get("test_id"))
                d["remakes"][rid] = {"remake_id": rid, "reel_url": r["reel_url"], "ec_id": au["ec_id"], "test_id": au.get("test_id") or r.get("test_id"),
                                     "profile_id": au.get("profile_id"), "us_pct": r["us_pct"], "threshold": low, "threshold_source": low_src,
                                     "from_vault_id": vid, "use_vault_id": (best or {}).get("vault_id"), "use_us_pct": (best or {}).get("us_pct"),
                                     "use_package": (best or {}).get("package"), "use_lesson_ids": (best or {}).get("lesson_ids"),
                                     "status": "queued", "held": hold, "created_at": _now(),
                                     "note": "queue only: the remake is a normal Producer job (same EC/source, direct copy) under the "
                                             "normal Production caps/credits" + (" - Test is on production_hold (Vincent lifts it)" if hold else "")}
                d["log"].append({"at": _now(), "event": "remake_queued", "remake_id": rid, "us_pct": r["us_pct"], "ec_id": au["ec_id"]})
                queued += 1
        if queued:
            _save(d)
    return {"attached": attached, "new_winners": winners, "evidence_references": seeded, "remakes_queued": queued, "low_usr_pct": low}


def _held(test_id: str | None) -> bool:
    if not test_id:
        return False
    camps = _read(STATE / "campaigns.json", {})
    rows = camps.get("campaigns") if isinstance(camps, dict) and "campaigns" in camps else camps
    rows = rows.values() if isinstance(rows, dict) else rows or []
    c = next((x for x in rows if isinstance(x, dict) and x.get("id") == test_id), {})
    return bool(c.get("production_hold"))


def _timeouts(cfg: dict, log=print) -> int:
    n = 0
    with _flock(LOCK):
        d = load()
        for au in d["audits"].values():
            late = _parse(au.get("awaiting_since")) < datetime.now(timezone.utc) - timedelta(minutes=int(cfg["score_wait_min"]))
            if au["status"] == "awaiting_source_score" and late:   # v215: volume never waits -> keep the source look, flagged
                _decide(au, d, None, f"no Analyst score of the source frame within {cfg['score_wait_min']} min")
                n += 1
            elif au["status"] == "preparing_source" and _parse(au.get("preparing_since")) < datetime.now(timezone.utc) - timedelta(minutes=20):
                au["status"] = "queued_source"
            elif au["status"] == "awaiting_score" and late and "usr_frame_unscored_blocked" not in (au.get("flags") or []):
                # R-FRAME-BAR (Vincent 2026-11-07 "Yes, fix all"): an unscored frame is BLOCKED, never released to the paid render.
                # The audit stays awaiting_score (no video row; the Analyst card stays open); a later score resolves it as usual.
                au.setdefault("flags", []).append("usr_frame_unscored_blocked")
                au["blocked_unscored_at"] = _now()
                d["log"].append({"at": _now(), "audit_id": au["audit_id"], "event": "unscored_blocked",
                                 "why": f"no Analyst score within {cfg['score_wait_min']} min: blocked, not rendered (R-FRAME-BAR 75)"})
                n += 1
            elif au["status"] == "generating" and _parse(au.get("generating_since")) < datetime.now(timezone.utc) - timedelta(minutes=20):
                au["status"] = "queued_generation"
            elif au["status"] == "awaiting_image_generation" and _hf_late(au, cfg) and _job_live(au.get("job_id") or ""):
                if _hf_fallback(au, d, "timeout", f"no Higgsfield image within {_hf_wait(au, cfg)} min of the row being ready"):
                    n += 1   # v229
        if n:
            _save(d)
    return n


def write_gate(log=print) -> dict:
    """World-readable snapshot the bridge hub reads before a Kling video call (fails open when stale/missing)."""
    d = load()
    cfg = config(d)
    ecs = {}
    # fixes5-1130 (MEASURED Nov 30: C1-REPAIR-20261108-EC03 showed awaiting_image_generation from UFA-906a1b89984f of the CANCELLED
    # job ...-rv2-straight-ff, hiding the passed UFA-6cc264e5ba94; the bridge refused the Nov 21 RV2 attach on it): an UNRESOLVED
    # audit whose job was cancelled never takes its EC's slot. Bridge unreadable = today's gate; an EC left with no audit stays closed.
    done_st = ("pass", "flagged", "skipped")
    open_jobs = {a.get("job_id") for a in d["audits"].values() if a.get("job_id") and a.get("status") not in done_st}
    try:
        import higgsfield_step as _HF
        dead = {j for j, s in (_HF._job_states(sorted(open_jobs)) if open_jobs else {}).items() if s == "cancelled"}
    except Exception:  # noqa: BLE001
        dead = set()
    for au in sorted(d["audits"].values(), key=lambda a: a["created_at"]):
        if au.get("job_id") in dead and au.get("status") not in done_st:
            continue
        ecs[au["ec_id"]] = {"status": au["status"], "audit_id": au["audit_id"], "ref_pic": au.get("ref_pic"), "job_id": au.get("job_id")}
    g = {"enabled": bool(cfg["enabled"]), "updated_at": _now(), "ecs": ecs,
         "note": "v213/v215 USR first-frame gate (core/usr_frame.py); the bridge hub refuses a Kling video call for an EC whose audit is not pass/flagged/skipped"}
    VAULT_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(VAULT_DIR, 0o755)
    tmp = VAULT_DIR / ".gate.tmp"
    tmp.write_text(json.dumps(g, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, GATE_FILE)
    return {"enabled": g["enabled"], "ecs": len(ecs)}


def _cards(cfg: dict, log=print) -> dict:
    """One open Analyst card while ref pics wait for a score (same pattern as the source-read batch card)."""
    if not cfg.get("analyst_cards") or os.environ.get("USR_FRAME_NO_CARDS"):
        return {"cards": "off"}
    d = load()
    meta = d.get("analyst_card") or {"open": None, "history": []}
    waiting = _score_waiting(d["audits"].values())
    try:   # v220: a swap waits (up to brief_wait_min) for the Analyst's one-time Reel brief of its source
        import reel_factory as RF
        need_brief = sorted({str((a.get("audit") or {}).get("brief_code")) for a in d["audits"].values()
                             if a["status"] == "awaiting_image_generation" and (a.get("audit") or {}).get("brief_code")
                             and _parse(a.get("awaiting_since")) < datetime.now(timezone.utc) - timedelta(minutes=15)   # the Producer writes it first (R-SWAP); the Analyst is the backup
                             and not RF.brief((a.get("audit") or {}).get("brief_code"))})
    except Exception:
        need_brief = []
    import source_video_fit as SVF
    if meta.get("open"):
        st = SVF._card_status(meta["open"]["task_id"])
        if st in ("done", "dropped", None) or not (waiting or need_brief):
            if st not in ("done", "dropped", None):
                SVF._close_card(meta["open"]["task_id"], f"{_ict()}: no USR first frame is waiting for a score (server check)", log=log)
            meta["history"] = (meta.get("history") or []) + [{**meta["open"], "closed_at": _now()}]
            meta["open"] = None
        else:
            return {"open": meta["open"]["task_id"], "waiting": len(waiting)}
    if waiting or need_brief:
        import reel_observation as RO
        ids = ([a["audit_id"] for a in waiting] or ["brief-" + need_brief[0]])[:20]
        details = ("v215 USR first-frame gate (Vincent 2026-10-28). Score each waiting frame BEFORE Kling: marketing_usr_frame_status"
                   "(audit_id) gives 15-min image links; score with the us-culture-rubric still-frame axes (cultural_specificity 0-25,"
                   " western_aesthetic 0-15, persona 0-10) -> marketing_usr_frame_score_save(audit_id, attempt, breakdown, feedback,"
                   " request_id grok-analyst-ufs-<audit_id>-a<n>). attempt=0 = the SOURCE Reel's own first frame (judge its outfit +"
                   f" background): >= {KEEP_ORIGINAL_MIN} keeps them (US cues only), under {KEEP_ORIGINAL_MIN} the server applies a vault/discovery"
                   f" package. attempt>=1 = the ref pic: >= {US_FIT_MIN} passes (R-FRAME-BAR); under it your feedback drives the redo (max 2)."
                   f" A ref pic still unscored after {cfg['score_wait_min']} min is BLOCKED (no paid video) until you score it. {_final_next_all()} (the status tool says when it applies.) Waiting: " + ", ".join(f"{a['audit_id']} (attempt "
                   f"{0 if a['status'] == 'awaiting_source_score' else len(a['attempts'])})" for a in waiting[:20])
                   + (". v220 swap frames: also check must-keep objects (must_keep_missing). Reel briefs needed (watch once,"
                      " marketing_reel_brief_save): " + ", ".join("ig:" + c for c in need_brief[:10]) if need_brief else ""))
        task = RO._analyst_card(f"Score USR first frames before Kling ({len(waiting)} waiting" + (f", {len(need_brief)} Reel briefs" if need_brief else "") + ")", details,
                                f"v215-ufs-{time.strftime('%Y%m%d%H%M')}-{ids[0]}")
        meta["open"] = {"task_id": task, "audits": ids, "opened_at": _now()}
    with _flock(LOCK):
        dd = load(); dd["analyst_card"] = meta; _save(dd)
    return {"open": (meta.get("open") or {}).get("task_id"), "waiting": len(waiting)}


def _ref_lock_held(cfg: dict, log=print) -> list:
    """facelock-1201 (owner rule: a live model's face and body never change): before any first frame is edited, her locked pictures
    are checked against refs.json and the picture paths this config sends must be those locked files (state/ can be written by
    anyone, so set_config's refusal alone is not enough). Checked before EVERY edit (a hash is re-read only when the file changed).
    Any problem holds every first-frame edit (the audits stay queued_generation) and raises ONE owner card. A check that cannot run
    holds too. Never raises."""
    try:
        import ref_lock as RL
        found = RL.problems([cfg.get("identity_ref")] + ([cfg.get("face_ref")] if cfg.get("send_face_ref") else []))
    except Exception as exc:  # noqa: BLE001
        found = [f"the face lock check could not run ({type(exc).__name__}: {str(exc)[:120]})"]
        log("face lock: first frames held: " + found[0])
        return found
    if found:
        log("face lock: first frames held: " + "; ".join(found)[:300])
        RL.hold(found, "the first-frame step (usr_frame)", log=log)
    else:
        RL.ok()
    return found


def run(log=print) -> dict:
    cfg = config()
    out = {"generated": 0, "sources": 0}
    out["frame_picks"] = _take_frame_picks(log=log)
    try:
        out["final_backfill"] = _final_backfill(cfg, log=log)
    except Exception as exc:  # noqa: BLE001
        out["backfill_error"] = str(exc)[:200]
    try:
        out["camera_checks"] = _camera_checks(log=log)
    except Exception as exc:  # noqa: BLE001
        out["camera_error"] = str(exc)[:200]
    try:
        out["face_checks"] = _face_checks(cfg, log=log)
    except Exception as exc:  # noqa: BLE001
        out["face_error"] = str(exc)[:200]
    for _ in range(20):   # v215 step 0: the source's own first frame for the keep-original score
        with _flock(LOCK):
            d = load()
            todo = [a for a in d["audits"].values() if a["status"] == "queued_source"]
            if not todo:
                break
            au = sorted(todo, key=lambda a: a["created_at"])[0]
            au["status"], au["preparing_since"] = "preparing_source", _now()
            _save(d)
        _prepare_source(copy.deepcopy(au), cfg, log=log)
        out["sources"] += 1
    try:
        out["late"] = reconcile_late(log=log)   # v246 item 5: late Analyst scores are kept, never dropped
    except Exception as exc:  # noqa: BLE001
        out["late_error"] = str(exc)[:200]
    out["timeouts"] = _timeouts(cfg, log=log)   # v215: before generation, so a timed-out source score is edited this run
    for _ in range(20):
        held = _ref_lock_held(cfg, log=log)   # facelock-1201: before every first-frame edit; a broken face lock holds them all
        if held:
            out["face_lock_held"] = held
            break
        with _flock(LOCK):
            d = load()
            todo = [a for a in d["audits"].values() if a["status"] == "queued_generation"]
            if not todo:
                break
            au = sorted(todo, key=lambda a: a["created_at"])[0]
            au["status"], au["generating_since"] = "generating", _now()
            _save(d)
        _generate(copy.deepcopy(au), cfg, log=log)
        out["generated"] += 1
    out["timeouts"] += _timeouts(cfg, log=log)
    out["mirrored"] = _mirror_vault(load())
    try:
        out["reads"] = sync_reads(log=log)
    except Exception as exc:
        out["reads_error"] = str(exc)[:300]
    try:
        out["card"] = _cards(cfg, log=log)
    except Exception as exc:
        out["card_error"] = str(exc)[:300]
    out["gate"] = write_gate(log=log)
    try:
        hp = {"at": _now(), "providers": providers_status()}
        with _flock(LOCK):
            d = load()
            if {k: v["available"] for k, v in (d.get("host_providers") or {}).get("providers", {}).items()} !=                     {k: v["available"] for k, v in hp["providers"].items()} or not d.get("host_providers"):
                d["host_providers"] = hp
                _save(d)
    except Exception as exc:
        out["providers_error"] = str(exc)[:200]
    return out


def vault_view(view: str = "vault", cluster: str = "", ec_id: str = "", limit: int = 50) -> dict:
    if view in ("lessons", "lessons_dry_run"):
        if view == "lessons_dry_run":
            return lessons_update(dry_run=True, by="read", request_id="dry-run")
        L = lessons()
        els = sorted(L["elements"].values(), key=lambda e: (e["family"], e["status"] != "keep", -((e.get("stats") or {}).get("lift") or 0)))
        return {"version": L["version"], "updated_at": L.get("updated_at"), "elements": els[:limit * 3],
                "market_reels": list(L["market_reels"].values())[-limit:], "runs": L["runs"][-5:], "min_sample": LESSONS_MIN_SAMPLE}
    if view == "remakes":
        d = load()
        return {"remakes": sorted(d["remakes"].values(), key=lambda r: r["created_at"], reverse=True)[:limit],
                "threshold": low_usr_threshold()}
    es = list(vault_entries().values())
    if cluster:
        es = [e for e in es if e.get("cluster") == cluster]
    if ec_id:
        es = [e for e in es if e.get("ec_id") == ec_id]
    if view == "winners":
        es = [e for e in es if e.get("winner")]
    es.sort(key=lambda e: (bool(e.get("winner")), e.get("us_pct") or -1, e.get("created_at") or ""), reverse=True)
    return {"count": len(es), "winner_us_pct": WINNER_US_PCT, "entries": es[:limit]}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "status", "lessons", "gate"])
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--backstop", action="store_true", help="weekly server backstop: run only if no lessons run in the last 7 days")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print(json.dumps(run(), indent=1, default=str))
    elif a.cmd == "status":
        print(json.dumps(status(), indent=1, default=str)[:6000])
    elif a.cmd == "gate":
        print(json.dumps(write_gate()))
    else:
        L = lessons()
        last = max((_parse(r["at"]) for r in L["runs"]), default=None)
        if a.backstop and last and last > datetime.now(timezone.utc) - timedelta(days=7):
            print(json.dumps({"skipped": "lessons already updated within 7 days", "last": str(last)}))
            return 0
        r = lessons_update(dry_run=a.dry, by="server:usr-lessons-weekly" if a.backstop else "server:cli", request_id=f"usr-lessons-{time.strftime('%Y%m%d%H%M')}",
                           reason="weekly USR lessons (server backstop of the Analyst's Routine C)" if a.backstop else "cli")
        print(json.dumps({k: v for k, v in r.items() if k != "ranking"} | {"top": r["ranking"][:12]}, indent=1, default=str))
    return 0


def _final_next_for(au: dict) -> str:
    """[models-1111 part 8] The final-check words for THIS audit's model. The first model: FINAL_NEXT, unchanged.
    workerprompt-1202: worker prompts on = the worker's plan checklist and the action-clothing question are added."""
    try:
        import models as _MD
        with _MD.working_for(_MD.for_audit(au, _card_safe(au))):
            words = FINAL_NEXT.replace(f"{_N1}", _MD.name_now())
    except Exception:  # noqa: BLE001
        words = FINAL_NEXT
    return words + _worker_final_words(au)


def _worker_on() -> bool:
    try:
        import worker_prompt as WP
        return WP.on()
    except Exception:  # noqa: BLE001
        return False


def _worker_final_words(au: dict) -> str:
    if not _worker_on():
        return ""
    try:
        import worker_prompt as WP
        return WP.final_words(str(au.get("job_id") or ""), str(au.get("ec_id") or ""))
    except Exception:  # noqa: BLE001
        return ""


def _action_clothing_miss(au: dict, at: dict) -> str | None:
    """workerprompt-1202 (audit Reel EC-DRAFT-309863E17D: jeans invented over the bikini bottom the action removes, passed at 82):
    worker prompts on = the final check must answer ACTION CLOTHING; MISSING or no answer stops the paid video. Off = None."""
    if not _worker_on():
        return None
    import worker_prompt as WP
    v = WP.action_clothing(str(at.get("feedback") or ""))
    if v == "ok":
        return None
    if v == "missing":
        return "action clothing missing (the Analyst's final check): " + str(at.get("feedback") or "")[:240]
    return "the final check did not answer ACTION CLOTHING (OK or MISSING <piece>): the video waits for a frame that is checked for it"


def _pick_next() -> str:
    """workerprompt-1202: with worker prompts on, the worker picks the START frame its plan names (the opening beat)."""
    if _worker_on():
        import worker_prompt as WP
        return WP.PICK_NEXT
    return SKILL_PICK_NEXT


def _final_next_all() -> str:
    """The same words on a card that covers frames of every model: with two or more models no single name is used."""
    try:
        import models as _MD
        if len(_MD.load()["models"]) > 1:
            return FINAL_NEXT.replace(f"{_N1}'s Brand Core references", "the Brand Core references of that frame's model (the status tool names her)").replace(f"'face not {_N1}'", "'face not <her name>'")
    except Exception:  # noqa: BLE001
        pass
    return FINAL_NEXT


if __name__ == "__main__":
    raise SystemExit(main())
