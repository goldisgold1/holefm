"""Bounded technical inspection of exact owner-bound original bytes.

This derivative adds native C5 avg-frame-rate/audio-stream fields missing from
the frozen MediaProbe. It does not accept QA and creates no cache or file.
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import hashlib
import io
import json
import math
import os
from pathlib import Path
import subprocess
import threading

from production_wan_apps_handoff_candidate.contracts import require, digest, Hold
from production_workflow_gateway_candidate.originals import WorkflowOriginals
from .originals import read_original


@dataclass(frozen=True)
class FixedFFprobe:
    binary: Path
    sha256: str
    timeout_seconds: float = 3.0

    def checked(self):
        path=Path(self.binary).absolute()
        require(path==path.resolve() and path.is_file() and not any(v.is_symlink() for v in [path,*path.parents]) and
            type(self.sha256) is str and len(self.sha256)==64 and hashlib.sha256(path.read_bytes()).hexdigest()==self.sha256 and
            type(self.timeout_seconds) in (int,float) and math.isfinite(self.timeout_seconds) and 0<self.timeout_seconds<=3,
            'fixed_reviewed_ffprobe_binary_required')
        return path


class HashBoundInputProbes:
    def __init__(self, originals, access, *, ffprobe_config=None, check_execution_policy=None, check_sources, enabled=False):
        require(type(enabled) is bool and isinstance(originals,WorkflowOriginals) and callable(check_sources) and
            (ffprobe_config is None or type(ffprobe_config) is FixedFFprobe) and
            (check_execution_policy is None or callable(check_execution_policy)), 'closed_native_input_probe_configuration_required')
        self.originals,self.access,self.config,self.policy,self.guard,self.enabled=originals,access,ffprobe_config,check_execution_policy,check_sources,enabled

    def _ffprobe(self, raw, mime):
        require(self.config is not None and self.policy is not None, 'native_input_ffprobe_role_configuration_missing')
        binary=self.config.checked(); self.policy(binary,self.config.sha256)
        args=[str(binary),'-v','error','-protocol_whitelist','file,pipe','-f','mov' if mime in {'video/mp4','video/quicktime'} else 'matroska,webm']
        if mime in {'video/mp4','video/quicktime'}: args += ['-enable_drefs','0']
        args += ['-show_entries','stream=codec_type,width,height,avg_frame_rate,duration:format=duration','-of','json','pipe:0']
        env={'PATH':str(binary.parent)}
        env.update({k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP'}})
        # No path, shell or environment field is supplied by a public request.
        process=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            shell=False,env=env,cwd=str(binary.parent),**({'creationflags':getattr(subprocess,'CREATE_NO_WINDOW',0)} if os.name=='nt' else {}))
        stop=threading.Event(); overflow=threading.Event(); out=bytearray(); err=bytearray()
        def read(stream,target,limit):
            try:
                while True:
                    block=stream.read(4096)
                    if not block: break
                    if len(target)+len(block)>limit:
                        overflow.set()
                        try: process.kill()
                        except OSError: pass
                        break
                    target.extend(block)
            except (OSError,ValueError): pass
            finally: stream.close()
        def write():
            try:
                for offset in range(0,len(raw),65536):
                    if stop.is_set(): break
                    process.stdin.write(raw[offset:offset+65536])
                process.stdin.flush()
            except (BrokenPipeError,OSError,ValueError): pass
            finally: process.stdin.close()
        threads=[threading.Thread(target=read,args=(process.stdout,out,65536),daemon=True),
                 threading.Thread(target=read,args=(process.stderr,err,8192),daemon=True),threading.Thread(target=write,daemon=True)]
        for thread in threads: thread.start()
        timed_out=False
        try:
            process.wait(timeout=self.config.timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out=True
            try: process.kill()
            except OSError: pass
            process.wait(timeout=1)
        finally:
            stop.set()
            for thread in threads: thread.join(timeout=1)
        require(not timed_out and not overflow.is_set() and process.returncode==0 and all(not t.is_alive() for t in threads),
            'bounded_native_input_probe_failed')
        self.config.checked(); self.policy(binary,self.config.sha256)
        try:
            data=json.loads(out); streams=data['streams']; videos=[v for v in streams if v.get('codec_type')=='video']
            require(type(streams) is list and 1<=len(streams)<=32 and len(videos)==1, 'single_native_input_video_stream_required')
            video=videos[0]; numerator,denominator=video['avg_frame_rate'].split('/')
            fps=Decimal(numerator)/Decimal(denominator); duration=Decimal(str(data['format']['duration']))
            video_duration=Decimal(str(video.get('duration') or data['format']['duration']))
            require(all(v.is_finite() and 0<v<=1800 for v in (duration,video_duration)) and fps.is_finite() and 0<fps<=240,
                'finite_native_input_media_facts_required')
            width,height=video['width'],video['height']
            require(all(type(v) is int and 0<v<=16384 for v in (width,height)), 'bounded_native_input_geometry_required')
            return {'duration':str(duration),'video_duration':str(video_duration),'width':width,'height':height,'fps':str(fps),
                'audio_streams':sum(v.get('codec_type')=='audio' for v in streams)}
        except Hold: raise
        except (ValueError,TypeError,KeyError,ZeroDivisionError,InvalidOperation):
            raise Hold('actual_native_input_probe_metadata_unavailable') from None

    def inspect(self,p,original):
        require(self.enabled is True, 'native_input_probe_disabled'); self.guard()
        native=self.access.resolve(p,{'production.read','generation.read','generation.vault.read'})
        require((native.tenant,native.subject,native.owner,native.role,native.task_owner_id)==('main',p.subject,'Vincent','owner','ceo'),
            'current_native_input_probe_owner_required')
        grant=self.access.for_principal(native)
        require(grant.active is True, 'current_native_input_original_grant_required')
        # This connected-app contract supports <=2 MiB upload_file inputs.
        # A larger source needs a separately implemented genuine web-upload
        # authority; silently probing it cannot make that authority exist.
        raw=read_original(self.originals,p,original,max_bytes=2*1024*1024)
        if original['kind']=='image':
            from PIL import Image
            try:
                with Image.open(io.BytesIO(raw)) as image:
                    width,height=image.size
                    require(image.format in {'PNG','JPEG','WEBP'} and original['mime']=={'PNG':'image/png','JPEG':'image/jpeg','WEBP':'image/webp'}[image.format] and
                        0<width*height<=64_000_000 and max(width,height)<=16384, 'bounded_native_input_image_required')
                    image.verify()
                facts={'duration':'0','video_duration':'0','width':width,'height':height,'fps':'0','audio_streams':0}
            except Hold: raise
            except Exception: raise Hold('actual_native_input_image_probe_failed') from None
            policy='pillow-original-image.v2'
        else:
            require(original['kind']=='video' and original['mime'] in {'video/mp4','video/quicktime','video/webm'}, 'supported_native_input_probe_required')
            facts=self._ffprobe(raw,original['mime']); policy='ffprobe:'+self.config.sha256
        self.guard(); require(self.access.for_principal(native)==grant, 'native_input_probe_grant_changed')
        # Re-open the current original metadata after inspection. The consumed
        # bytes were exact; this catches an owner/metadata revocation mid-probe.
        handle=self.originals.open_original(p,original['native_asset_id'])
        try:
            from .originals import original_ref
            require(original_ref(p,handle.receipt)==original,'native_input_probe_original_changed')
        finally: handle.close()
        result={'sha256':original['sha256'],'bytes':original['bytes'],**facts}
        return {**result,'probe_reference':'nativeprobe_v2_'+digest({'original':original,'facts':result,'policy':policy})}
