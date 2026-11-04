"""Private content-addressed storage. Media bytes are never edited or re-encoded."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import Iterable

HEX = re.compile(r"^[0-9a-f]{64}$")
MIMES = frozenset({"image/png", "image/jpeg", "image/webp", "video/mp4", "video/webm",
                   "audio/mpeg", "audio/wav", "audio/flac", "application/octet-stream"})


class AssetStore:
    def __init__(self, root: Path, max_bytes: int = 512 * 1024 * 1024):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.max_bytes = max_bytes

    @staticmethod
    def partition(tenant: str, subject: str) -> str:
        return hashlib.sha256((tenant + "\0" + subject).encode()).hexdigest()

    def _path(self, tenant: str, subject: str, sha256: str) -> Path:
        if not HEX.fullmatch(sha256):
            raise ValueError("invalid_asset_hash")
        directory = self.root / self.partition(tenant, subject)
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink():
            raise ValueError("asset_partition_is_symlink")
        return directory / sha256

    def put(self, tenant: str, subject: str, chunks: Iterable[bytes], mime: str) -> dict:
        if mime not in MIMES:
            raise ValueError("unsupported_media_type")
        directory = self._path(tenant, subject, "0" * 64).parent
        fd, temporary = tempfile.mkstemp(prefix=".incoming-", dir=directory)
        digest, size = hashlib.sha256(), 0
        try:
            with os.fdopen(fd, "wb") as stream:
                for chunk in chunks:
                    if not isinstance(chunk, bytes):
                        raise ValueError("media_chunk_must_be_bytes")
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise ValueError("media_size_limit")
                    digest.update(chunk)
                    stream.write(chunk)
                stream.flush()
                os.fsync(stream.fileno())
            if not size:
                raise ValueError("empty_media")
            sha = digest.hexdigest()
            target = self._path(tenant, subject, sha)
            if target.exists():
                self.verify(tenant, subject, sha)
            else:
                # Same hash means same bytes; replacing another concurrent
                # identical writer is safe. No filename comes from a caller.
                os.replace(temporary, target)
                os.chmod(target, 0o600)
                if os.name != "nt":
                    directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
                    try:
                        os.fsync(directory_fd)
                    finally:
                        os.close(directory_fd)
            return {"asset_id": "asset_" + sha, "sha256": sha, "size": size, "mime": mime}
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def verify(self, tenant: str, subject: str, sha256: str) -> Path:
        target = self._path(tenant, subject, sha256)
        if target.is_symlink() or not target.is_file():
            raise ValueError("asset_unavailable")
        digest = hashlib.sha256()
        with target.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != sha256:
            raise ValueError("asset_integrity_failure")
        return target


class BoundAssetReader:
    """Native compiler's owner-bound view; constructed by the app worker only."""
    def __init__(self, store, tenant, subject):
        self._store, self._tenant, self._subject = store, tenant, subject

    def verified_path(self, sha256):
        return self._store.verify(self._tenant, self._subject, sha256)
