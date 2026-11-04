"""Closed public task bridge contract. All native packets remain internal."""
from copy import deepcopy
from hole_mcp.security import Fault

ID={'type':'string','pattern':r'^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,199}$','maxLength':200}
REV={'type':'string','pattern':'^[0-9a-f]{64}$'}
DATE={'anyOf':[{'type':'string','format':'date','pattern':r'^\d{4}-\d{2}-\d{2}$'},{'type':'null'}]}
REASON={'type':'string','minLength':1,'maxLength':500}
RID={'type':'string','pattern':r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$','maxLength':96}
def obj(properties,required=None):return {'type':'object','properties':properties,'required':list(properties) if required is None else required,'additionalProperties':False}
COMMON={'expected_revision':REV,'request_id':RID,'reason':REASON}
PATCH=obj({'deadline':DATE,'plannedWeekStart':DATE},[]);PATCH['minProperties']=1
COMPANY_PATCH=obj({'deadline':DATE,'plannedWeekStart':DATE,'assignee_member_id':ID},[]);COMPANY_PATCH['minProperties']=1
TOOLS=[
 {'name':'marketing_task_link_context','description':'Check the canonical existing Marketing item and its existing link in your own Self OS before Add to Self. Reads never import, sync or create tasks.',
  'inputSchema':obj({'task_id':ID}),'scopes':['marketing.read','self.read'],'read':True},
 {'name':'marketing_task_add_to_self','description':'Use native Add to Self for one existing Marketing task. Return an existing active or archived link unchanged. Preserve its source ID; never create a second planning item or a Calendar block.',
  'inputSchema':obj({'task_id':ID,'expected_source_revision':REV,**COMMON}),'scopes':['marketing.read','self.read','self.tasks.write'],'read':False},
 {'name':'self_linked_task_context','description':'Read the existing Marketing-linked task in your own Self workspace, its native revision and permitted planning fields. Another person\'s private workspace is unavailable.',
  'inputSchema':obj({'self_task_id':ID}),'scopes':['marketing.read','self.read'],'read':True},
 {'name':'self_linked_task_plan','description':'After Add to Self, plan that existing War Map task by date. Change deadline/planned week without forced time blocks. Shared assignment requires the separately approved Company scope and native owner/admin rights; no Marketing-first rewrite or private-workspace transfer.',
  'inputSchema':obj({'self_task_id':ID,'patch':PATCH,**COMMON}),'scopes':['marketing.read','self.read','self.tasks.write'],'read':False},
 {'name':'self_company_task_context','description':'Read an existing native shared Company task in your own authorized workspace and its source link before a shared planning edit. Never opens another member\'s private workspace.',
  'inputSchema':obj({'self_task_id':ID}),'scopes':['marketing.read','self.read','self.company.read'],'read':True},
 {'name':'self_company_task_plan','description':'Change date planning or one verified assignee on an existing native shared Marketing-linked Company task. Requires current native owner/admin authority and explicit Company write consent. Preserves source IDs, manual fields and native Company events; no private-to-shared conversion or Calendar time block.',
  'inputSchema':obj({'self_task_id':ID,'patch':COMPANY_PATCH,**COMMON}),'scopes':['marketing.read','self.read','self.company.read','self.company.tasks.write'],'read':False},
 {'name':'self_company_assignees','description':'Discover current same-organization assignees by verified native membership/device and Marketing team identities. No caller tenant, user, device or workspace selector exists.',
  'inputSchema':obj({}),'scopes':['marketing.read','self.read','self.company.read'],'read':True},
]

def definitions():
    result=[]
    for original in TOOLS:
        row=deepcopy(original);scopes=row.pop('scopes');readonly=row.pop('read')
        schemes=[{'type':'oauth2','scopes':scopes}]
        row['securitySchemes']=schemes;row['_meta']={'securitySchemes':deepcopy(schemes)}
        row['annotations']={'readOnlyHint':readonly,'destructiveHint':not readonly,'idempotentHint':True,'openWorldHint':False}
        result.append(row)
    return result

def validate(name,args):
    from jsonschema import Draft202012Validator,FormatChecker
    tool=next((r for r in TOOLS if r['name']==name),None)
    if not tool:raise Fault('unknown_tool','This task bridge operation is unavailable',404)
    if list(Draft202012Validator(tool['inputSchema'],format_checker=FormatChecker()).iter_errors(args)):
        raise Fault('invalid_arguments','Arguments do not match the closed native task contract',400)
    return tool
