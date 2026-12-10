"""Cheap per-Reel labels for every Sourcing Reel (Vincent 2026-11-07: "the analyst watch reels now for deep analysis send it to google
for cheap analysis use ffmpeg and a whisper model or anything that identify music"). The Analyst keeps the deep source reads
(pass / fail into clusters); nothing here touches that path. These labels feed the trends (core/market_trends.py) only.

Per Reel (newest first, Reels with a live preview link, posted in the last label_max_age_days):
  1. the Instagram CDN video goes to a temp dir (deleted right after; only labels are stored);
  2. ffmpeg takes 6 frames (the first frame + 5 spread over the Reel), small JPEGs in memory;
  3. faster-whisper base.en (core/finish._whisper_chunks, pinned: called) under the reels worker's ASR lock
     (/home/reels/.dot-bridge/asr.lock, non-blocking: a production job transcribing = stop, try next run); this runs one at a time
     at low priority (the timer unit: Nice 19, idle I/O);
  4. music: the IG audio name from the scrape. "Original audio" would get a Chromaprint (fpcalc) + AcoustID fingerprint only if an
     AcoustID key already exists on the server (ACOUSTID_API_KEY in the env / .env) and fpcalc is installed; neither does (checked
     2026-11-07), so the IG audio name + Gemini's sound type are stored;
  5. ONE Gemini text+image call (clients/gemini_client.GeminiClient: key + endpoint; never upload_video, which stays blocked for source
     reads since v201): 6 frames + transcript + caption + audio name + the live clusters + the approved desire bank -> strict JSON:
     format, hook, desire, positioning_cue, cluster_guess, us_cues, sound_type, confidence.
     VIDEO (Nov 30, switch label_video): the same ONE call carries the whole mp4 (with its sound) instead of the frames, when it is
     under INLINE_VIDEO_MAX; over it / the video refused / a video error that is not an outage = ONE fallback call with the frames.
     Each label says read = video | frames, model, thinking and tokens by modality; cost from the API's usage numbers.
     R-VERTICAL reader lv 4 (while verticals.mode() == "verticals"): the closed format (talking, skit, mirror, dance, does_not_fit)
     + place, desire_read (one plain sentence, no bank, no key: owner Nov 30 "the desire we start from scratch") + desire_evidence,
     situation / central action / payoff (never a name for the bit), confidence per read, only the approved verticals in the prompt;
     cluster_guess = the vertical join made at label time. The old desire field is never written by this reader (a re-read keeps it). Switch label_video_reread: old labels read again by
     video after the new Reels, inside the same caps and the same Instagram link-fetch limit.
Caps (state/trend_settings.json): label_max_per_run, label_max_per_day, label_spend_cap_usd_day (default $1/day; reached = skip).
Store: state/reel_labels.json (labels, cost per Reel, daily spend; no media, no secrets). After labeling the timer refreshes the trends
and sends the day's deep reads (core/market_trends.py).

    python -u -m core.reel_labels tick [--max N] [--codes A,B]     # what reels-reel-labels.timer runs
    python -u -m core.reel_labels show [CODE]
"""
from __future__ import annotations

import argparse
import base64
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
ROOT = HERE.parent
STATE = Path(os.environ.get("MT_STATE_DIR") or ROOT / "state")
STORE = STATE / "reel_labels.json"
LOCK = STATE / ".reel_labels.lock"
RUN_LOCK = STATE / ".reel_labels.run.lock"
ASR_LOCK = Path(os.environ.get("RL_ASR_LOCK") or "/home/reels/.dot-bridge/asr.lock")
UTC = timezone.utc
ICT = timezone(timedelta(hours=7))
SCHEMA = "reel-labels.v1"
FORMATS = ("talking_to_camera", "pov_skit", "mirror", "car", "dance_trend", "couple_skit", "other")
HOOKS = ("question", "bold_claim", "direct_address", "pov_setup", "tease_reveal", "reaction", "visual_only", "other")
SOUNDS = ("talking", "voice_over", "trending_song", "original_music", "none")
MAX_VIDEO_BYTES = 60 * 1024 * 1024
RETRY_ERROR_S = 6 * 3600
MAX_TRIES = 3
# coder-timeout-1128: under heavy server load one run used its whole 30 min systemd limit and was killed (labels never failed
# a Reel, so the same Reels ran again forever). A run starts no new Reel after RUN_BUDGET_S, and Whisper on one Reel stops
# after ASR_TIMEOUT_S (a normal Reel error: one try used, the run goes on).
RUN_BUDGET_S = int(os.environ.get("LABELS_RUN_BUDGET_S") or 900)
ASR_TIMEOUT_S = int(os.environ.get("LABELS_ASR_TIMEOUT_S") or 480)
# labels-retry-1120 (Vincent Nov 20 "Yes, do both"): the provider being out of credit or down is not the Reel's failure. 955 of 957
# failed sorts were Gemini out of credit; the 3-try limit locked them out for good while the sorter sat idle.
OUTAGE = re.compile(r"Gemini\s+(?:402|429|5\d\d)\b|prepayment credits are depleted|insufficient\s+(?:credit|balance)|"
                    r"currently unavailable|overloaded|quota", re.I)


# labels-link-1120 (Vincent Nov 20 "Yes, build it"): a Reel whose preview link expired is fetched by its Instagram link (the burner +
# yt-dlp route of source_fetch.py). The daily limit protects the burner; it is a guess, setting label_link_fetch_per_day.
LINK_FETCH_PER_DAY = 100   # Vincent Nov 20: "=100" (was 60, a guess)
OUTAGE_LINK_SHARE = 0.5    # upstream-1126: share of the daily link fetches kept for outage-failed Reels (GUESS)
LINK_HOOK = None          # tests: fn(instagram_url, dest) -> None (writes a video file)
LINK_REFUSED = re.compile(r"login|rate.?limit|\b429\b|checkpoint|challenge|cookies", re.I)


class LinkRefused(Exception):
    """Instagram refused the burner: not the Reel's failure; fetching by link stops for the day."""


def link_refused(err) -> bool:
    return bool(LINK_REFUSED.search(str(err or "")))


def needs_link(r: dict, now: datetime) -> bool:
    m = r.get("media") or {}
    exp = m.get("expires_ts")
    return not (m.get("video_small") or m.get("video")) or bool(exp and exp <= now.timestamp() + 300)


def link_left(d: dict, s: dict, now: datetime) -> int:
    day = _day(now)
    if (d.get("link_block") or {}).get("day") == day:
        return 0
    return max(0, int(s.get("label_link_fetch_per_day", LINK_FETCH_PER_DAY)) - int((d.get("link_fetch") or {}).get(day) or 0))


def _fetch_link(url: str, dest: Path) -> None:
    if LINK_HOOK:
        return LINK_HOOK(url, dest)
    import source_fetch as SF
    quiet = lambda *a, **k: None
    if not SF.refresh_cookies(log=quiet):
        raise LinkRefused("burner cookies could not be refreshed")
    err = SF.download(url, dest, log=quiet)
    if err:
        if link_refused(err):
            raise LinkRefused(err[:200])
        raise RuntimeError("fetch by Instagram link failed: " + err[:160])
    if dest.stat().st_size > MAX_VIDEO_BYTES:
        raise RuntimeError("video too large")


def fetch_video(r: dict, dest: Path, now: datetime | None = None) -> None:
    """The preview link while it lives, else the Reel's own Instagram link."""
    m = r.get("media") or {}
    url = m.get("video_small") or m.get("video")
    if url and not needs_link(r, now or _now()):
        try:
            return _fetch(url, dest)
        except RuntimeError as exc:
            if "preview link expired" not in str(exc) or not r.get("url"):
                raise
    if not r.get("url"):
        raise RuntimeError("no video link stored")
    return _fetch_link(r["url"], dest)


def outage(err) -> bool:
    return bool(OUTAGE.search(str(err or "")))
GEMINI_HOOK = None        # tests: fn(prompt, images) -> (json_text, usage dict); video mode: fn(prompt, images, video=bytes)
# VIDEO (Vincent Nov 30: "Why are you not giving it the video"). Gemini docs (ai.google.dev video understanding): inline data is for a
# total request under 20 MB; base64 grows the body by 4/3, so ~14 MB of raw video. Video is read at 1 frame a second with its sound.
INLINE_VIDEO_MAX = 14 * 1024 * 1024
VIDEO_SWITCH, REREAD_SWITCH = "label_video", "label_video_reread"
VIDEO_ON_HOOK = REREAD_ON_HOOK = READER_HOOK = None   # tests: fn() -> bool
LV = 4   # VIDEO/R-VERTICAL reader: "lv": 4 on a label = closed format + place + two desires + evidence + per-sort confidence.
#          "v" stays 3 (the facts shape every reader checks), so the 1,890 v3 labels are not all read again at once.
CLOSED = ("talking", "skit", "mirror", "dance", "does_not_fit")          # format_level.FORMATS + does_not_fit
TO_OLD = {"talking": "talking_to_camera", "skit": "pov_skit", "mirror": "mirror", "dance": "dance_trend", "does_not_fit": "other"}
PLACES = ("car", "bedroom", "bathroom", "kitchen", "living_room", "gym", "street", "outdoors", "store_or_public", "office",
          "pool_or_beach", "other")
DESIRE_CONF_MIN = 0.5    # GUESS (setting label_desire_conf_min): a desire_read the reader is less sure of is stored as "unsure"


class VideoRejected(RuntimeError):
    """Gemini refused the video part itself (413, or a 400 about the video / size / mime type): the frames are tried once."""


def _switch(name: str, hook) -> bool:
    if hook is not None:
        return bool(hook())
    try:
        import upstream_switches as US
        return US.on(name)
    except Exception:  # noqa: BLE001 - unreadable = off
        return False


def video_on() -> bool:
    return _switch(VIDEO_SWITCH, VIDEO_ON_HOOK)


def reread_on() -> bool:
    """The video re-read of old labels (D11): the switch AND the reader scored on his hand labels (core/label_key, every field at
    80%+: "Label re-reads and the backlog wait on this score"). Tests (REREAD_ON_HOOK) decide alone."""
    if REREAD_ON_HOOK is not None:
        return bool(REREAD_ON_HOOK())
    return _switch(REREAD_SWITCH, None) and reread_scored()


def reread_scored() -> bool:
    """Scored NOW on the stored labels (never a stale flag): his key, the current reader's reads, verdicts on those very reads."""
    try:
        import label_key as LK
        sc = LK.score(load()["labels"])
        return all(LK.trusted(f, sc) for f in ("format", "desire"))
    except Exception:  # noqa: BLE001 - no score = not scored
        return False


def reader_v4() -> bool:
    """The R-VERTICAL reader while the closed vertical list is live (verticals.mode() == "verticals"); else the old cluster reader."""
    if READER_HOOK is not None:
        return bool(READER_HOOK())
    try:
        import verticals as VT
        return VT.mode() == "verticals"
    except Exception:  # noqa: BLE001
        return False


def build_parts(text: str, images: list, video: bytes | None = None) -> list:
    """The request parts: the prompt, then the video (inlineData video/mp4, its sound included) or the frames (image/jpeg)."""
    if video is not None:
        return [{"text": text}, {"inlineData": {"mimeType": "video/mp4", "data": base64.b64encode(video).decode()}}]
    return [{"text": text}] + [{"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(b).decode()}} for b in images]
FETCH_HOOK = None         # tests: fn(url, dest) -> None (writes a video file)
TRANSCRIBE_HOOK = None    # tests: fn(path) -> str


class AsrBusy(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(d: datetime | None = None) -> str:
    return (d or _now()).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ts(v) -> float:
    try:
        t = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return (t if t.tzinfo else t.replace(tzinfo=UTC)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load() -> dict:
    d = _read(STORE, None)
    if not isinstance(d, dict):
        d = {}
    d.setdefault("schema", SCHEMA)
    d.setdefault("labels", {})
    d.setdefault("spend", {})
    d.setdefault("count", {})
    d.setdefault("runs", [])
    return d


def _save(d: dict) -> None:
    import market_trends as MT
    MT._write(STORE, d)


def _day(now: datetime) -> str:
    return now.astimezone(ICT).date().isoformat()


# ------------------------------------------------------------------ what Gemini may answer
def vocab() -> dict:
    """The fixed lists the label must use: formats, hooks, sound types, the live clusters and the approved desire bank + known groups."""
    import sourcing as SO
    md = _read(ROOT / "state" / "market_desire.json", {}) or {}
    bank = [{"key": x["key"], "label": x["label"], "description": x.get("description", ""), "source_groups": x.get("source_groups") or []}
            for x in (((md.get("bank_list") or {}).get("approved") or {}).get("desires") or [])]
    groups = sorted({r.get("group_key") for r in (md.get("reads") or {}).values() if r.get("group_key")} - {x["key"] for x in bank})
    clusters = []
    try:
        import cluster_intelligence as CI
        by = {c.get("id"): c for c in CI.dataset().get("clusters") or []}
    except Exception:  # noqa: BLE001
        by = {}
    for c in SO.clusters():
        raw = by.get(c["id"]) or {}
        dna = raw.get("dna") if isinstance(raw.get("dna"), dict) else {}
        clusters.append({"id": c["id"], "name": c["name"], "pattern": str(raw.get("original_pattern") or "")[:300],
                         "dna": {k: str(dna.get(k) or "")[:220] for k in DNA_KEYS if dna.get(k)},
                         "guardrail": str(raw.get("guardrail") or "")[:200]})
    return {"formats": list(FORMATS), "hooks": list(HOOKS), "sounds": list(SOUNDS), "bank": bank, "groups": groups, "clusters": clusters}


# clusterfit-1113 (Vincent 2026-11-13: "make sure the cluster part is bulletproof, gemini need to understand what a cluster is, give
# it a list of cluster and it definitions so it can match"). A label names a cluster only when the Reel matches that cluster's
# definition (fit 70+ with the situation AND the central action matching, checked again in clean()); anything else is "new" with
# the Reel's own pattern, which core/label_clusters.py groups into new clusters (NC8+).
LABEL_V = 3   # facts-1113: v3 adds the full facts the Analyst judges from (Vincent 2026-11-13: "judging relies on my claude holebot")
DNA_KEYS = ("hook", "situation", "trigger", "central_action", "viewer_question", "payoff")
FIT_MIN = 70
MUST_MATCH = ("situation", "central_action")
CLUSTER_DEF_BUILTIN = """A Strategy Cluster is a REPEATABLE REEL STRUCTURE, not a look, a girl, an outfit or a filming format. It is defined by its DNA:
  situation = where she is and what is going on; trigger = what sets the moment off; central_action = what she DOES in the Reel;
  viewer_question = what the viewer wonders while watching; payoff = what the viewer gets at the end; hook = how the first second opens.
Two Reels are in the same cluster when the situation AND the central action match (the trigger, payoff and hook usually match too).
The same structure filmed in a car or a bedroom, by a blonde or a brunette, is the same cluster; a different structure in the same
room is a different cluster. Never pick a cluster only because the format, the outfit, the vibe or the desire is similar."""


def _cluster_def() -> str:
    """poscards-1122 T6: one wording for the label prompt, the cluster check and the playbooks: the codebook's cluster definition
    (state/positioning_codebook.json "cluster_definition") when it has one, else the built-in text above."""
    try:
        import positioning_codebook as PC
        txt = str(PC.load().get("cluster_definition") or "").strip()
        return txt or CLUSTER_DEF_BUILTIN
    except Exception:  # noqa: BLE001 - never stop labelling over the codebook
        return CLUSTER_DEF_BUILTIN


CLUSTER_DEF = _cluster_def()


def _cluster_lines(v: dict) -> str:
    out = []
    for c in v["clusters"]:
        dna = c.get("dna") or {}
        body = "; ".join(f"{k}: {dna[k]}" for k in DNA_KEYS if dna.get(k)) or f"pattern: {c.get('pattern') or c['name']}"
        out.append(f"- {c['id']} \"{c['name']}\": {body}" + (f"; NOT this: {c['guardrail']}" if c.get("guardrail") else ""))
    return "\n".join(out)


def _owner_examples() -> str:
    """coo-1122 Task 15: Vincent's / Elle's Relabels (core/label_corrections.py), the 10 newest, as labelled examples. Empty when
    there are none, so the prompt is then byte-identical to before."""
    try:
        import label_corrections as LC
        ex = LC.examples(10)
    except Exception:  # noqa: BLE001 - never break a label run over the examples
        return ""
    if not ex:
        return ""
    return "\n  Reels the owners corrected after a wrong pick (learn from them; never copy a cluster without the DNA match):\n" + \
        "\n".join(f"  - {e}" for e in ex)


def prompt(r: dict, transcript: str, v: dict) -> str:
    bank = "\n".join(f"- {b['key']}: {b['label']} - {b['description']}" for b in v["bank"])
    groups = ", ".join(v["groups"]) or "none"
    cl = _cluster_lines(v)
    return f"""You label one Instagram Reel for market research (an adult-creator agency studies which Reel types win). You get frames
of it (frame 1 = the first frame), the spoken transcript, the caption and the audio name. Answer ONLY with JSON matching the schema.

Fields:
- format: one of {", ".join(v["formats"])}. talking_to_camera = she talks to the viewer; pov_skit = a scripted POV / scene;
  mirror = mirror selfie video; car = filmed in a car; dance_trend = dance or a trend template; couple_skit = she and a man act
  a scene; other = none fits.
- hook: the first line / first second type, one of {", ".join(v["hooks"])}.
- desire: the viewer fantasy the Reel sells. Use one key of the approved desire bank when it fits:
{bank}
  or one of these known groups: {groups}
  otherwise "other:<2-5 word new label in snake_case>".
- positioning_cue: what she would be remembered for, 3-8 words (e.g. "blonde girl next door who flirts first").
- clusters. {CLUSTER_DEF}
  The clusters (id "name": DNA):
{cl}
  First write this Reel's own DNA (new_pattern: situation, trigger, central_action, viewer_question, payoff, a 3-6 word name and a
  snake_case key of 2-4 words naming the structure). Then compare it with every cluster above and give cluster_fits: the best 1-2
  clusters with fit 0-100 and matched = which DNA parts really match. cluster_guess = that cluster id ONLY when fit is {FIT_MIN}+ and
  both situation and central_action match; otherwise cluster_guess = "new". When unsure, answer "new": a wrong match hides a new
  cluster, a "new" costs nothing.{_owner_examples()}
- what_happened: 2-4 plain sentences: what she does and says from start to end, in order.
- actions: what happens in order, up to 8 items, each "<when>: <who> <does what>" (e.g. "0-2s: she looks up from her phone").
- on_screen_text: every caption / text overlay shown in the video, word for word (up to 6), [] if none.
- frames_seen: one line for EVERY frame you got, in order, as "<number> @<time>s: what is visible" (place, her action and
  expression, framing, other people, objects, text on screen). Never skip or merge frames.
- us_cues: up to 5 short cues that read as American (accent, US places, brands, slang); [] if none.
- sound_type: one of {", ".join(v["sounds"])} (talking = her own voice to camera; voice_over = narration over the video).
- confidence: 0 to 1, how sure you are about desire and cluster_guess.

Caption: {json.dumps((r.get("caption") or "")[:600])}
Audio (Instagram): {json.dumps(r.get("audio") or "unknown")}
Transcript: {json.dumps((transcript or "")[:1500])}"""


def schema(v: dict) -> dict:
    return {"type": "OBJECT", "properties": {
        "format": {"type": "STRING", "enum": v["formats"]},
        "hook": {"type": "STRING", "enum": v["hooks"]},
        "desire": {"type": "STRING"},
        "positioning_cue": {"type": "STRING"},
        "cluster_guess": {"type": "STRING", "enum": [c["id"] for c in v["clusters"]] + ["new"]},
        "cluster_fits": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "id": {"type": "STRING", "enum": [c["id"] for c in v["clusters"]]}, "fit": {"type": "NUMBER"},
            "matched": {"type": "ARRAY", "items": {"type": "STRING", "enum": list(DNA_KEYS)}}}, "required": ["id", "fit", "matched"]}},
        "new_pattern": {"type": "OBJECT", "properties": {k: {"type": "STRING"} for k in ("name", "key") + DNA_KEYS[1:]},
                        "required": ["name", "key", "situation", "central_action"]},
        "us_cues": {"type": "ARRAY", "items": {"type": "STRING"}},
        "what_happened": {"type": "STRING"}, "actions": {"type": "ARRAY", "items": {"type": "STRING"}},
        "on_screen_text": {"type": "ARRAY", "items": {"type": "STRING"}}, "frames_seen": {"type": "ARRAY", "items": {"type": "STRING"}},
        "sound_type": {"type": "STRING", "enum": v["sounds"]},
        "confidence": {"type": "NUMBER"}},
        "required": ["format", "hook", "desire", "positioning_cue", "cluster_guess", "cluster_fits", "new_pattern", "us_cues",
                     "what_happened", "actions", "on_screen_text", "frames_seen", "sound_type", "confidence"]}


# ------------------------------------------------------------------ R-VERTICAL reader (lv 4): three sorts from the Reel itself
def _vertical_list() -> dict:
    """Only the approved verticals (C2, C5 today) go into the prompt; never the old cluster list."""
    try:
        import verticals as VT
        return VT.verticals()
    except Exception:  # noqa: BLE001
        return {}


def vocab_v4() -> dict:
    """vocab() without the ~28 old cluster DNAs and without the desire bank / known groups (owner Nov 30: "the desire we start from
    scratch"): hooks, sounds and the approved verticals only."""
    return {"formats": list(FORMATS), "hooks": list(HOOKS), "sounds": list(SOUNDS), "bank": [], "groups": [], "clusters": [],
            "verticals": _vertical_list(), "reader": LV, **_open_vocab()}


def _open_vocab() -> dict:
    """C-SL05: {"open": {"format": [{name, meaning}], "vertical": [...]}} only while switch label_open_lists is on; else {}."""
    try:
        import open_lists as OL
        if not OL.on():
            return {}
        d = OL.load()
        return {"open": {dim: OL.names_for_prompt(dim, d) for dim in OL.DIMS}}
    except Exception:  # noqa: BLE001 - the open lists cannot be read: the reader runs as before
        return {}


VIDEO_LINES_MAX = 12   # GUESS (lean-1130): lines of frames_seen in video mode; the answer is the bigger half of a video read's bill


def video_lines(s: dict) -> str:
    """lean-1130 setting label_video_lines: "changes" (default: one line per visible change, capped) or "every_second" (the first
    wording: one line for every second)."""
    return "every_second" if str((s or {}).get("label_video_lines") or "") == "every_second" else "changes"


def video_lines_cap(n_sec: int, s: dict) -> int:
    """The most frames_seen lines a video read may write (never under 3)."""
    top = int(n_sec or 0) + 2
    return max(3, top if video_lines(s) == "every_second" else min(top, VIDEO_LINES_MAX))


def prompt_v4(r: dict, transcript: str, v: dict, mode: str = "frames", lines: str = "changes") -> str:
    # owner Nov 30 "the desire we start from scratch": no desire bank, no known groups, no key to pick; the reader describes it
    vl = "\n".join(f"   - {vid} \"{x.get('name')}\": format {x.get('format')}; the viewer feels "
                   f"{str(x.get('desire') or '').replace('_', ' ')}; {x.get('bit')}"
                   for vid, x in sorted((v.get("verticals") or {}).items()))
    intro = ("You get the FULL VIDEO with its sound (read at 1 frame a second), the spoken transcript, the caption and the audio name."
             if mode == "video" else "You get frames of it (frame 1 = the first frame), the spoken transcript, the caption and the audio name.")
    seen = ('- frames_seen: one line for EVERY second of the video, in order, as "<n> @<time>s: what is visible" (place, her action and\n'
            '  expression, framing, other people, objects, text on screen). Never skip or merge seconds.'
            if mode == "video" and lines == "every_second" else
            '- frames_seen: one line each time something visible CHANGES, in order, as "<n> @<time>s: what is visible" (place, her action\n'
            f'  and expression, framing, other people, objects, text on screen). A still shot is ONE line. At most {VIDEO_LINES_MAX} lines.'
            if mode == "video" else
            '- frames_seen: one line for EVERY frame you got, in order, as "<number> @<time>s: what is visible" (place, her action and\n'
            '  expression, framing, other people, objects, text on screen). Never skip or merge frames.')
    op = v.get("open") or {}
    only = ("These verticals exist; they are names to match, never boxes: when this Reel is not one of them, say so (you name it in 4)."
            if op else "Only these exist; never invent one:")
    return f"""You label one Instagram Reel for market research (an adult-creator agency studies which Reel types win). {intro}
Answer ONLY with JSON matching the schema. Judge from what is seen and heard in the Reel; the caption only helps.

Three reads decide where this Reel goes (format, desire, what happens):
1. format: HOW it is filmed, one of:
   talking = she talks to the viewer (a line, a question, a story, to camera);
   skit = a scripted scene or POV, she acts out a moment (alone or with a man);
   mirror = a mirror selfie video;
   dance = dance, lip-sync or a trend template;
   does_not_fit = none of these (posing, walking, an outfit change, quick cuts...): never force one of the four.
   WHERE it is filmed is never a format: put it in place ({", ".join(PLACES)}). A talking Reel filmed in a car = format talking, place car.
   with_man = true when a man is on screen acting in the scene.
2. desire, in your own plain words from this Reel (no category names, no labels, no keys):
   desire_read = ONE plain sentence: what the viewer is made to feel or want (write "unsure" when you cannot tell).
   desire_evidence = the moment(s) that sell it, up to 3, each "<time>s: what she does or says".
3. what happens (describe it, never give it a name or a title): new_pattern.situation = where she is and what is going on;
   new_pattern.central_action = what she DOES; new_pattern.payoff = what the viewer gets at the end.
The verticals on the list (id "name": format + desire: the bit). {only}
{vl}
   cluster_fits: for each vertical above, fit 0-100 = how well this Reel IS that vertical; matched = which of format, desire, bit
   (the vertical's described bit vs what happens here) really match. cluster_guess: the vertical id when fit is {FIT_MIN}+ with
   format and desire matched, else "new".
- conf: 0 to 1 for each sort: format, desire, bit (= how sure you are of what happens). Low when the Reel is ambiguous (two desires
  about equal, a format between two).
  Do not round up: a 0.9 means you would bet on it.
- hook: the first line / first second type, one of {", ".join(v["hooks"])}.
- positioning_cue: what she would be remembered for, 3-8 words (e.g. "blonde girl next door who flirts first").
- what_happened: 2-4 plain sentences: what she does and says from start to end, in order.
- actions: what happens in order, up to 8 items, each "<when>: <who> <does what>" (e.g. "0-2s: she looks up from her phone").
- on_screen_text: every caption / text overlay shown in the video, word for word (up to 6), [] if none.
{seen}
- us_cues: up to 5 short cues that read as American (accent, US places, brands, slang); [] if none.
- sound_type: one of {", ".join(v["sounds"])} (talking = her own voice to camera; voice_over = narration over the video).{_open_part(op)}

Caption: {json.dumps((r.get("caption") or "")[:600])}
Audio (Instagram): {json.dumps(r.get("audio") or "unknown")}
Transcript: {json.dumps((transcript or "")[:1500])}"""


def _open_part(op: dict) -> str:
    """C-SL05 (switch label_open_lists): look like a person, name it first, then match. "" when off (the prompt is as before)."""
    if not op:
        return ""
    ln = lambda dim: "\n".join(f'   - "{x["name"]}": {x.get("meaning") or ""}' for x in op.get(dim) or []) or "   (none yet)"
    return f"""
4. Name it yourself, the way a person who watches the whole market would (never sort it into a box):
   format_named = HOW it is filmed; vertical_named = the repeatable bit (what she does + what he is made to feel).
   For each, FIRST write: name (2-5 plain words of your own), meaning (one line), evidence (up to 2 moments "<time>s: ...").
   ONLY THEN compare with the names that already exist and set same_as = that exact name when it is really the same thing,
   else "new". A close name is not the same thing; "new" costs nothing, a wrong match hides something new.
   Formats that exist:
{ln("format")}
   Verticals that exist:
{ln("vertical")}"""


def schema_v4(v: dict) -> dict:
    vids = sorted(v.get("verticals") or {}) or ["C5"]
    S, N, B = {"type": "STRING"}, {"type": "NUMBER"}, {"type": "BOOLEAN"}
    return {"type": "OBJECT", "properties": {
        "format": {"type": "STRING", "enum": list(CLOSED)},
        "place": {"type": "STRING", "enum": list(PLACES)},
        "with_man": B,
        "hook": {"type": "STRING", "enum": v["hooks"]},
        "desire_read": S, "desire_evidence": {"type": "ARRAY", "items": S},
        "new_pattern": {"type": "OBJECT", "properties": {k: S for k in ("situation", "central_action", "payoff")},
                        "required": ["situation", "central_action", "payoff"]},
        "cluster_guess": {"type": "STRING", "enum": vids + ["new"]},
        "cluster_fits": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "id": {"type": "STRING", "enum": vids}, "fit": N,
            "matched": {"type": "ARRAY", "items": {"type": "STRING", "enum": ["format", "desire", "bit"]}}}, "required": ["id", "fit", "matched"]}},
        "conf": {"type": "OBJECT", "properties": {"format": N, "desire": N, "bit": N}, "required": ["format", "desire", "bit"]},
        "positioning_cue": S,
        "us_cues": {"type": "ARRAY", "items": S},
        "what_happened": S, "actions": {"type": "ARRAY", "items": S},
        "on_screen_text": {"type": "ARRAY", "items": S}, "frames_seen": {"type": "ARRAY", "items": S},
        "sound_type": {"type": "STRING", "enum": v["sounds"]}, **_open_schema(v.get("open") or {})},
        "required": ["format", "place", "with_man", "hook", "desire_read", "desire_evidence", "new_pattern", "cluster_guess",
                     "cluster_fits", "conf", "positioning_cue", "us_cues", "what_happened", "actions", "on_screen_text", "frames_seen",
                     "sound_type"] + (["format_named", "vertical_named"] if v.get("open") else [])}


def _open_schema(op: dict) -> dict:
    """C-SL05: name, meaning, evidence, then same_as (a name on the list or "new"); the prompt asks for the name first."""
    if not op:
        return {}
    S = {"type": "STRING"}
    one = lambda dim: {"type": "OBJECT", "properties": {
        "name": S, "meaning": S, "evidence": {"type": "ARRAY", "items": S},
        "same_as": {"type": "STRING", "enum": [str(x["name"]) for x in op.get(dim) or [] if x.get("name")] + ["new"]}},
        "required": ["name", "meaning", "evidence", "same_as"]}
    return {"format_named": one("format"), "vertical_named": one("vertical")}


def _c01(x) -> float:
    try:
        return round(max(0.0, min(1.0, float(x))), 2)
    except (TypeError, ValueError):
        return 0.0


def clean_v4(raw, v: dict, code: str | None = None, s: dict | None = None, old_desire=None) -> dict:
    """The lv 4 label. Old keys stay so every reader parses it (format = a reader value format_level accepts, cluster_guess,
    cluster_fits, new_pattern, confidence, facts); new keys beside them.
    desire (owner Nov 30 "the desire we start from scratch"): the reader writes desire_read (one plain sentence) + desire_evidence
    (moments) + its confidence; no bank key, no other: key. The OLD desire field is never filled by the new reader: a re-read
    carries the old label's value over untouched (old_desire), a new Reel gets "" (bank readers then treat it as no desire),
    until Vincent names the new desire list.
    cluster_guess = the vertical join, made here at label time: the reader's vertical when its fit is FIT_MIN+ with format AND desire
    matched and its closed format is that vertical's format; else "new". Gemini's raw pick is kept as cluster_guess_reader."""
    d = raw if isinstance(raw, dict) else json.loads(raw)
    closed = d.get("format") if d.get("format") in CLOSED else "does_not_fit"
    old = TO_OLD[closed]
    if closed == "skit" and d.get("with_man") is True:
        old = "couple_skit"
    conf = {k: _c01((d.get("conf") or {}).get(k)) for k in ("format", "desire", "bit")}
    cmin = float((s or {}).get("label_desire_conf_min") or DESIRE_CONF_MIN)
    dr = re.sub(r"\s+", " ", str(d.get("desire_read") or "")).strip()[:240]
    unsure = (not dr) or dr.lower().strip(" .") == "unsure" or conf["desire"] < cmin
    np_raw = d.get("new_pattern") if isinstance(d.get("new_pattern"), dict) else {}
    npat = {k: str(np_raw.get(k) or "").strip()[:200] for k in ("situation", "central_action", "payoff") if str(np_raw.get(k) or "").strip()}
    # the reader never names the bit (coordinator Nov 30); old readers still want a key: made here from the action words, never
    # used to group in verticals mode (label_clusters.cell_groups groups by cell + fingerprint family)
    npat["key"] = _key(npat.get("central_action"))
    vl = v.get("verticals") or {}
    ids = {k.upper(): k for k in vl}
    fits = []
    for f in d.get("cluster_fits") or []:
        if isinstance(f, dict) and ids.get(str(f.get("id") or "").upper()):
            m = sorted({str(x) for x in (f.get("matched") or []) if str(x) in ("format", "desire", "bit")})
            fits.append({"id": ids[str(f["id"]).upper()], "fit": round(_c01((f.get("fit") or 0) / 100) * 100), "matched": m})
    fits.sort(key=lambda f: -f["fit"])
    ok = [f for f in fits if f["fit"] >= FIT_MIN and "format" in f["matched"] and "desire" in f["matched"]
          and (vl.get(f["id"]) or {}).get("format") == closed]
    guess = ids.get(str(d.get("cluster_guess") or "").upper())
    join = next((f["id"] for f in ok if f["id"] == guess), ok[0]["id"] if ok else None)
    named = _named(d, v)
    return _sound_rule({**({"named": named} if named else {}), "format": old, "format_closed": closed, "place": d.get("place") if d.get("place") in PLACES else "other",
            "with_man": d.get("with_man") is True,
            "hook": d.get("hook") if d.get("hook") in v["hooks"] else "other",
            "desire": old_desire if old_desire is not None else "",
            "desire_read": "unsure" if unsure else dr, **({"desire_read_raw": dr} if unsure and dr and dr.lower() != "unsure" else {}),
            "desire_evidence": [str(x).strip()[:160] for x in (d.get("desire_evidence") or []) if str(x).strip()][:3],
            "positioning_cue": str(d.get("positioning_cue") or "").strip()[:80],
            "cluster_guess": join or "new", "cluster_fits": fits[:2], "new_pattern": npat if npat.get("key") else {},
            "cluster_guess_reader": guess or "new",
            "conf": conf, "confidence": conf["desire"],
            "us_cues": [str(x).strip()[:40] for x in (d.get("us_cues") or []) if str(x).strip()][:5],
            "sound_type": d.get("sound_type") if d.get("sound_type") in v["sounds"] else "none",
            "facts": {"what_happened": str(d.get("what_happened") or "").strip()[:700],
                      "actions": [str(x).strip()[:160] for x in (d.get("actions") or []) if str(x).strip()][:8],
                      "on_screen_text": [str(x).strip()[:160] for x in (d.get("on_screen_text") or []) if str(x).strip()][:6],
                      "frames_seen": [str(x).strip()[:220] for x in (d.get("frames_seen") or []) if str(x).strip()][:MAX_FRAMES + 4]},
            "v": LABEL_V, "lv": LV}, vl)


def _named(d: dict, v: dict) -> dict:
    """C-SL05 open lists (switch label_open_lists; v["open"] is set only then): the reader's own name, meaning and evidence per
    dimension, then same_as (a name on the list, or "new"). Empty when the switch is off (the label is as before)."""
    if not v.get("open"):
        return {}
    out = {}
    for dim in ("format", "vertical"):
        n = d.get(f"{dim}_named") if isinstance(d.get(f"{dim}_named"), dict) else {}
        name = re.sub(r"\s+", " ", str(n.get("name") or "")).strip()[:60]
        if not name:
            continue
        allowed = {str(x.get("name") or "") for x in (v["open"].get(dim) or [])}
        same = str(n.get("same_as") or "new")
        out[dim] = {"name": name, "meaning": re.sub(r"\s+", " ", str(n.get("meaning") or "")).strip()[:160],
                    "evidence": [str(x).strip()[:160] for x in (n.get("evidence") or []) if str(x).strip()][:3],
                    "same_as": same if same in allowed else "new"}
    return out


def desire_key(text, v: dict) -> str:
    """A bank key or a known group (exact, or the model's label / a cut-off key that starts it), else other:<label>."""
    known = [b["key"] for b in v["bank"]] + list(v["groups"])
    label_of = {re.sub(r"[^a-z0-9]+", "_", b["label"].lower()).strip("_"): b["key"] for b in v["bank"]}
    to_bank = {g: b["key"] for b in v["bank"] for g in (b.get("source_groups") or [])}   # a group the bank was built from = that bank desire
    pick = lambda k: to_bank.get(k, k)
    s = str(text or "").strip()
    other = s.lower().startswith("other:")
    full = re.sub(r"[^a-z0-9]+", "_", (s[6:] if other else s).lower()).strip("_")
    if full in known:
        return pick(full)
    if full in label_of:
        return label_of[full]
    if len(full) >= 16:
        cut = [k for k in known if k.startswith(full)]            # the model cut a key off
        if len(cut) == 1:
            return pick(cut[0])
        longer = sorted((k for k in known if full.startswith(k)), key=len, reverse=True)   # the model added words to a key
        if longer:
            return pick(longer[0])
    return "other:" + (full[:40] or "unlabeled")


def _key(s) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", str(s or "").lower())).strip("_")[:40]


def _cluster_pick(d: dict, ids: dict) -> dict:
    """clusterfit-1113: a cluster only on a proven match (fit FIT_MIN+, situation AND central_action matched), else "new" with the
    Reel's own pattern. Gemini's own cluster_guess is never trusted alone."""
    fits = []
    for f in d.get("cluster_fits") or []:
        if not isinstance(f, dict):
            continue
        cid = ids.get(str(f.get("id") or "").strip().upper())
        try:
            fit = max(0.0, min(100.0, float(f.get("fit"))))
        except (TypeError, ValueError):
            continue
        m = sorted({str(x) for x in (f.get("matched") or []) if str(x) in DNA_KEYS})
        if cid:
            fits.append({"id": cid, "fit": round(fit), "matched": m})
    fits.sort(key=lambda f: -f["fit"])
    ok = [f for f in fits if f["fit"] >= FIT_MIN and all(k in f["matched"] for k in MUST_MATCH)]
    guess = ids.get(str(d.get("cluster_guess") or "").strip().upper())
    pick = next((f["id"] for f in ok if f["id"] == guess), ok[0]["id"] if ok else None)
    np_raw = d.get("new_pattern") if isinstance(d.get("new_pattern"), dict) else {}
    npat = {k: str(np_raw.get(k) or "").strip()[:200] for k in ("name",) + DNA_KEYS[1:] if str(np_raw.get(k) or "").strip()}
    npat["key"] = _key(np_raw.get("key") or np_raw.get("name"))
    return {"cluster_guess": pick or "new", "cluster_fits": fits[:2], "new_pattern": npat if npat.get("key") else {}, "v": LABEL_V}


def clean(raw, v: dict) -> dict:
    """Strict label: unknown values fall back to the fixed lists; desire = a bank key, a known group or other:<label>."""
    d = raw if isinstance(raw, dict) else json.loads(raw)
    des = desire_key(d.get("desire"), v)
    cl = str(d.get("cluster_guess") or "none").strip().upper()
    ids = {c["id"].upper(): c["id"] for c in v["clusters"]}
    try:
        conf = max(0.0, min(1.0, float(d.get("confidence"))))
    except (TypeError, ValueError):
        conf = 0.0
    return _sound_rule({"format": d.get("format") if d.get("format") in v["formats"] else "other",
            "hook": d.get("hook") if d.get("hook") in v["hooks"] else "other",
            "desire": des, "positioning_cue": str(d.get("positioning_cue") or "").strip()[:80],
            **_cluster_pick(d, ids),
            "us_cues": [str(x).strip()[:40] for x in (d.get("us_cues") or []) if str(x).strip()][:5],
            "sound_type": d.get("sound_type") if d.get("sound_type") in v["sounds"] else "none",
            "confidence": round(conf, 2),
            "facts": {"what_happened": str(d.get("what_happened") or "").strip()[:700],
                      "actions": [str(x).strip()[:160] for x in (d.get("actions") or []) if str(x).strip()][:8],
                      "on_screen_text": [str(x).strip()[:160] for x in (d.get("on_screen_text") or []) if str(x).strip()][:6],
                      "frames_seen": [str(x).strip()[:220] for x in (d.get("frames_seen") or []) if str(x).strip()][:MAX_FRAMES + 4]}},
                       _vertical_list())


def _sound_rule(lab: dict, vlist: dict | None = None) -> dict:
    """sourcing2-1202 C-SL06 (Vincent Nov 30: "the format is determine if the audio evne have spoken word or not"): a label whose own
    sound read says no spoken word is never "talking" (core/label_rules). A rule that cannot run never stops a label; the label says so."""
    try:
        import label_rules as LR
        LR.apply_sound_rule(lab, vlist, _iso())
    except Exception as exc:  # noqa: BLE001
        lab["format_rule_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return lab


# ------------------------------------------------------------------ media (temp dir only)
def _fetch(url: str, dest: Path) -> None:
    if FETCH_HOOK:
        return FETCH_HOOK(url, dest)
    import requests
    with requests.get(url, stream=True, timeout=60, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://www.instagram.com/"}) as r:
        if r.status_code in (403, 404, 410):
            raise RuntimeError(f"preview link expired (Instagram answered {r.status_code})")
        r.raise_for_status()
        n = 0
        with open(dest, "wb") as fh:
            for chunk in r.iter_content(256 * 1024):
                n += len(chunk)
                if n > MAX_VIDEO_BYTES:
                    raise RuntimeError("video too large")
                fh.write(chunk)


def _duration(path: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30).stdout.strip()
        return float(out)
    except (ValueError, subprocess.SubprocessError, OSError):
        return 0.0


# allframes-1113: every DISTINCT frame of the Reel (ffmpeg decodes all of them; mpdecimate drops only frames that look the same as
# the frame before), each with its time. Over MAX_FRAMES the kept frames are thinned evenly (the first and last always stay).
MAX_FRAMES = 96
GEMINI_FRAMES = 24   # allframes-1113 part 3: Gemini reads this many of the distinct frames at full detail
FACTS_DIR = ROOT / "state" / "reel_facts"     # synced read-only to HoleBot: Shared/holefm-sync/state/reel_facts/
SHEET_COLS, SHEET_ROWS = 4, 3


def frames_all(path: Path, max_n: int = MAX_FRAMES) -> list[tuple[float, bytes]]:
    """[(seconds, jpeg)] for every distinct frame, 384 px tall."""
    tmp = Path(tempfile.mkdtemp(prefix="rf-", dir=str(path.parent)))
    try:
        p = subprocess.run(["ffmpeg", "-v", "info", "-i", str(path), "-vf", "mpdecimate,showinfo,scale=-2:384", "-vsync", "vfr",
                            "-q:v", "6", str(tmp / "f%05d.jpg")], capture_output=True, text=True, timeout=300)
        times = [float(m) for m in re.findall(r"pts_time:([0-9.]+)", p.stderr or "")]
        files = sorted(tmp.glob("f*.jpg"))
        out = [(times[i] if i < len(times) else float(i), f.read_bytes()) for i, f in enumerate(files)]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if len(out) > max_n:
        idx = sorted({round(i * (len(out) - 1) / (max_n - 1)) for i in range(max_n)})
        out = [out[i] for i in idx]
    return out


def write_facts(code: str, r: dict, lab: dict, shots: list[tuple[float, bytes]], out_dir: Path | None = None) -> dict:
    """allframes-1113: the Analyst's full context for one Reel: <code>.md (every frame described with its time, actions, on-screen
    text, transcript, her own structure) + <code>-<n>.jpg contact sheets of every kept frame, time-stamped."""
    import io
    from PIL import Image, ImageDraw
    out_dir = out_dir or FACTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    f = lab.get("facts") or {}
    dna = lab.get("new_pattern") or {}
    md = [f"# ig:{code} - @{r.get('creator')} - {r.get('url') or ''}",
          f"views {r.get('views')}, posted {r.get('posted_at')}, {len(shots)} distinct frames, format {lab.get('format')}, hook {lab.get('hook')}, "
          f"sound {lab.get('sound_type')}", "", "## What happened", f.get("what_happened") or "", "", "## Actions in order"]
    md += [f"- {a}" for a in f.get("actions") or []]
    md += ["", "## Every frame (time: what is visible)"] + [f"- {x}" for x in f.get("frames_seen") or []]
    md += ["", "## On-screen text"] + ([f"- {x}" for x in f.get("on_screen_text") or []] or ["- none"])
    md += ["", "## Transcript", lab.get("transcript") or "(no speech)", "", "## Her own structure (Gemini's read; you judge the cluster)"]
    md += [f"- {k}: {dna[k]}" for k in ("situation", "trigger", "central_action", "viewer_question", "payoff") if dna.get(k)]
    per = SHEET_COLS * SHEET_ROWS
    sheets = []
    for si in range(0, len(shots), per):
        chunk = shots[si:si + per]
        tiles = [Image.open(io.BytesIO(b)).convert("RGB") for _, b in chunk]
        tw = max(t.width for t in tiles)
        th = max(t.height for t in tiles)
        sheet = Image.new("RGB", (SHEET_COLS * tw, SHEET_ROWS * (th + 28)), (255, 255, 255))
        dr = ImageDraw.Draw(sheet)
        for k, ((t, _), im) in enumerate(zip(chunk, tiles)):
            x, y = (k % SHEET_COLS) * tw, (k // SHEET_COLS) * (th + 28)
            sheet.paste(im, (x, y + 28))
            dr.text((x + 6, y + 6), f"#{si + k + 1}  {t:.2f}s", fill=(0, 0, 0))
        name = f"{code}-{len(sheets) + 1}.jpg"
        sheet.save(out_dir / name, quality=72)
        sheets.append(name)
    md += ["", "## Frame sheets (every distinct frame, numbered with its time)"] + [f"- {n}" for n in sheets]
    (out_dir / f"{code}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    return {"md": f"{code}.md", "sheets": sheets}


def clean_facts(keep: set, out_dir: Path | None = None) -> int:
    """Drop facts files of Reels no longer waiting for the Analyst (keeps the HoleBot sync small). upbank-1125 Task 2.1: the Reels of an
    unsaved weekly pattern batch part are kept too, and the part files themselves (batch-*.md) are never dropped here."""
    out_dir = out_dir or FACTS_DIR
    n = 0
    try:
        import pattern_batch as _PB
        keep = set(keep) | _PB.open_codes()
    except Exception:  # noqa: BLE001
        pass
    for p in out_dir.glob("*") if out_dir.exists() else []:
        code = p.name.split(".")[0].rsplit("-", 1)[0] if p.suffix == ".jpg" else p.stem
        if p.name.startswith("batch-"):
            continue
        if code not in keep:
            p.unlink(missing_ok=True)
            n += 1
    return n



def ensure_facts(codes, out_dir: Path | None = None, log=print) -> list:
    """factsfill-1125 (Coder): a Reel labelled BEFORE it joined the Analyst's todo got no facts file (write_facts runs only for
    _analyst_codes() at label time), so the Analyst had no transcript and failed the clear-queue wake. Back-fill: for each waiting
    code with a v3 label and no <code>.md on disk, rebuild the file from the label + the video on disk (no Gemini call, no cost)."""
    out_dir = out_dir or FACTS_DIR
    done = []
    try:
        labels = load()["labels"]
    except Exception:  # noqa: BLE001
        return done
    for code in sorted(set(codes or ())):
        lab = labels.get(code) or {}
        if lab.get("v") != LABEL_V or not lab.get("facts"):
            continue
        md = (lab.get("facts_file") or {}).get("md")
        if md and (out_dir / md).is_file():
            continue
        try:
            import reel_observation as RO
            path = RO.find_media("ig:" + code)
            if not path:
                continue
            shots = frames_all(Path(path))
            if not shots:
                continue
            ff = write_facts(code, {"creator": lab.get("creator"), "url": lab.get("url"), "views": lab.get("views"),
                                    "posted_at": lab.get("posted_at")}, lab, shots, out_dir=out_dir)
        except Exception as exc:  # noqa: BLE001 - one Reel never stops the rest
            log(f"ensure_facts {code}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        with open(LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = load()
            if isinstance(d["labels"].get(code), dict):
                d["labels"][code]["facts_file"] = ff
                d["labels"][code].pop("facts_file_error", None)
                _save(d)
        done.append(code)
    return done

def frames(path: Path, n: int = 6) -> list[bytes]:
    """The first frame + n-1 frames spread over the Reel, as small JPEGs (384 px tall: one Gemini image tile each)."""
    dur = _duration(path)
    times = [0.0] + ([dur * (i / n) for i in range(1, n)] if dur > 1 else [])
    out = []
    for t in times[:n]:
        jpg = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, min(t, max(0.0, dur - 0.2))):.2f}", "-i", str(path), "-frames:v", "1",
                              "-vf", "scale=-2:384", "-q:v", "6", "-f", "image2pipe", "-vcodec", "mjpeg", "-"],
                             capture_output=True, timeout=60).stdout
        if jpg:
            out.append(jpg)
    return out


def asr_lock():
    """The reels worker's Whisper lock, non-blocking: busy = a production job is transcribing -> stop, try the next run."""
    if TRANSCRIBE_HOOK or not ASR_LOCK.parent.exists():
        return None
    fh = open(ASR_LOCK, "a+")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise AsrBusy("ASR busy (a worker job is transcribing)")
    return fh


def transcribe(path: Path) -> str:
    if TRANSCRIBE_HOOK:
        return TRANSCRIBE_HOOK(path)
    # asr-1201 (Vincent Dec 1): the hosted large model first, the local engine (core/finish, pinned: called, never edited)
    # when it fails; every call and every fallback reason is in state/asr_hosted_log.jsonl
    import asr_hosted as AH
    return AH.text(path, purpose="label")


def _asr_mark(path) -> dict:
    """preflight1203: {"asr_fallback": why} when this file's hosted speech read fell back to the local model (core/asr_hosted)."""
    try:
        import asr_hosted as AH
        return AH.mark(path)
    except Exception:  # noqa: BLE001  a mark never stops a label
        return {}


def music(r: dict, sound_type: str | None = None) -> dict:
    ig = r.get("audio")
    original = (not ig) or str(ig).lower().startswith("original audio")
    key = os.environ.get("ACOUSTID_API_KEY") or ""
    if not key and (ROOT / ".env").exists():
        try:   # sourcing2-1202 C-LH29: the job run as admin cannot read the root-only .env; no key is the answer, never a failed label
            key = next((ln.split("=", 1)[1].strip() for ln in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
                        if ln.startswith("ACOUSTID_API_KEY=")), "")
        except OSError:
            key = ""
    fp = None
    if original:
        fp = ("skipped: no AcoustID key on this server (no account is created for it)" if not key else
              "skipped: fpcalc (Chromaprint) is not installed" if not shutil.which("fpcalc") else "available (not run in v1)")
    return {"ig_audio": ig, "kind": "original" if original else "licensed", "sound_type": sound_type, "fingerprint": fp}


# ------------------------------------------------------------------ Gemini (existing client: key + endpoint; images, never a video upload)
def gemini(text: str, images: list[bytes], model: str, sch: dict, video: bytes | None = None,
           thinking: str = "minimal") -> tuple[str, dict]:
    """ONE generateContent call: the prompt + the frames, or the prompt + the whole video (VIDEO Nov 30). thinking = the setting
    label_thinking_level (default "minimal", kept for cost; to compare on 20 Reels before changing)."""
    if GEMINI_HOOK:
        return GEMINI_HOOK(text, images) if video is None else GEMINI_HOOK(text, images, video=video)
    import requests
    sys.path.insert(0, str(ROOT))
    from clients.gemini_client import GEN, GeminiClient
    g = GeminiClient(model=model)
    parts = build_parts(text, images, video)
    cfg = {"responseMimeType": "application/json", "responseSchema": sch, "maxOutputTokens": 16384, "temperature": 0.2,
           "thinkingConfig": {"thinkingLevel": str(thinking or "minimal")}}
    for attempt in range(3):
        r = g.post({"contents": [{"role": "user", "parts": parts}], "generationConfig": cfg}, timeout=120)
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code == 400 and attempt == 0 and "thinking" in json.dumps(data).lower():
            cfg.pop("thinkingConfig", None)       # a model without thinking levels: ask again without it
            continue
        if r.status_code == 400 and attempt < 2 and "mediaresolution" in json.dumps(data).lower().replace("_", ""):
            cfg.pop("mediaResolution", None)
            continue
        if not r.ok:
            msg = str((data.get("error") or {}).get("message") or r.text)[:200]
            if video is not None and (r.status_code == 413 or (r.status_code == 400 and
                                      re.search(r"video|mime|inline|payload|too large|size", msg, re.I))):
                raise VideoRejected(f"Gemini {r.status_code}: {msg}")
            raise RuntimeError(f"Gemini {r.status_code}: {msg}")
        text_out = "".join(p.get("text", "") for p in (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []))
        return text_out, data.get("usageMetadata") or {}
    raise RuntimeError("Gemini: no answer")


def cost(usage: dict, s: dict) -> float:
    """From the API's own usage numbers. With promptTokensDetails (per modality: TEXT, IMAGE, VIDEO, AUDIO) each modality is priced:
    AUDIO at label_price_audio_in_per_m when that setting exists, the rest at label_price_in_per_m. Without details: promptTokenCount."""
    det = [x for x in (usage.get("promptTokensDetails") or []) if isinstance(x, dict)]
    if det:
        p_in = float(s["label_price_in_per_m"])
        p_au = float(s.get("label_price_audio_in_per_m") or p_in)
        usd_in = sum(int(x.get("tokenCount") or 0) / 1e6 * (p_au if str(x.get("modality")).upper() == "AUDIO" else p_in) for x in det)
        tout = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
        return round(usd_in + tout / 1e6 * float(s["label_price_out_per_m"]), 6)
    tin = int(usage.get("promptTokenCount") or 0)
    tout = int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0)
    return round(tin / 1e6 * float(s["label_price_in_per_m"]) + tout / 1e6 * float(s["label_price_out_per_m"]), 6)


# ------------------------------------------------------------------ one Reel, the run
def transcribe_locked(path: Path) -> str:
    """Hold the ASR lock only while Whisper runs (a production job waiting gets it right after); busy -> AsrBusy."""
    fh = asr_lock()
    import signal

    def _late(*_):
        raise TimeoutError(f"speech-to-text took over {ASR_TIMEOUT_S} s (server busy)")
    old = signal.signal(signal.SIGALRM, _late) if ASR_TIMEOUT_S > 0 else None   # coder-timeout-1128
    if old is not None:
        signal.alarm(ASR_TIMEOUT_S)
    try:
        return transcribe(path)
    finally:
        if old is not None:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, old)
        if fh:
            fh.close()


def label_one(code: str, r: dict, s: dict, v: dict, tmp_root: str | None = None, old_desire=None) -> dict:
    media = r.get("media") or {}
    url = media.get("video_small") or media.get("video")
    local = None
    try:   # facts-1113: the Analyst queue's video already on disk (never expires)
        import reel_observation as RO
        local = RO.find_media("ig:" + code)
    except Exception:  # noqa: BLE001
        local = None
    if not url and not local and not r.get("url"):
        raise RuntimeError("no video link stored")
    tmp = tempfile.mkdtemp(prefix="rl-", dir=tmp_root or os.environ.get("TMPDIR") or None)
    try:
        path = Path(tmp) / "v.mp4"
        if local and Path(local).exists():
            shutil.copyfile(local, path)
        else:
            fetch_video(r, path)          # labels-link-1120
        shots = frames_all(path)          # allframes-1113
        try:                              # poscards-1122 T3: keep proof frames on our server (a frame failure never fails a label)
            import proof_frames as PF
            PF.store(r.get("creator"), code, shots)
        except Exception:  # noqa: BLE001
            pass
        try:                              # fix1201 frames: the map's frames are cut from this video, not the scan's screenshots (never fails a label)
            import video_frames as VF
            VF.refresh(r.get("creator"), code, path)
        except Exception:  # noqa: BLE001
            pass
        g_shots = shots if len(shots) <= GEMINI_FRAMES else [shots[round(k * (len(shots) - 1) / (GEMINI_FRAMES - 1))] for k in range(GEMINI_FRAMES)]   # allframes-1113 part 3
        imgs = [b for _, b in g_shots]
        if not imgs:
            raise RuntimeError("ffmpeg read no frames")
        # labeller-1202 (Vincent Dec 2 2026, approved plan: "Paid Whisper / speech reading is removed from labelling"): no speech-to-text
        # on the label path, hosted or local; in video mode the model hears the sound itself. core/usfit_read keeps transcribe_locked.
        text = ""
        vbytes, fallback, secs = None, None, 0.0
        if video_on():
            size = path.stat().st_size
            if size <= INLINE_VIDEO_MAX:
                vbytes, secs = path.read_bytes(), _duration(path)
            else:
                fallback = f"over the inline limit ({size / 1048576:.1f} MB > {INLINE_VIDEO_MAX // 1048576} MB)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)            # the video never stays: labels only
    v4 = bool(v.get("reader") == LV)
    P, SCH, CL = (prompt_v4, schema_v4, lambda raw: clean_v4(raw, v, code, s, old_desire)) if v4 else (prompt, schema, lambda raw: clean(raw, v))
    think = s.get("label_thinking_level") or "minimal"
    times = ", ".join(f"{i + 1} @{t:.2f}s" for i, (t, _) in enumerate(g_shots))
    raw, usage, read = None, None, "frames"
    if vbytes is not None:   # VIDEO: the whole video in the same single call; ONE fallback to the frames, never on an outage
        n_sec = max(1, min(MAX_FRAMES, int(round(secs or 0)) or 1))
        vsch = SCH(v)
        vsch["properties"]["frames_seen"] = {**vsch["properties"]["frames_seen"], "minItems": 1, "maxItems": video_lines_cap(n_sec, s)}
        vp = (prompt_v4(r, text, v, mode="video", lines=video_lines(s)) if v4 else prompt(r, text, v).replace(
            "You get frames\nof it (frame 1 = the first frame)", "You get the FULL VIDEO with its sound (read at 1 frame a second)"))
        try:
            raw, usage = gemini(vp + f"\nThe video is about {secs:.0f} s long. Describe what CHANGES from second to second (pose, position, who is in shot, action, text); never repeat a line word for word.",
                                [], s["label_model"], vsch, video=vbytes, thinking=think)
            read = "video"
        except Exception as exc:  # noqa: BLE001
            if outage(exc):
                raise                      # the provider is out: the frames would be refused too (no second paid call)
            fallback = f"{type(exc).__name__}: {str(exc)[:120]}"
            raw = None
    if raw is None:
        sch = SCH(v)   # allframes-1113 part 2: exactly one line per frame
        sch["properties"]["frames_seen"] = {**sch["properties"]["frames_seen"], "minItems": len(g_shots), "maxItems": len(g_shots)}
        raw, usage = gemini(P(r, text, v) + f"\nThe {len(g_shots)} frames you get, in order (number @ time): {times}. Describe what CHANGES from frame to frame (pose, position, who is in shot, action, text); never repeat a line word for word.", imgs,
                            s["label_model"], sch, thinking=think)
    lab = CL(raw)
    out = {**lab, "music": music(r, lab["sound_type"]), "transcript": "", "speech": "none: the label path reads no speech (labeller-1202)", "frames": len(imgs), "frames_sent": len(imgs) if read == "frames" else 0,
           "model": s["label_model"], "read": read, "thinking": think,
           **({"video_fallback": fallback} if fallback else {}), **({"video_secs": round(secs, 1)} if read == "video" else {}),
           "tokens": {"in": usage.get("promptTokenCount"), "out": usage.get("candidatesTokenCount"), "thoughts": usage.get("thoughtsTokenCount"),
                      "by_modality": {str(x.get("modality")): x.get("tokenCount") for x in (usage.get("promptTokensDetails") or [])
                                      if isinstance(x, dict)}},
           "cost_usd": cost(usage, s), "at": _iso()}
    if code in _analyst_codes():          # allframes-1113: the Analyst's full context file + frame sheets
        try:
            out["facts_file"] = write_facts(code, r, out, shots)
        except Exception as exc:  # noqa: BLE001  the label still counts; the card falls back to the facts inline
            out["facts_file_error"] = f"{type(exc).__name__}: {str(exc)[:120]}"
    return out


def todo(src: dict, d: dict, s: dict, now: datetime, codes: list[str] | None = None) -> list[tuple[str, dict]]:
    live = {h for h, x in (src.get("handles") or {}).items() if not x.get("removed_at")}
    t0 = (now - timedelta(days=int(s["label_max_age_days"]))).timestamp()
    aq = _analyst_codes()
    prio = priority_codes()   # poscards-1122 T6: Reels a card cites or a bot flags come first (any age)
    rows, late = [], []   # labels-link-1120: late = preview link expired, fetched by the Instagram link within the daily limit
    for code, r in (src.get("reels") or {}).items():
        if codes and code not in codes:
            continue
        prev = d["labels"].get(code) or {}
        if prev.get("format") and prev.get("v") == LABEL_V and not codes:   # clusterfit-1113: v1 labels are re-labelled
            continue
        if prev.get("error") and not codes:
            if now.timestamp() - _ts(prev.get("at")) < RETRY_ERROR_S:
                continue
            if prev.get("tries", 0) >= MAX_TRIES and not outage(prev.get("error")):   # labels-retry-1120: an outage uses up no tries
                continue
        queued = code in aq
        if r.get("creator") not in live:
            continue
        by_link = not queued and needs_link(r, now)
        if by_link and not r.get("url"):
            continue
        if _ts(r.get("posted_at")) < t0 and not codes and not queued and code not in prio:
            continue
        (late if by_link and not codes else rows).append((code, r))
    lab = lambda c: d["labels"].get(c) or {}
    _xv = lambda r: -float(r.get("x") or 0)   # market-machine plan1 T1 (Vincent Nov 26): outliers first, the budget goes where desire shows
    pr = pile_rank(d, src, s)   # sourcing2-1202 C-SL07: Reels of piles near the birth line next (after cards / bots / the Analyst)
    rows.sort(key=lambda cr: (cr[0] not in prio, cr[0] not in aq, bool(lab(cr[0]).get("format")), bool(lab(cr[0]).get("error")), pr(cr[0]), _xv(cr[1]), -_ts(cr[1].get("posted_at"))))
    ref = d.get("link_refused") or {}   # a Reel Instagram refused before goes behind the others: a deleted Reel must not stall the queue
    late.sort(key=lambda cr: (cr[0] not in prio, int(ref.get(cr[0]) or 0), pr(cr[0]), _xv(cr[1]), -_ts(cr[1].get("posted_at"))))
    n_link = link_left(d, s, now)   # labels-link-1120: after every Reel whose preview link still lives (it dies in about 35 h)
    # upstream-1126 (Vincent Nov 26 "Yes, plan and build"): Reels that failed on a provider outage (612 on Gemini 402, Nov 14-16)
    # get their own share of the link fetches, or newer expired Reels take the whole day forever. Priority Reels stay first; a
    # share one side cannot fill goes to the other. label_outage_link_share is a GUESS (0.5).
    pri = [x for x in late if x[0] in prio][:n_link]
    room = n_link - len(pri)
    rest = [x for x in late if x[0] not in prio]
    out_l = [x for x in rest if outage(lab(x[0]).get("error"))]
    new_l = [x for x in rest if not outage(lab(x[0]).get("error"))]
    k = min(len(out_l), int(room * float(s.get("label_outage_link_share", OUTAGE_LINK_SHARE))))
    new_l = new_l[:room - k]
    out_l = out_l[:room - len(new_l)]
    late = pri + out_l + new_l
    rows = ([x for x in rows if x[0] in prio] + [x for x in late if x[0] in prio]          # poscards-1122 T6: priority first
            + [x for x in rows if x[0] not in prio] + [x for x in late if x[0] not in prio])
    return rows   # facts-1113: the Reels waiting for the Analyst first, then never-labelled, then retries (labels-retry-1120), then re-labels


PILE_HOOK = None   # tests: fn(d, src, s) -> rank fn


def pile_rank(d: dict, src: dict, s: dict):
    """sourcing2-1202 C-SL07: code -> sort key, (0, -size) for a Reel of an open pile near the birth line (core/label_rules), else
    (1, 0). Setting label_pile_first false, or anything failing here = every Reel (1, 0) = the order as before."""
    flat = lambda code: (1, 0)
    if PILE_HOOK is not None:
        return PILE_HOOK(d, src, s)
    try:   # (core/label_rules.pile_ranker's rank fn itself answers (1, 0) on any error)
        import label_rules as LR
        if not LR.pile_first_on(s):
            return flat
        import verticals as VT
        if VT.mode() != "verticals":
            return flat
        cur = (lambda lab: lab.get("lv") == LV)   # only the current reader's labels say where a creator's NEW Reel lands
        return LR.pile_ranker(d.get("labels") or {}, src.get("reels") or {}, int(VT.bars()["vertical_reels"]), predicts=cur)
    except Exception:  # noqa: BLE001 - the order is a preference; the labels never stop over it
        return flat


# ------------------------------------------------------------------ VIDEO: re-read the old frame labels by video (switch label_video_reread)
def _local_video(code: str):
    try:
        import reel_observation as RO
        p = RO.find_media("ig:" + code)
        return p if p and Path(p).exists() else None
    except Exception:  # noqa: BLE001
        return None


def reread_todo(d: dict, src: dict, now: datetime, local_of=None, rank=None) -> list:
    """Labelled Reels not read by video yet -> [(code, reel, needs_link_fetch)]: the ones fetchable for free (the video on this
    server or a live preview link) first, then the ones needing the Instagram link fetch; oldest label first inside each
    (rank given = sourcing2-1202 C-SL07: growing piles first inside each, then oldest label).
    Left out: a Reel the re-read could not fetch before (reread_skip) and a Reel with no way to fetch it."""
    local_of = local_of or _local_video
    reels = src.get("reels") or {}
    free, link = [], []
    for c, l in (d.get("labels") or {}).items():
        if not (isinstance(l, dict) and l.get("format") and l.get("v") == LABEL_V and l.get("read") != "video"
                and not l.get("reread_skip") and c in reels):
            continue
        r = reels[c]
        if local_of(c) or not needs_link(r, now):
            free.append((c, r, False))
        elif r.get("url"):
            link.append((c, r, True))
    at = lambda x: str((d["labels"][x[0]] or {}).get("at") or "")
    key = (lambda x: (rank(x[0]), at(x))) if rank else at
    return sorted(free, key=key) + sorted(link, key=key)


def _reread(d: dict, src: dict, s: dict, now: datetime, room: int, spent: float, count: int, out: dict, log, local_of=None) -> tuple:
    """Inside the same daily caps and the same Instagram link-fetch limit (LINK_FETCH_PER_DAY, shared with new Reels, never raised).
    The old label stays until a new one exists; the new one keeps the old summary as prev."""
    if room <= 0 or not video_on():
        return spent, count
    day = _day(now)
    v = vocab_v4() if reader_v4() else vocab()
    out["reread"] = []
    refused = 0
    t0 = time.monotonic()
    for code, r, by_link in reread_todo(d, src, now, local_of, rank=pile_rank(d, src, s)):
        if len(out["reread"]) >= room:
            break
        if time.monotonic() - t0 > RUN_BUDGET_S:
            out["skipped"] = f"run time budget reached ({RUN_BUDGET_S} s) during the re-read"
            break
        if spent >= float(s["label_spend_cap_usd_day"]) or count >= int(s["label_max_per_day"]):
            out["skipped"] = "a daily cap was reached during the re-read"
            break
        if by_link:
            if link_left(d, s, now) <= 0:
                continue                      # waits for tomorrow's link fetches
            d.setdefault("link_fetch", {})[day] = int((d.get("link_fetch") or {}).get(day) or 0) + 1
        old = d["labels"].get(code) or {}
        try:
            lab = label_one(code, r, s, v, **({"old_desire": old["desire"]} if old.get("desire") else {}))   # old desire untouched
        except LinkRefused as exc:
            d.setdefault("link_refused", {})[code] = int((d.get("link_refused") or {}).get(code) or 0) + 1
            refused += 1
            if refused >= 2:
                d["link_block"] = {"day": day, "at": _iso(), "why": str(exc)[:160]}
            continue
        except AsrBusy as exc:
            out["skipped"] = f"{exc}: the re-read waits for the next run"
            break
        except Exception as exc:  # noqa: BLE001 - the old label stays
            if outage(exc):
                out["skipped"] = "the label provider is out of credit or down: the re-read waits for the next run"
                break
            old["reread_skip"] = f"{type(exc).__name__}: {str(exc)[:160]}"   # e.g. the Reel can no longer be fetched
            d["labels"][code] = old
            continue
        refused = 0
        lab["prev"] = {k: old.get(k) for k in ("format", "desire", "cluster_guess", "at", "cost_usd", "model")}
        lab["prev"]["read"] = old.get("read") or "frames"
        lab["prev"]["tokens_in"] = (old.get("tokens") or {}).get("in")
        d["labels"][code] = lab
        spent += lab["cost_usd"]
        count += 1
        out["reread"].append({"code": code, "read": lab.get("read"), "cost_usd": lab["cost_usd"]})
        log(f"re-read {code} by {lab.get('read')}: {lab['format']} / {lab['desire']} (${lab['cost_usd']:.5f})")
        d["spend"][day], d["count"][day] = round(spent, 6), count
        with open(LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            _save(d)
    return spent, count


# ------------------------------------------------------------------ poscards-1122 T6: priority codes + re-opening outage failures
PRIORITY = STATE / "label_priority.json"
PRIORITY_LOCK = STATE / ".label_priority.lock"
CODE_OK = re.compile(r"^[A-Za-z0-9_-]{5,40}$")


def priority_codes() -> set:
    d = _read(PRIORITY, {}) or {}
    return set((d.get("codes") or {}).keys()) if isinstance(d.get("codes"), dict) else set()


def _priority_edit(fn) -> int:
    STATE.mkdir(parents=True, exist_ok=True)
    with open(PRIORITY_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _read(PRIORITY, {}) or {}
        if not isinstance(d.get("codes"), dict):
            d = {"codes": {}}
        n = fn(d["codes"])
        if n:
            tmp = PRIORITY.with_suffix(".tmp")
            tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
            os.chmod(tmp, 0o644)
            os.replace(tmp, PRIORITY)
        return n


def prioritise(codes: list[str], by: str, hint: str = "") -> int:
    """Put Reels first in the label queue (a card cites them, a bot flags a pattern). Returns how many codes were taken."""
    ok = [str(c).strip() for c in codes or [] if CODE_OK.match(str(c or "").strip())]

    def add(m: dict) -> int:
        for c in ok:
            m[c] = {"by": str(by or "")[:40], "at": _iso(), "hint": str(hint or "")[:200]}
        return len(ok)
    return _priority_edit(add)


def unprioritise(codes: list[str]) -> int:
    """A done label leaves the priority list."""
    def drop(m: dict) -> int:
        return sum(1 for c in list(codes or []) if m.pop(c, None) is not None)
    return _priority_edit(drop)


def retry_failed_pure(d: dict) -> dict:
    """Reset the tries of reads the provider refused (out of credit / down: OUTAGE). A Reel's own failures keep their tries."""
    reset = []
    for code, lab in (d.get("labels") or {}).items():
        if isinstance(lab, dict) and lab.get("error") and outage(lab.get("error")) and int(lab.get("tries") or 0) > 0:
            lab["tries"] = 0
            reset.append(code)
    return {"reset": len(reset), "codes": reset}


def retry_failed(log=print) -> dict:
    with open(LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = load()
        out = retry_failed_pure(d)
        if out["reset"]:
            _save(d)
    failed = sum(1 for x in d["labels"].values() if isinstance(x, dict) and x.get("error"))
    log(f"reset {out['reset']} of {failed} failed reads (provider out of credit / down); they are read again inside the daily caps")
    return {"reset": out["reset"], "failed": failed}


def _analyst_codes() -> set:
    try:
        import source_video_fit as SVF
        return {str(i.get("content_id")).split(":")[-1] for i in SVF.todo()}
    except Exception:  # noqa: BLE001
        return set()


def tick(max_n: int | None = None, codes: list[str] | None = None, log=print, now: datetime | None = None, follow_up: bool = True) -> dict:
    import market_trends as MT
    now = now or _now()
    s = MT.settings()
    out = {"labeled": [], "errors": [], "skipped": None}
    STATE.mkdir(parents=True, exist_ok=True)
    with open(RUN_LOCK, "a+") as rl:
        try:
            fcntl.flock(rl, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"busy": "another labels run"}
        src = _read(STATE / "sourcing.json", {}) or {}
        d = load()
        day = _day(now)
        spent, count = float(d["spend"].get(day) or 0.0), int(d["count"].get(day) or 0)
        rows = todo(src, d, s, now, codes)
        cap = int(max_n or s["label_max_per_run"])
        if spent >= float(s["label_spend_cap_usd_day"]):
            out["skipped"] = f"daily spend cap reached (${spent:.4f} of ${float(s['label_spend_cap_usd_day']):.2f})"
        elif count >= int(s["label_max_per_day"]):
            out["skipped"] = f"daily label cap reached ({count})"
        elif rows:
            v = vocab_v4() if reader_v4() else vocab()
            refused_run = 0   # labels-link-1120
            t_run = time.monotonic()
            for code, r in rows[:cap]:
                if time.monotonic() - t_run > RUN_BUDGET_S:   # coder-timeout-1128
                    out["skipped"] = f"run time budget reached ({RUN_BUDGET_S} s): the rest waits for the next run"
                    break
                if spent >= float(s["label_spend_cap_usd_day"]) or count >= int(s["label_max_per_day"]):
                    out["skipped"] = "a daily cap was reached during the run"
                    break
                by_link = code not in (codes or []) and needs_link(r, now)   # labels-link-1120
                if by_link:
                    d.setdefault("link_fetch", {})[day] = int((d.get("link_fetch") or {}).get(day) or 0) + 1
                try:
                    od = (d["labels"].get(code) or {}).get("desire")   # an old label's desire field stays as it was
                    lab = label_one(code, r, s, v, **({"old_desire": od} if od else {}))
                except LinkRefused as exc:        # labels-link-1120: not the Reel's failure. Twice in a row = the burner: stop for today
                    d.setdefault("link_refused", {})[code] = int((d.get("link_refused") or {}).get(code) or 0) + 1
                    refused_run += 1
                    if refused_run >= 2:
                        d["link_block"] = {"day": day, "at": _iso(), "why": str(exc)[:160]}
                        out["skipped"] = "Instagram refused the burner: fetching by link waits until tomorrow"
                        break
                    continue
                except AsrBusy as exc:            # production Whisper comes first: stop, the rest waits for the next run
                    out["skipped"] = f"{exc}: labels wait for the next run"
                    break
                except Exception as exc:  # noqa: BLE001 - one Reel failing does not stop the run
                    prev = d["labels"].get(code) or {}
                    d["labels"][code] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}", "tries": int(prev.get("tries") or 0) + 1, "at": _iso()}
                    out["errors"].append({"code": code, "error": str(exc)[:200]})
                    if outage(exc):   # labels-retry-1120: the next Reel would be refused too; no download + speech-to-text for nothing
                        out["skipped"] = "the label provider is out of credit or down: the rest waits for the next run"
                        d["spend"][day], d["count"][day] = round(spent, 6), count
                        break
                else:
                    d["labels"][code] = lab
                    try:
                        unprioritise([code])      # poscards-1122 T6: a done label leaves the priority list
                    except Exception:  # noqa: BLE001
                        pass
                    spent += lab["cost_usd"]
                    count += 1
                    refused_run = 0
                    out["labeled"].append({"code": code, "format": lab["format"], "desire": lab["desire"], "cluster": lab["cluster_guess"],
                                           "cost_usd": lab["cost_usd"]})
                    log(f"labeled {code}: {lab['format']} / {lab['desire']} / {lab['cluster_guess']} (${lab['cost_usd']:.5f})")
                d["spend"][day], d["count"][day] = round(spent, 6), count
                with open(LOCK, "a+") as lk:
                    fcntl.flock(lk, fcntl.LOCK_EX)
                    _save(d)
        out["left"] = max(0, len(rows) - len(out["labeled"]) - len(out["errors"]))
        if not out["skipped"] and out["left"] == 0 and not codes and reread_on():   # VIDEO: new Reels first, then old labels
            spent, count = _reread(d, src, s, now, int(max_n or s["label_max_per_run"]) - len(out["labeled"]) - len(out["errors"]),
                                   spent, count, out, log)
        out["spend_today"] = round(spent, 6)
        d["runs"] = (d.get("runs") or [])[-19:] + [{"at": _iso(), "labeled": len(out["labeled"]), "errors": len(out["errors"]),
                                                    "skipped": out["skipped"], "spend_today": out["spend_today"]}]
        with open(LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            _save(d)
    if out["labeled"] or out["errors"]:
        out["cost_list_usd_month"] = log_cost(load(), now)
    if follow_up:
        try:
            t = MT.refresh(now)
            out["trends"] = {"reels_now": t["reels_now"], "rising": len(t["rising"]), "falling": len(t["falling"])}
        except Exception as exc:  # noqa: BLE001
            out["trends_error"] = str(exc)[:200]
        try:
            out["deep_reads"] = MT.deep_reads(now)
        except Exception as exc:  # noqa: BLE001
            out["deep_reads_error"] = str(exc)[:200]
    return out


COST_ITEM = "Gemini labels (Sourcing, month to date)"


def log_cost(d: dict, now: datetime | None = None) -> float | None:
    """The month's label spend on hole.fm's cost list (state/costs.json through core/money.save_costs), next to R-SPEND.
    Updated when the cents change; the $1/day cap (label_spend_cap_usd_day) stays the brake."""
    now = now or _now()
    month = now.astimezone(ICT).strftime("%Y-%m")
    mtd = round(sum(float(v or 0) for k, v in (d.get("spend") or {}).items() if str(k).startswith(month)), 2)
    try:
        import money as MO
        c = MO.costs()
        items = [dict(i) for i in c["items"]]
        cur = next((i for i in items if i.get("name") == COST_ITEM), None)
        if cur and round(float(cur.get("usd_month") or 0), 2) == mtd:
            return mtd
        if cur:
            cur["usd_month"] = mtd
        else:
            items.append({"name": COST_ITEM, "usd_month": mtd, "kind": "tools"})
        MO.save_costs(items, by="core/reel_labels.py (auto, label spend)")
        return mtd
    except Exception:  # noqa: BLE001 - never stop labeling over the cost list
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tick")
    t.add_argument("--max", type=int)
    t.add_argument("--codes", default="")
    t.add_argument("--no-follow-up", action="store_true", help="label only (no trends refresh, no deep reads)")
    s = sub.add_parser("show")
    s.add_argument("code", nargs="?")
    sub.add_parser("remap-desires", help="re-map stored desire values to the bank / known groups (no model call)")
    sub.add_parser("retry-failed", help="read again the Reels the provider refused (out of credit / down); poscards-1122 T6")
    ns = ap.parse_args(argv)
    if ns.cmd == "retry-failed":
        print(json.dumps(retry_failed(), indent=1))
        return 0
    if ns.cmd == "remap-desires":
        v = vocab()
        with open(LOCK, "a+") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            d = load()
            moved = []
            for code, lab in d["labels"].items():
                if lab.get("desire"):
                    k = desire_key(lab["desire"], v)
                    if k != lab["desire"]:
                        moved.append((code, lab["desire"], k))
                        lab["desire"] = k
            _save(d)
        print(json.dumps(moved, indent=1))
        return 0
    if ns.cmd == "tick":
        codes = [c for c in ns.codes.split(",") if c] or None
        print(json.dumps(tick(ns.max, codes, follow_up=not ns.no_follow_up), indent=1, default=str), flush=True)
    else:
        d = load()
        print(json.dumps(d["labels"].get(ns.code) if ns.code else {"labels": len(d["labels"]), "spend": d["spend"], "count": d["count"],
                                                                 "runs": d["runs"][-5:]}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
