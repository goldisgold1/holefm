"""Acquire the frozen Linux fence on fd 3 inherited from native Node.

Node retains another descriptor for this *same open file description*. Exiting
this helper closes only its duplicate; it must never LOCK_UN. Last close in
Node releases the lock even on crash. No socket, shell, credential or write.
"""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import sys
import time


def main():
    if sys.platform != "linux" or len(sys.argv) != 3:raise ValueError("admission_requires_linux_flock")
    import fcntl
    helper = Path(__file__).with_name("native_admission.py")
    spec = importlib.util.spec_from_file_location("node_frozen_native_admission", helper)
    native = importlib.util.module_from_spec(spec);spec.loader.exec_module(native)
    root = native._root(sys.argv[1]);timeout = native._timeout(int(sys.argv[2]) / 1000)
    path = root / "state" / native.LOCK_NAME
    identity = native._identity(path);opened = os.fstat(3)
    if (opened.st_dev, opened.st_ino) != identity:raise ValueError("admission_lock_inode_changed")
    deadline = time.monotonic() + timeout
    while True:
        try:fcntl.flock(3, fcntl.LOCK_EX | fcntl.LOCK_NB);break
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:raise ValueError("admission_busy") from None
            time.sleep(min(0.02, remaining))
    if native._identity(path) != identity:raise ValueError("admission_lock_inode_changed")
    print(json.dumps({"schema": "native-node-fd-admission.v1", "acquired": True}), flush=True)
    # Do not call native.hold()/LOCK_UN or close the parent's OFD explicitly.
    os._exit(0)


if __name__ == "__main__":
    try:main()
    except BaseException:
        # No record, root, environment, subprocess stderr or exception material.
        print(json.dumps({"schema": "native-node-fd-admission.v1", "acquired": False}), flush=True)
        os._exit(1)
