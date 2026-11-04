"""Bounded Studio WaveSpeed adapter over the existing native MCP transport.

No app/model tool receives this session, an endpoint, provider credentials or
raw transport payload. Existing input/output receipts resolve media references;
this adapter never silently uploads them. Worker-only prepare may read schema
and price. Saved MCP status tools never call this adapter.
"""
from decimal import Decimal,InvalidOperation,ROUND_CEILING
import copy
import re
import time

from jsonschema import Draft202012Validator
from generation_candidate.batch_mcp.contracts import Submission,Observation
from generation_candidate.batch_mcp.engine import BatchError
from .validation import canonical,digest,media_refs,safe_template

TASK=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,191}$')


def no_schema_refs(value):
    if isinstance(value,dict):return not {'$ref','$dynamicRef'}.intersection(value) and all(no_schema_refs(x) for x in value.values())
    if isinstance(value,list):return all(no_schema_refs(x) for x in value)
    return True


class StudioWaveSpeed:
    def __init__(self,session,source,principal,native_plan_id,*,enabled=False,credential_reuse_enabled=False,
                 transport_profile='official_stdio',clock=time.time):
        if type(enabled) is not bool or type(credential_reuse_enabled) is not bool or transport_profile not in {'official_stdio','private_owner_mcp'}:
            raise ValueError('closed_studio_provider_configuration_required')
        self.session,self.source,self.p,self.plan_id=session,source,principal,native_plan_id
        self.enabled,self.credential_reuse,self.profile,self.clock=enabled,credential_reuse_enabled,transport_profile,clock

    def ready(self):
        if not self.enabled or not self.credential_reuse:raise BatchError('studio_provider_not_activated')
        self.source.assert_current(self.p,self.plan_id,'generation.run')

    def _compile(self,request):
        self.ready()
        native=self.source.native_job(self.p,self.plan_id,request['key'])
        candidate=copy.deepcopy(request);candidate['inputs']=copy.deepcopy(native['inputs'])
        if canonical(candidate)!=canonical(native):raise BatchError('native_studio_request_changed')
        mapping={}
        if len(request['inputs'])!=len(native['inputs']):raise BatchError('native_studio_input_changed')
        for expected,resolved in zip(native['inputs'],request['inputs']):
            if expected['role']!=resolved['role'] or set(resolved)!={'role','asset_id','sha256'} or resolved['asset_id']!='asset_'+resolved['sha256']:
                raise BatchError('native_studio_input_changed')
            if 'from_job' in expected:
                self.source.assert_accepted_output(self.p,self.plan_id,expected['from_job'],resolved['sha256'])
                mapping[('job',expected['from_job'])]=resolved['sha256']
            else:
                if expected['sha256']!=resolved['sha256']:raise BatchError('native_studio_input_changed')
                mapping[('sha',expected['sha256'])]=resolved['sha256']
        def resolve(value):
            if isinstance(value,dict):
                if set(value)=={'native_asset_id','sha256'}:
                    sha=mapping.get(('sha',value['sha256']))
                    if sha is None:raise BatchError('native_studio_original_unbound')
                    return self.source.upload_reference(self.p,self.plan_id,value['native_asset_id'],sha)
                if set(value)=={'from_job','requires'}:
                    if value['requires']!='qa_pass' or ('job',value['from_job']) not in mapping:raise BatchError('native_studio_dependency_unbound')
                    return self.source.output_reference(self.p,self.plan_id,value['from_job'],mapping[('job',value['from_job'])])
                return {k:resolve(v) for k,v in value.items()}
            if isinstance(value,list):return [resolve(v) for v in value]
            return value
        safe_template(native['studio']['input_template'])
        payload=resolve(native['studio']['input_template'])
        if len(canonical(payload).encode())>200000:raise BatchError('studio_payload_size_limit')
        return payload

    def prepare(self,request,assets):
        payload=self._compile(request)
        for row in request['inputs']:assets.verified_path(row['sha256'])
        schema=self.session.call('get_model_schema',{'model':request['model']},timeout=20)
        if (not isinstance(schema,dict) or schema.get('model_id')!=request['model'] or not isinstance(schema.get('properties'),dict)
            or not isinstance(schema.get('required'),list) or len(canonical(schema).encode())>100000 or not no_schema_refs(schema)):
            raise BatchError('current_studio_model_schema_required')
        validator=Draft202012Validator({'type':'object','properties':schema['properties'],'required':schema['required'],'additionalProperties':False})
        if not validator.is_valid(payload):raise BatchError('current_studio_schema_mismatch')
        quote=self.session.call('get_price',{'model':request['model'],'input':payload},timeout=20)
        if (not isinstance(quote,dict) or quote.get('model_id')!=request['model'] or quote.get('currency')!='USD'
            or quote.get('estimate') is not True or quote.get('at_base_price') is not False or quote.get('unpriced_inputs')!=[]):
            raise BatchError('complete_studio_provider_quote_required')
        try:
            price=Decimal(str(quote['price']))
            if not price.is_finite() or price<=0:raise ValueError()
            micros=int((price*1000000).to_integral_value(rounding=ROUND_CEILING))
        except (KeyError,InvalidOperation,ValueError):raise BatchError('complete_studio_provider_quote_required') from None
        if request['unit']!='usd_micros' or micros>request['max_cost']:raise BatchError('studio_quote_exceeds_approved_ceiling')
        self.ready()
        return {'schema':'native-studio-prepared.v1','model':request['model'],'input':payload,
                'request_digest':digest(request),'schema_digest':digest(schema),'quote_digest':digest(quote),
                'quote_usd_micros':micros,'payload_digest':digest(payload),'prepared_at':self.clock()}

    def submit_once(self,prepared,intent_id):
        self.ready()
        if not TASK.fullmatch(intent_id):raise BatchError('durable_submission_intent_required')
        self.source.assert_submission(self.p,self.plan_id,intent_id,prepared)
        if set(prepared)!={'schema','model','input','request_digest','schema_digest','quote_digest','quote_usd_micros','payload_digest','prepared_at'} or prepared['schema']!='native-studio-prepared.v1' or digest(prepared['input'])!=prepared['payload_digest']:
            raise BatchError('studio_prepared_request_changed')
        if not 0<=self.clock()-prepared['prepared_at']<=60:raise BatchError('studio_preflight_expired')
        args={'model':prepared['model'],'input':prepared['input']}
        if self.profile=='official_stdio':args['wait_seconds']=0
        else:args.update({'confirm_spend':True,'approved_quote_usd':prepared['quote_usd_micros']/1000000})
        # Exactly one native call. There is no timeout/HTTP/decoder retry here.
        result=self.session.call('run_model',args,timeout=30)
        if not isinstance(result,dict) or not isinstance(result.get('id'),str) or not TASK.fullmatch(result['id']):
            raise BatchError('studio_provider_reply_uncertain')
        return Submission(result['id'])

    def observe(self,task_id):
        self.ready();self.source.assert_recorded_task(self.p,self.plan_id,task_id)
        if not TASK.fullmatch(task_id):raise BatchError('recorded_provider_task_required')
        args={'id':task_id}
        if self.profile=='official_stdio':args['wait_seconds']=0
        result=self.session.call('get_prediction',args,timeout=20)
        expected_model=self.source.recorded_model(self.p,task_id)
        if not isinstance(result,dict) or result.get('id')!=task_id or result.get('model',expected_model)!=expected_model:raise BatchError('studio_provider_observation_invalid')
        status=str(result.get('status','')).lower()
        if status in {'completed','succeeded','success'}:
            outputs=result.get('outputs')
            if not isinstance(outputs,list) or not 1<=len(outputs)<=8 or any(not isinstance(x,str) for x in outputs):raise BatchError('studio_provider_output_invalid')
            handles=tuple(self.source.record_artifact(self.p,self.plan_id,task_id,i,url) for i,url in enumerate(outputs))
            return Observation('succeeded',handles,None,None)
        if status in {'failed','error','cancelled','canceled','timeout','deleted'}:return Observation('failed',(),None,None)
        if status not in {'created','starting','running','processing','queued','pending','in_progress'}:raise BatchError('studio_provider_status_unknown')
        return Observation('running',(),None,None)

    def download(self,task_id,handle):
        self.ready();self.source.assert_recorded_task(self.p,self.plan_id,task_id)
        # Concrete source resolves only an immutable recorded task/ordinal URL
        # through the existing bounded DNS/TLS/host allowlist downloader.
        return self.source.download_recorded(self.p,self.plan_id,task_id,handle)
