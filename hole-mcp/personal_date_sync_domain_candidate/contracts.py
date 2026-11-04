"""Two closed personal-only tools; no date, source, tenant or account selector."""
from copy import deepcopy
from jsonschema import Draft202012Validator
from hole_mcp.security import Fault

ID = {'type': 'string', 'pattern': r'^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,159}$', 'maxLength': 160}
REV = {'type': 'string', 'pattern': r'^[a-f0-9]{64}$'}
RID = {'type': 'string', 'pattern': r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$', 'maxLength': 96}
READ = ['marketing.read', 'self.read']
WRITE = READ + ['marketing.tasks.write', 'self.tasks.write']


def obj(fields, required=None):
    return {'type': 'object', 'properties': fields, 'required': list(fields) if required is None else required,
            'additionalProperties': False}


COMMON = {'self_task_id': ID, 'expected_revision': REV, 'expected_source_revision': REV,
          'expected_marketing_revision': REV, 'request_id': RID,
          'reason': {'type': 'string', 'minLength': 1, 'maxLength': 500},
          'adopt_war_map_only': {'type': 'boolean', 'default': False}}
TOOLS = [
    {'name': 'self_linked_task_sync_context', 'read': True, 'scopes': READ,
     'description': 'Read one retained Marketing-linked task (own personal, or Company-scoped with self.company.read), saved deadline, both current revisions and date sync eligibility. Preview explicit legacy War Map policy adoption without changing it. No Calendar import, refresh, provider call or write.',
     'inputSchema': obj({'self_task_id': ID})},
    {'name': 'self_linked_task_sync_date', 'read': False, 'scopes': WRITE,
     'description': 'Explicitly reconcile only the saved deadline of this War Map task (own personal, or Company-scoped with both Company scopes and war_map_only already set; the Company copy is published to the team) to its own Marketing source date under both revisions. A legacy task with absent policy and no Calendar state requires explicit adopt_war_map_only=true; policy changes only after source confirmation. Preserve the original task and planning receipt. Retry partial or uncertain effects using the exact same sync request ID and arguments. No assignment, owner, completion, Company or Calendar edit.',
     'inputSchema': obj(COMMON, [key for key in COMMON if key != 'adopt_war_map_only'])},
]
NAMES = frozenset(t['name'] for t in TOOLS)


def validate(name, args):
    tool = next((t for t in TOOLS if t['name'] == name), None)
    if tool is None:
        raise Fault('unknown_tool', 'Unsupported personal date operation', 404)
    if list(Draft202012Validator(tool['inputSchema']).iter_errors(args)):
        raise Fault('invalid_arguments', 'Arguments do not match the closed personal date contract', 400)
    return tool


def definitions():
    rows = []
    for tool in TOOLS:
        row = deepcopy(tool); scopes, read = row.pop('scopes'), row.pop('read')
        schemes = [{'type': 'oauth2', 'scopes': scopes}]
        row['securitySchemes'] = schemes; row['_meta'] = {'securitySchemes': deepcopy(schemes)}
        row['annotations'] = {'readOnlyHint': read, 'destructiveHint': not read,
                              'idempotentHint': True, 'openWorldHint': False}
        rows.append(row)
    return rows
