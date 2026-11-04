"""Owned C5 originals -> single-use assistant upload and unverified estimates.

This module has no connected-app client, host-event port or provider transport.
Only the existing native scope, Vault streams and current SSO decisions supply
original/QA/consent facts. Assistant reports remain explicitly unverified.
Durability uses the existing batch idempotency and audit tables only.
"""
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
from copy import deepcopy
import base64
from decimal import Decimal, InvalidOperation
import ipaddress
import json
import math
import re
import time
from urllib.parse import urlsplit
import uuid

from generation_candidate.batch_mcp.contracts import Principal as BatchPrincipal
from production_connected_evidence_v2_candidate.native.originals import read_original
from .contract import MODEL, RUN, UPLOAD, PRICE, SCHEMA, POLICY, Hold, canonical, digest, hashed, identifier, require
from production_kling_mcp_handoff_candidate.deadline import remaining

# MCP repeats structuredContent in content.text. 48 KiB decoded fits the
# existing 190000-byte private RPC frame even with both copies and metadata.
CHUNK_BYTES = 48 * 1024
MAX_ORIGINAL = 2 * 1024 * 1024
FENCE = 'assistant_wan_input_upload_fence_v2'
CLAIM = 'assistant_wan_input_upload_claim_v2'
OBSERVE = 'assistant_wan_input_upload_observe_v2'
QUOTE = 'assistant_wan_input_price_current_v2'
QUOTE_OBSERVE = 'assistant_wan_input_price_observe_v2'
TRUST = {'evidence_policy': POLICY, 'provider_receipt_verified': False,
         'remote_input_identity_verified': False, 'server_can_invoke_connected_app': False}


def media_url(value):
    """Syntactic public-HTTPS filter only; no DNS, download or identity proof."""
    require(type(value) is str and 0 < len(value) <= 8192 and
            not any(ord(c) < 33 or 127 <= ord(c) <= 159 for c in value) and
            re.search(r'%(?:0[0-9a-f]|1[0-9a-f]|7f)',value,re.I) is None, 'bounded_app_media_url_required')
    try:
        parsed = urlsplit(value)
        require(parsed.scheme == 'https' and parsed.hostname and parsed.username is None and parsed.password is None and
                not parsed.fragment and parsed.port in (None, 443) and '\\' not in value,
                'public_https_app_media_url_required')
        host = parsed.hostname.lower()
        require(not host.endswith('.') and '%' not in host, 'canonical_public_app_media_host_required')
        try: address = ipaddress.ip_address(host)
        except ValueError:
            require(not re.fullmatch(r'(?:0[xX][0-9a-fA-F]+|[0-9]+)(?:\.(?:0[xX][0-9a-fA-F]+|[0-9]+))*', host),
                    'canonical_public_app_media_host_required')
            labels = host.split('.')
            require(2 <= len(labels) <= 127 and len(host) <= 253 and all(
                re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels) and
                not any(host == suffix or host.endswith('.'+suffix) for suffix in
                    ('localhost','local','internal','invalid','test','example','onion','home.arpa')),
                'public_https_app_media_url_required')
        else: require(address.is_global and not address.is_multicast and not address.is_reserved,
                      'public_https_app_media_url_required')
    except (ValueError, UnicodeError): raise Hold('public_https_app_media_url_required') from None
    return value


def price_body(body):
    require(type(body) is dict and set(body) == {'model_id','price','discounted_price','discount_rate','currency','estimate','disclaimer'} and
            body['model_id'] == MODEL and body['currency'] == 'USD' and body['estimate'] is True and
            type(body['disclaimer']) is str and 1 <= len(body['disclaimer']) <= 4000,
            'actual_connected_app_estimate_shape_required')
    try: values = [Decimal(str(body[k])) for k in ('price','discounted_price','discount_rate')]
    except (InvalidOperation, ValueError, TypeError): raise Hold('finite_app_estimate_required') from None
    require(all(type(body[k]) in (int,float) for k in ('price','discounted_price','discount_rate')) and
            all(v.is_finite() for v in values) and 0 <= values[1] <= values[0] <= 1_000_000 and 0 <= values[2] <= 100,
            'finite_app_estimate_required')
    micros = values[0] * 1_000_000
    require(micros > 0 and micros == micros.to_integral(), 'finite_explicit_estimate_allocation_required')
    return int(micros)


def _request(value):
    identifier(value); require(len(value) <= 96, 'bounded_input_request_id_required'); return value


def _revision(value):
    require(type(value) is str and re.fullmatch('[a-f0-9]{64}', value), 'exact_native_input_source_revision_required')


def _observed(value, now, *, age=None):
    require(type(value) in (int,float) and 0 < value <= now and math.isfinite(value) and
            (age is None or now- age <= value), 'current_assistant_observation_time_required')


class AssistantWanInputs:
    def __init__(self, bundle, native_ports, *, enabled=False, clock=time.time):
        require(type(enabled) is bool, 'explicit_assistant_wan_inputs_flag_required')
        self.bundle, self.native, self.base = bundle, native_ports, native_ports.projection
        self.engine, self.access = bundle.services.engine, bundle.services.access
        self.sources, self.enabled, self.clock = native_ports.probes.sources, enabled, clock
        self._operation=ContextVar('assistant_wan_native_operation_'+str(id(self)),default=None)
        require(native_ports.source_bundle is bundle and self.base.owned.access is self.access and
                all(callable(getattr(self.engine, name, None)) for name in ('_read','_transaction','_replay','_remember','_audit')),
                'same_existing_native_input_bundle_required')

    @contextmanager
    def operation_scope(self):
        """Coalesce the existing technical scope only within one native call.

        No SQL/auth/source-hash result is cached. The existing native scope
        validates its full current domain on exit; mutations close it inside
        their SQL transaction, before commit and the unchanged deadline.
        """
        require(self._operation.get() is None,'nested_wan_operation_scope_denied')
        held={'stack':ExitStack(),'native_scope':None,'source':None,'closed':False}
        token=self._operation.set(held)
        try:yield
        finally:
            try:held['stack'].close()
            finally:self._operation.reset(token)

    def finish_request(self,incoming):
        held=self._operation.get()
        if held is None or held['native_scope'] is None or held['closed']:return
        self._before_commit(incoming,held['source'])
        held['stack'].close()
        held['closed']=True

    def _ready(self, incoming, *, write=False):
        require(self.enabled is True, 'assistant_wan_inputs_disabled')
        self.native.check_sources(); self.sources.check(); self.base.sources.check()
        scopes = {'production.read','generation.read','generation.vault.read'}
        if write: scopes.add('generation.plan')
        p = self.access.resolve(incoming, scopes)
        require((p.tenant,p.subject,p.owner,p.role,p.task_owner_id) ==
                ('main',incoming.subject,'Vincent','owner','ceo'), 'current_owned_wan_input_principal_required')
        grant = self.access.for_principal(p)
        require(grant.active is True and grant.expires_at > self.clock() and (grant.tenant,grant.subject)==(p.tenant,p.subject) and
                grant.client_id and grant.grant_reference and grant.session_binding and
                (getattr(incoming,'client_id',None) in (None,grant.client_id)), 'original_wan_input_request_grant_required')
        binding = digest({'domain':'assistant-wan-input-original.v2','tenant':p.tenant,'subject':p.subject,
            'client':grant.client_id,'grant':grant.grant_reference,'session':grant.session_binding})
        batch = BatchPrincipal(p.tenant,p.subject,p.scopes,True,grant.actor or p.subject,grant.client_id)
        return p,batch,binding

    @contextmanager
    def _source(self, incoming, plan_id, *, write=False):
        identifier(plan_id); p,batch,binding = self._ready(incoming,write=write)
        with self.native.probes.bind(p,plan_id) as scope:
            creative = self.native.reviews.require_current(p,'accept_workflow_plan',{'native_plan_id':plan_id})
            consent = self.native.consent.current(p,{'native_plan_id':plan_id})
            proposal = creative['proposal']; transfer = consent['proposal']
            refs = [v for v in scope.originals if v['native_asset_id'] in scope.probes]
            require(proposal['details'] == scope.details and proposal['originals'] == list(scope.originals) and
                    digest(proposal) == creative['proposal_digest'] and
                    transfer['details'] == scope.details and transfer['originals'] == refs and
                    digest(transfer) == consent['proposal_digest'] and consent['expires_at'] > self.clock(),
                    'current_exact_native_c5_input_decisions_required')
            data = digest({'binding':binding,'scope_binding':scope.binding,'details':scope.details,
                           'originals':list(scope.originals),'creative_proposal_digest':creative['proposal_digest']})
            revision = digest({'native_data_revision':data,'creative_reference':creative['reference'],
                'upload_reference':consent['reference'],'upload_proposal_digest':consent['proposal_digest']})
            result = {'p':p,'batch':batch,'binding':binding,'scope':scope,'creative':creative,'consent':consent,
                      'data_revision':data,'source_revision':revision,'references':refs}
            yield result
            require(self._ready(incoming,write=write)[2] == binding, 'original_wan_input_request_binding_changed')

    def _before_commit(self, incoming, source):
        """Revoke/drift failures roll back the SQL changes, not only the reply."""
        # _source closes BEFORE the surrounding SQL transaction commits. Its
        # final live binding and genuine native full validation supply these
        # checks once; saved SSO decisions need their own current checks here.
        target={'native_plan_id':source['scope'].native_plan_id}
        require(self.native.reviews.require_current(source['p'],'accept_workflow_plan',target)==source['creative'] and
                self.native.consent.current(source['p'],target)==source['consent'], 'native_input_decisions_changed_before_commit')

    @contextmanager
    def _mutation_source(self, incoming, plan_id):
        # Initial native inspection precedes BEGIN IMMEDIATE. Close the source
        # inside the SQL transaction so its final original binding/full native
        # checks can still roll back. ExitStack pops the callback exactly once;
        # body/close errors propagate through the actual transaction rollback.
        with ExitStack() as sources:
            source=sources.enter_context(self._source(incoming,plan_id,write=True))
            with self.engine._transaction() as db:
                yield source,db
                sources.close()
                remaining()

    @staticmethod
    def _fence_key(source, original):
        return digest({'plan':source['scope'].native_plan_id,'asset':original['native_asset_id'],
                       'sha256':original['sha256'],'binding':source['binding']})

    @staticmethod
    def _row(db,p,operation,key):
        row = db.execute('SELECT response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
            (p.tenant,p.subject,operation,key)).fetchone()
        return json.loads(row[0]) if row else None

    def _find(self, db, p, claim_id):
        rows = db.execute("SELECT request_id,response FROM idempotency WHERE tenant=? AND subject=? AND operation=? AND json_extract(response,'$.upload_claim_id')=? LIMIT 2",
            (p.tenant,p.subject,FENCE,claim_id)).fetchall()
        require(len(rows)==1, 'owned_assistant_upload_claim_not_found')
        return rows[0]['request_id'],json.loads(rows[0]['response'])

    @staticmethod
    def _bound(source, record):
        require(record['request_binding']==source['binding'] and record['native_plan_id']==source['scope'].native_plan_id and
                record['native_data_revision']==source['data_revision'] and record['original'] in source['references'],
                'current_original_upload_claim_source_changed')

    @staticmethod
    def _repeat(record):
        return {'upload_claim_id':record['upload_claim_id'],'revision':record['revision'],'execute':False,
                'state':record['state'],'source_revision':record['source_revision'],
                'app_call_digest':record['app_call_digest'],**TRUST}

    def context(self, incoming, native_plan_id):
        with self._source(incoming,native_plan_id) as source, self.engine._read() as db:
            originals = []
            for original in source['references']:
                prior = self._row(db,source['batch'],FENCE,self._fence_key(source,original))
                originals.append({'original':deepcopy(original),'upload_state':prior['state'] if prior else 'not_claimed',
                    'upload_claim_id':prior['upload_claim_id'] if prior else None,
                    'revision':prior['revision'] if prior else None,
                    'upload_observation_id':prior.get('completed',{}).get('observation_id') if prior else None,
                    'upload_supported':original['bytes'] <= MAX_ORIGINAL})
            return {'native_plan_id':native_plan_id,'source_revision':source['source_revision'],
                'native_plan_snapshot_digest':source['scope'].record['native_plan_digest'],
                'details':deepcopy(source['scope'].details),'originals':originals,'chunk_bytes':CHUNK_BYTES,
                'creative_qa_reference':source['creative']['reference'],'upload_consent_reference':source['consent']['reference'],**TRUST}

    def upload_claim(self, incoming, native_plan_id, native_asset_id, expected_source_revision, request_id):
        identifier(native_asset_id); _request(request_id); _revision(expected_source_revision)
        with self._mutation_source(incoming,native_plan_id) as (source,db):
            matches = [v for v in source['references'] if v['native_asset_id']==native_asset_id]
            require(len(matches)==1, 'owned_compiled_c5_input_required'); original = matches[0]
            key = self._fence_key(source,original); p = source['batch']
            payload = {'plan':native_plan_id,'asset':native_asset_id,'expected_source_revision':expected_source_revision,
                       'request_binding':source['binding']}
            prior = self.engine._replay(db,p,CLAIM,request_id,payload)
            if prior:
                _,record = self._find(db,p,prior['upload_claim_id']); self._bound(source,record)
                return self._repeat(record)
            require(source['source_revision']==expected_source_revision,'stale_native_input_source_revision')
            raw = read_original(self.native.originals,source['p'],original,max_bytes=MAX_ORIGINAL)
            suffix = {'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','video/mp4':'.mp4','video/quicktime':'.mov'}.get(original['mime'])
            require(suffix is not None, 'connected_app_input_mime_required')
            # The filename is native-generated, not an arbitrary path/URL.
            filename = 'input_'+digest(original)[:40]+suffix
            args = {'base64':base64.b64encode(raw).decode('ascii'),'content_type':original['mime'],'filename':filename}
            call_digest = digest({'tool':UPLOAD,'arguments':args})
            record = self._row(db,p,FENCE,key)
            if record is not None:
                self._bound(source,record)
                self.engine._remember(db,p,CLAIM,request_id,payload,{'upload_claim_id':record['upload_claim_id']})
                self._before_commit(incoming,source)
                return self._repeat(record)
            record = {'upload_claim_id':'upload_'+uuid.uuid4().hex,'revision':1,'state':'claimed_unknown',
                'native_plan_id':native_plan_id,'source_revision':source['source_revision'],
                'native_data_revision':source['data_revision'],'request_binding':source['binding'],
                'original':deepcopy(original),'app_call_digest':call_digest,
                'arguments':{'content_type':original['mime'],'filename':filename},'claimed_at':self.clock(),
                'upload_consent_reference':source['consent']['reference'],'consent_expires_at':source['consent']['expires_at'],
                'observations':[],'completed':{},'conflict_hold':False}
            self.engine._remember(db,p,FENCE,key,{'fence':key},record)
            self.engine._remember(db,p,CLAIM,request_id,payload,{'upload_claim_id':record['upload_claim_id']})
            self.engine._audit(db,p,'assistant_wan_input_upload_claimed',detail={'upload_claim_id':record['upload_claim_id'],
                'original_sha256':original['sha256'],'app_call_digest':call_digest,'provider_receipt_verified':False})
            self._before_commit(incoming,source)
            return {**self._repeat(record),'execute':True,'app_tool':UPLOAD,'arguments':deepcopy(record['arguments']),
                    'original':deepcopy(original),'chunk_bytes':CHUNK_BYTES}

    def original_chunk(self, incoming, upload_claim_id, offset):
        identifier(upload_claim_id)
        require(type(offset) is int and offset>=0 and offset % CHUNK_BYTES==0,'fixed_original_chunk_offset_required')
        _,p,binding = self._ready(incoming)
        with self.engine._read() as db: _,record = self._find(db,p,upload_claim_id)
        require(record['request_binding']==binding,'original_wan_input_request_binding_changed')
        with self._source(incoming,record['native_plan_id']) as source:
            self._bound(source,record)
            require(record['source_revision']==source['source_revision'] and record['consent_expires_at']>self.clock() and
                    not record['conflict_hold'] and record['state']=='claimed_unknown', 'current_claimed_upload_transfer_required')
            raw = read_original(self.native.originals,source['p'],record['original'],max_bytes=MAX_ORIGINAL)
            require(offset<len(raw),'original_chunk_offset_out_of_range')
            chunk = raw[offset:offset+CHUNK_BYTES]; end = offset+len(chunk)
            return {'upload_claim_id':upload_claim_id,'revision':record['revision'],'source_revision':source['source_revision'],
                'original':deepcopy(record['original']),'offset':offset,'next_offset':end,'eof':end==len(raw),
                'base64':base64.b64encode(chunk).decode('ascii'),'chunk_sha256':hashed(chunk),
                'app_call_digest':record['app_call_digest'],**TRUST}

    def upload_observation(self, incoming, upload_claim_id, expected_revision, request_id, observation):
        identifier(upload_claim_id); _request(request_id)
        require(type(expected_revision) is int and expected_revision>=1,'current_upload_observation_revision_required')
        require(type(observation) is dict and {'status','assistant_observed_at'} <= set(observation) <=
                {'status','assistant_observed_at','url','host_tool_call_id'} and
                observation['status'] in {'completed','failed','unknown'},'closed_assistant_upload_observation_required')
        _observed(observation['assistant_observed_at'],self.clock())
        if 'host_tool_call_id' in observation:identifier(observation['host_tool_call_id'])
        if observation['status']=='completed':media_url(observation.get('url'))
        else:require('url' not in observation,'completed_upload_url_only')
        _,p,binding = self._ready(incoming,write=True)
        payload = {'upload_claim_id':upload_claim_id,'expected_revision':expected_revision,
                   'observation':observation,'request_binding':binding}
        with self.engine._read() as db:_,record = self._find(db,p,upload_claim_id)
        require(record['request_binding']==binding,'original_wan_input_request_binding_changed')
        with self._mutation_source(incoming,record['native_plan_id']) as (source,db):
            old = self.engine._replay(db,p,OBSERVE,request_id,payload)
            if old:return old
            key,record = self._find(db,p,upload_claim_id);self._bound(source,record)
            require(record['revision']==expected_revision,'stale_upload_observation_revision')
            require(len(record['observations'])<16,'bounded_upload_observation_history_required')
            require(observation['assistant_observed_at']>=record['claimed_at'],'upload_observation_precedes_claim')
            require(observation['assistant_observed_at']<=record['consent_expires_at'],
                    'upload_effect_outside_original_consent_window')
            saved = {'observation_id':'aobs_'+uuid.uuid4().hex,'server_recorded_at':self.clock(),
                     **deepcopy(observation),'provider_receipt_verified':False}
            completed = record['completed']
            # A changed known URL or call ID is retained as a conflict, never
            # accepted as another upload or a new executable capability.
            known_ids = {v['host_tool_call_id'] for v in record['observations'] if v.get('host_tool_call_id')}
            conflict = bool((completed and observation['status']=='completed' and completed['url']!=observation['url']) or
                            (known_ids and observation.get('host_tool_call_id') and observation['host_tool_call_id'] not in known_ids) or
                            (completed and observation['status']=='failed'))
            record['conflict_hold'] = record['conflict_hold'] or conflict
            record['observations'].append(saved);record['revision']+=1
            if observation['status']=='completed' and not completed and not record['conflict_hold']:
                # A permission deadline is distinct from the documented upload
                # lifetime. Later consent may permit reuse, never extend this
                # first unverified URL observation's lifetime.
                record['completed']={**saved,'expires_at':saved['assistant_observed_at']+7*86400}
            record['state'] = ('conflict_hold' if record['conflict_hold'] else 'completed_observed' if record['completed'] else
                               'failed_held' if observation['status']=='failed' else 'claimed_unknown')
            db.execute('UPDATE idempotency SET response=? WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                (canonical(record),p.tenant,p.subject,FENCE,key))
            response = {**self._repeat(record),'observation_id':saved['observation_id'],
                'assistant_observed_at':saved['assistant_observed_at'],'server_recorded_at':saved['server_recorded_at']}
            self.engine._audit(db,p,'assistant_wan_input_upload_observed',detail={'upload_claim_id':upload_claim_id,
                'observation_id':saved['observation_id'],'state':record['state'],'provider_receipt_verified':False})
            response=self.engine._remember(db,p,OBSERVE,request_id,payload,response)
            self._before_commit(incoming,source)
            return response

    def _compiled(self, source, db):
        parents,children = [],[]; scope=source['scope'];p=source['batch']
        native = self.base.resolve(source['p'],frozenset({'production.read','generation.read'}))
        for parent in scope.details['parents']:
            card = self.base.contexts.sources.card(native,parent['ec_id']);work=card['workspace'];keys=[]
            for child in parent['children']:
                refs=[];urls=[]
                for item in child['ordered_inputs']:
                    original=item['original'];row=self._row(db,p,FENCE,self._fence_key(source,original))
                    require(row is not None,'completed_assistant_upload_observation_missing');self._bound(source,row)
                    completed=row['completed']
                    require(not row['conflict_hold'] and row['state']=='completed_observed' and completed and
                            self.clock()<completed['expires_at'],'current_unconflicted_assistant_upload_observation_required')
                    urls.append(media_url(completed['url']))
                    refs.append({'role':item['role'],'original':deepcopy(original),'qa_reference':source['creative']['reference'],
                        'probe':deepcopy(item['probe']),'upload_observation_id':completed['observation_id'],
                        'upload_expires_at':completed['expires_at']})
                require([v['role'] for v in refs]==['face_identity','body_proportions','accepted_appearance','source_motion'],
                        'exact_native_ordered_reference_roles_required')
                model_input={'prompt':child['prompt'],'reference_images':urls[:3],'reference_videos':urls[3:],
                    'duration':child['output_seconds'],**child['settings']}
                require(set(model_input)=={'prompt','reference_images','reference_videos','duration','resolution','aspect_ratio',
                    'generate_audio','enable_prompt_expansion'} and type(model_input['duration']) is int and
                    2<=model_input['duration']<=30 and model_input['resolution']=='720p' and model_input['aspect_ratio']=='9:16' and
                    model_input['generate_audio'] is True and model_input['enable_prompt_expansion'] is False,
                    'exact_native_app_input_settings_required')
                key=parent['queue_id']+':'+child['child_id']
                children.append({'key':key,'queue_id':parent['queue_id'],'ec_id':parent['ec_id'],'child_id':child['child_id'],
                    'native_child_fingerprint':child['request_fingerprint'],'source_start_seconds':child['source_start_seconds'],
                    'source_end_seconds':child['source_end_seconds'],'input_seconds':child['input_seconds'],
                    'output_seconds':child['output_seconds'],'input_digest':digest(model_input),'model_input':model_input,
                    'originals':refs,'required_qa':list(self.sources.checks()),
                    'depends_on':keys[-1:] if parent['dependency']['mode']=='a_then_b' else []})
                keys.append(key)
            parents.append({k:deepcopy(parent[k]) for k in ('ec_id','queue_id','queue_revision','binding_reference',
                'native_child_plan_digest','dependency','single_master_seconds')})
            parents[-1].update(creative_digest=work['creative_digest'],creative_revision=work['creative_revision'],
                episode_digest=digest(card['episode_card']),child_keys=keys,reel_variant_ids=[v['id'] for v in card['variants']],
                master_qa=sorted(set(self.sources.checks())|set(self.sources.limits()['STITCH_CHECKS'])))
        require(1<=len(parents)<=3 and 1<=len(children)<=5,'bounded_owned_c5_assistant_children_required')
        return parents,children

    @staticmethod
    def _quote_key(source, child):
        return digest({'plan':source['scope'].native_plan_id,'child':child['key'],'input_digest':child['input_digest'],
                       'binding':source['binding'],'native_data_revision':source['data_revision']})

    def price_prepare(self, incoming, native_plan_id):
        with self._source(incoming,native_plan_id) as source, self.engine._read() as db:
            _,children=self._compiled(source,db)
            result=[]
            for child in children:
                call={'tool':PRICE,'arguments':{'model':MODEL,'input':deepcopy(child['model_input'])}}
                result.append({'child_id':child['key'],'native_child_id':child['child_id'],
                    'app_call':call,'app_call_digest':digest(call),'input_digest':child['input_digest']})
            return {'native_plan_id':native_plan_id,'source_revision':source['source_revision'],'children':result,
                    'remote_hard_cap':False,'pricing_notice':'estimate_not_guaranteed_final_charge',**TRUST}

    def price_observation(self, incoming, native_plan_id, child_id, expected_source_revision, app_call_digest, request_id, observation):
        identifier(child_id);_request(request_id);_revision(expected_source_revision);_revision(app_call_digest)
        require(type(observation) is dict and {'assistant_observed_at','result'}<=set(observation)<=
                {'assistant_observed_at','result','host_tool_call_id'},'closed_assistant_price_observation_required')
        _observed(observation['assistant_observed_at'],self.clock(),age=300)
        if 'host_tool_call_id' in observation:identifier(observation['host_tool_call_id'])
        amount=price_body(observation['result'])
        with self._mutation_source(incoming,native_plan_id) as (source,db):
            p=source['batch'];payload={'plan':native_plan_id,'child_id':child_id,'expected_source_revision':expected_source_revision,
                'app_call_digest':app_call_digest,'observation':observation,'request_binding':source['binding']}
            old=self.engine._replay(db,p,QUOTE_OBSERVE,request_id,payload)
            if old:return old
            require(source['source_revision']==expected_source_revision,'stale_native_input_source_revision')
            _,children=self._compiled(source,db);matches=[v for v in children if v['key']==child_id]
            require(len(matches)==1,'exact_owned_c5_child_required');child=matches[0]
            expected=digest({'tool':PRICE,'arguments':{'model':MODEL,'input':child['model_input']}})
            require(app_call_digest==expected,'exact_native_app_price_call_digest_required')
            key=self._quote_key(source,child);previous=self._row(db,p,QUOTE,key)
            require(previous is None or observation['assistant_observed_at']>=previous['assistant_observed_at'],
                    'assistant_price_observation_time_regression')
            saved={'observation_id':'aobs_'+uuid.uuid4().hex,'server_recorded_at':self.clock(),
                'native_plan_id':native_plan_id,'child_id':child_id,'source_revision':source['source_revision'],
                'request_binding':source['binding'],'app_call_digest':expected,'estimate_micros':amount,
                **deepcopy(observation),**TRUST}
            if previous:
                db.execute('UPDATE idempotency SET response=? WHERE tenant=? AND subject=? AND operation=? AND request_id=?',
                    (canonical(saved),p.tenant,p.subject,QUOTE,key))
            else:self.engine._remember(db,p,QUOTE,key,{'quote':key},saved)
            self.engine._audit(db,p,'assistant_wan_input_price_observed',detail={'observation_id':saved['observation_id'],
                'child_id':child_id,'app_call_digest':expected,'estimate_micros':amount,'provider_receipt_verified':False})
            response=self.engine._remember(db,p,QUOTE_OBSERVE,request_id,payload,deepcopy(saved))
            self._before_commit(incoming,source)
            return response

    def current(self, incoming, native_plan_id):
        held=self._operation.get()
        if held is not None:
            require(not held['closed'],'closed_wan_operation_scope')
            if held['native_scope'] is None:
                native,_,_=self._ready(incoming)
                held['native_scope']=held['stack'].enter_context(self.native.probes.bind(native,native_plan_id))
            require(held['native_scope'].native_plan_id==native_plan_id,'one_native_c5_plan_per_request_required')
        with self._source(incoming,native_plan_id) as source, self.engine._read() as db:
            parents,children=self._compiled(source,db)
            for child in children:
                quote=self._row(db,source['batch'],QUOTE,self._quote_key(source,child))
                require(quote is not None,'current_exact_assistant_price_observation_missing')
                require(quote['request_binding']==source['binding'] and quote['app_call_digest']==digest(
                    {'tool':PRICE,'arguments':{'model':MODEL,'input':child['model_input']}}),'exact_native_app_price_call_digest_required')
                _observed(quote['assistant_observed_at'],self.clock(),age=300)
                child.update(estimate_micros=quote['estimate_micros'],price_observation_id=quote['observation_id'],
                             price_observed_at=quote['assistant_observed_at'])
            scope=source['scope']
            if held is not None:held['source']=source
            return {'schema':SCHEMA,'native_plan_id':native_plan_id,'native_plan_snapshot_digest':scope.record['native_plan_digest'],
                'owner':{'tenant':source['p'].tenant,'subject':source['p'].subject,'native_owner_id':'ceo'},
                'task':deepcopy(scope.record['task']),'source_revision':source['source_revision'],
                'source_manifest_digest':self.sources.digest,'app_contract_digest':self.sources.pins['connected_app_contracts_sha256'],
                'model':MODEL,'tool':RUN,'parents':parents,'children':children,
                'estimated_total_micros':sum(v['estimate_micros'] for v in children),'remote_hard_cap':False,
                'pricing_notice':'estimate_not_guaranteed_final_charge',**TRUST}
