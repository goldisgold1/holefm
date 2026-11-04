from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT),str(ROOT/'full_shared_patch/connector')]
import os,signal,shutil,subprocess,time,unittest
from types import SimpleNamespace
from unittest.mock import patch
from production_vault_transport_candidate import child_exec
HERE=Path(__file__).resolve().parents[1]
class GuardTests(unittest.TestCase):
    def test_guard_rejects_nonlinux_and_wrong_worker_without_exec(self):
        with patch.object(child_exec.sys,'platform','win32'),patch.object(child_exec.os,'execv',side_effect=AssertionError('No exec')):self.assertEqual(child_exec.main(),78)
        args=['helper','123',str(Path(shutil.which('node')).resolve()),str(HERE/'another_worker.mjs')]
        with patch.object(child_exec.sys,'platform','linux'),patch.object(child_exec.sys,'argv',args),patch.object(child_exec.os,'execv',side_effect=AssertionError('No exec')):self.assertEqual(child_exec.main(),78)
    def test_guard_sets_sigkill_then_rechecks_parent_before_exact_exec(self):
        calls=[];args=['helper','123',str(Path(shutil.which('node')).resolve()),str(HERE/'node_stdio.mjs')]
        libc=SimpleNamespace(prctl=lambda *a:(calls.append(('prctl',a))or 0))
        with patch.object(child_exec.sys,'platform','linux'),patch.object(child_exec.sys,'argv',args),patch.object(child_exec.ctypes,'CDLL',return_value=libc),patch.object(child_exec.signal,'SIGKILL',9,create=True),patch.object(child_exec.os,'getppid',return_value=999),patch.object(child_exec.os,'execv',side_effect=AssertionError('Parent changed')):
            self.assertEqual(child_exec.main(),78)
        self.assertEqual(calls[0],('prctl',(1,9,0,0,0)))
    @unittest.skipUnless(sys.platform=='linux','Actual Linux PDEATHSIG requires Linux; no kernel fallback')
    def test_actual_linux_parent_death_kills_fixed_native_child(self):
        parent=subprocess.Popen([sys.executable,str(HERE/'tests/death_parent.py'),str(Path(shutil.which('node')).resolve())],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
        try:
            pid=int(parent.stdout.readline());deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                try:cmd=Path('/proc')/str(pid)/'cmdline';ready=b'node_stdio.mjs'in cmd.read_bytes()
                except OSError:ready=False
                if ready:break
                time.sleep(.02)
            self.assertTrue(ready,'Guarded exec did not reach exact fixed Node child');parent.kill();parent.wait(timeout=2);deadline=time.monotonic()+3
            alive=True
            while time.monotonic()<deadline:
                try:state=(Path('/proc')/str(pid)/'stat').read_text().split()[2];alive=state not in {'Z','X'}
                except OSError:alive=False
                if not alive:break
                time.sleep(.02)
            self.assertFalse(alive,'Fixed Node child survived supervisor death')
        finally:
            if parent.poll()is None:parent.kill();parent.wait(timeout=2)
            parent.stdin.close();parent.stdout.close()

if __name__=='__main__':unittest.main()
