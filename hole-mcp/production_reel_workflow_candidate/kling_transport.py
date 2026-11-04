"""Private exact native CLI worker. No arbitrary command/Element/upload tool.

Uses native preflight/build_request/_cli_json functions, replacing only the
process launcher with explicitly reviewed, hash-pinned absolute executables.
The ordinary official remote MCP client remains a separate integration path.
"""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import time

from .contracts import require, bytes_hash, WorkflowError


class NativeKlingCLI:
    def __init__(self, sources, command_prefix=(), executable_hashes=(), *, enabled=False, run=None, clock=time.time):
        self.sources, self.prefix, self.hashes = sources, tuple(command_prefix), tuple(executable_hashes)
        self.enabled, self.run, self.clock = enabled, run or subprocess.run, clock
        self.injected = run is not None

    def _ready(self):
        require(self.enabled is True, "native_kling_cli_disabled")
        require(not self.sources.fixture_only or self.injected, "fixture_kling_process_transport_required")
        self.sources.check()
        require(1 <= len(self.prefix) <= 2 and len(self.prefix) == len(self.hashes), "fixed_kling_executable_required")
        for value, expected in zip(self.prefix, self.hashes):
            path = Path(value)
            require(path.is_absolute() and path.is_file() and not path.is_symlink() and
                    hashlib.sha256(path.read_bytes()).hexdigest() == expected, "kling_executable_changed")

    def _run(self, command, *, timeout=90):
        self._ready()
        require(isinstance(command,list) and command and command[0]=="kling" and 2<=len(command)<=22 and
                command[1] in {"--version","who_am_i","element_get","account","motion_control","query_tasks"}, "fixed_kling_command_required")
        # No shell, environment mutation, login, credential query, uploads,
        # element creation or retry. Stdout stays inside the private adapter.
        result=self.run([*self.prefix,*command[1:]],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=min(timeout,180),check=False)
        require(len(str(result.stdout or ""))<=200000 and len(str(result.stderr or ""))<=20000,"bounded_kling_response_required")
        return result

    def _packet(self, packet):
        self._ready()
        require(isinstance(packet,dict) and set(packet)=={"ec_id","request_fingerprint","element_id","element_name","model","frame_sha256","source_sha256","argv"}, "native_kling_packet_required")
        argv=packet["argv"]
        require(isinstance(argv,list) and len(argv)==19 and argv[0:4]==["kling","motion_control","--model","kling-video-v3_0"], "native_kling_packet_required")
        row={"normalized_engine":"kling3_mc","method":"driving_video","ec_id":packet["ec_id"],"request_fingerprint":packet["request_fingerprint"],
             "reuse_element":packet["element_name"],"prompt":{"text":"<<<"+packet["element_id"]+">>>"},
             "accepted_first_frame":{"path":argv[5],"sha256":packet["frame_sha256"]},
             "source_video":{"local_path":argv[7],"sha256":packet["source_sha256"]},
             "settings":{"resolution":"1080p","motionDirection":"motion_direction","keepOriginalSound":True}}
        expected=self.sources.get("scripts/c5_kling_cli_adapter.py","build_request")(row,element_id=packet["element_id"],element_name=packet["element_name"])
        require(expected==packet,"native_kling_packet_changed")
        return packet

    def preflight(self, packet):
        packet=self._packet(packet)
        try:
            version=self._run(["kling","--version"])
            require(version.returncode==0 and 0<len(str(version.stdout).strip())<=100,"kling_cli_version_unavailable")
            value=self.sources.get("scripts/c5_kling_cli_adapter.py","preflight")(
                packet["element_id"],element_name=packet["element_name"],run=self._run)
            require(type(value["available_credits"]) in (int,float) and math.isfinite(value["available_credits"]),"kling_credit_observation_invalid")
        except Exception:
            raise WorkflowError("native_kling_current_model_element_account_check_failed") from None
        return {"schema":"native-kling-preflight.v1",**value,"checked_at":self.clock(),"expires_at":self.clock()+60}

    def submit(self, packet):
        packet=self._packet(packet)
        cli=self.sources.get("scripts/c5_kling_cli_adapter.py","_cli_json")
        body=self.sources.get("scripts/c5_kling_cli_adapter.py","_body")
        # Invoked only after frozen ledger intent and current approval checks.
        # An exception is uncertain; the frozen engine retains its reservation.
        return body(cli(packet["argv"],self._run,timeout=180))

    def get_task(self, saved_id):
        require(isinstance(saved_id,str) and 1<=len(saved_id)<=192 and all(c.isalnum() or c in "_- ." for c in saved_id) and " " not in saved_id,"recorded_kling_id_required")
        cli=self.sources.get("scripts/c5_kling_cli_adapter.py","_cli_json")
        body=self.sources.get("scripts/c5_kling_cli_adapter.py","_body")
        return body(cli(["kling","query_tasks",saved_id],self._run))
