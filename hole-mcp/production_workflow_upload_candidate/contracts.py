"""Closed internal workflow-original transfer contracts."""
import re
from production_approval_candidate.contracts import ApprovalError,canonical,digest,identifier,sha

PURPOSE='authorize_workflow_upload'
MAX_BYTES=512*1024*1024
MAX_TOTAL=1024*1024*1024
CHUNK=64*1024
MIMES={'image/png':'png','image/jpeg':'jpg','image/webp':'webp','image/gif':'gif','image/avif':'avif',
    'video/mp4':'mp4','video/webm':'webm','video/quicktime':'mov','audio/mpeg':'mp3','audio/wav':'wav','audio/mp4':'m4a'}
FIELDS={'native_asset_id','sha256','bytes','mime','kind','metadata_revision'}

def fail(code,status=503):raise ApprovalError(code,status)
def closed(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):fail('closed_workflow_upload_material_required',400)
def target(value):
    if not isinstance(value,dict) or set(value) not in ({'studio_plan_id'},{'native_plan_id'},{'batch_id','job_id'}):fail('closed_workflow_upload_target_required',400)
    for v in value.values():identifier(v)
    return value
def original(value):
    closed(value,FIELDS);identifier(value['native_asset_id']);sha(value['sha256']);sha(value['metadata_revision'])
    if (value['mime'] not in MIMES or value['kind'] not in {'image','video','audio'}
            or not value['mime'].startswith(value['kind']+'/') or type(value['bytes'])is not int or not 1<=value['bytes']<=MAX_BYTES):fail('workflow_original_bound_or_mime',413)
    return value
def originals(rows):
    if not isinstance(rows,list) or not 1<=len(rows)<=32:fail('workflow_original_count_bound',413)
    for row in rows:original(row)
    if len({r['native_asset_id'] for r in rows})!=len(rows) or sum(r['bytes'] for r in rows)>MAX_TOTAL:fail('workflow_original_total_or_duplicate',413)
    return rows
def checked_receipt(p,ref,receipt):
    original(ref)
    if (not isinstance(receipt,dict) or receipt.get('schema') not in {'native-vault-original.v1','trusted-batch-output-original.v1'}
            or (receipt.get('tenant'),receipt.get('subject'),receipt.get('user_id'))!=(p.tenant,p.subject,p.subject[5:])
            or any(receipt.get(k)!=v for k,v in ref.items()) or receipt.get('original_bytes_verified')is not True
            or receipt.get('ownership_verified')is not True or receipt.get('provider_called')is not False
            or receipt.get('upload_authorized')is not False):fail('current_owned_workflow_original_required',403)
    if receipt['schema']=='trusted-batch-output-original.v1':
        if (not ref['native_asset_id'].startswith('output_') or receipt.get('accepted')is not True
                or not re.fullmatch('[a-f0-9]{64}',receipt.get('ledger_row_digest',''))):fail('accepted_saved_workflow_output_required',403)
    elif ref['native_asset_id'].startswith('output_'):fail('workflow_output_origin_required',403)
    return receipt
