"""WAN-specific package on the existing paid_batch browser/SSO protocol.

No new purpose is sent to the authorizer. The existing signed original grant,
client/session cookie binding, nonce, CSRF and immutable decision code remain.
"""
from contextlib import contextmanager, nullcontext
from html import escape
import json

from production_approval_candidate.contracts import ApprovalError, Package, canonical, digest, identifier
from production_approval_candidate.store import ApprovalStore
from production_approval_candidate.http_component import Request, ReviewHTTPComponent, response
from production_bootstrap_candidate.browser import GrantReviewService, BrowserBoundOwnerAccess
from .contract import MODEL, RUN, POLICY

PACKAGE_SCHEMA = 'wan-assistant-observation-paid-review.v2'


def target(value):
    if (not isinstance(value, dict) or set(value) != {'batch_id', 'expected_revision', 'child_maximum_micros', 'maximum_planning_micros'} or
        type(value['expected_revision']) is not int or value['expected_revision'] < 1 or not isinstance(value['child_maximum_micros'], dict)):
        raise ApprovalError('closed_wan_app_review_target_required', 400)
    identifier(value['batch_id'])
    for key, amount in value['child_maximum_micros'].items():
        identifier(key)
        if type(amount) is not int or not 0 < amount <= 10**12: raise ApprovalError('finite_wan_review_allocation_required', 400)
    if type(value['maximum_planning_micros']) is not int or not 0 < sum(value['child_maximum_micros'].values()) == value['maximum_planning_micros'] <= 10**12:
        raise ApprovalError('complete_wan_review_allocation_required', 400)
    return value


class WanPackage(Package):
    def validate(self, access):
        try:
            raw = [self.target_json, self.proposal_json, self.view_json, self.source_json]
            t, proposal, view, source = [json.loads(v) for v in raw]
            target(t)
            if self.purpose != 'paid_batch' or any(canonical(v) != r for v, r in zip((t, proposal, view, source), raw)) or sum(len(v.encode()) for v in raw) > 160000:
                raise ValueError()
            if source['schema'] != PACKAGE_SCHEMA or source['owner'] != {'tenant': access.tenant, 'subject': access.subject}:
                raise ValueError()
            if proposal['target'] != {'batch_id': t['batch_id']} or proposal['child_maximum_micros'] != t['child_maximum_micros'] or proposal['maximum_planning_micros'] != t['maximum_planning_micros']:
                raise ValueError()
            if proposal.get('evidence_policy') != POLICY or not all(proposal[k] is True for k in (
                    'estimate_not_hard_cap', 'charge_may_exceed_planning_ceiling', 'explicit_connected_app_dispatch',
                    'assistant_observations_unverified', 'remote_input_identity_unverified')):
                raise ValueError()
            if set(view) != {'task', 'brief', 'native_plan', 'ordered_subset', 'costs', 'caps', 'instruction', 'effects'} or view['caps']['remote_hard_cap'] is not False:
                raise ValueError()
        except ApprovalError: raise
        except Exception: raise ApprovalError('invalid_wan_app_review_package', 503) from None
        return self


class WanApprovalStore(ApprovalStore):
    def package(self, row):
        if row is not None:
            try: is_wan = json.loads(row['source_json']).get('schema') == PACKAGE_SCHEMA
            except Exception: is_wan = False
            if is_wan:
                value = WanPackage(row['purpose'], row['target_json'], row['proposal_json'], row['view_json'], row['source_json'])
                if value.package_digest != row['package_digest'] or value.proposal_digest != row['proposal_digest']:
                    raise ApprovalError('approval_integrity_failed', 503)
                return value
        return super().package(row)


class WanReviewSource:
    def __init__(self, handoffs, native_access): self.handoffs, self.native = handoffs, native_access

    @contextmanager
    def guard(self, access, purpose, value, *, phase):
        if purpose != 'paid_batch': raise ApprovalError('wan_paid_browser_purpose_required', 400)
        t = target(value); service = self.handoffs; p = self.native.principal(access)
        with service.planner.base.admission():
            service._ready(p, 'generation.approve')
            with service.engine._read() as db:
                batch, snap = service._snapshot(db, p, t['batch_id'])
                if batch['state'] not in {'draft', 'running'}: raise ApprovalError('wan_review_batch_inactive', 403)
                if phase in {'prepare', 'review', 'decision'} and (batch['revision'] != t['expected_revision'] or batch['state'] != 'draft'):
                    raise ApprovalError('wan_review_revision_changed')
            service._current(p, snap)
            children = snap['handoff']['children']
            if set(t['child_maximum_micros']) != {v['key'] for v in children} or any(t['child_maximum_micros'][v['key']] < v['estimate_micros'] for v in children):
                raise ApprovalError('complete_wan_parent_allocation_required', 400)
            proposal = {'target': {'batch_id': batch['id']}, 'plan_digest': batch['digest'],
                'child_maximum_micros': t['child_maximum_micros'], 'maximum_planning_micros': t['maximum_planning_micros'],
                'estimate_not_hard_cap': True, 'charge_may_exceed_planning_ceiling': True, 'explicit_connected_app_dispatch': True,
                'evidence_policy': POLICY, 'assistant_observations_unverified': True, 'remote_input_identity_unverified': True}
            view = {'task': snap['origin'], 'brief': snap['handoff']['task']['brief'],
                'native_plan': {'id': snap['native_plan_id'], 'digest': batch['digest'], 'model': snap['handoff']['model'],
                                'native_plan_snapshot_digest': snap['handoff']['native_plan_snapshot_digest'],
                                'parents': snap['handoff']['parents'], 'app_tool': RUN},
                'ordered_subset': [{'key': v['key'], 'ec_id': v['ec_id'], 'child_id': v['child_id'], 'prompt': v['model_input']['prompt'],
                    'settings': {k: v['model_input'][k] for k in ('duration', 'resolution', 'aspect_ratio', 'generate_audio', 'enable_prompt_expansion')},
                    'input_digest': v['input_digest'],
                    'app_call_digest': digest({'tool': RUN, 'arguments': {'model': MODEL, 'input': v['model_input'],
                        'approved_quote_usd': v['estimate_micros']/1_000_000, 'confirm_spend': True}}),
                    'source_timing': {k: v[k] for k in ('source_start_seconds', 'source_end_seconds', 'input_seconds', 'output_seconds')},
                    'depends_on': v['depends_on'], 'required_qa': v['required_qa'],
                    'originals': [{'role': r['role'], 'original': r['original'], 'upload_observation_id': r['upload_observation_id']} for r in v['originals']],
                    'reported_remote_inputs': {'reference_images': v['model_input']['reference_images'], 'reference_videos': v['model_input']['reference_videos']},
                    'price_observation_id': v['price_observation_id'], 'provider_receipt_verified': False} for v in children],
                'costs': {'estimated_total_micros': snap['handoff']['estimated_total_micros'], 'estimated_child_micros': {v['key']: v['estimate_micros'] for v in children},
                          'estimate_trust': 'assistant_observation', 'provider_receipt_verified': False},
                'caps': {'child_planning_micros': t['child_maximum_micros'], 'maximum_planning_micros': t['maximum_planning_micros'], 'remote_hard_cap': False},
                'instruction': 'Approve this exact WAN call using the displayed assistant-reported remote input URLs and price estimate. Native original bytes and input acceptance are verified separately; the provider upload identity and quote provenance are unverified. The assistant will call the connected WaveSpeed app once. Final charges may exceed the planning allocation. This decision accepts those exact evidence limitations and price uncertainty; it creates no verified provider receipt, output QA, retry or publication permission.',
                'effects': {'approve_exact_connected_app_handoff': True, 'dispatch_by_server': False, 'publication': False, 'provider_price_guarantee': False}}
            source = {'schema': PACKAGE_SCHEMA, 'owner': {'tenant': p.tenant, 'subject': p.subject}, 'source_digest': digest(snap),
                      'request_binding': snap['request_binding']}
            yield WanPackage('paid_batch', canonical(t), canonical(proposal), canonical(view), canonical(source)).validate(access)


class WanReviewService(GrantReviewService):
    @contextmanager
    def _context(self, row, cookie):
        # Final native scope validation still needs the original browser
        # grant/session. Close it before the inherited binding exits.
        with super()._context(row, cookie):
            scope=getattr(self.source.handoffs.planner,'operation_scope',None)
            with scope() if callable(scope) else nullcontext():
                yield

    def prepare_wan(self, p, value, request_id): return self.prepare(p, 'paid_batch', target(value), request_id)

    def require_current(self, p, purpose, value):
        self._ready()
        if purpose != 'approve_connected_app_wan' or not isinstance(value, dict) or set(value) != {'batch_id'}:
            raise ApprovalError('closed_wan_app_receipt_required', 400)
        identifier(value['batch_id']); access = self.access.for_principal(p, 'paid_batch')
        with self.store.read() as db:
            rows = db.execute("SELECT p.* FROM pending p JOIN decisions d ON d.review_id=p.id WHERE p.tenant=? AND p.subject=? AND p.client_id=? AND p.session_hash=? AND p.purpose='paid_batch' AND json_extract(p.target_json,'$.batch_id')=? AND d.decision='approve' ORDER BY d.created DESC,p.id DESC LIMIT 8",
                (access.tenant, access.subject, access.client_id, access.session_hash, value['batch_id'])).fetchall()
        for row in rows:
            if json.loads(row['source_json']).get('schema') != PACKAGE_SCHEMA: continue
            with self.store.read() as db:
                decision = db.execute('SELECT * FROM decisions WHERE review_id=?', (row['id'],)).fetchone()
                self.store.verified_decision(decision, row)
                if self.store.revoked(db, row['id']) or self.clock() >= decision['expires']: continue
            # Current checks are strictly read-only. The general browser
            # component's _fresh hook can append a revocation on source drift;
            # that behavior is appropriate for review/decision, not this read.
            expected = self.store.package(row).validate(access)
            with self.source.guard(access, row['purpose'], json.loads(row['target_json']), phase='current') as package:
                package.validate(access)
                if package.package_digest != expected.package_digest:
                    raise ApprovalError('review_source_changed', 403)
                self._live_access(row, self.access.for_principal(p, 'paid_batch'))
                with self.store.read() as db:
                    if self.store.revoked(db, row['id']) or self.clock() >= decision['expires']: continue
                return {'reference': decision['reference'], 'proposal_digest': row['proposal_digest'],
                        'expires_at': decision['expires'], 'proposal': json.loads(package.proposal_json)}
        raise ApprovalError('exact_current_wan_app_browser_receipt_missing', 403)


class WanReviewHTTP(ReviewHTTPComponent):
    @staticmethod
    def _render(path, review):
        page = ReviewHTTPComponent._render(path, review)
        return page.replace('Review exact paid subset', 'Approve WAN through the connected app').replace(
            'Approval records only the displayed ordered jobs and maximum costs.',
            'Approval records the exact ordered native inputs, assistant-reported remote URLs and unverified estimated prices. Remote input identity is unverified. Final app charges may change and exceed the planning allocation.').replace(
            'Approve this exact spending limit', 'Approve this exact app handoff and price uncertainty')


class WanHTTPMux:
    def __init__(self, prior, wan, *, check_sources, enabled=False):
        if type(enabled) is not bool or not callable(check_sources): raise ValueError('closed_wan_review_http_configuration_required')
        self.prior, self.wan, self.enabled, self.guard = prior, wan, enabled, check_sources
    def handle(self, request):
        try:
            if self.enabled:
                if not isinstance(request, Request): return response(400, 'Invalid request')
                if not isinstance(request.path, str) or len(request.path) > 512: return response(404, 'Not found')
                self.guard()
                import re
                found = re.fullmatch(r'/production/review/(review_[a-f0-9]{32})', request.path)
                if found:
                    with self.wan.service.store.read() as db: row = db.execute('SELECT source_json FROM pending WHERE id=?', (found[1],)).fetchone()
                    if row is not None and json.loads(row[0]).get('schema') == PACKAGE_SCHEMA:
                        return self.wan.handle(request)
            return self.prior.handle(request)
        except Exception: return response(503, 'Review unavailable')
