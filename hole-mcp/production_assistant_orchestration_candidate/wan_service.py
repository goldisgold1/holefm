"""One app ledger, one durable assistant handoff; no app/provider transport."""
import copy
import json
import math
import time
import uuid

from .contract import SCHEMA, MODEL, RUN, POLL, POLICY, exact, require, digest, canonical, identifier, public_child
from production_kling_mcp_handoff_candidate.deadline import remaining


class WanAppHandoffs:
    def __init__(self, core_engine, planner, browser_reviews, *, pool, request_access=None, enabled=False, clock=time.time):
        self.engine, self.planner, self.reviews, self.pool, self.enabled, self.clock = core_engine, planner, browser_reviews, pool, enabled, clock
        self.request_access = request_access
        require(type(enabled) is bool, 'explicit_wan_app_handoff_flag_required')
        config = self.engine.pools.get(pool)
        require(isinstance(config, dict) and config.get('provider') == 'wavespeed' and config.get('unit') == 'usd_micros' and
                type(config.get('cap')) is int and 1 <= config['cap'] <= 3, 'fixed_shared_wan_app_pool_required')

    def _ready(self, p, scope):
        require(self.enabled is True, 'wan_connected_app_handoff_disabled')
        self.engine.require(p, scope)
        native = self.planner.base.resolve(p, frozenset({'production.read', 'generation.read', scope}))
        require((native.tenant, native.subject, native.owner, native.role, native.task_owner_id) ==
                ('main', p.subject, 'Vincent', 'owner', 'ceo'), 'current_owned_generate_principal_required')
        return native

    def _binding(self, p):
        require(self.request_access is not None and callable(getattr(self.request_access, 'for_principal', None)),
                'original_wan_app_request_grant_reader_missing')
        native = self.planner.base.resolve(p, frozenset({'production.read', 'generation.read'}))
        grant = self.request_access.for_principal(native)
        require((grant.tenant, grant.subject, grant.client_id) == (p.tenant, p.subject, p.client_id) and grant.active is True and
                grant.expires_at > self.clock() and grant.grant_reference and grant.session_binding,
                'current_original_wan_app_grant_required')
        return digest({'domain': 'assistant-wan-original-request.v2', 'tenant': grant.tenant, 'subject': grant.subject,
            'client': grant.client_id, 'grant': grant.grant_reference, 'session': grant.session_binding})

    def _snapshot(self, db, p, batch_id):
        batch = self.engine._batch(db, p, batch_id); snap = json.loads(batch['snapshot'])
        require(snap.get('schema') == SCHEMA and snap.get('owner') == {'tenant': p.tenant, 'subject': p.subject, 'native_owner_id': 'ceo'},
                'owned_wan_app_batch_required')
        require(snap.get('request_binding') == self._binding(p), 'original_wan_app_request_binding_changed')
        return batch, snap

    def _current(self, p, snap):
        require(self.planner.current(p, snap['native_plan_id']) == snap['handoff'], 'wan_app_native_or_input_source_changed')

    def _before_commit(self,p):
        finish=getattr(self.planner,'finish_request',None)
        if callable(finish):finish(p)
        remaining()

    def propose_owned(self, p, native_plan_id, request_id):
        self._ready(p, 'generation.plan'); identifier(native_plan_id); identifier(request_id)
        payload = {'native_plan_id': native_plan_id}
        with self.engine._read() as db:
            old = self.engine._replay(db, p, 'assistant_wan_plan_v2', request_id, payload)
            if old: self._snapshot(db, p, old['batch_id']); return old
        handoff = self.planner.current(p, native_plan_id)
        require(handoff.get('evidence_policy') == POLICY and handoff.get('provider_receipt_verified') is False and
                handoff.get('remote_input_identity_verified') is False, 'explicit_assistant_observation_policy_required')
        jobs = []
        for child in handoff['children']:
            jobs.append({'key': child['key'], 'ec_id': child['ec_id'], 'stage': 'video_master', 'route': 'wan_connected_app_child',
                'provider': 'wavespeed', 'pool': self.pool, 'unit': 'usd_micros', 'max_cost': child['estimate_micros'],
                'model': MODEL, 'candidate': 1, 'prompt': child['model_input']['prompt'], 'negative_prompt': '',
                'settings': {}, 'inputs': [], 'dependencies': child['depends_on'], 'required_qa_locks': child['required_qa']})
        snap = {'schema': SCHEMA, 'native_plan_id': native_plan_id, 'owner': handoff['owner'], 'request_binding': self._binding(p), 'handoff': handoff,
                'origin': {'system': 'marketing', **{k: handoff['task'][k] for k in
                    ('task_id', 'task_revision', 'canonical_task_key', 'source_lineage_digest')}}, 'jobs': jobs}
        with self.planner.base.admission(), self.engine._transaction() as db:
            self._ready(p, 'generation.plan'); self._current(p, snap)
            require(snap['request_binding'] == self._binding(p), 'original_wan_app_request_binding_changed')
            old = self.engine._replay(db, p, 'assistant_wan_plan_v2', request_id, payload)
            if old: self._snapshot(db, p, old['batch_id']); return old
            key = snap['origin']['canonical_task_key']
            require(db.execute('SELECT 1 FROM origin_fences WHERE tenant=? AND subject=? AND canonical_key=?', (p.tenant, p.subject, key)).fetchone() is None,
                    'canonical_task_already_has_fenced_batch')
            bid = 'batch_' + uuid.uuid4().hex; now = self.clock(); exact_digest = digest(snap)
            db.execute('INSERT INTO batches(id,tenant,subject,title,revision,state,digest,snapshot,created,updated) VALUES(?,?,?,?,1,?,?,?,?,?)',
                (bid, p.tenant, p.subject, 'Owned C5 WAN connected-app handoff', 'draft', exact_digest, canonical(snap), now, now))
            db.execute('INSERT INTO origin_fences VALUES(?,?,?,?)', (p.tenant, p.subject, key, bid))
            result_jobs = []
            for position, job in enumerate(jobs):
                jid = 'job_' + uuid.uuid4().hex
                db.execute('INSERT INTO jobs(id,batch_id,tenant,subject,local_key,position,fingerprint,request,pool,unit,max_cost) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (jid, bid, p.tenant, p.subject, job['key'], position, digest({'origin': snap['origin'], 'child': handoff['children'][position]}),
                     canonical(job), self.pool, 'usd_micros', job['max_cost']))
                result_jobs.append({'job_id': jid, 'key': job['key'], 'ec_id': job['ec_id'], 'child_id': handoff['children'][position]['child_id'], 'revision': 1})
            self.engine._audit(db, p, 'wan_connected_app_plan_prepared', bid, detail={'plan_digest': exact_digest, 'children': len(jobs), 'remote_hard_cap': False})
            response = {'batch_id': bid, 'revision': 1, 'plan_digest': exact_digest, 'jobs': result_jobs,
                'estimated_total_micros': handoff['estimated_total_micros'], 'requires_exact_human_approval': True,
                'evidence_policy': POLICY, 'remote_input_identity_verified': False, 'provider_receipt_verified': False,
                'remote_hard_cap': False, 'provider_calls': 0, 'server_can_invoke_connected_app': False}
            result=self.engine._remember(db, p, 'assistant_wan_plan_v2', request_id, payload, response)
            self._before_commit(p)
            return result

    def _approval(self, p, batch, snap):
        require(self.reviews is not None, 'current_explicit_wan_app_approval_missing')
        receipt = self.reviews.require_current(p, 'approve_connected_app_wan', {'batch_id': batch['id']})
        exact(receipt, {'reference', 'proposal_digest', 'expires_at', 'proposal'})
        proposal = receipt['proposal']
        require(receipt['reference'] and type(receipt['expires_at']) in (int, float) and receipt['expires_at'] > self.clock() and
                digest(proposal) == receipt['proposal_digest'], 'current_explicit_wan_app_approval_missing')
        exact(proposal, {'target', 'plan_digest', 'child_maximum_micros', 'maximum_planning_micros', 'estimate_not_hard_cap',
                         'charge_may_exceed_planning_ceiling', 'explicit_connected_app_dispatch', 'evidence_policy',
                         'assistant_observations_unverified', 'remote_input_identity_unverified'})
        require(proposal['target'] == {'batch_id': batch['id']} and proposal['plan_digest'] == batch['digest'] and
                proposal['estimate_not_hard_cap'] is True and proposal['charge_may_exceed_planning_ceiling'] is True and
                proposal['explicit_connected_app_dispatch'] is True and proposal['evidence_policy'] == POLICY and
                proposal['assistant_observations_unverified'] is True and proposal['remote_input_identity_unverified'] is True,
                'exact_assistant_wan_evidence_and_price_uncertainty_approval_required')
        caps = proposal['child_maximum_micros']
        require(isinstance(caps, dict) and set(caps) == {v['key'] for v in snap['handoff']['children']} and
                all(type(caps[v['key']]) is int and v['estimate_micros'] <= caps[v['key']] <= 10**12 for v in snap['handoff']['children']) and
                type(proposal['maximum_planning_micros']) is int and 0 < sum(caps.values()) == proposal['maximum_planning_micros'] <= 10**12,
                'finite_complete_wan_parent_exposure_required')
        return receipt

    def authorize_parent(self, p, batch_id, expected_revision, request_id):
        self._ready(p, 'generation.approve'); self.engine.require(p, 'generation.run')
        payload = {'batch_id': batch_id, 'expected_revision': expected_revision}
        with self.engine._read() as db:
            old = self.engine._replay(db, p, 'assistant_wan_authorize_v2', request_id, payload)
            if old: self._snapshot(db, p, old['batch_id']); return old
            batch, snap = self._snapshot(db, p, batch_id)
        self._current(p, snap); receipt = self._approval(p, batch, snap); caps = receipt['proposal']['child_maximum_micros']
        with self.planner.base.admission(), self.engine._transaction() as db:
            self._ready(p, 'generation.approve'); self.engine.require(p, 'generation.run'); self._current(p, snap)
            old = self.engine._replay(db, p, 'assistant_wan_authorize_v2', request_id, payload)
            if old: self._snapshot(db, p, old['batch_id']); return old
            batch, current = self._snapshot(db, p, batch_id); self.engine._revision(batch, expected_revision)
            require(current == snap and self._approval(p, batch, snap) == receipt and batch['state'] == 'draft', 'wan_app_approval_changed')
            jobs = db.execute('SELECT * FROM jobs WHERE batch_id=? ORDER BY position', (batch_id,)).fetchall()
            require(all(v['state'] == 'planned' and v['authorization'] is None for v in jobs), 'wan_parent_already_authorized')
            total = sum(caps.values())
            wallet = db.execute('SELECT ceiling FROM wallets WHERE tenant=? AND subject=? AND unit=?', (p.tenant, p.subject, 'usd_micros')).fetchone()
            owner_exposure = db.execute('SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE tenant=? AND subject=? AND unit=?',
                (p.tenant, p.subject, 'usd_micros')).fetchone()[0]
            pool_exposure = db.execute('SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE pool=?', (self.pool,)).fetchone()[0]
            require(wallet is not None and owner_exposure + total <= wallet[0] and pool_exposure + total <= self.engine.pools[self.pool]['ceiling'] and
                    db.execute('SELECT 1 FROM pool_holds WHERE pool=?', (self.pool,)).fetchone() is None, 'complete_wan_parent_planning_budget_unavailable')
            authorization = {'reference': receipt['reference'], 'proposal_digest': receipt['proposal_digest'], 'expires_at': receipt['expires_at'],
                'plan_digest': batch['digest'], 'remote_hard_cap': False, 'unknown_overrun_possible': True}
            for row in jobs:
                cap = caps[row['local_key']]
                db.execute('UPDATE jobs SET max_cost=?,authorization=?,revision=revision+1 WHERE id=?', (cap, canonical(authorization), row['id']))
                db.execute('INSERT INTO reservations VALUES(?,?,?,?,?,?,0)', (row['id'], self.pool, p.tenant, p.subject, 'usd_micros', cap))
            db.execute("UPDATE batches SET state='running',approval=?,revision=revision+1,updated=? WHERE id=?", (canonical(authorization), self.clock(), batch_id))
            response = {'batch_id': batch_id, 'revision': expected_revision + 1, 'state': 'approved_connected_app_handoff',
                'reserved_planning_micros': total, 'remote_hard_cap': False, 'unknown_overrun_possible': True, 'provider_calls': 0}
            self.engine._audit(db, p, 'wan_app_complete_parent_exposure_reserved', batch_id, detail=response)
            result=self.engine._remember(db, p, 'assistant_wan_authorize_v2', request_id, payload, response)
            self._before_commit(p)
            return result

    @staticmethod
    def _repeat(row):
        prepared = json.loads(row['prepared']) if row['prepared'] else {}
        return {'handoff_id': row['intent_id'], 'revision': row['revision'], 'execute': False, 'job_id': row['id'],
            'approved_payload_digest': prepared.get('approved_payload_digest'), 'trust': 'assistant_orchestrated_connected_app',
            'provider_receipt_verified': False, 'paid_call_performed_by_server': False, 'state': 'existing_claim_reconcile_only'}

    def claim_handoff(self, p, job_id, expected_revision, request_id):
        self._ready(p, 'generation.run'); identifier(request_id)
        payload = {'job_id': job_id, 'expected_revision': expected_revision}
        with self.engine._read() as db:
            prior = self.engine._replay(db, p, 'assistant_wan_claim_v2', request_id, payload)
            row = self.engine._job(db, p, job_id)
            batch, snap = self._snapshot(db, p, row['batch_id'])
            if prior: return self._repeat(row)
            existing = bool(row['intent_id'])
        if existing:
            # A successful reconcile-only response also binds its request ID.
            # Otherwise that ID could later name another eligible child while
            # bypassing the changed-body conflict on its first use.
            with self.planner.base.admission(), self.engine._transaction() as db:
                self._ready(p, 'generation.run')
                old = self.engine._replay(db, p, 'assistant_wan_claim_v2', request_id, payload)
                row = self.engine._job(db, p, job_id); self._snapshot(db, p, row['batch_id'])
                require(row['intent_id'], 'wan_app_existing_claim_changed')
                if not old: self.engine._remember(db, p, 'assistant_wan_claim_v2', request_id, payload,
                    {'handoff_id': row['intent_id'], 'job_id': row['id']})
                self._before_commit(p)
                return self._repeat(row)
        self._current(p, snap); receipt = self._approval(p, batch, snap)
        child = next(v for v in snap['handoff']['children'] if v['key'] == row['local_key'])
        call = {'tool': RUN, 'arguments': {'model': MODEL, 'input': copy.deepcopy(child['model_input']),
            'approved_quote_usd': child['estimate_micros']/1_000_000, 'confirm_spend': True}}
        exact_call_digest = digest(call)
        with self.planner.base.admission(), self.engine._transaction() as db:
            self._ready(p, 'generation.run'); self._current(p, snap)
            prior = self.engine._replay(db, p, 'assistant_wan_claim_v2', request_id, payload); row = self.engine._job(db, p, job_id)
            batch, current = self._snapshot(db, p, row['batch_id'])
            if prior: return self._repeat(row)
            if row['intent_id']:
                self.engine._remember(db, p, 'assistant_wan_claim_v2', request_id, payload, {'handoff_id': row['intent_id'], 'job_id': row['id']})
                self._before_commit(p)
                return self._repeat(row)
            require(current == snap and batch['state'] == 'running' and row['state'] == 'planned' and row['revision'] == expected_revision,
                    'stale_wan_app_claim_revision')
            auth = json.loads(row['authorization'] or 'null')
            require(auth and auth['plan_digest'] == batch['digest'] and auth['proposal_digest'] == receipt['proposal_digest'] and
                    auth['expires_at'] > self.clock() and self._approval(p, batch, snap) == receipt, 'current_exact_wan_app_approval_required')
            # A dependency needs a native owned output/QA receipt. An assistant
            # result report, string ID or model-supplied PASS cannot provide it.
            for key in child['depends_on']:
                parent = db.execute('SELECT state FROM jobs WHERE batch_id=? AND local_key=?', (batch['id'], key)).fetchone()
                require(parent and parent['state'] == 'qa_pass', 'current_native_wan_child_output_qa_required')
            self.engine._assert_budget_current(db, p, self.pool)
            occupied = db.execute("SELECT COUNT(*) FROM jobs WHERE pool=? AND state IN ('submitting','ambiguous','submitted')", (self.pool,)).fetchone()[0]
            require(occupied < self.engine.pools[self.pool]['cap'], 'shared_app_capacity_or_unknown_exposure_hold')
            reserved = db.execute('SELECT held FROM reservations WHERE job_id=?', (job_id,)).fetchone()
            require(reserved and reserved[0] == row['max_cost'] == receipt['proposal']['child_maximum_micros'][child['key']], 'complete_wan_parent_reservation_missing')
            handoff_id = 'apphandoff_' + uuid.uuid4().hex
            prepared = {'schema': 'wan-app-one-call-handoff.v1', 'app_call': call, 'approved_payload_digest': exact_call_digest,
                'source_plan_digest': batch['digest'], 'original_job_revision': row['revision'], 'assistant_observations': []}
            db.execute("UPDATE jobs SET state='ambiguous',intent_id=?,worker='assistant_connected_app',claimed=?,prepared=?,resolved_fingerprint=?,revision=revision+1 WHERE id=?",
                (handoff_id, self.clock(), canonical(prepared), exact_call_digest, job_id))
            db.execute('UPDATE batches SET revision=revision+1,updated=? WHERE id=?', (self.clock(), batch['id']))
            result = {'handoff_id': handoff_id, 'revision': row['revision']+1, 'execute': True, 'app_call': call,
                'approved_payload_digest': exact_call_digest, 'job_id': job_id, 'trust': 'assistant_orchestrated_connected_app',
                'evidence_policy': POLICY, 'remote_input_identity_verified': False,
                'provider_receipt_verified': False, 'paid_call_performed_by_server': False}
            self.engine._audit(db, p, 'wan_app_single_use_handoff_claimed', batch['id'], job_id,
                {'handoff_id': handoff_id, 'approved_payload_digest': exact_call_digest, 'provider_receipt_verified': False})
            self.engine._remember(db, p, 'assistant_wan_claim_v2', request_id, payload, {'handoff_id': handoff_id, 'job_id': job_id})
            self._before_commit(p)
            return result

    def record_observation(self, p, handoff_id, expected_revision, observation, request_id):
        self._ready(p, 'generation.run')
        identifier(handoff_id); identifier(request_id)
        require(type(expected_revision) is int and expected_revision >= 1, 'current_observation_revision_required')
        fields = {'tool', 'app_call_digest', 'result', 'assistant_observed_at'}
        require(isinstance(observation, dict) and fields <= set(observation) <= fields | {'host_tool_call_id'} and
                len(canonical(observation).encode()) <= 80000, 'closed_assistant_app_observation_required')
        if 'host_tool_call_id' in observation: identifier(observation['host_tool_call_id'])
        require(observation['tool'] in {RUN, POLL} and type(observation['assistant_observed_at']) in (int, float) and
                math.isfinite(observation['assistant_observed_at']) and 0 < observation['assistant_observed_at'] <= self.clock()+30,
                'invalid_assistant_app_observation')
        value = observation['result']
        if value == {'status': 'unknown'}: pass
        else:
            exact(value, {'id', 'status', 'outputs'})
            identifier(value['id'])
            require(value['status'] in {'submitted', 'running', 'succeeded', 'failed', 'unknown'} and
                    isinstance(value['outputs'], list) and len(value['outputs']) <= 8 and all(isinstance(v, str) and len(v) <= 8192 for v in value['outputs']),
                    'invalid_assistant_app_result')
            from .wan_inputs import media_url
            for url in value['outputs']: media_url(url)
        payload = {'handoff_id': handoff_id, 'expected_revision': expected_revision, 'observation': observation}
        with self.engine._transaction() as db:
            prior = self.engine._replay(db, p, 'assistant_wan_observation_v2', request_id, payload)
            if prior:
                prior_row = self.engine._job(db, p, prior['job_id']); self._snapshot(db, p, prior_row['batch_id']); return prior
            rows = db.execute('SELECT * FROM jobs WHERE tenant=? AND subject=? AND intent_id=?', (p.tenant, p.subject, handoff_id)).fetchall()
            require(len(rows) == 1, 'owned_wan_app_handoff_not_found'); row = rows[0]
            self._snapshot(db, p, row['batch_id'])
            require(row['revision'] == expected_revision, 'stale_assistant_observation_revision')
            prepared = json.loads(row['prepared'])
            expected_digest = prepared['approved_payload_digest']
            if observation['tool'] == POLL:
                require(prepared.get('reported_prediction_id') and not prepared.get('reported_identity_conflict'),
                        'known_same_handoff_prediction_required')
                expected_digest = digest({'tool': POLL, 'arguments': {'id': prepared['reported_prediction_id']}})
                require(value.get('id') in {None, prepared['reported_prediction_id']}, 'observed_prediction_id_changed')
            require(observation['app_call_digest'] == expected_digest and row['state'] == 'ambiguous', 'wan_app_observation_binding_changed')
            reports = prepared['assistant_observations']
            require(len(reports) < 32, 'assistant_app_observation_bound')
            observation_id = 'aobs_' + uuid.uuid4().hex
            reports.append({**copy.deepcopy(observation), 'observation_id': observation_id,
                            'server_recorded_at': self.clock(), 'provider_receipt_verified': False})
            if value.get('id'):
                previous_id = prepared.get('reported_prediction_id')
                if previous_id is not None and previous_id != value['id']: prepared['reported_identity_conflict'] = True
                elif previous_id is None: prepared['reported_prediction_id'] = value['id']
            db.execute('UPDATE jobs SET prepared=?,revision=revision+1 WHERE id=?', (canonical(prepared), row['id']))
            db.execute('UPDATE batches SET revision=revision+1,updated=? WHERE id=?', (self.clock(), row['batch_id']))
            # No provider_task_id, verified output, reservation release or QA
            # state can be created from these unverified model/host reports.
            result = {'handoff_id': handoff_id, 'job_id': row['id'], 'state': 'assistant_observation_held',
                'revision': row['revision'] + 1,
                'observation_id': observation_id, 'observation_trust': 'assistant_observation',
                'assistant_observed_at': observation['assistant_observed_at'], 'server_recorded_at': reports[-1]['server_recorded_at'],
                'provider_receipt_verified': False, 'actual_cost_known': False, 'retry_permitted': False, 'exposure_retained': True,
                'reported_identity_conflict': prepared.get('reported_identity_conflict', False), 'query_handoff_issued': False}
            self.engine._audit(db, p, 'assistant_wan_app_observation_recorded', row['batch_id'], row['id'],
                {'handoff_id': handoff_id, 'observation_id': observation_id, 'host_tool_call_id': observation.get('host_tool_call_id'),
                 'app_call_digest': observation['app_call_digest'], 'provider_receipt_verified': False})
            remembered = self.engine._remember(db, p, 'assistant_wan_observation_v2', request_id, payload, result)
            # Revocation or a changed original session during the transaction
            # must roll the observation and audit back before commit.
            self._ready(p, 'generation.run')
            self._snapshot(db, p, row['batch_id'])
            self._before_commit(p)
            return remembered

    def validate_handoff(self, p, handoff_id, approved_payload_digest):
        """Bounded saved/current read for the assistant's last pre-effect check.

        This never reissues the executable call or changes the unknown-effect
        fence. Native originals, saved assistant observations and owner browser
        decisions are read through their fixed authorities; no refresh occurs.
        """
        self._ready(p, 'generation.run'); self.engine.require(p, 'generation.approve')
        identifier(handoff_id)
        require(isinstance(approved_payload_digest, str) and len(approved_payload_digest) == 64 and
                all(v in '0123456789abcdef' for v in approved_payload_digest), 'invalid_app_call_digest')
        with self.planner.base.admission():
            with self.engine._read() as db:
                rows = db.execute('SELECT * FROM jobs WHERE tenant=? AND subject=? AND intent_id=?',
                    (p.tenant, p.subject, handoff_id)).fetchall()
                require(len(rows) == 1, 'owned_wan_app_handoff_not_found'); row = rows[0]
                batch, snap = self._snapshot(db, p, row['batch_id']); prepared = json.loads(row['prepared'] or 'null')
                require(batch['state'] == 'running' and row['state'] == 'ambiguous' and isinstance(prepared, dict) and
                        prepared.get('approved_payload_digest') == row['resolved_fingerprint'] == approved_payload_digest and
                        digest(prepared.get('app_call')) == approved_payload_digest and not prepared.get('assistant_observations'),
                        'wan_app_handoff_not_current_for_first_dispatch')
                auth = json.loads(row['authorization'] or 'null')
                self.engine._assert_budget_current(db, p, self.pool)
                require(db.execute('SELECT 1 FROM pool_holds WHERE pool=?', (self.pool,)).fetchone() is None,
                        'shared_app_capacity_or_unknown_exposure_hold')
                reservation = db.execute('SELECT held FROM reservations WHERE job_id=?', (row['id'],)).fetchone()
                require(reservation and reservation[0] == row['max_cost'], 'complete_wan_parent_reservation_missing')
            self._current(p, snap); receipt = self._approval(p, batch, snap)
            require(auth and auth['plan_digest'] == batch['digest'] and auth['proposal_digest'] == receipt['proposal_digest'] and
                    auth['reference'] == receipt['reference'] and auth['expires_at'] > self.clock(),
                    'current_exact_wan_app_approval_required')
            # Recheck the saved state after the native/SSO reads. An observation,
            # grant change or concurrent operator action cannot reuse this read
            # to acquire another executable packet.
            with self.engine._read() as db:
                current = self.engine._job(db, p, row['id']); current_batch, current_snap = self._snapshot(db, p, row['batch_id'])
                self.engine._assert_budget_current(db, p, self.pool)
                require(db.execute('SELECT 1 FROM pool_holds WHERE pool=?', (self.pool,)).fetchone() is None,
                        'shared_app_capacity_or_unknown_exposure_hold')
                reserved_now = db.execute('SELECT held FROM reservations WHERE job_id=?', (row['id'],)).fetchone()
                require(current['revision'] == row['revision'] and current['prepared'] == row['prepared'] and
                        current['authorization'] == row['authorization'] and current['state'] == 'ambiguous' and
                        reserved_now and reserved_now[0] == current['max_cost'] and
                        current_batch['state'] == 'running' and current_batch['digest'] == batch['digest'] and current_snap == snap,
                        'wan_app_handoff_changed_during_current_check')
            return {'handoff_id': handoff_id, 'job_id': row['id'], 'revision': row['revision'],
                'approved_payload_digest': approved_payload_digest, 'current': True, 'execute': False,
                'approval_expires_at': receipt['expires_at'], 'server_checked_at': self.clock(),
                'source_binding_current': True, 'original_grant_session_current': True,
                'provider_observed_at': None, 'provider_receipt_verified': False, 'provider_refresh_performed': False,
                'price_estimate_assistant_observed_at': min(v['price_observed_at'] for v in snap['handoff']['children']),
                'planning_exposure_retained': True, 'remote_hard_cap': False, 'paid_call_performed_by_server': False}

    def status(self, p, batch_id):
        self._ready(p, 'generation.read')
        with self.engine._read() as db:
            batch, snap = self._snapshot(db, p, batch_id)
            rows = db.execute('SELECT id,local_key,revision,state,intent_id,provider_task_id,prepared FROM jobs WHERE batch_id=? ORDER BY position', (batch_id,)).fetchall()
            held = db.execute('SELECT COALESCE(SUM(held+spent),0) FROM reservations WHERE job_id IN (SELECT id FROM jobs WHERE batch_id=?)', (batch_id,)).fetchone()[0]
            jobs = []
            for row in rows:
                job = dict(row); prepared = json.loads(job.pop('prepared') or '{}')
                job['assistant_observed_at'] = max((v['assistant_observed_at'] for v in prepared.get('assistant_observations', [])), default=None)
                job['reported_identity_conflict'] = prepared.get('reported_identity_conflict', False)
                job['reported_prediction_id'] = None if job['reported_identity_conflict'] else prepared.get('reported_prediction_id')
                if job['reported_prediction_id']:
                    job['query_call'] = {'tool': POLL, 'arguments': {'id': job['reported_prediction_id']}}
                jobs.append(job)
            return {'batch_id': batch_id, 'revision': batch['revision'], 'plan_digest': batch['digest'], 'jobs': jobs,
                'planning_exposure_micros': held, 'remote_hard_cap': False, 'actual_cost_known': False,
                'server_checked_at': self.clock(), 'saved_state_updated_at': batch['updated'], 'provider_observed_at': None,
                'price_estimate_assistant_observed_at': min(v['price_observed_at'] for v in snap['handoff']['children']),
                'evidence_policy': POLICY, 'remote_input_identity_verified': False,
                'provider_refresh_performed': False, 'provider_receipt_verified': False, 'server_can_invoke_connected_app': False}
