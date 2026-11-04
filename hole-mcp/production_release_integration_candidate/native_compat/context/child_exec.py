"""Fixed Linux parent-death guard derived from the frozen upload helper."""
import ctypes
import os
from pathlib import Path
import signal
import sys


def main():
    if sys.platform!="linux" or len(sys.argv)!=4:return 78
    parent,node,worker=sys.argv[1:]
    if not parent.isdecimal() or int(parent)<1:return 78
    node,worker=Path(node),Path(worker)
    if not node.is_absolute() or node.resolve()!=node or not node.is_file():return 78
    if worker.resolve()!=Path(__file__).resolve().parent/"worker.mjs":return 78
    libc=ctypes.CDLL(None,use_errno=True)
    if libc.prctl(1,signal.SIGKILL,0,0,0)!=0 or os.getppid()!=int(parent):return 78
    os.execv(str(node),[str(node),"--experimental-transform-types","--disable-warning=ExperimentalWarning",str(worker)])
    return 78


if __name__=="__main__":sys.exit(main())
