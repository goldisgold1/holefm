"""Prepare-only registration package; inactive without explicit composition."""
from .review import PURPOSES, validate_target
from production_approval_candidate.contracts import ApprovalError, identifier


def descriptor():
    ident={"type":"string","pattern":"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$","maxLength":96}
    def target(fields):
        return {"type":"object","additionalProperties":False,"required":list(fields),"properties":{key:({"type":"string","pattern":"^[a-f0-9]{64}$"} if key=="asset_sha256" else ident) for key in fields}}
    variants=[]
    for purpose in sorted(PURPOSES):
        targets=([("studio_plan_id",),("native_plan_id",),("batch_id","job_id")] if purpose=="authorize_workflow_upload" else [("studio_plan_id",),("native_plan_id",)] if purpose=="accept_workflow_plan" else [("batch_id","job_id","asset_sha256")] if purpose=="workflow_output_qa" else [("batch_id",)])
        for fields in targets:
            variants.append({"type":"object","additionalProperties":False,"required":["purpose","target","request_id"],"properties":{"purpose":{"const":purpose},"target":target(fields),"request_id":ident}})
    return {"name":"generation_workflow_review_prepare","description":"Prepare an exact owned workflow review for a separate native browser decision. Upload consent, creative acceptance, QA and release are separate purposes. Does not decide, approve spending, dispatch, publish or change a Test/account stage.","inputSchema":{"type":"object","oneOf":variants},"annotations":{"readOnlyHint":False,"destructiveHint":False,"idempotentHint":True,"openWorldHint":False},"securitySchemes":[{"type":"oauth2","scopes":["generation.plan"]}]}


class WorkflowReviewTools:
    def __init__(self,service,*,enabled=False):self.service,self.enabled=service,enabled
    def prepare(self,p,args):
        if self.enabled is not True:raise ApprovalError("workflow_review_tool_disabled",503)
        if not isinstance(args,dict) or set(args)!={"purpose","target","request_id"}:raise ApprovalError("closed_workflow_review_arguments_required",400)
        validate_target(args["purpose"],args["target"]);identifier(args["request_id"])
        return self.service.prepare(p,args["purpose"],args["target"],args["request_id"])
