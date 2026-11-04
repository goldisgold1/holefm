"""Authored real Linux flock/parent-death tests. Windows explicitly skips."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT=Path(__file__).resolve().parent.parent


@unittest.skipUnless(sys.platform=="linux","actual Linux flock/PDEATHSIG required; no Windows kernel claim")
class LinuxTests(unittest.TestCase):
    def test_actual_existing_shared_inode_excludes_an_independent_process(self):
        from production_admission_candidate.native_admission import writer_admission,held_for
        with tempfile.TemporaryDirectory(prefix="studio-flock-synthetic-") as directory:
            root=Path(directory);(root/"state").mkdir(mode=0o700);lock=root/"state/.production-admission.lock";lock.touch(mode=0o600)
            command=[sys.executable,"-I","-B","-c","import fcntl,os,sys;f=os.open(sys.argv[1],os.O_RDONLY);\ntry: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);print('acquired')\nexcept BlockingIOError: print('blocked')\nfinally:os.close(f)",str(lock)]
            with writer_admission(root)():
                self.assertTrue(held_for(root));self.assertEqual(subprocess.check_output(command,text=True).strip(),"blocked")
                with writer_admission(root)():self.assertTrue(held_for(root))
            self.assertEqual(subprocess.check_output(command,text=True).strip(),"acquired")

    def test_fixed_child_guard_refuses_wrong_worker_or_parent_without_exec(self):
        import shutil
        helper=ROOT/"production_studio_native_context_candidate/child_exec.py"
        worker=ROOT/"production_studio_native_context_candidate/worker.mjs"
        node=Path(shutil.which("node")).resolve()
        for parent,script in ((str(os.getpid()),helper),("0",worker)):
            result=subprocess.run([sys.executable,"-I","-B",str(helper),parent,str(node),str(script)],capture_output=True,timeout=3)
            self.assertEqual(result.returncode,78);self.assertEqual(result.stdout,b"")

    def test_actual_parent_death_kills_fixed_node_child_even_while_original_stdin_stays_open(self):
        import shutil
        helper=ROOT/"production_studio_native_context_candidate/child_exec.py"
        worker=ROOT/"production_studio_native_context_candidate/worker.mjs"
        node=Path(shutil.which("node")).resolve();read_fd,write_fd=os.pipe();supervisor=None;pid=None;confirmed_dead=False
        program="import os,subprocess,sys; child=subprocess.Popen([sys.executable,'-I','-B',sys.argv[2],str(os.getpid()),sys.argv[3],sys.argv[4]],stdin=int(sys.argv[1]),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);print(child.pid,flush=True);sys.stdin.buffer.read(1)"
        try:
            supervisor=subprocess.Popen([sys.executable,"-I","-B","-c",program,str(read_fd),str(helper),str(node),str(worker)],pass_fds=(read_fd,),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
            pid=int(supervisor.stdout.readline());os.close(read_fd);read_fd=None
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                comm=Path(f"/proc/{pid}/comm")
                if comm.exists() and comm.read_text().strip()=="node":break
                time.sleep(.025)
            else:self.fail("fixed guard did not reach Node exec")
            supervisor.kill();supervisor.wait(timeout=3)
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                stat=Path(f"/proc/{pid}/stat")
                if not stat.exists() or stat.read_text().split()[2]=="Z":confirmed_dead=True;break
                time.sleep(.025)
            else:self.fail("Node remained live after original parent death")
            # write_fd is still open here, so EOF cannot explain termination.
        finally:
            if supervisor is not None:
                if supervisor.poll()is None:supervisor.kill();supervisor.wait(timeout=3)
                supervisor.stdin.close();supervisor.stdout.close()
            if read_fd is not None:os.close(read_fd)
            os.close(write_fd)
            if pid is not None and not confirmed_dead:
                try:os.kill(pid,9)
                except ProcessLookupError:pass
