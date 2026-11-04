"""Five fixed, disabled local-RV companions. No human-decision tool exists."""
from copy import deepcopy

from jsonschema import Draft202012Validator
from generation_candidate.batch_mcp.engine import utc
from generation_candidate.batch_mcp.validation import canonical
from production_approval_candidate.contracts import ApprovalError
from .contracts import WorkflowError,require,RV_PURPOSE as PURPOSE

ID={"type":"string","pattern":"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$","maxLength":96}
REV={"type":"integer","minimum":1,"maximum":2**53-1}
REV0={**REV,"minimum":0}
BASE=["production.read","production.bind","marketing.read","generation.read","generation.plan","generation.qa"]
CHECK_NAMES=("identity_consistency","body_consistency","anatomy_integrity","outfit_lock","setting_lock","story_sequence","camera_lock","delivery_spec",
             "source_motion_and_timing","source_performance","storyboard_panel_order","storyboard_continuity","audio_lock","caption_safe_area")

def obj(properties,required=None):
    return {"type":"object","additionalProperties":False,"properties":properties,"required":list(properties) if required is None else required}

CUES={"type":"array","minItems":1,"maxItems":200,"items":obj({
    "start":{"type":"number","minimum":0,"maximum":120},"end":{"type":"number","exclusiveMinimum":0,"maximum":120},
    "text":{"type":"string","minLength":1,"maxLength":240}})}
CHECK=obj({"status":{"enum":["PASS","FAIL","UNSCORED"]},"observation":{"type":"string","minLength":1,"maxLength":2000},
    "evidence_refs":{"type":"array","minItems":0,"maxItems":32,"items":{"type":"string","maxLength":1000,
        "pattern":"^(?:asset:[0-9a-f]{64}|timecode@[0-9]+(?:\\.[0-9]{1,3})?(?:-[0-9]+(?:\\.[0-9]{1,3})?)?)$"}}})
CHECKS=obj({name:CHECK for name in CHECK_NAMES},[])

def definition(name,description,schema,*,read=False,render=False):
    scopes=BASE+(["generation.run"] if render else [])
    security=[{"type":"oauth2","scopes":scopes}]
    return {"name":name,"description":description,"inputSchema":schema,"securitySchemes":security,
        "_meta":{"securitySchemes":deepcopy(security)},
        "annotations":{"readOnlyHint":read,"destructiveHint":render,"idempotentHint":True,"openWorldHint":False},"_scopes":scopes}

TOOLS=[
    definition("local_rv_draft_create","Save exact timed spoken cues for three fixed native RV treatments of an accepted master. Draft observations and master QA do not authorise editing.",
        obj({"batch_id":ID,"master_job_id":ID,"expected_job_revision":REV,"expected_draft_revision":REV0,"cues":CUES,"request_id":ID})),
    definition("local_rv_review_prepare","Prepare an exact original-grant-bound browser review of saved cues, source master and all three treatments. Only the authenticated owner browser can approve or deny.",
        obj({"rv_draft_id":ID,"request_id":ID})),
    definition("local_rv_render","Run the three fixed local caption/emphasis/crop edits only after the exact current browser receipt. Durable run identity prevents duplicate renders; interrupted runs stay held. No provider call or publication.",
        obj({"rv_draft_id":ID}),render=True),
    definition("local_rv_status","Read saved owned local-RV run/hash status while rechecking current source and original browser instruction. No render, provider refresh or QA acceptance.",
        obj({"run_id":ID}),read=True),
    definition("local_rv_pack_inspection_draft","Save hash/timecode-bound draft observations for all three rendered RVs using actual bounded technical probes. This never grants QA acceptance, release, publication or a Test decision.",
        obj({"batch_id":ID,"run_id":ID,"expected_draft_revision":REV0,"checks":obj({label:CHECKS for label in "ABC"}),"request_id":ID})),
]


class RVRegistration:
    def __init__(self,drafts,reviews,plans,worker,exports,*,enabled=False):
        require(type(enabled) is bool,"explicit_rv_activation_required")
        self.drafts,self.reviews,self.plans,self.worker,self.exports,self.enabled=drafts,reviews,plans,worker,exports,enabled
        self.by_name={tool["name"]:tool for tool in TOOLS}
        for tool in TOOLS:Draft202012Validator.check_schema(tool["inputSchema"])

    def _owner(self,p,item):
        self.drafts.owner(p)
        for scope in item["_scopes"]:self.worker.engine.require(p,scope)

    def definitions(self,p):
        if not self.enabled:return []
        self.drafts.owner(p)
        return [{k:deepcopy(v) for k,v in item.items() if k!="_scopes"} for item in TOOLS if set(item["_scopes"])<=p.scopes]

    def call(self,p,name,arguments):
        require(self.enabled is True,"local_rv_tools_disabled")
        item=self.by_name.get(name);require(item is not None,"unknown_local_rv_tool")
        self._owner(p,item)
        require(not list(Draft202012Validator(item["inputSchema"]).iter_errors(arguments)),"invalid_local_rv_parameters")
        if name=="local_rv_draft_create":return self.drafts.create(p,arguments)
        if name=="local_rv_review_prepare":
            result=self.reviews.prepare(p,PURPOSE,{"rv_draft_id":arguments["rv_draft_id"]},arguments["request_id"])
            return {**result,"review_path":"/production/review/"+result["review_id"],"human_decision_required":True}
        if name=="local_rv_render":
            plan=self.plans.for_draft(p,arguments["rv_draft_id"])
            return self.worker.render(p,plan.reference)
        if name=="local_rv_status":return self.worker.status(p,arguments["run_id"])
        return self.exports.create_inspection_draft(p,arguments)

    def call_mcp(self,p,name,arguments):
        try:
            body={"ok":True,"result":self.call(p,name,arguments),"server_time":utc()}
            return {"isError":False,"structuredContent":body,"content":[{"type":"text","text":canonical(body)}]}
        except (WorkflowError,ApprovalError) as error:code=error.code
        except Exception:code="local_rv_operation_unavailable"
        body={"ok":False,"error":{"code":code},"server_time":utc()}
        return {"isError":True,"structuredContent":body,"content":[{"type":"text","text":canonical(body)}]}


def contract():
    return {"schema":"reels-local-rv-mcp.v1","enabled":False,"tools":[{k:v for k,v in item.items() if k!="_scopes"} for item in TOOLS],
        "human_purpose":PURPOSE,"no_model_decision_tool":True,"state_authority":"application_database",
        "render_runtime":"bounded fixed local worker; synchronous companion may take up to three per-variant180s deadlines; host must use a reviewed local-worker executor",
        "interrupted_render":"held; no automatic retry or paid-generation submission",
        "final_release":"separate current workflow_release browser receipt and generation_batch_release; never publishes",
        "preview_path":"/production/local-rv-original/<review_id>/<master_sha256>",
        "output_asset_id":"rvoutput_<rv_run_id>_[ABC]","result_wrapper":"same MCP text+structuredContent {ok,result|error,server_time} as frozen core16",
        "clocks":{"server_time":"response time only","provider_observed_at":None,"render_created":"saved local run creation, not provider freshness"}}
