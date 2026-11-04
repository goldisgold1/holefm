"""Exactly four bounded Company tools, copied from reviewed existing contracts."""
from copy import deepcopy
from task_sync_candidate.contracts import TOOLS as LINKED
from task_bridge_candidate.contracts import TOOLS as PERSONAL
from jsonschema import Draft202012Validator
from hole_mcp.security import Fault

NAMES = frozenset({'self_linked_task_sharing_context', 'self_linked_task_share',
                   'self_company_assignees', 'self_company_task_assign'})
_ALL = {row['name']: row for row in [*LINKED, *PERSONAL]}
TOOLS = [deepcopy(_ALL[name]) for name in sorted(NAMES)]

_ITEM = {'database_id': {'enum': ['db_goals', 'db_input_goals', 'db_metrics', 'db_projects']},
         'record_id': {'type': 'string', 'minLength': 1, 'maxLength': 160, 'pattern': '^[A-Za-z0-9_.:@-]+$'}}
_EDIT = {'expected_revision': {'type': 'string', 'pattern': '^[0-9a-f]{64}$'},
         'request_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_.:@-]{1,160}$'}, 'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500}}
_READ = ['marketing.read', 'self.read', 'self.company.read']
def _o(props):
    return {'type': 'object', 'properties': props, 'required': sorted(props), 'additionalProperties': False}
ITEM_TOOLS = [
    {'name': 'self_company_item_sharing_context', 'read': True, 'scopes': _READ,
     'description': 'Read one of your own Self goals, input goals, metrics or projects before sharing it with the Company: whether it is'
                    ' shared, your Company role, which private relations sharing would detach, how many metric observations would'
                    ' be published, and the revision for self_company_item_share / _unshare. Nothing is shared by this read.',
     'inputSchema': _o(dict(_ITEM))},
    {'name': 'self_company_item_share', 'read': False, 'scopes': _READ + ['self.tasks.write', 'self.company.tasks.write'],
     'description': 'Share one of your own goals, input goals, metrics or projects with the Company through the app\'s own Company'
                    ' share (same item ID): it becomes visible to current Company members, private relations to unshared items are'
                    ' detached, and a metric\'s existing observations are published. Needs a current Company owner or admin;'
                    ' unrelated native effects roll it back. Get the context and explicit approval first. Keep the same request ID'
                    ' if publication is pending.',
     'inputSchema': _o({**_ITEM, **_EDIT})},
    {'name': 'self_company_item_unshare', 'read': False, 'scopes': _READ + ['self.tasks.write', 'self.company.tasks.write'],
     'description': 'Move a shared goal, input goal or metric back to your own items through the app\'s own unshare (Company copies'
                    ' are removed and links from other shared items are cleaned). Projects stay shared. Needs a current Company owner'
                    ' or admin.',
     'inputSchema': _o({**_ITEM, **_EDIT})},
]
TOOLS = TOOLS + [deepcopy(t) for t in ITEM_TOOLS]
NAMES = NAMES | frozenset(t['name'] for t in ITEM_TOOLS)

def validate(name, args):
    tool = next((row for row in TOOLS if row['name'] == name), None)
    if tool is None:
        raise Fault('unknown_tool', 'Unsupported Company task tool', 404)
    if list(Draft202012Validator(tool['inputSchema']).iter_errors(args)):
        raise Fault('invalid_arguments', 'Arguments do not match the bounded Company task contract', 400)
    return tool

def definitions():
    rows = []
    for tool in TOOLS:
        row = deepcopy(tool); scopes = row.pop('scopes'); read = row.pop('read')
        schemes = [{'type': 'oauth2', 'scopes': scopes}]
        row['securitySchemes'] = schemes
        row['_meta'] = {'securitySchemes': deepcopy(schemes)}
        row['annotations'] = {'readOnlyHint': read, 'destructiveHint': not read,
                              'idempotentHint': True, 'openWorldHint': False}
        rows.append(row)
    return rows
