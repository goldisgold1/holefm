"""Closed, inactive same-task sharing/assignment and date-only sync tools."""
from copy import deepcopy
from jsonschema import Draft202012Validator, FormatChecker
from hole_mcp.security import Fault

ID = {'type': 'string', 'pattern': r'^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$', 'maxLength': 160}
REV = {'type': 'string', 'pattern': r'^[a-f0-9]{64}$'}
RID = {'type': 'string', 'pattern': r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$', 'maxLength': 96}


def obj(fields):
    return {'type': 'object', 'properties': fields, 'required': list(fields), 'additionalProperties': False}


COMMON = {'self_task_id': ID, 'expected_revision': REV, 'request_id': RID,
          'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}
READ = ['marketing.read', 'self.read', 'self.company.read']
TOOLS = [
    {'name': 'self_linked_task_sync_context', 'read': True, 'scopes': ['marketing.read', 'self.read'],
     'description': 'Read this existing own War Map task and both native revisions before explicit date synchronization. Personal tasks need no Company grant. Shared tasks additionally require current Company read authority. This read never imports, refreshes or synchronizes.',
     'inputSchema': obj({'self_task_id': ID})},
    {'name': 'self_linked_task_sharing_context', 'read': True, 'scopes': READ,
     'description': 'Read the retained Marketing-linked task in your own Self workspace, native sharing consequences, current revision and source date revision. No sharing, import, refresh or synchronization occurs.',
     'inputSchema': obj({'self_task_id': ID})},
    {'name': 'self_linked_task_share', 'read': False, 'scopes': READ + ['self.tasks.write', 'self.company.tasks.write'],
     'description': 'Explicitly convert the retained personal Marketing-linked task to native Company visibility with the same task ID and source link. Native sharing removes private relation links. Requires reviewed Company write consent and current native owner/admin; rollback on unrelated native effects.',
     'inputSchema': obj(COMMON)},
    {'name': 'self_company_task_assign', 'read': False, 'scopes': READ + ['self.company.tasks.write'],
     'description': 'Explicitly assign an existing canonical shared linked task to one currently verified same-organization member/device. Preserve task/source IDs, dates and completion fields. Does not change Marketing ownership or open another private workspace.',
     'inputSchema': obj({**COMMON, 'assignee_member_id': ID})},
    {'name': 'self_linked_task_sync_date', 'read': False,
     'scopes': ['marketing.read', 'self.read', 'self.tasks.write', 'marketing.tasks.write'],
     'description': 'Explicitly copy this existing War Map task deadline to its own Marketing source date using both current revisions and native retry receipts. Shared tasks additionally require Company read/write grants. No owner, completion or Calendar edits. Actor must remain the Marketing source owner. Retain the same request ID for uncertain or partially committed results.',
     'inputSchema': obj({**COMMON, 'expected_source_revision': REV, 'expected_marketing_revision': REV})},
]
NAMES = frozenset(t['name'] for t in TOOLS)


def validate(name, args):
    tool = next((t for t in TOOLS if t['name'] == name), None)
    if tool is None:
        raise Fault('unknown_tool', 'Unsupported linked-task operation', 404)
    if list(Draft202012Validator(tool['inputSchema'], format_checker=FormatChecker()).iter_errors(args)):
        raise Fault('invalid_arguments', 'Arguments do not match the closed linked-task contract', 400)
    return tool


def definitions():
    result = []
    for tool in TOOLS:
        row = deepcopy(tool); scopes, read = row.pop('scopes'), row.pop('read')
        schemes = [{'type': 'oauth2', 'scopes': scopes}]
        row['securitySchemes'] = schemes; row['_meta'] = {'securitySchemes': deepcopy(schemes)}
        row['annotations'] = {'readOnlyHint': read, 'destructiveHint': not read,
                              'idempotentHint': True, 'openWorldHint': False}
        result.append(row)
    return result
