"""Fixed source-derived metadata; no privileged native service is constructed."""
from copy import deepcopy
import json
from pathlib import Path


def templates(value):
    from generation_candidate.batch_mcp.tools import TOOLS
    from production_plan_authoring_candidate.contracts import definitions
    from production_reel_workflow_candidate.tools import TOOLS as RV
    from production_studio_native_context_candidate.tools import descriptor as capture
    from production_workflow_review_candidate.tools import descriptor as review
    from production_workflow_gateway_candidate.catalog import scopes,BASE,SOURCE,extra_definitions
    pure={'generation_capabilities','generation_batch_list','generation_batch_status','generation_batch_results','generation_batch_events'}
    result=[]
    for row in TOOLS:
        if row['name']=='generation_job_reconcile' and not value['receipt_reconciliation']:continue
        result.append(scopes({k:deepcopy(v) for k,v in row.items() if not k.startswith('_') or k=='_meta'},BASE if row['name'] in pure else SOURCE))
    result+=definitions()
    extras={row['name']:row for row in extra_definitions()}
    if value['studio_enabled']:
        result+=[extras[name] for name in ('generation_studio_draft_create','generation_studio_draft_context')]
        if value['catalog_capture_enabled']:result.append(scopes(capture(),BASE))
    result+=[scopes(review(),SOURCE|{'generation.qa'}),extras['generation_paid_review_prepare'],extras['generation_output_inspection_draft']]
    if value['upload_enabled']:result.append(extras['generation_workflow_original_upload'])
    if value['rv_enabled']:result+=[scopes({k:deepcopy(v) for k,v in row.items() if k!='_scopes'},{'generation.vault.read'}) for row in RV]
    from production_workflow_gateway_candidate.catalog import descriptor
    vault=json.loads((Path(__file__).resolve().parent.parent/'production_vault_transport_candidate/tool-schemas.json').read_text(encoding='utf-8'))
    result += [descriptor(name,row['description'],row['inputSchema'],{row['scope']},read=row['read'],destructive=not row['read'])
               for name,row in vault.items() if row['read'] or value['vault_write_enabled']]
    if value['worker_enabled']:
        from .worker_tools import definition
        result.append(definition())
    approved=set(value['approved_tools'])
    if approved-{row['name'] for row in result}:raise ValueError('unsupported_production_tool_enrollment')
    return [deepcopy(row) for row in result if row['name'] in approved]
