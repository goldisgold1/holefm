"""Actual saved-domain reader for the verifier; no Node/Self data or secrets."""
import copy
import os
from hole_mcp.backend import Backend
from task_bridge_candidate.marketing_source import NativeMarketingSource, digest, identifier, fail
from .leases import code_check


class SourceReadBackend(Backend):
    """Existing Marketing implementation with native original-request checks.

    authorize.service has no Self data, bridge-read.env or IP socket access.
    Its saved reader must therefore not create the normal NodeBridge. Existing
    TaskAccess and HoleUsers provide current native session/mode/owner checks.
    """
    def __init__(self, public_backend_config, access, users):
        root = public_backend_config.get('marketing_root')
        if not isinstance(root, str) or not root:
            raise ValueError('The existing public Marketing source root is required')
        if any(os.environ.get(key) for key in ('BRIDGE_ADMIN_TOKEN', 'BRIDGE_STATS_TOKEN')):
            raise ValueError('The verifier saved reader must not receive bridge credentials')
        super().__init__({'marketing_root': root, 'allow_local_bridge_reads': False})
        self.access, self.users = access, users

    def _market(self, principal):
        principal.require('marketing.read')
        self.access.current(principal)
        actor = self.users.by_subject(principal.subject)
        if (not principal.marketing or principal.tenant != 'main' or actor is None or actor['role'] != principal.role or
                'marketing' not in actor['modes'] or principal.owner == 'Eleanor' and actor.get('title') != 'coo'):
            fail('current_native_identity_required')

    def _snapshot(self, principal):
        # This backend is private to the verifier. Do not retain the ordinary
        # 10-second read cache across final source-revision callbacks.
        with self.cache_lock:
            self.cache.pop((principal.tenant, 'snapshot'), None)
            return super()._snapshot(principal)


class SavedNativeMarketingSource(NativeMarketingSource):
    """Keep the native packet contract but use the actual existing detail read.

    That read passes operating-state rules into WP.view and tolerates unrelated
    noncritical errors exactly as today's saved detail API does. Direct
    WP.view() instead invokes the stricter all-errors rule_snapshot path.
    """
    def check(self):
        code_check(('marketing-source', id(self)), super().check)

    def packet(self, principal, task_id):
        identifier(task_id)
        self._ready(principal)
        detail = self.backend.marketing_task_detail(principal, {'task_id': task_id})
        with self.backend._read_context():
            planner = self.backend._m('work_planning')
            task = copy.deepcopy(detail.get('task'))
            team = self._team(planner)
            if (not isinstance(task, dict) or task.get('id') != task_id or
                    not isinstance(task.get('source_key'), str) or planner._source_id(task['source_key']) != task_id):
                fail('native_task_identity_changed', 503)
            if task.get('archived_at') or task.get('deleted_at'):
                fail('source_task_archived', 409)
            owner = next((row for row in team['members'] if row['member_id'] == task.get('owner')), None)
            canonical = {key: task.get(key) for key in ('id', 'source_key', 'title', 'details', 'owner',
                'scheduled_date', 'status', 'links', 'source_eligible', 'source_waiting', 'history',
                'updated_at', 'done_checks', 'done_evidence')}
            packet = {'schema': 'marketing-self-task.v1', 'tenant': 'main', 'task_id': task_id,
                'canonical_source_key': task['source_key'], 'holefmRef': 'plan:' + task_id,
                'source_revision': digest(canonical), 'team_revision': team['revision'],
                'title': task['title'], 'details': task.get('details', ''), 'status': task['status'],
                'source_eligible': task.get('source_eligible', True), 'scheduled_date': task.get('scheduled_date'),
                'planned_week_start': None, 'owner': {key: owner[key] if owner else None for key in ('login', 'user_id', 'subject')}}
            return packet, team, {'task': task, 'marketing_plan_revision': detail['revision']}
