"""Actual Linux kernel invariants; never counted as Windows evidence."""
from contextlib import closing
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest

from production_admission_candidate.native_admission import writer_admission,held_for
HERE=Path(__file__).resolve().parent

@unittest.skipUnless(sys.platform=='linux','Actual Linux PR_SET_PDEATHSIG/flock required; pending on Windows')
class LinuxWorkflowTests(unittest.TestCase):
    def test_fixed_node_child_dies_with_its_supervisor(self):
        parent=subprocess.Popen([sys.executable,'-I','-B',str(HERE/'fixture_parent.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        child=None
        try:
            ready,_,_=select.select([parent.stdout],[],[],5);self.assertTrue(ready);child=int(parent.stdout.readline())
            until=time.monotonic()+5
            while time.monotonic()<until:
                try:
                    if Path(os.readlink('/proc/'+str(child)+'/exe')).name.startswith('node'):break
                except OSError:pass
                time.sleep(.02)
            else:self.fail('Fixed child failed to exec under parent-death guard')
            parent.kill();parent.wait(timeout=3);until=time.monotonic()+3
            while time.monotonic()<until:
                status=Path('/proc/'+str(child)+'/stat')
                if not status.exists() or status.read_text().split()[2]=='Z':break
                time.sleep(.02)
            else:self.fail('Child survived supervisor death')
        finally:
            if parent.poll()is None:parent.kill();parent.wait(timeout=3)
            if child:
                try:os.kill(child,9)
                except ProcessLookupError:pass
            parent.stdin.close();parent.stdout.close()
    def test_actual_existing_kernel_gate_is_reentrant_and_never_created(self):
        with tempfile.TemporaryDirectory(dir=HERE,prefix='linux-gate-') as raw:
            root=Path(raw).resolve();(root/'state').mkdir(mode=0o700)
            gate=root/'state/.production-admission.lock'
            with self.assertRaises(Exception):
                with writer_admission(root)():pass
            self.assertFalse(gate.exists());gate.write_bytes(b'');gate.chmod(0o600)
            with writer_admission(root)():
                self.assertTrue(held_for(root))
                with writer_admission(root)():self.assertTrue(held_for(root))
            self.assertFalse(held_for(root));self.assertEqual(gate.read_bytes(),b'')

if __name__=='__main__':unittest.main()
