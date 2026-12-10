"""Local LRU disk media cache for hole-steer MCP App Server.

Caches resized WebP/JPEG thumbnails fetched from the CEO-only VPS steering
gateway (`https://ai.holeacquisition.com/assistant-mcp/steer/v1/media`) under
`<data-dir>/media_cache/`, keyed by SHA-256 of `(kind, w, url)`, with a
500 MB default LRU eviction cap.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import os
import time
from pathlib import Path
from typing import Any, Callable

import httpx

DEFAULT_MAX_BYTES = 500 * 1024 * 1024  # 500 MB
DEFAULT_MEDIA_BASE_URL = "https://ai.holeacquisition.com/assistant-mcp/steer/v1/media"

_MIME_TO_EXT: dict[str, str] = {
    "image/webp": ".webp",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/gif": ".gif",
    "image/avif": ".avif",
}

_EXT_TO_MIME: dict[str, str] = {
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".avif": "image/avif",
}

_LOOKUP_EXTS: tuple[str, ...] = (".webp", ".jpg", ".png", ".gif", ".avif")


def load_bearer_token(token_file: str | Path | None) -> str:
    """Read Bearer token from token_file (or HOLE_STEER_TOKEN env override)."""
    env_tok = os.environ.get("HOLE_STEER_TOKEN", "").strip()
    if env_tok:
        return env_tok
    if not token_file:
        return ""
    p = Path(token_file)
    if not p.is_file():
        return ""
    return p.read_text(encoding="utf-8").strip()


def clamp_width(w: Any, default: int = 360) -> int:
    """Clamp requested thumbnail width to [64, 1080]."""
    try:
        val = int(w)
    except (TypeError, ValueError):
        val = default
    return max(64, min(1080, val))


def cache_digest(url: str, kind: str = "dash", w: int = 360) -> str:
    """Compute canonical SHA-256 hex key for a media request."""
    canonical = f"{kind.strip().lower()}|{int(w)}|{url.strip()}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_mime(content_type: str | None) -> str:
    if not content_type:
        return "image/webp"
    base = content_type.split(";", 1)[0].strip().lower()
    if base in _MIME_TO_EXT:
        return "image/jpeg" if base == "image/jpg" else base
    if base.startswith("image/"):
        return base
    return "image/webp"


class MediaCache:
    """Disk-backed LRU cache + parallel async httpx media fetcher."""

    def __init__(
        self,
        cache_dir: str | Path,
        *,
        max_bytes: int = DEFAULT_MAX_BYTES,
        base_url: str = DEFAULT_MEDIA_BASE_URL,
        token_loader: Callable[[], str] | None = None,
        http_client: httpx.AsyncClient | None = None,
        max_concurrency: int = 8,
        timeout_seconds: float = 20.0,
    ) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_bytes = max(1024, int(max_bytes))
        self.base_url = base_url.rstrip("/")
        self._token_loader = token_loader or (lambda: "")
        self._owns_client = http_client is None
        self._client = http_client
        self._timeout = timeout_seconds
        self._max_concurrency = max(1, int(max_concurrency))
        self._io_lock = asyncio.Lock()

    def _get_client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout),
                follow_redirects=True,
                limits=httpx.Limits(
                    max_connections=max(16, self._max_concurrency * 2),
                    max_keepalive_connections=max(8, self._max_concurrency),
                ),
            )
            self._owns_client = True
        return self._client

    async def close(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def _find_cached(self, digest: str) -> tuple[Path, str] | None:
        for ext in _LOOKUP_EXTS:
            candidate = self.cache_dir / f"{digest}{ext}"
            if candidate.is_file():
                return candidate, _EXT_TO_MIME.get(ext, "image/webp")
        return None

    def get_cached_bytes(self, url: str, kind: str = "dash", w: int = 360) -> tuple[bytes, str] | None:
        """Read cached bytes synchronously and bump mtime for LRU tracking."""
        digest = cache_digest(url, kind, clamp_width(w))
        hit = self._find_cached(digest)
        if hit is None:
            return None
        path, mime = hit
        try:
            data = path.read_bytes()
            now = time.time()
            os.utime(path, (now, now))
            return data, mime
        except OSError:
            return None

    def put_cached_bytes(
        self,
        url: str,
        data: bytes,
        *,
        mime: str = "image/webp",
        kind: str = "dash",
        w: int = 360,
    ) -> Path:
        """Atomically store media bytes on disk and run LRU eviction if needed."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        norm_mime = _normalize_mime(mime)
        ext = _MIME_TO_EXT.get(norm_mime, ".webp")
        digest = cache_digest(url, kind, clamp_width(w))
        target = self.cache_dir / f"{digest}{ext}"
        tmp = self.cache_dir / f".{digest}.{os.getpid()}.{time.monotonic_ns()}.tmp"
        try:
            tmp.write_bytes(data)
            os.replace(tmp, target)
            now = time.time()
            os.utime(target, (now, now))
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass
        self.evict_if_needed(protect={target.name})
        return target

    def current_size_bytes(self) -> int:
        """Return total size in bytes of cached media files."""
        total = 0
        if not self.cache_dir.exists():
            return 0
        for entry in self.cache_dir.iterdir():
            if entry.is_file() and not entry.name.startswith("."):
                try:
                    total += entry.stat().st_size
                except OSError:
                    continue
        return total

    def evict_if_needed(self, protect: set[str] | None = None) -> list[str]:
        """Evict least-recently-used files until total size <= max_bytes."""
        protected = protect or set()
        entries: list[tuple[float, int, Path]] = []
        total = 0
        if not self.cache_dir.exists():
            return []
        for entry in self.cache_dir.iterdir():
            if not entry.is_file() or entry.name.startswith("."):
                continue
            try:
                st = entry.stat()
            except OSError:
                continue
            total += st.st_size
            entries.append((st.st_mtime, st.st_size, entry))

        if total <= self.max_bytes:
            return []

        # Oldest mtime first (LRU)
        entries.sort(key=lambda item: (item[0], item[2].name))
        evicted: list[str] = []
        for _, size, path in entries:
            if total <= self.max_bytes:
                break
            if path.name in protected:
                continue
            try:
                path.unlink()
                total -= size
                evicted.append(path.name)
            except OSError:
                continue
        return evicted

    @staticmethod
    def to_data_url(data: bytes, mime: str = "image/webp") -> str:
        b64 = base64.b64encode(data).decode("ascii")
        return f"data:{_normalize_mime(mime)};base64,{b64}"

    async def _fetch_one(
        self,
        url: str,
        kind: str,
        w: int,
        sem: asyncio.Semaphore,
    ) -> tuple[str, bool, str | None]:
        """Return (data_url, from_cache, error_msg)."""
        if not url:
            return "", False, "empty url"
        if url.startswith("data:"):
            return url, True, None

        hit = self.get_cached_bytes(url, kind=kind, w=w)
        if hit is not None:
            data, mime = hit
            return self.to_data_url(data, mime), True, None

        token = self._token_loader()
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        params = {"url": url, "kind": kind, "w": str(w)}

        async with sem:
            # Double-check cache in case a sibling coroutine just populated it
            hit2 = self.get_cached_bytes(url, kind=kind, w=w)
            if hit2 is not None:
                data, mime = hit2
                return self.to_data_url(data, mime), True, None

            try:
                client = self._get_client()
                resp = await client.get(self.base_url, params=params, headers=headers)
            except Exception as exc:  # noqa: BLE001
                return "", False, f"fetch error: {exc}"

            if resp.status_code != 200:
                return "", False, f"HTTP {resp.status_code}"

            content = resp.content
            if not content:
                return "", False, "empty response body"

            mime = _normalize_mime(resp.headers.get("content-type"))
            async with self._io_lock:
                self.put_cached_bytes(url, content, mime=mime, kind=kind, w=w)
            return self.to_data_url(content, mime), False, None

    async def fetch_batch(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """Fetch a batch of media items in parallel, returning data URLs by key.

        Each item in `items`: `{"key": str, "url": str, "kind"?: "dash"|"bridge", "w"?: int}`.
        Returns `{"items": {key: data_url}, "cached": int, "fetched": int, "errors": {key: msg}}`.
        """
        if not items:
            return {"items": {}, "cached": 0, "fetched": 0, "errors": {}}

        sem = asyncio.Semaphore(self._max_concurrency)

        # Deduplicate identical (url, kind, w) within the same batch
        unique_specs: dict[tuple[str, str, int], list[str]] = {}
        key_order: list[str] = []
        for idx, raw in enumerate(items):
            if not isinstance(raw, dict):
                continue
            key = str(raw.get("key") or raw.get("url") or f"item_{idx}")
            url = str(raw.get("url") or "").strip()
            kind = str(raw.get("kind") or "dash").strip().lower() or "dash"
            w = clamp_width(raw.get("w"), default=360)
            key_order.append(key)
            unique_specs.setdefault((url, kind, w), []).append(key)

        specs_list = list(unique_specs.keys())
        tasks = [self._fetch_one(url, kind, w, sem) for (url, kind, w) in specs_list]
        results = await asyncio.gather(*tasks)

        out_items: dict[str, str] = {}
        errors: dict[str, str] = {}
        cached_count = 0
        fetched_count = 0

        for spec, (data_url, from_cache, err) in zip(specs_list, results):
            keys = unique_specs[spec]
            if err:
                for k in keys:
                    errors[k] = err
            else:
                if from_cache:
                    cached_count += len(keys)
                else:
                    fetched_count += len(keys)
                for k in keys:
                    out_items[k] = data_url

        # Preserve caller key order for deterministic output
        ordered_items = {k: out_items[k] for k in key_order if k in out_items}
        return {
            "items": ordered_items,
            "cached": cached_count,
            "fetched": fetched_count,
            "errors": errors,
        }
