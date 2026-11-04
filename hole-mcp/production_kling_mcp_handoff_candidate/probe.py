"""Frozen technical probe derivative with original-request timeout checks.

Source: production_workflow_gateway_candidate/inspection.py MediaProbe,
SHA256 c3b13363693d508043e9fa970a12a83d74521a158975fc171638ecc5a169b2e1.
Only class name, entry/exit deadline checks and video timeout differ.
"""
import hashlib
import json
import math
import subprocess
from generation_candidate.batch_mcp.engine import BatchError
from production_workflow_gateway_candidate.storage import existing_file
from production_workflow_gateway_candidate.validation import digest
from .deadline import remaining


class HandoffMediaProbe:
    def __init__(self,engine,*,ffprobe_binary=None,ffprobe_sha256=None,enabled=False):
        self.engine,self.binary,self.expected,self.enabled=engine,ffprobe_binary,ffprobe_sha256,enabled
    def inspect(self,p,ref):
        remaining()
        if self.enabled is not True:raise BatchError('workflow_media_probe_disabled')
        path=existing_file(self.engine.assets.verify(p.tenant,p.subject,ref['sha256']))
        mime=ref['mime']
        if mime.startswith('image/'):
            from PIL import Image
            with Image.open(path) as image:
                width,height=image.size
                if image.format not in {'PNG','JPEG','WEBP'} or not 0<width*height<=64000000:raise BatchError('bounded_workflow_image_required')
                image.verify()
            duration_ms=0
        elif mime in {'video/mp4','video/webm'}:
            binary=existing_file(self.binary)
            if hashlib.sha256(binary.read_bytes()).hexdigest()!=self.expected:raise BatchError('reviewed_ffprobe_binary_required')
            fmt='mov' if mime=='video/mp4' else 'matroska,webm'
            args=[str(binary),'-v','error','-protocol_whitelist','file,pipe','-f',fmt]
            if mime=='video/mp4':args+=['-enable_drefs','0']
            args+=['-show_entries','stream=codec_type,width,height:format=duration','-of','json',str(path)]
            env={'PATH':str(binary.parent)}
            import os
            env.update({k:v for k,v in os.environ.items() if k.upper() in {'SYSTEMROOT','WINDIR','TEMP','TMP'}})
            result=subprocess.run(args,capture_output=True,timeout=min(6.0,remaining()),env=env)
            if result.returncode or len(result.stdout)>100000:raise BatchError('bounded_video_probe_failed')
            value=json.loads(result.stdout);video=[s for s in value.get('streams',[]) if s.get('codec_type')=='video']
            if len(video)!=1:raise BatchError('single_video_stream_required')
            width,height=video[0].get('width'),video[0].get('height')
            seconds=float(value.get('format',{}).get('duration',0))
            if not math.isfinite(seconds) or not 0<seconds<=1800:raise BatchError('bounded_video_duration_required')
            duration_ms=round(seconds*1000)
        else:raise BatchError('supported_output_probe_required')
        if type(width) is not int or type(height) is not int or not 0<width<=16384 or not 0<height<=16384:raise BatchError('bounded_output_dimensions_required')
        self.engine.assets.verify(p.tenant,p.subject,ref['sha256'])
        result={'asset_sha256':ref['sha256'],'width':width,'height':height,'duration_ms':duration_ms}
        remaining()
        return {**result,'probe_reference':'probe_'+digest(result)}
