"""Generation adapters for WaveSpeed MCP and the existing Kling CLI lanes.

WaveSpeed defaults to the official MCP server through one persistent session per
Python process. The CLI and HTTP adapters remain selectable for compatibility.
Every generation call spends credits; dry runs never submit a provider job.
"""
from __future__ import annotations
import concurrent.futures, hashlib, json, os, re, shutil, subprocess, threading, uuid
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C

WS = shutil.which("wavespeed") or "wavespeed"
KL = shutil.which("kling") or "kling"


def _dry() -> bool:
    return os.environ.get("GEN_DRYRUN", "") in ("1", "true", "yes")


def _run(argv: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


_MEDIA_EXT = r"mp4|mov|webm|png|jpe?g|webp|mp3|wav|m4a|aac|ogg|flac"   # incl. AUDIO (voice-changer outputs mp3)


def _first_url(text: str) -> str | None:
    m = re.search(r"https?://[^\s\"']+\.(?:" + _MEDIA_EXT + r")", text or "")
    return m.group(0) if m else None


def _urls_from_json(obj) -> list[str]:
    """Pull output URLs out of whatever JSON shape the CLI emits."""
    found = []
    def walk(o):
        if isinstance(o, str) and o.startswith("http"):
            found.append(o)
        elif isinstance(o, dict):
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(obj)
    seen, out = set(), []                       # Kling repeats the same output URL 2-3× — dedupe, keep order
    for u in found:
        if re.search(r"\.(?:" + _MEDIA_EXT + r")(\?|$)", u) and u not in seen:
            seen.add(u); out.append(u)
    return out


# ---------------- WaveSpeed ----------------
def ws_upload(path: str, dry_run: bool = False) -> str:
    if str(path).startswith("http"):
        return path
    if C.get("wavespeed.transport", "mcp") == "mcp":
        if dry_run or _dry():
            return "DRYRUN:WaveSpeed MCP upload_file " + str(path)
        from clients.wavespeed_mcp_client import WaveSpeedMCPClient
        return WaveSpeedMCPClient().upload_file(path)
    argv = [WS, "upload", str(path), "--json"]
    if dry_run or _dry():
        return "DRYRUN:" + " ".join(argv)
    r = _run(argv, timeout=180)
    # an upload returns the uploaded FILE's url — accept ANY http url. (The media-extension filter in
    # _urls_from_json drops audio like .mp3/.wav and extensionless CDN urls → the voice-changer then got
    # an empty `audio` field and 400'd. Try the media-filtered parse first, then fall back to any url.)
    try:
        urls = _urls_from_json(json.loads(r.stdout))
        if urls:
            return urls[0]
    except Exception:
        pass
    m = re.search(r"https?://[^\s\"']+", r.stdout or "")
    return m.group(0) if m else ""


def ws_run(model: str, inputs: dict, dry_run: bool = False, timeout: int = 900) -> dict:
    """Run any WaveSpeed model. inputs = {key: value}; a list value (a string[] field such as
    reference_images / images) is passed as repeated `-i key=item`. Returns {outputs:[urls], cmd, raw}."""
    if C.get("wavespeed.transport", "mcp") == "mcp":
        if dry_run or _dry():
            return {"outputs": [], "dry_run": True, "transport": "mcp",
                    "model": model, "input": inputs}
        from clients.wavespeed_mcp_client import WaveSpeedMCPClient
        result = WaveSpeedMCPClient().run(
            model, inputs, max_attempts=max(1, int(timeout * 1000 / 2000)))
        return {"outputs": result["outputs"], "raw": result.get("raw"),
                "transport": "mcp", "model": model}
    argv = [WS, "run", model]
    for k, v in inputs.items():
        if v is None or v == "":
            continue
        if isinstance(v, bool):
            argv += ["-i", f"{k}={'true' if v else 'false'}"]   # CLI wants lowercase booleans
        elif isinstance(v, (list, tuple)):
            # WaveSpeed CLI wants string[] fields (reference_images/videos, images) as a JSON array,
            # NOT repeated -i flags (repeats send a bare string → HTTP 400 "must be an array").
            argv += ["-i", f"{k}={json.dumps([x for x in v if x is not None and x != ''])}"]
        else:
            argv += ["-i", f"{k}={v}"]
    argv += ["--json"]
    cmd = " ".join(argv)
    if dry_run or _dry():
        return {"outputs": [], "cmd": cmd, "dry_run": True}
    r = _run(argv, timeout=timeout)
    outs = []
    try:
        outs = _urls_from_json(json.loads(r.stdout))
    except Exception:
        u = _first_url(r.stdout)
        outs = [u] if u else []
    if not outs and r.returncode != 0:
        raise RuntimeError(f"wavespeed run failed: {(r.stderr or r.stdout)[:300]}")
    return {"outputs": outs, "cmd": cmd, "raw": r.stdout[-1000:]}


def image_edit_payload(model: str, prompt: str, images: list[str], *, purpose: str = "reel",
                       **overrides) -> dict:
    """Build a provider-valid image-edit payload.

    Historical Kie GPT requests use ``input_urls``. Current WaveSpeed GPT and other
    WaveSpeed edit models use ``images``.
    """
    is_kie_gpt = str(model) in {
        "gpt-image-2-5-sunburst-image-to-image", "gpt-image-2-5-sunburst-text-to-image"
    }
    payload = {"prompt": str(prompt or "").strip()}
    if is_kie_gpt:
        if images:
            payload["input_urls"] = list(images)
        payload.update(dict(C.get("kie.gpt_image_defaults", {}) or {}))
        ratio = C.get(f"kie.gpt_image_aspect_ratios.{purpose}")
        if ratio:
            payload["aspect_ratio"] = ratio
        # Old WaveSpeed-only fields are intentionally ignored instead of leaking into Kie.
        for key in ("quality", "output_format"):
            overrides.pop(key, None)
    else:
        payload["images"] = list(images or [])
        if str(model) == "openai/gpt-image-2.5-sunburst/edit":
            payload.update({"resolution": "2k", "quality": "medium", "output_format": "png"})
            ratio = C.get(f"wavespeed.gpt_image_aspect_ratios.{purpose}")
            if ratio:
                payload["aspect_ratio"] = ratio
            overrides.pop("background", None)
    payload.update({key: value for key, value in overrides.items() if value is not None})
    return payload


def kie_asset_url(value: str) -> str:
    """Return a Kie-readable URL, publishing a local asset into the dashboard asset directory.

    Live generation is expected to run on the VPS that serves ``dashboard.public_origin``. HTTP(S)
    inputs pass through unchanged. Local assets use a content-addressed opaque filename so repeated
    requests and retries reuse the same published bytes instead of copying and uploading them again.
    The original local filename is never exposed.
    """
    raw = str(value or "").strip()
    if raw.startswith(("https://", "http://")):
        return raw
    src = Path(raw).expanduser().resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Kie input asset does not exist: {src}")
    upload_dir = Path(__file__).resolve().parent.parent / "uploads" / "kie"
    upload_dir.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower()
    digest = hashlib.sha256()
    with src.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    name = f"asset_{digest.hexdigest()}" + ext
    dest = upload_dir / name
    if not dest.is_file() or dest.stat().st_size != src.stat().st_size:
        temporary = upload_dir / f".{name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
        try:
            shutil.copy2(src, temporary)
            os.replace(temporary, dest)
        finally:
            temporary.unlink(missing_ok=True)
    origin = str(C.get("dashboard.public_origin", "http://127.0.0.1:8765")).rstrip("/")
    return f"{origin}/api/kie/assets/{name}"


_kie_mcp_upload_lock = threading.Lock()
_kie_mcp_upload_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=6, thread_name_prefix="kie-local-asset-upload")
_kie_mcp_uploads: dict[tuple[str, str], concurrent.futures.Future[str]] = {}


def kie_mcp_asset_url(value: str) -> str:
    """Publish a local Kie input through WaveSpeed MCP without a VPS file copy."""
    raw = str(value or "").strip()
    if raw.startswith(("https://", "http://")):
        return raw
    source = Path(raw).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Kie input asset does not exist: {source}")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    key = (digest.hexdigest(), source.suffix.lower())
    with _kie_mcp_upload_lock:
        future = _kie_mcp_uploads.get(key)
        if future is None:
            def upload() -> str:
                from clients.wavespeed_mcp_client import WaveSpeedMCPClient
                return WaveSpeedMCPClient().upload_file(str(source))
            future = _kie_mcp_upload_pool.submit(upload)
            _kie_mcp_uploads[key] = future
    try:
        url = future.result()
    except BaseException:
        with _kie_mcp_upload_lock:
            if _kie_mcp_uploads.get(key) is future:
                del _kie_mcp_uploads[key]
        raise
    if not isinstance(url, str) or not url.startswith(("https://", "http://")):
        raise RuntimeError("MCP upload returned no public Kie-readable asset URL")
    return url


def kie_mcp_asset_urls(values: list[str]) -> dict[str, str]:
    """Resolve distinct Kie input assets concurrently before the paid submit."""
    unique = list(dict.fromkeys(str(value) for value in values))
    if not unique:
        return {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(6, len(unique)),
                                               thread_name_prefix="kie-asset-preflight") as pool:
        futures = {pool.submit(kie_mcp_asset_url, value): value for value in unique}
        return {value: future.result() for future, value in futures.items()}


def kie_image_run(model: str, payload: dict, *, dry_run: bool = False,
                  wait: bool = True, timeout: int | None = None) -> dict:
    """Run one Kie GPT Image task, or return the exact validated payload without spending."""
    from clients.kie_client import KieClient
    normalized = KieClient.validate_input(payload, model=model)
    if dry_run or _dry():
        return {"outputs": [], "dry_run": True, "provider": "kie", "model": model,
                "endpoint": str(C.get("kie.base_url", "https://api.kie.ai/api/v1")).rstrip("/") + "/jobs/createTask",
                "payload": {"model": model, "input": normalized}}
    client = KieClient()
    submitted = client.create_task(normalized, model=model)
    if not wait:
        return {"outputs": [], "provider": "kie", **submitted}
    result = client.wait_task(submitted["task_id"], timeout_seconds=timeout)
    return {"outputs": result.get("outputs", []), "provider": "kie", "model": model,
            "task_id": submitted["task_id"], "status": result.get("status"), "raw": result.get("raw")}


def gpt_image_edit(prompt: str, images: list[str], *, purpose: str = "reel",
                   dry_run: bool = False, **overrides) -> dict:
    """Run GPT Image 2.5 Sunburst edit through the configured WaveSpeed transport."""
    model = C.model("gpt_image_edit")
    urls = [ws_upload(str(value), dry_run=dry_run) for value in images]
    if not dry_run and any(not url or url.startswith("DRYRUN:") for url in urls):
        raise RuntimeError("WaveSpeed GPT input upload did not return a usable URL")
    payload = image_edit_payload(model, prompt, urls, purpose=purpose, **overrides)
    return ws_run(model, payload, dry_run=dry_run)


def gpt_image_text(prompt: str, *, purpose: str = "reel", dry_run: bool = False,
                   **overrides) -> dict:
    """Run GPT Image 2.5 Sunburst text-to-image through the configured WaveSpeed transport."""
    model = C.model("gpt_image_text_to_image")
    payload = {"prompt": str(prompt or "").strip(), "resolution": "2k",
               "quality": "medium", "output_format": "png"}
    ratio = C.get(f"wavespeed.gpt_image_aspect_ratios.{purpose}")
    if ratio:
        payload["aspect_ratio"] = ratio
    payload.update({key: value for key, value in overrides.items()
                    if key in {"aspect_ratio", "resolution", "quality", "output_format"}
                    and value is not None})
    return ws_run(model, payload, dry_run=dry_run)


# ---------------- Kling ----------------
def kling_run(command: str, prompt: str, image: str | None = None, tail_image: str | None = None,
              model: str | None = None, omni: bool = True, poll: int = 240, extra: dict | None = None,
              dry_run: bool = False, timeout: int = 900) -> dict:
    """Run a Kling generation via the CLI. Local image paths are auto-uploaded by the CLI. --poll waits
    for the finished URL. Returns {outputs:[urls], generation_id, cmd, raw}."""
    argv = [KL, command]
    if image:
        argv += ["--image", str(image)]
    if tail_image:
        argv += ["--tailImage", str(tail_image)]
    if model:
        argv += ["--model", model]
    elif omni:
        argv += ["--omni"]
    for k, v in (extra or {}).items():
        if v is not None and v != "":
            argv += [f"--{k}", str(v)]
    if poll:
        argv += ["--poll", str(poll)]
    argv += [prompt]
    cmd = " ".join(argv[:-1] + [f'"{prompt[:40]}…"'])
    if dry_run or _dry():
        return {"outputs": [], "cmd": cmd, "dry_run": True}
    r = _run(argv, timeout=timeout)
    txt = r.stdout or ""
    outs = []
    # Kling returns BOTH a watermarked `url` and a clean `url_without_watermark` — ALWAYS prefer the clean one.
    nowm = re.findall(r'"[^"]*[wW]ithout[_]?[wW]atermark"\s*:\s*"(https?://[^"]+\.(?:mp4|mov|webm)[^"]*)"', txt)
    if nowm:
        outs = list(dict.fromkeys(nowm))
    else:
        try:
            obj = json.loads(txt[txt.find("{"):] if "{" in txt else txt)
            outs = _urls_from_json(obj)
        except Exception:
            u = _first_url(txt)
            outs = [u] if u else []
    m = re.search(r"generation[_ ]?id[\"':\s]+([A-Za-z0-9_-]+)", txt)
    gid = m.group(1) if m else None
    if not outs and r.returncode != 0:
        raise RuntimeError(f"kling {command} failed: {(r.stderr or r.stdout)[:300]}")
    return {"outputs": outs, "generation_id": gid, "cmd": cmd, "raw": txt[-1000:]}


def kling_query(generation_id: str, poll: int = 240, dry_run: bool = False) -> dict:
    argv = [KL, "query_tasks", "--poll", str(poll), generation_id]
    if dry_run or _dry():
        return {"outputs": [], "cmd": " ".join(argv), "dry_run": True}
    r = _run(argv, timeout=poll + 60)
    try:
        return {"outputs": _urls_from_json(json.loads(r.stdout)), "raw": r.stdout[-800:]}
    except Exception:
        return {"outputs": [u for u in [_first_url(r.stdout)] if u], "raw": r.stdout[-800:]}


def available() -> dict:
    """Which CLIs are on PATH."""
    return {"wavespeed": bool(shutil.which("wavespeed")), "kling": bool(shutil.which("kling"))}


# ---------------- legacy WaveSpeed CLI adapter ----------------
from wavespeed_client import WaveSpeedClient  # noqa: E402  (clients/ is on sys.path above)


class CliWaveSpeed(WaveSpeedClient):
    """WaveSpeed adapter.

    When this legacy transport is selected, generic lanes use the CLI; Seedance reference-video generation uses
    through the JSON HTTP client. The CLI previously accepted these jobs while silently falling back
    to defaults (16:9, 5 seconds), which is unsafe for motion-control work.
    """
    def __init__(self):
        try:
            super().__init__()                 # still loads the key (balance() etc. keep working)
        except Exception:
            self.key, self.base, self.h = "", "", {}

    def upload_file(self, file_path: str) -> str:
        return ws_upload(str(file_path))

    def seedance_faceswap(self, ref_video_url: str, identity_img_url: str, prompt: str,
                          scene_img_url: str | None = None, aspect_ratio: str = "9:16",
                          duration: int = 5, resolution: str = "1080p") -> dict:
        """Submit Seedance reference-video jobs through WaveSpeed's JSON API.

        The HTTP path preserves array fields and generation controls exactly; routing this call
        through ``run()`` would use the CLI path that returned default 1280x720/5s clips despite
        requested 9:16/duration values.
        """
        ref_images = [scene_img_url, identity_img_url] if scene_img_url else [identity_img_url]
        payload = {
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "duration": duration,
            "resolution": resolution,
            "reference_images": ref_images,
            "reference_videos": [ref_video_url],
            "reference_audios": [],
            "enable_web_search": False,
            "generate_audio": True,
        }
        model = C.get("wavespeed.models.seedance_t2v_refs", "bytedance/seedance-2.0/text-to-video")
        return WaveSpeedClient.run(self, model, payload)

    def run(self, model_path: str, payload: dict, **_kw) -> dict:
        r = ws_run(model_path, payload)
        return {"status": "completed", "outputs": r.get("outputs", []), "raw": r.get("raw"), "cmd": r.get("cmd")}


def wavespeed():
    """Return the live WaveSpeed adapter.

    All image and video calls follow ``wavespeed.transport``. The CLI transport
    alone retains its JSON HTTP override for Seedance reference-video calls.
    """
    transport = C.get("wavespeed.transport", "mcp")
    if transport == "mcp":
        from clients.wavespeed_mcp_client import WaveSpeedMCPClient
        return WaveSpeedMCPClient()
    if transport == "cli":
        return CliWaveSpeed()
    if transport == "http":
        return WaveSpeedClient()
    raise ValueError(f"Unsupported WaveSpeed transport: {transport}")


if __name__ == "__main__":
    os.environ["GEN_DRYRUN"] = "1"
    print("CLIs:", available())
    print(ws_run(C.get("wavespeed.models.seedance_i2v", "bytedance/seedance-2.0/image-to-video"),
                 {"image": "REF.jpg", "prompt": "she smiles", "resolution": "720p", "duration": 5}))
    print(kling_run("image_to_video", "she looks at camera and speaks", image="REF.jpg")["cmd"])
    print(ws_run(C.get("wavespeed.models.grok_image_edit", "x-ai/grok-imagine-image-quality/edit"),
                 {"image": "REF.jpg", "prompt": "example edit", "resolution": "2k"}))
