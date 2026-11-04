"""Exact current connected Kling MCP contract; no provider client or CLI."""
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import time
from urllib.parse import urlsplit

from generation_candidate.batch_mcp.validation import canonical,digest
from production_reel_workflow_candidate.contracts import CompiledVideo,VideoFacts,VideoInput,require
from production_media_candidate.media_pipeline.policy import ExactHosts
from .deadline import remaining

HERE=Path(__file__).resolve().parent
MOTION='mcp__codex_apps__kling_motion_control'
QUERY='mcp__codex_apps__kling_query_tasks'
MODEL='kling-video-v3_0'
PINS={'connected-app-contracts.json':'60d12454d0c256c545fecb3e32f571d43c874e9e83da718a9eb8c62998f9b7f6',
      'connected-kling-tools.json':'980235127f124c59b0e1b5eb423f55fea5de7b755d2733488fff6220cc87756e'}


def check_contract():
    for name,want in PINS.items():
        p=HERE/'source_reference'/name
        require(not p.is_symlink() and p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==want,
                'connected_kling_contract_changed')
    v=json.loads((HERE/'source_reference/connected-app-contracts.json').read_text(encoding='utf-8'))
    require(v['kling']['read_succeeded']is True and v['kling']['taskTraceId_is_idempotency']is False,
            'connected_kling_current_read_contract_required')
    model=[m for m in v['kling']['motion_control']['models'] if m['model']==MODEL]
    require(len(model)==1,'connected_kling_native_model_unavailable')
    row=model[0]
    require({r['name'] for r in row['arguments']}=={'prompt','motionId','motionDirection','resolution','keepOriginalSound','elements'}
            and {r['name'] for r in row['inputs']}=={'image','video'},'connected_kling_model_shape_changed')
    metadata=json.loads((HERE/'source_reference/connected-kling-tools.json').read_text(encoding='utf-8'))
    query=[t for t in metadata['tools'] if t['name']==QUERY]
    require(len(query)==1 and 'generationId: string;'in query[0]['description']
            and 'generation_id:'not in query[0]['description'],'connected_kling_query_schema_changed')
    return row


class ConnectedMotionCompiler:
    def __init__(self,*,upload_hosts,clock=time.time):
        self.hosts,self.clock=ExactHosts(upload_hosts),clock
        check_contract()

    def __call__(self,request,facts,assets):
        remaining()
        check_contract()
        require(isinstance(facts,VideoFacts) and (facts.engine,facts.method,facts.production_method)==
                ('kling3_mc','driving_video','kling_motion_control'),'actual_owned_kling_motion_facts_required')
        require(request.get('provider')=='kling' and request.get('model')==MODEL and
                request.get('route')=='kling_motion_control' and request.get('stage')=='video_master' and
                request.get('candidate')==1 and request.get('negative_prompt')=='', 'exact_owned_kling_motion_request_required')
        require(digest(request)==facts.request_digest and (request['key'],request['ec_id'])==(facts.job_key,facts.ec_id)
                and facts.evidence_reference and facts.element_reference.startswith('native_saved_element_'),
                'current_native_saved_kling_evidence_required')
        settings=request['settings']
        require(set(settings)=={'duration_seconds','resolution','keep_original_sound','motion_direction','element_id','bind_name','output_count'}
                and settings['resolution']=='1080p' and settings['motion_direction']=='motion_direction'
                and settings['keep_original_sound']is True and settings['output_count']==1,
                'exact_native_kling_settings_required')
        require(isinstance(facts.element_id,str) and facts.element_id.isdigit() and facts.element_name=='scarlett_1'
                and settings['element_id']==facts.element_id and settings['bind_name']==facts.element_name
                and request['prompt']=='<<<'+facts.element_id+'>>>','exact_saved_kling_element_binding_required')
        require(len(facts.inputs)==len(request['inputs'])==2 and [v.role for v in facts.inputs]==['first_frame','driving_video'],
                'kling_frame_then_driver_required')
        now=self.clock();require(type(now)in(int,float) and math.isfinite(now),'trusted_clock_required')
        public_inputs=[];roles=[]
        for ref,fact,name in zip(request['inputs'],facts.inputs,('image','video')):
            require(isinstance(fact,VideoInput) and (fact.tenant,fact.subject)==(facts.tenant,facts.subject)
                    and ref=={'role':fact.role,'asset_id':fact.asset_id,'sha256':fact.sha256}
                    and fact.asset_id=='asset_'+fact.sha256 and fact.receipt_id and fact.qa_reference,
                    'current_owned_kling_original_binding_required')
            path=Path(assets.verified_path(fact.sha256))
            require(path.is_file() and not path.is_symlink() and path.stat().st_size==fact.size
                    and 0<fact.size<=100*1024*1024,'bounded_owned_kling_original_required')
            hashed=hashlib.sha256()
            with path.open('rb') as stream:
                while block:=stream.read(1024*1024):remaining();hashed.update(block)
            observed=hashed.hexdigest()
            require(observed==fact.sha256,'kling_original_bytes_changed')
            require(fact.upload_reference and fact.upload_sha256==fact.sha256 and
                    type(fact.upload_expires_at)in(int,float) and math.isfinite(fact.upload_expires_at)
                    and fact.upload_expires_at>now,'current_connected_kling_transfer_receipt_required')
            self.hosts.destination(fact.upload_url)
            require(urlsplit(fact.upload_url).scheme=='https','secure_connected_kling_input_required')
            require((name=='image' and fact.mime in {'image/png','image/jpeg'}) or
                    (name=='video' and fact.mime in {'video/mp4','video/webm'}),'native_kling_input_media_type_changed')
            public_inputs.append({'name':name,'inputType':'URL','url':fact.upload_url})
            roles.append({'role':fact.role,'asset_id':fact.asset_id,'sha256':fact.sha256,
                'original_receipt':fact.receipt_id,'upload_reference':fact.upload_reference,'qa_reference':fact.qa_reference})
        driver=facts.inputs[1];duration=settings['duration_seconds']
        # Retain the existing native route's local bound and duration evidence;
        # this does not claim an undocumented current provider-wide limit.
        require(type(duration)is int and 3<=duration<=30 and 3000<=driver.duration_ms<=30000
                and abs(duration*1000-driver.duration_ms)<=1250 and driver.width>0 and driver.height>0
                and abs(driver.width/driver.height-9/16)<=.03,'native_kling_driver_duration_or_crop_changed')
        args={'model':MODEL,'arguments':[{'name':'prompt','value':request['prompt']},
            {'name':'motionDirection','value':'motion_direction'},{'name':'resolution','value':'1080p'},
            {'name':'keepOriginalSound','value':'true'},
            {'name':'elements','value':json.dumps([{'id':facts.element_id,'bindName':facts.element_name}],separators=(',',':'))}],
            'inputs':public_inputs,'rationale':'Execute the exact approved owned native Motion Control master '+facts.ec_id+'.'}
        payload=canonical({'tool':MOTION,'arguments':args})
        remaining()
        return CompiledVideo('kling',MODEL,payload,digest(json.loads(payload)),digest(request),digest(asdict(facts)),
            digest(roles),facts.evidence_reference,'connected_kling_motion_control')


class NoServerKlingDispatch:
    """Availability for native paid reservation, never a second dispatcher."""
    def _deny(self,*args,**kwargs):require(False,'assistant_connected_kling_handoff_required')
    prepare=submit_once=observe=download=_deny
