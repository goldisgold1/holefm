"""Cross-process provider capacity for local Reels Expert generation workers."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def wavespeed_slot(count: int = 3):
    """Hold one of the account's shared image-generation slots until completion."""
    if count < 1:
        raise ValueError("provider slot count must be positive")
    folder = ROOT / "state" / ".provider-slots" / "wavespeed"
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        for index in range(count):
            path = folder / f"slot-{index + 1}.lock"
            path.touch(exist_ok=True)
            handle = path.open("r+b")
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                handle.close()
                continue
            try:
                yield index + 1
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
                handle.close()
            return
        time.sleep(0.2)
