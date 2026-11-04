"""The same four native tools, with a versioned assistant-observation schema."""
from copy import deepcopy
from jsonschema import Draft202012Validator
from production_reel_workflow_candidate.contracts import require
from production_kling_mcp_handoff_candidate.catalog import (
    HandoffCatalog as NativeCatalog,definitions as native_definitions,PREPARE,CLAIM,RECORD,STATUS)
from .service import AssistantKlingHandoff


def definitions():
    rows=deepcopy(native_definitions())
    for row in rows:
        if row['name']!=RECORD:continue
        schema=row['inputSchema']['properties']['observation']
        schema['properties'].pop('tool_call_id')
        schema['properties'].pop('observed_at')
        schema['properties'].update(assistant_observed_at={'type':'number','exclusiveMinimum':0},
            host_tool_call_id={'type':'string','minLength':1,'maxLength':192})
        schema['required']=['tool','app_call_digest','result','assistant_observed_at']
        row['description']=('Record an explicitly unverified assistant observation. The server assigns a local observation_id; '
            'host_tool_call_id is optional and must be omitted when unavailable. This creates no host/provider receipt, '
            'execution proof, settlement, accepted QA, dependency release or retry authorization. '
            'assistant_observed_at and server_recorded_at remain distinct.')
    return rows


class AssistantKlingCatalog(NativeCatalog):
    def __init__(self,base,service,*,approved_tools):
        require(isinstance(service,AssistantKlingHandoff),'actual_assistant_kling_native_service_required')
        self.base,self.service=base,service
        self.extra={r['name']:r for r in definitions()if r['name']in approved_tools}
        require(not set(self.extra)&set(base.rows),'connected_kling_tool_collision')
        self.rows={**base.rows,**self.extra}
        self.validators={name:Draft202012Validator(row['inputSchema'])for name,row in self.extra.items()}
