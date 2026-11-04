"""No DB or request: hold fixed child stdin until its fixture parent dies."""
from pathlib import Path
import os,subprocess,sys
HERE=Path(__file__).resolve().parents[1]
if sys.platform!='linux':raise SystemExit(78)
child=subprocess.Popen([sys.executable,str(HERE/'child_exec.py'),str(os.getpid()),sys.argv[1],str(HERE/'node_stdio.mjs')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
print(child.pid,flush=True)
sys.stdin.readline()
if child.poll()is None:child.kill();child.wait(timeout=2)
