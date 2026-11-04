"""Versioned Studio contract; the frozen Reel validator remains authoritative.

The only extension is native Studio image/video recipe jobs. It does not turn
legacy grouping or cached base prices into ownership or spending approval.
"""
import copy
import math
import re

from generation_candidate.batch_mcp.validation import (
    ID, SHA, canonical, digest, approval_digest, fields, text, integer,
    validate_snapshot as validate_reel_snapshot,
)

SCHEMA = 'native-studio-batch-export.v2'
ROUTES = {'studio_image', 'studio_video'}
STAGES = {'native_studio_image', 'native_studio_video'}
KINDS = {'clone_video', 'face_swap', 'single_image', 'prompt_library', 'playground'}


def safe_template(value, depth=0, key=''):
    if depth > 12:
        raise ValueError('studio_input_depth_limit')
    if isinstance(value, dict):
        if set(value) == {'native_asset_id', 'sha256'}:
            text(value['native_asset_id'], 96, ID); text(value['sha256'], 64, SHA)
            return
        if set(value) == {'from_job', 'requires'}:
            text(value['from_job'], 96, ID)
            if value['requires'] != 'qa_pass': raise ValueError('studio_dependency_requires_qa')
            return
        if {'native_asset_id', 'sha256', 'from_job', 'requires'} & set(value):
            raise ValueError('closed_studio_media_reference_required')
        if len(value) > 100 or any(not isinstance(k, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,95}', k) for k in value):
            raise ValueError('studio_input_fields_invalid')
        for k, child in value.items(): safe_template(child, depth+1, k)
    elif isinstance(value, list):
        if len(value) > 32: raise ValueError('studio_input_array_limit')
        for child in value: safe_template(child, depth+1, key)
    elif isinstance(value, str):
        if len(value) > 32000: raise ValueError('studio_input_value_limit')
        if key not in {'prompt', 'negative_prompt'} and (
                re.search(r'(?i)(?:https?://|file:|data:|mcp:|[A-Z]:[\\/])', value)
                or value.startswith(('/', '\\', '@'))):
            raise ValueError('studio_external_reference_forbidden')
    elif value is not None and (type(value) not in {int, float, bool}
                               or type(value) is float and not math.isfinite(value)):
        raise ValueError('studio_input_value_invalid')


def media_refs(value):
    if isinstance(value, dict):
        if set(value) in ({'native_asset_id', 'sha256'}, {'from_job', 'requires'}):
            yield value
        else:
            for child in value.values(): yield from media_refs(child)
    elif isinstance(value, list):
        for child in value: yield from media_refs(child)


def validate_snapshot(snapshot, pool_config):
    if snapshot.get('schema') != SCHEMA:
        return validate_reel_snapshot(snapshot, pool_config)
    fields(snapshot, {'schema','native_plan_id','native_digest','origin','brief','workflow','gates','jobs'})
    text(snapshot['native_plan_id'],96,ID); text(snapshot['native_digest'],64,SHA)
    text(snapshot['brief'],16000)
    origin=snapshot['origin']
    fields(origin,{'system','task_id','task_revision','brief_digest','canonical_task_key','source_lineage_digest'})
    if origin['system'] not in {'marketing','self'}: raise ValueError('native_origin_required')
    text(origin['task_id'],96,ID);text(origin['task_revision'],64,SHA)
    text(origin['canonical_task_key'],256,re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$'))
    text(origin['source_lineage_digest'],64,SHA)
    if origin['brief_digest'] != digest(snapshot['brief']): raise ValueError('native_brief_digest_mismatch')
    workflow=snapshot['workflow']
    fields(workflow,{'stage','creative_mode','pack_kind','experiment_decision_owner','allowed_native_action'})
    if workflow != {'stage':'untethered_approved','creative_mode':'original_creative',
                    'pack_kind':'native_studio_saved_plan','experiment_decision_owner':'human',
                    'allowed_native_action':'generate_approved_assets'}:
        raise ValueError('exact_native_studio_workflow_required')
    fields(snapshot['gates'],{'ec_digest','episode_digest','route_digest','assets_digest','ofm_digest','qa_profile_digest'})
    for value in snapshot['gates'].values(): text(value,64,SHA)
    jobs=snapshot['jobs']
    if not isinstance(jobs,list) or not 1<=len(jobs)<=128:raise ValueError('native_job_count_limit')
    seen={}; fingerprints=set()
    for job in jobs:
        fields(job,{'key','ec_id','stage','route','provider','pool','model','candidate','prompt','negative_prompt',
                    'settings','inputs','dependencies','max_cost','unit','required_qa_locks','studio'})
        for key in ['key','ec_id','pool']:text(job[key],96,ID)
        if job['key'] in seen:raise ValueError('duplicate_job_key')
        if job['stage'] not in STAGES or job['route'] != ('studio_image' if job['stage']=='native_studio_image' else 'studio_video'):
            raise ValueError('native_studio_route_mismatch')
        if job['provider']!='wavespeed' or pool_config.get(job['pool'],{}).get('provider')!='wavespeed' or job['unit']!='usd_micros' or pool_config[job['pool']].get('unit')!=job['unit']:
            raise ValueError('provider_pool_not_bound')
        text(job['model'],160,re.compile(r'^[A-Za-z0-9_.:/-]+$'))
        integer(job['candidate'],1,1);integer(job['max_cost'],1,10**12)
        if not isinstance(job['prompt'],str) or len(job['prompt'])>32000 or job['negative_prompt']!='' or job['settings']!={'output_count':1}:
            raise ValueError('native_studio_request_shape_invalid')
        deps=job['dependencies']
        if not isinstance(deps,list) or len(deps)>16 or len(set(deps))!=len(deps) or any(x not in seen for x in deps):
            raise ValueError('dependencies_must_be_prior_jobs')
        inputs=job['inputs']
        if not isinstance(inputs,list) or len(inputs)>32:raise ValueError('input_count_limit')
        roles=set(); hashes=set(); parent_inputs=set()
        for row in inputs:
            if 'from_job' in row:
                fields(row,{'role','from_job'})
                if row['from_job'] not in deps:raise ValueError('input_must_depend_on_qa_pass')
                parent_inputs.add(row['from_job'])
            else:
                fields(row,{'role','asset_id','sha256'})
                text(row['sha256'],64,SHA)
                if row['asset_id']!='asset_'+row['sha256']:raise ValueError('asset_identifier_mismatch')
                hashes.add(row['sha256'])
            text(row['role'],96,ID)
            if row['role'] in roles:raise ValueError('duplicate_studio_input_role')
            roles.add(row['role'])
        locks=job['required_qa_locks']
        if not isinstance(locks,list) or not 1<=len(locks)<=32 or len(set(locks))!=len(locks):raise ValueError('required_qa_locks_missing')
        for lock in locks:text(lock,96,ID)
        studio=job['studio']
        fields(studio,{'native_kind','native_job_digest','catalog_digest','model_digest','input_template'})
        if studio['native_kind'] not in KINDS:raise ValueError('native_studio_kind_invalid')
        for key in ['native_job_digest','catalog_digest','model_digest']:text(studio[key],64,SHA)
        if not isinstance(studio['input_template'],dict) or len(canonical(studio['input_template']).encode())>150000:
            raise ValueError('studio_input_limit')
        safe_template(studio['input_template'])
        for ref in media_refs(studio['input_template']):
            if 'sha256' in ref and ref['sha256'] not in hashes:raise ValueError('studio_unbound_original')
            if 'from_job' in ref and ref['from_job'] not in parent_inputs:raise ValueError('studio_unbound_output')
        material={k:job[k] for k in ('ec_id','stage','route','provider','model','candidate','prompt','negative_prompt','settings','inputs','studio')}
        material['parent_fingerprints']=[seen[x] for x in deps]
        fingerprint=digest(material)
        if fingerprint in fingerprints:raise ValueError('duplicate_native_request')
        seen[job['key']]=fingerprint;fingerprints.add(fingerprint)
    return seen
