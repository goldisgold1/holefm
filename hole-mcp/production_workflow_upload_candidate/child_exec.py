"""Fixed worker exec with Linux parent-death signal; no shell or network setup."""
import ctypes
import os
from pathlib import Path
import signal
import sys

def main():
    if sys.platform!='linux' or len(sys.argv)!=4:return 78
    parent,node,worker=sys.argv[1:]
    if not parent.isdecimal() or int(parent)<1:return 78
    node,worker=Path(node),Path(worker)
    if not node.is_absolute() or node.resolve()!=node or not node.is_file():return 78
    if worker.resolve().parent!=Path(__file__).resolve().parent or worker.name not in {'runtime_worker.mjs','fixture_worker.mjs'}:return 78
    if ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)!=0 or os.getppid()!=int(parent):return 78
    os.execv(str(node),[str(node),'--experimental-transform-types','--disable-warning=ExperimentalWarning',str(worker)])
    return 78
if __name__=='__main__':raise SystemExit(main())
