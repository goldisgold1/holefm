"""One closed trusted startup configuration; never accepted as a tool input."""
from pathlib import Path
import hashlib
import json
import re

KEY='production_workflow_runtime'
FLAGS=('enabled','browser_enabled','worker_enabled','native_routes_v3','receipt_reconciliation','vault_write_enabled','rv_enabled','studio_enabled','catalog_capture_enabled','originals_enabled','upload_enabled','credential_reuse_enabled')
FIELDS=set(FLAGS)|{'approved_tools','scope_mapping','native','binaries','pools','reel_cost_caps','studio_ceiling_sha256','source_closure_sha256','effective_policy','transport'}


def options(config):
    value=config.get(KEY,{})
    if not isinstance(value,dict) or type(value.get('enabled',False))is not bool:raise ValueError('closed_production_configuration_required')
    if not value.get('enabled',False):
        if any(value.get(flag,False) is not False for flag in FLAGS[1:]):raise ValueError('production_requires_explicit_main_activation')
        return None
    if set(value)!=FIELDS or any(type(value.get(flag))is not bool for flag in FLAGS):raise ValueError('complete_closed_production_configuration_required')
    if (not isinstance(value['approved_tools'],list) or not value['approved_tools'] or len(set(value['approved_tools']))!=len(value['approved_tools'])
        or any(not isinstance(name,str) or not name.startswith(('generation_','local_rv_')) for name in value['approved_tools'])):raise ValueError('exact_production_tool_allowlist_required')
    native=value['native']
    if (not isinstance(native,dict) or set(native)!={'profile','source_root','data_root','dependency_root','parser_root'} or native['profile']!='shared-writer-native.v3'
        or native['source_root']!='/opt/holeai/app' or native['data_root']!='/opt/holeai/data'
        or any(not isinstance(native[k],str) or not native[k].startswith('/opt/holeai/app/') or '..' in Path(native[k]).parts for k in ('dependency_root','parser_root'))):raise ValueError('reviewed_fixed_native_layout_required')
    transport=value['transport']
    if (not isinstance(transport,dict) or set(transport)!={'wavespeed','kie','kling','upload_hosts','download_hosts','kling_prefix','kling_hashes','wavespeed_source_pins'}
        or any(type(transport[k])is not bool for k in ('wavespeed','kie','kling'))):raise ValueError('closed_existing_provider_transport_required')
    if value['worker_enabled'] and not value['credential_reuse_enabled']:raise ValueError('ongoing_provider_reuse_not_approved')
    if value['upload_enabled'] and (not value['originals_enabled'] or not value['credential_reuse_enabled']):raise ValueError('original_transfer_and_reuse_not_approved')
    if value['catalog_capture_enabled'] and (not value['studio_enabled'] or not value['credential_reuse_enabled']):raise ValueError('native_catalog_capture_reuse_not_approved')
    if value['receipt_reconciliation'] and not value['worker_enabled']:raise ValueError('actual_reply_worker_required_for_reconciliation')
    if not isinstance(value['source_closure_sha256'],str) or not re.fullmatch('[a-f0-9]{64}',value['source_closure_sha256']):raise ValueError('exact_production_source_map_digest_required')
    return value


def runtime_closure(config,value,key):
    """Bind to the complete map already enforced by the actual R5 role guard."""
    pins=config.get(key,{}).get('runtime_pins')
    if (not isinstance(pins,dict) or not pins or any(not isinstance(k,str) or not isinstance(v,str) or not re.fullmatch('[a-f0-9]{64}',v) for k,v in pins.items())
            or hashlib.sha256(json.dumps(pins,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()!=value['source_closure_sha256']):
        raise ValueError('same_reviewed_complete_role_source_map_required')
    return pins
