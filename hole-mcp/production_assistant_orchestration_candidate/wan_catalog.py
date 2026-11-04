"""Default-off existing Production namespace wrapper with closed tool schemas."""
from copy import deepcopy
from contextlib import nullcontext
import json
import re
from jsonschema import Draft202012Validator

from hole_mcp.write_transport import request_authorization
from hole_mcp.security import Fault
from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from generation_candidate.batch_mcp.engine import BatchError, utc
from production_workflow_gateway_candidate.catalog import WorkflowCatalog, descriptor, obj, ID, REV, SOURCE, BASE
from .contract import canonical


def definitions():
    host_id = {'type': 'string', 'minLength': 1, 'maxLength': 192, 'pattern': '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}$'}
    caps = {'type': 'object', 'minProperties': 1, 'maxProperties': 5, 'propertyNames': ID,
            'additionalProperties': {'type': 'integer', 'minimum': 1, 'maximum': 10**12}}
    approval = SOURCE | {'generation.approve', 'generation.run'}
    observation = obj({'tool': {'enum': ['mcp__codex_apps__wavespeed_private_connector_run_model',
                                      'mcp__codex_apps__wavespeed_private_connector_get_prediction']}, 'host_tool_call_id': host_id,
        'app_call_digest': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}, 'assistant_observed_at': {'type': 'number', 'exclusiveMinimum': 0},
        'result': {'oneOf': [obj({'status': {'const': 'unknown'}}), obj({'id': host_id,
            'status': {'enum': ['submitted', 'running', 'succeeded', 'failed', 'unknown']},
            'outputs': {'type': 'array', 'maxItems': 8, 'items': {'type': 'string', 'maxLength': 8192}}})]}},
            ['tool', 'app_call_digest', 'assistant_observed_at', 'result'])
    sha = {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}
    upload_observation = obj({'status': {'enum': ['completed', 'failed', 'unknown']},
        'assistant_observed_at': {'type': 'number', 'exclusiveMinimum': 0}, 'url': {'type': 'string', 'maxLength': 8192},
        'host_tool_call_id': host_id}, ['status', 'assistant_observed_at'])
    quote = obj({'model_id': {'const': 'alibaba/wan-3.0/reference-to-video'},
        'price': {'type': 'number'}, 'discounted_price': {'type': 'number'},
        'discount_rate': {'type': 'number'}, 'currency': {'const': 'USD'}, 'estimate': {'const': True},
        'disclaimer': {'type': 'string', 'maxLength': 4000}})
    price_observation = obj({'assistant_observed_at': {'type': 'number', 'exclusiveMinimum': 0},
        'result': quote, 'host_tool_call_id': host_id}, ['assistant_observed_at', 'result'])
    rows = [
        descriptor('generation_app_input_context', 'Read exact owned C5 WAN inputs and source revision after the separate native input and upload browser decisions. No provider observation or refresh.',
            obj({'native_plan_id': ID}), SOURCE, read=True),
        descriptor('generation_app_upload_claim', 'Reserve one exact separately approved original for the assistant to upload through WaveSpeed. Returns a one-use packet identity; the server uploads nothing. Replays never authorize another upload.',
            obj({'native_plan_id': ID, 'native_asset_id': ID, 'expected_source_revision': sha, 'request_id': ID}), SOURCE, destructive=True, external=True),
        descriptor('generation_app_original_chunk', 'Read one fixed-size chunk of a previously claimed, currently owned and browser-approved WAN original. No path, URL, alternate asset or provider selector.',
            obj({'upload_claim_id': ID, 'offset': {'type': 'integer', 'minimum': 0, 'maximum': 2*1024*1024}}), SOURCE, read=True),
        descriptor('generation_app_upload_observation_record', 'Record an explicitly unverified assistant upload result against one native claim. The native server assigns its observation ID; no host ID is required or invented. Unknown effects remain fenced.',
            obj({'upload_claim_id': ID, 'expected_revision': REV, 'request_id': ID, 'observation': upload_observation}), SOURCE),
        descriptor('generation_app_price_prepare', 'Read exact complete reference-video estimate packets from current native C5 inputs and recorded assistant upload observations. No quote, refresh or paid call is performed.',
            obj({'native_plan_id': ID}), SOURCE, read=True),
        descriptor('generation_app_price_observation_record', 'Record a fresh exact-input WaveSpeed quote as an unverified assistant observation, never as a guaranteed cap or provider receipt. Same request replay preserves its original timestamp.',
            obj({'native_plan_id': ID, 'child_id': host_id, 'expected_source_revision': sha, 'app_call_digest': sha,
                 'request_id': ID, 'observation': price_observation}), SOURCE),
        descriptor('generation_wan_app_plan', 'Prepare owned C5 WAN child timing, QA, originals and app estimates in the shared ledger. No app or provider invocation.',
            obj({'native_plan_id': ID, 'request_id': ID}), SOURCE),
        descriptor('generation_wan_app_review_prepare', 'Prepare the exact connected-app WAN estimate and uncertainty for the original owner browser. No model-callable decision.',
            obj({'batch_id': ID, 'expected_revision': REV, 'child_maximum_micros': caps,
                 'maximum_planning_micros': {'type': 'integer', 'minimum': 1, 'maximum': 10**12}, 'request_id': ID}), approval),
        descriptor('generation_wan_app_authorize', 'Reserve complete parent planning exposure only from a current exact owner browser receipt. No paid request.',
            obj({'batch_id': ID, 'expected_revision': REV, 'request_id': ID}), approval, destructive=True),
        descriptor('generation_wan_app_claim', 'Issue one durable assistant-connected-app call packet. Any replay is reconciliation-only. The server never invokes the app.',
            obj({'job_id': ID, 'expected_revision': REV, 'request_id': ID}), approval, destructive=True, external=True),
        descriptor('generation_wan_app_observation', 'Record a closed unverified assistant app observation. It cannot verify an ID, release exposure, accept QA or permit retry.',
            obj({'handoff_id': ID, 'expected_revision': REV, 'observation': observation, 'request_id': ID}), SOURCE | {'generation.run'}, destructive=True),
        descriptor('generation_wan_app_handoff_current', 'Read current original grant, browser approval, native sources and held exposure for one already claimed handoff immediately before assistant app dispatch. No executable packet or provider refresh.',
            obj({'handoff_id': ID, 'approved_payload_digest': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}}), approval, read=True),
        descriptor('generation_wan_app_status', 'Read own saved WAN handoff states and held planning exposure. No refresh, app call or derived write.',
            obj({'batch_id': ID}), BASE, read=True)]
    return rows


class WanCatalog:
    def __init__(self, base, service, reviews, access, *, inputs, check_sources, enabled=False):
        self.base, self.service, self.reviews, self.access, self.guard, self.enabled = base, service, reviews, access, check_sources, enabled
        self.inputs = inputs
        if type(enabled) is not bool or not callable(check_sources): raise ValueError('explicit_wan_catalog_configuration_required')
        self.extra = {v['name']: v for v in definitions()} if enabled else {}
        if set(self.extra) & set(getattr(base, 'rows', {})): raise ValueError('wan_catalog_name_collision')
        self.rows = {**getattr(base, 'rows', {}), **self.extra}
        for row in self.extra.values(): Draft202012Validator.check_schema(row['inputSchema'])

    @property
    def instructions(self): return getattr(self.base, 'instructions', '') + ' WAN assistant_observed_inputs_v1 is a separate evidence policy. Use current native SSO input/upload decisions, one-use upload claims and bounded original chunks, actual connected app calls, then native unverified observations. Exact paid SSO review must acknowledge remote input identity and quote provenance are unverified. Unknown effects stay fenced; observations never release exposure or accept QA.'

    def list(self, p):
        existing = self.base.list(p)
        if not self.enabled: return existing
        self.guard()
        with self.access.bind(request_authorization.get()) as incoming:
            WorkflowCatalog._identity(p, incoming); native = self.access.resolve(incoming, set())
            return existing + [deepcopy(row) for name, row in self.extra.items() if name in (native.allowed_tools or ()) and
                set(row['securitySchemes'][0]['scopes']) <= native.scopes and (native.owner, native.role, native.task_owner_id) == ('Vincent', 'owner', 'ceo')]

    def _call(self, p, name, args):
        if name == 'generation_app_input_context': return self.inputs.context(p, **args)
        if name == 'generation_app_upload_claim': return self.inputs.upload_claim(p, **args)
        if name == 'generation_app_original_chunk': return self.inputs.original_chunk(p, **args)
        if name == 'generation_app_upload_observation_record': return self.inputs.upload_observation(p, **args)
        if name == 'generation_app_price_prepare': return self.inputs.price_prepare(p, **args)
        if name == 'generation_app_price_observation_record': return self.inputs.price_observation(p, **args)
        if name == 'generation_wan_app_plan': return self.service.propose_owned(p, **args)
        if name == 'generation_wan_app_review_prepare':
            target = {k: v for k, v in args.items() if k != 'request_id'}
            result = self.reviews.prepare_wan(p, target, args['request_id'])
            return {**result, 'review_url': 'https://ai.holeacquisition.com/production/review/' + result['review_id'], 'human_decision_required': True}
        if name == 'generation_wan_app_authorize': return self.service.authorize_parent(p, **args)
        if name == 'generation_wan_app_claim': return self.service.claim_handoff(p, **args)
        if name == 'generation_wan_app_observation': return self.service.record_observation(p, **args)
        if name == 'generation_wan_app_handoff_current': return self.service.validate_handoff(p, **args)
        if name == 'generation_wan_app_status': return self.service.status(p, **args)
        raise BatchError('unknown_tool')

    def call_result(self, principal, name, args):
        if name not in self.extra or not self.enabled: return self.base.call_result(principal, name, args)
        row = self.extra[name]
        try:
            if not isinstance(args, dict) or len(canonical(args).encode()) > 190000 or not Draft202012Validator(row['inputSchema']).is_valid(args):
                raise BatchError('invalid_parameters')
            self.guard()
            with self.access.bind(request_authorization.get()) as incoming:
                WorkflowCatalog._identity(principal, incoming)
                native = self.access.resolve(incoming, set(row['securitySchemes'][0]['scopes']))
                if name not in (native.allowed_tools or ()): raise BatchError('tool_not_granted')
                if (native.owner, native.role, native.task_owner_id) != ('Vincent', 'owner', 'ceo'): raise BatchError('fixed_production_owner_required')
                grant = self.access.for_principal(native)
                p = BatchPrincipal(native.tenant, native.subject, native.scopes, True, grant.actor or grant.subject, grant.client_id)
                scope=getattr(self.inputs,'operation_scope',None)
                with scope() if callable(scope) else nullcontext():
                    result = self._call(p, name, args)
                self.guard(); self.access.for_principal(native)
            body = {'ok': True, 'result': result, 'server_time': utc()}
            result = {'isError': False, 'structuredContent': body, 'content': [{'type': 'text', 'text': canonical(body)}]}
            # The RPC transports this whole duplicated MCP envelope. Leave
            # room for its fixed outer frame, not only the inner result body.
            if len(canonical(result).encode()) > 180000: raise BatchError('result_too_large')
            return result
        except Exception as exc:
            code = getattr(exc, 'code', None)
            if not isinstance(code, str) or not re.fullmatch('[a-z_]{1,96}', code): code = 'wan_app_operation_unavailable'
            body = {'ok': False, 'error': {'code': code}, 'server_time': utc()}
            return {'isError': True, 'structuredContent': body, 'content': [{'type': 'text', 'text': canonical(body)}]}

    def call(self, p, name, args):
        value = self.call_result(p, name, args)
        if value.get('isError'): raise Fault(value['structuredContent']['error']['code'], 'WAN app operation unavailable', 403)
        return value['structuredContent']
