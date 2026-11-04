"""
Browser-lane bridge. REUSES Hole AI's proven Electron automation instead of reimplementing
kling.ai / GPT / IG drivers. Hole AI holds the logged-in sessions (Kling, AIO, IG cookies)
in persistent partitions, so we drive IT rather than a fresh browser.

Reuse map (discovered from Hole AI main.js):
  IG/social scrape  -> scrapeSocialProfile({sourceUrl, rawDir, cookiesFile})   [generic, env-parametrized]
  Kling MC          -> submitKlingStagehandJob(payload) + 'hole-ai-kling-stagehand-check' poll
  AIO MC            -> 'hole-ai-aio-fm-submit' / 'hole-ai-aio-fm-playground-run'
  GPT               -> 'hole-ai-openai-responses'   (API) ; GPT-web loop = Stagehand (see NOTE)
  Gemini analyze    -> 'hole-ai-seedance-ai-gemini-analyze'
  stitch            -> 'hole-ai-seedance-ai-stitch-clips'

Two invocation modes:
  A) HEADLESS CLI  — launch the Electron app with a flag + env vars, read JSON from stdout.
     Works TODAY for the social scraper (env-parametrized). See run_scrape().
  B) RUNNING-APP IPC — for Kling/AIO/GPT we need the app running; cleanest is a thin local
     HTTP endpoint in Hole AI (see bridge/HOLE_AI_ADDITIONS.md for the ~30-line addition).
Until (B) lands, browser-lane steps fall back to human handoff (prep inputs -> you run it ->
drop output back). The pipeline degrades gracefully rather than failing.
"""
from __future__ import annotations
import json, os, subprocess
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import config_loader as C

HOLE_AI_DIR = Path(C.get("assets.holeai_dir", r"C:/Users/Administrator/Documents/Hole AI"))


class BridgeUnavailable(RuntimeError):
    pass


def _electron_cmd(extra_args: list[str]) -> list[str]:
    """Prefer a built exe; else `npm run start` in the Hole AI dir."""
    if os.environ.get("HOLEAI_USE_SOURCE") == "1":
        npm = "npm.cmd" if sys.platform.startswith("win") else "npm"
        return [npm, "--prefix", str(HOLE_AI_DIR), "run", "start", "--", *extra_args]
    # Prefer the unpacked runtime executable; the release folder also contains the
    # installer, which cannot accept automation flags.
    preferred = HOLE_AI_DIR / "release" / "win-unpacked" / "HoleA.I.exe"
    if preferred.exists():
        return [str(preferred), *extra_args]
    for exe in HOLE_AI_DIR.glob("release/**/HoleA*.exe"):
        if "setup" not in exe.name.lower():
            return [str(exe), *extra_args]
    # dev fallback
    npm = "npm.cmd" if sys.platform.startswith("win") else "npm"
    return [npm, "--prefix", str(HOLE_AI_DIR), "run", "start", "--", *extra_args]


# ---------- A) headless social scrape (works today via env) ----------
def run_scrape(source_url: str, out_dir: str, cookies_file: str = "", max_posts: int = 30,
               platform_env: str = "HOLEAI_X") -> dict:
    """
    Drive Hole AI's social scraper headlessly. It writes per-post metadata json (incl. stats)
    into out_dir. Returns {out_dir, ran}. NOTE: today the smoke-test harness only iterates
    X/Threads/TikTok; for a single arbitrary URL (incl. Instagram) Hole AI needs the tiny
    `--scrape-one` flag documented in bridge/HOLE_AI_ADDITIONS.md.
    """
    env = dict(os.environ)
    env["HOLEAI_SOCIAL_TEST_OUTPUT"] = out_dir
    env["HOLEAI_SOCIAL_TEST_MAX"] = str(max_posts)
    env[f"{platform_env}_TEST_URL"] = source_url
    if cookies_file:
        env[f"{platform_env}_COOKIE"] = cookies_file
    # Instagram needs a single-target invocation; the legacy smoke-test harness only
    # exercises its fixed X/Threads/TikTok cases. This remains read-only and ephemeral.
    if platform_env == "HOLEAI_IG" or "instagram.com" in source_url.lower():
        env.update({"SCRAPE_URL": source_url, "SCRAPE_OUT": out_dir,
                    "SCRAPE_COOKIES": cookies_file or "", "SCRAPE_MAX": str(max_posts)})
        cmd = _electron_cmd(["--scrape-one"])
    else:
        cmd = _electron_cmd(["--social-scraper-smoke-test"])
    try:
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
    except FileNotFoundError as e:
        raise BridgeUnavailable(f"Could not launch Hole AI ({e}). Build it or start it first.")
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    return {"out_dir": out_dir, "ran": True, "stdout_tail": proc.stdout[-800:]}


def collect_scraped_posts(out_dir: str) -> list[dict]:
    """Read every per-post metadata json the scraper wrote; normalize stats."""
    posts = []
    for j in Path(out_dir).rglob("*.json"):
        if j.name in ("post.json",):
            continue
        try:
            m = json.loads(j.read_text(encoding="utf-8"))
        except Exception:
            continue
        stats = m.get("stats", {}) or {}
        posts.append({
            "post_id": m.get("post_id"), "url": m.get("post_url"),
            "caption": m.get("caption", ""), "created_at": m.get("created_at", ""),
            "plays": stats.get("views") or stats.get("playCount") or stats.get("play_count"),
            "likes": stats.get("likes") or stats.get("likeCount"),
            "comments": stats.get("replies") or stats.get("comments"),
            "media_path": str(j.with_suffix("")) ,
        })
    return posts


# ---------- B) running-app IPC (needs the HTTP addition) ----------
def _ipc_endpoint() -> str | None:
    return C.get("browser_lanes.holeai_bridge_url")  # e.g. http://127.0.0.1:8777


def ipc_call(channel: str, payload: dict, timeout: int = 900) -> dict:
    url = _ipc_endpoint()
    if not url:
        raise BridgeUnavailable(
            f"Running-app bridge not configured. Add the local HTTP endpoint to Hole AI "
            f"(bridge/HOLE_AI_ADDITIONS.md) and set browser_lanes.holeai_bridge_url. "
            f"Channel wanted: {channel}")
    import requests
    r = requests.post(f"{url.rstrip('/')}/ipc", json={"channel": channel, "payload": payload}, timeout=timeout)
    r.raise_for_status()
    return r.json()


def kling_mc_submit(payload: dict) -> dict:
    return ipc_call("hole-ai-kling-stagehand-submit", payload)


def kling_mc_check(job_id: str) -> dict:
    return ipc_call("hole-ai-kling-stagehand-check", {"jobId": job_id})


def aio_mc_submit(payload: dict) -> dict:
    return ipc_call("hole-ai-aio-fm-submit", payload)


def social_scrape(payload: dict) -> dict:
    return ipc_call("hole-ai-social-profile-scrape", payload)


# ---------- folder-drop: full motion-control pipeline via Hole AI supervisor ----------
def drop_to_holeai_inbox(reel_path: str, meta: dict | None = None) -> dict:
    """
    Drop a driving reel (+ optional sidecar meta json) into Hole AI's inbox folder. Hole AI's
    supervisor runs the FULL pipeline (face-swap -> element create/select -> Kling MC -> finish)
    and writes the result to the review/output folder. This is the driver for the motion-control
    lane, because submitKlingStagehandJob needs a job Hole AI's own pipeline prepares.
    Returns {dropped, inbox, review_dir}.
    """
    import shutil, json
    inbox = C.get("browser_lanes.holeai_inbox_folder", "")
    if not inbox:
        raise BridgeUnavailable("browser_lanes.holeai_inbox_folder not set (run /onboard).")
    Path(inbox).mkdir(parents=True, exist_ok=True)
    dest = Path(inbox) / Path(reel_path).name
    shutil.copyfile(reel_path, dest)
    if meta:
        dest.with_suffix(dest.suffix + ".json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"dropped": str(dest), "inbox": inbox,
            "review_dir": C.get("browser_lanes.holeai_review_folder", "")}


def poll_holeai_review(name_hint: str, review_dir: str = "", since_mtime: float = 0.0) -> str | None:
    """Look for a finished output in Hole AI's review/output folder matching a hint. Returns path or None."""
    review_dir = review_dir or C.get("browser_lanes.holeai_review_folder", "")
    d = Path(review_dir)
    if not d.exists():
        return None
    hits = [p for p in d.rglob("*") if p.suffix.lower() in {".mp4", ".mov"}
            and (not name_hint or name_hint.lower() in p.name.lower())
            and p.stat().st_mtime >= since_mtime]
    return str(sorted(hits, key=lambda p: p.stat().st_mtime, reverse=True)[0]) if hits else None


def collect_holeai_result(name_hint: str, out_path: str, timeout_s: int = 1800,
                          poll_s: int = 10, since_mtime: float = 0.0) -> str | None:
    """
    Block-poll Hole AI's review folder until a finished reel matching name_hint appears, then copy it
    into out_path. Closes the folder-drop loop (drop -> Hole AI supervisor -> finished reel -> here).
    Returns the copied path, or None on timeout.
    """
    import time, shutil
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        hit = poll_holeai_review(name_hint, since_mtime=since_mtime)
        if hit:
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(hit, out_path)
            return out_path
        time.sleep(poll_s)
    return None


def sweep_holeai_review(since_mtime: float = 0.0) -> list[str]:
    """Return all finished reels in the review folder newer than since_mtime (for batch collection)."""
    d = Path(C.get("browser_lanes.holeai_review_folder", ""))
    if not d.exists():
        return []
    return sorted((str(p) for p in d.rglob("*")
                   if p.suffix.lower() in {".mp4", ".mov"} and p.stat().st_mtime >= since_mtime),
                  key=lambda x: Path(x).stat().st_mtime, reverse=True)


# ---------- GPT-web refusal handler (for the storyboard/ref-pic loop) ----------
REFUSAL_MARKERS = ["can't help", "cannot help", "won't be able", "against", "policy",
                   "not able to create", "i'm sorry", "unable to generate"]


def looks_like_refusal(text: str) -> bool:
    t = (text or "").lower()
    return any(m in t for m in REFUSAL_MARKERS)


def soften_prompt(prompt: str) -> str:
    """One conservative rephrase pass to get past a soft refusal."""
    return (prompt
            .replace("revealing", "stylish").replace("cleavage", "neckline")
            .replace("sexy", "confident").replace("lingerie", "loungewear")
            + "\n(Keep it tasteful, editorial, fully clothed.)")


if __name__ == "__main__":
    print("Hole AI dir:", HOLE_AI_DIR, "exists:", HOLE_AI_DIR.exists())
    print("IPC endpoint configured:", bool(_ipc_endpoint()))
