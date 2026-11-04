"""Closed public contracts; no tenant/owner/path/URL/provider selectors."""
from copy import deepcopy
import hashlib
import json
from jsonschema import Draft202012Validator
from hole_mcp.security import Fault

BASE = ['production.read', 'generation.read', 'marketing.read']
ID = {'type': 'string', 'pattern': r'^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$', 'maxLength': 160}
REV = {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}
TEXT = {'type': 'string', 'minLength': 1, 'maxLength': 12000}
ROLES = ['identity','body','expression','hair','wardrobe','setting','prop','supporting_character','first_frame','storyboard','motion','audio','teeth']
def obj(properties, required=None):
    return {'type':'object','properties':properties,'required':list(properties) if required is None else required,'additionalProperties':False}
ASSETS = obj({'source_video_asset_id': {'anyOf':[ID,{'type':'null'}]}, 'references':{'type':'array','maxItems':8,
    'items':obj({'role':{'enum':ROLES},'native_asset_id':ID})},
    **{key:{'anyOf':[ID,{'type':'null'}]} for key in ['first_frame_asset_id','storyboard_asset_id','audio_asset_id']}},
    ['source_video_asset_id','references'])
OPTIONS = obj({
    'instructions':TEXT, 'generation_prompt':TEXT, 'negative_prompt':{'type':'string','maxLength':4000},
    'format':{'type':'string','minLength':1,'maxLength':120},
    'lane':{'enum':['auto','kling_mc','seedance','kling_web','carousel','kling3','wan3','scail2']},
    'intent':{'enum':['direct_copy','remix','original_creative']},
    'method':{'enum':['auto','driving_video','first_frame','storyboard','direct_prompt','references']},
    'video_input_mode':{'enum':['auto','without_video','with_video']},
    'engine_policy':{'enum':['preferred','locked','auto']},
    'character_profile':ID, 'batch_name':{'type':'string','maxLength':200},
    'settings_overrides':obj({'duration':{'type':'integer','minimum':2,'maximum':30},
        'resolution':{'enum':['720p','1080p']},'aspect_ratio':{'enum':['9:16','16:9','1:1']},
        'audio':{'type':'boolean'},'generate_audio':{'type':'boolean'}},[]),
    'outfit_instruction':{'type':'string','maxLength':4000},'background_instruction':{'type':'string','maxLength':4000},
    'scene_count':{'type':'integer','minimum':1,'maximum':12},'characters':{'type':'integer','minimum':1,'maximum':6},
    **{name:{'type':'boolean'} for name in ['multi_character','complex_action','exact_motion_needed','motion_is_point','volume_priority','needs_captions']},
    'reel_dna':obj({key:{'type':'string','maxLength':2000} for key in ['hook','situation','trigger','central_action','viewer_question','payoff']})}, [])
MUTATION = {'expected_task_revision':REV,'expected_queue_revision':REV,
    'request_id':{'type':'string','pattern':r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$','maxLength':96},
    'reason':{'type':'string','minLength':1,'maxLength':500}}
QUEUE_IDS = {'type':'array','minItems':1,'maxItems':8,'uniqueItems':True,'items':ID}
TOOLS = [
 {'name':'generation_inbox_context','read':True,'description':'Read current own Marketing task and saved queue context. Legacy rows remain legacy. Never plans, resolves, downloads or refreshes.',
  'inputSchema':obj({'task_id':ID,'queue_id':ID},['task_id'])},
 {'name':'generation_inbox_item_create','read':False,'description':'Stage an own-task native ContentInbox item from existing native media IDs or a linked approved EC/RV. No download, generation, approval or spend.',
  'inputSchema':obj({'task_id':ID,**MUTATION,'source':{'enum':['manual','execution_concept']},'assets':ASSETS,'options':OPTIONS,'ec_id':ID,'rv_id':ID},
    ['task_id',*MUTATION,'source','assets','options'])},
 {'name':'generation_inbox_item_edit','read':False,'description':'Edit one exactly owned unexecuted queue item with current revisions; native approval pointers are invalidated. Preserve unrelated manual fields and archives.',
  'inputSchema':obj({'task_id':ID,'queue_id':ID,**MUTATION,'expected_item_revision':REV,'patch':OPTIONS,'assets':ASSETS},
    ['task_id','queue_id',*MUTATION,'expected_item_revision','patch'])},
 {'name':'generation_native_plan_context','read':True,'description':'Read saved planning inputs and native deterministic route recommendations for exact owned queue IDs. Does not invoke native planning or asset resolution.',
  'inputSchema':obj({'task_id':ID,'queue_ids':QUEUE_IDS})},
 {'name':'generation_native_plan_create','read':False,'description':'Save one exact native immutable awaiting-approval plan and original owner/task/EC origin receipt. No human creative acceptance or paid approval is inferred.',
  'inputSchema':obj({'task_id':ID,'queue_ids':QUEUE_IDS,**MUTATION,'expected_plan_revision':REV,
    'expected_item_revisions':{'type':'object','propertyNames':ID,'additionalProperties':REV,'minProperties':1,'maxProperties':8}})},
 {'name':'generation_owned_plan_context','read':True,'description':'Read an immutable connector-proven native plan projection. Legacy plans never acquire ownership by matching a task, URL, creator or title.',
  'inputSchema':obj({'native_plan_id':ID})},
]
def canonical(value): return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def digest(value): return hashlib.sha256(canonical(value).encode()).hexdigest()
def fail(code,status=409): raise Fault(code,code.replace('_',' '),status)
def validate(name,args):
    row=next((t for t in TOOLS if t['name']==name),None)
    if row is None: fail('unknown_tool',404)
    if list(Draft202012Validator(row['inputSchema']).iter_errors(args)): fail('invalid_arguments',400)
    if len(canonical(args).encode())>80000:fail('invalid_arguments',400)
    return row
def definitions():
    result=[]
    for t in TOOLS:
        row=deepcopy(t); read=row.pop('read'); schemes=[{'type':'oauth2','scopes':BASE+([] if read else ['generation.plan'])}]
        row.update(securitySchemes=schemes,_meta={'securitySchemes':deepcopy(schemes)},
            annotations={'readOnlyHint':read,'destructiveHint':t['name']=='generation_inbox_item_edit','idempotentHint':True,'openWorldHint':False})
        result.append(row)
    return result
