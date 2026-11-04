"""Fixed native-domain staging with exact, recoverable native save phases."""
import copy
import hashlib
import inspect
import json
import sys
from pathlib import Path
from types import FunctionType, SimpleNamespace
from hole_mcp.backend import read_guard
from .contracts import canonical,digest,fail

NAMES=('config_loader','state','genqueue','reel_workspace','production_router','brand_assets','storyboard_pipeline','reel_lineage','business_state')
SOURCE_FILES=frozenset('core/'+n+'.py' for n in NAMES+('funnels','iterative_ofm','carousel_ofm','formal_repair','usr_workflow','fresh_accounts','owner_workflow',
    'reel_intelligence','cluster_intelligence','cost','research/__init__','research/contracts','research/inspection'))
STATE_FUNCTIONS=('get_gen_queue','_save_gen_queue','add_gen_item','update_gen_item','get_gen_plans','save_gen_plan','get_gen_plan')


def clone(function, namespace):
    original=inspect.unwrap(function)
    if not isinstance(original,FunctionType):fail('native_domain_function_required',503)
    result=FunctionType(original.__code__,{**original.__globals__,**namespace},original.__name__,original.__defaults__,original.__closure__)
    result.__kwdefaults__=original.__kwdefaults__
    return result


class NativeQueuePort:
    """Trusted backend/source configuration only; no public module/file selector."""
    def __init__(self,backend,source_pins,*,enabled=False):
        self.backend,self.root,self.pins,self.enabled=backend,Path(backend.marketing_root).absolute(),dict(source_pins),enabled
        if type(enabled) is not bool or set(self.pins)!=SOURCE_FILES:fail('exact_native_authoring_sources_required',503)
    def check(self):
        if self.enabled is not True:fail('native_authoring_disabled',503)
        if self.root!=self.root.resolve() or any(p.is_symlink() for p in [self.root,*self.root.parents]):fail('native_authoring_source_changed',503)
        for name,expected in self.pins.items():
            path=self.root/name
            if not path.is_file() or any(p.is_symlink() for p in [path,*path.parents]) or hashlib.sha256(path.read_bytes()).hexdigest()!=expected:fail('native_authoring_source_changed',503)
            module=name[len('core/'):-3].replace('/','.')
            if module.endswith('.__init__'):module=module[:-9]
            for alias in (module,'core.'+module):
                loaded=sys.modules.get(alias)
                if loaded is not None and Path(loaded.__file__).absolute()!=path:fail('native_loaded_module_mismatch',503)
    def modules(self):
        self.check(); modules={name:self.backend._m(name) for name in NAMES}
        for name,module in modules.items():
            if Path(module.__file__).absolute()!=self.root/'core'/str(name+'.py'):fail('native_loaded_module_mismatch',503)
        state=modules['state']
        if (Path(state._GEN_Q),Path(state._GEN_PLANS))!=(self.root/'state/gen_queue.json',self.root/'state/gen_plans.json'):fail('native_authoring_store_changed',503)
        return modules
    def snapshot(self):
        self.check(); result={}
        for kind,name,key,maximum in [('queue','gen_queue.json','items',2_000_000),('plans','gen_plans.json','plans',4_000_000)]:
            path=self.root/'state'/name
            if any(p.is_symlink() for p in [path,*path.parents]):fail('native_authoring_store_changed',503)
            if not path.exists():data={key:[]}
            else:
                if not path.is_file() or path.stat().st_size>maximum:fail('native_authoring_store_bound',413)
                try:data=json.loads(path.read_text(encoding='utf-8'))
                except (ValueError,OSError):fail('native_authoring_store_invalid',503)
            if not isinstance(data,dict) or not isinstance(data.get(key),list) or len(data[key])>(2000 if kind=='queue' else 200):fail('native_authoring_store_bound',413)
            ids=[row.get('id') for row in data[key] if isinstance(row,dict)]
            if (len(ids)!=len(data[key]) or any(not isinstance(value,str) or not value for value in ids)
                    or len(ids)!=len(set(ids))):fail('native_authoring_store_invalid',503)
            result[kind]=copy.deepcopy(data)
        return result
    def stage(self,operation,inputs):
        modules=self.modules(); state,gen,rw=modules['state'],modules['genqueue'],modules['reel_workspace']
        initial=self.snapshot(); current=copy.deepcopy(initial); steps=[]
        paths={state._GEN_Q:'queue',state._GEN_PLANS:'plans'}
        def load(path,default):
            return copy.deepcopy(current[paths[path]]) if path in paths else state._load(path,default)
        def save(path,value):
            if path not in paths:fail('unexpected_native_authoring_write',503)
            kind=paths[path]; before=copy.deepcopy(current[kind]); after=copy.deepcopy(value)
            if set(before)!=set(after):fail('native_envelope_fields_would_change')
            steps.append({'store':kind,'before':digest(before),'after':digest(after),'value':after});current[kind]=after
        namespace={**state.__dict__,'_load':load,'_save':save}
        for name in STATE_FUNCTIONS:namespace[name]=clone(getattr(state,name),namespace)
        facade=SimpleNamespace(**{name:namespace[name] for name in STATE_FUNCTIONS})
        for name in ['get_campaign','get_campaigns']:setattr(facade,name,getattr(state,name))
        if operation=='create':
            result=clone(gen.add_manual,{'S':facade})(**inputs['manual'])
            if inputs.get('patch'):result=clone(gen.edit_item,{'S':facade})(result['id'],inputs['patch'])
        elif operation=='queue_ec':
            result=clone(rw.queue_variant,{'S':facade})(**inputs['ec'])
            if inputs.get('patch'):result=clone(gen.edit_item,{'S':facade})(result['id'],inputs['patch'])
        elif operation=='edit':result=clone(gen.edit_item,{'S':facade})(inputs['queue_id'],inputs['patch'])
        elif operation=='plan':
            # This native planning call is a mutation preparation, never a read
            # helper. All native saves are captured in memory before dispatch.
            result=clone(gen.create_plan,{'S':facade})(inputs['queue_ids'])
            if any(row.get('id')==result['id'] for row in initial['plans']['plans']):fail('native_plan_id_collision')
            if current['plans']['plans'][:-1]!=initial['plans']['plans']:fail('native_plan_retention_would_prune_history')
        else:fail('unknown_native_authoring_operation',503)
        if not steps:fail('existing_native_item_cannot_be_adopted')
        if len(steps)>10 or len(canonical(steps).encode())>32_000_000:fail('native_authoring_stage_bound',413)
        return {'operation':operation,'initial':{k:digest(v) for k,v in initial.items()},'steps':steps,'result':result,'final':current}
    def commit(self,step):
        self.check(); state=self.modules()['state']; current=self.snapshot()[step['store']]
        if digest(current)==step['after']:return 'already_saved'
        if digest(current)!=step['before']:fail('native_authoring_phase_conflict')
        path=state._GEN_Q if step['store']=='queue' else state._GEN_PLANS
        # Exactly the existing native writer, with a closed server-selected path.
        state._save(path,copy.deepcopy(step['value']))
        if digest(self.snapshot()[step['store']])!=step['after']:fail('native_authoring_save_uncertain',503)
        return 'saved'
    def route(self,item):
        with read_guard():return self.modules()['production_router'].route_job(copy.deepcopy(item))
