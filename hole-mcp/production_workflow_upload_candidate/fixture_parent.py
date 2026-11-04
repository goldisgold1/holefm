"""Disposable Linux supervisor-death proof; child only waits on its private pipe."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE=Path(__file__).resolve().parent
node=shutil.which('node')
if sys.platform!='linux' or node is None:raise SystemExit(78)
child=subprocess.Popen([sys.executable,'-I','-B',str(HERE/'child_exec.py'),str(os.getpid()),str(Path(node).resolve()),str(HERE/'runtime_worker.mjs')],
    stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env={'PATH':'/usr/bin:/bin'})
print(child.pid,flush=True)
try:sys.stdin.readline()
finally:
    if child.poll()is None:child.kill()
    child.wait(timeout=3);child.stdin.close()
