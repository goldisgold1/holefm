"""Owned source/QA/originals -> exact connected-app input; no app invocation."""
import copy
from decimal import Decimal, InvalidOperation
import hashlib
import math
import time
from urllib.parse import urlsplit

from .contracts import AppEvidencePort, MODEL, RUN, UPLOAD, PRICE, SCHEMA, exact, require, digest, hashed


def micros(value):
    require(type(value) in (int, float, str), 'finite_explicit_usd_required')
    try: number = Decimal(str(value))
    except (InvalidOperation, ValueError): require(False, 'finite_explicit_usd_required')
    require(number.is_finite() and 0 < number <= 1_000_000 and number * 1_000_000 == (number * 1_000_000).to_integral(),
            'finite_explicit_usd_required')
    return int(number * 1_000_000)


class OwnedOriginalInputs:
    def __init__(self, originals, probes, input_qa, app_evidence, *, clock=time.time):
        self.originals, self.probes, self.qa, self.app, self.clock = originals, probes, input_qa, app_evidence, clock

    def read(self, p, owned, native, role):
        selected = [v for v in owned['assets'] if v['location'] == native['path'] and v['sha256'] == native['sha256'].lower()]
        require(len(selected) == 1, 'wan_input_not_owned_by_native_parent'); bound = selected[0]
        require(self.originals is not None, 'current_native_original_reader_missing')
        handle = self.originals.open_original(p, bound['native_asset_id'])
        try:
            receipt = handle.receipt
            require(receipt.get('schema') == 'native-vault-original.v1' and receipt.get('ownership_verified') is True and
                    receipt.get('original_bytes_verified') is True and (receipt.get('tenant'), receipt.get('subject')) == (p.tenant, p.subject),
                    'current_owned_original_required')
            fields = ('native_asset_id', 'sha256', 'bytes', 'mime', 'kind', 'metadata_revision')
            original = {key: receipt[key] for key in fields}
            require(all(original[k] == bound[k] for k in fields) and
                    type(original['bytes']) is int and 0 < original['bytes'] <= 100_000_000, 'native_input_original_changed')
            total = 0; checksum = hashlib.sha256()
            for block in handle.chunks():
                require(isinstance(block, bytes) and 0 < len(block) <= 1024 * 1024, 'bounded_original_input_chunk_required')
                total += len(block); require(total <= original['bytes'], 'original_input_size_changed'); checksum.update(block)
            require(total == original['bytes'] and checksum.hexdigest() == original['sha256'], 'original_input_bytes_changed')
        finally: handle.close()
        require(self.qa is not None, 'current_native_input_qa_reader_missing')
        qa = self.qa.current(p, original)
        require(isinstance(qa, dict) and qa.get('sha256') == original['sha256'] and qa.get('metadata_revision') == original['metadata_revision'] and
                qa.get('decision') == 'ACCEPT_INPUT' and qa.get('reference') and qa.get('evidence'), 'current_native_input_acceptance_required')
        require(self.probes is not None, 'current_hash_bound_motion_probe_missing')
        probe = self.probes.current(p, original)
        require(isinstance(probe, dict) and probe.get('sha256', '').lower() == original['sha256'] and probe.get('probe_reference'),
                'current_hash_bound_motion_probe_missing')
        if role == 'source_motion':
            require(original['kind'] == 'video' and original['mime'] in {'video/mp4', 'video/quicktime'} and
                    {'duration', 'width', 'height', 'fps', 'audio_streams', 'bytes'} <= set(probe) and probe['bytes'] == original['bytes'],
                    'muted_motion_original_probe_missing')
        else:
            require(original['kind'] == 'image' and original['mime'].startswith('image/'), 'explicit_owned_image_reference_required')
        require(isinstance(self.app, AppEvidencePort), 'actual_app_upload_evidence_reader_missing')
        upload = self.app.upload(p, original)
        require(isinstance(upload, dict) and upload.get('tool') == UPLOAD and upload.get('event_id') and
                upload.get('original') == original and isinstance(upload.get('tool_arguments_sha256'), str) and
                len(upload['tool_arguments_sha256']) == 64 and all(v in '0123456789abcdef' for v in upload['tool_arguments_sha256']) and
                type(upload.get('observed_at')) in (int, float) and upload['observed_at'] <= self.clock() and
                type(upload.get('expires_at')) in (int, float) and self.clock() < upload['expires_at'] <= upload['observed_at'] + 7*86400,
                'actual_original_app_upload_evidence_required')
        # The captured tool accepts at most 2 MiB. Larger inputs require the
        # connector's web-upload evidence adapter, which is not invented here.
        require(original['bytes'] <= 2*1024*1024, 'connected_app_web_upload_evidence_required')
        parsed = urlsplit(upload.get('url', ''))
        require(parsed.scheme == 'https' and parsed.hostname and parsed.username is None and parsed.password is None and
                not parsed.fragment and parsed.port in (None, 443), 'verified_app_input_url_required')
        return {'role': role, 'original': original, 'qa_reference': qa['reference'], 'probe': probe,
                'upload_event_id': upload['event_id'], 'upload_expires_at': upload['expires_at'], 'url': upload['url']}


class OwnedC5AppPlanner:
    def __init__(self, base_projection, sources, child_plans, inputs, app_evidence, *, enabled=False, clock=time.time):
        self.base, self.sources, self.plans, self.inputs, self.app = base_projection, sources, child_plans, inputs, app_evidence
        self.enabled, self.clock = enabled, clock

    def current(self, incoming, native_plan_id):
        require(self.enabled is True, 'wan_connected_app_handoff_disabled')
        base = self.base
        with base.admission():
            self.sources.check(); base.sources.check()
            p = base.resolve(incoming, frozenset({'production.read', 'generation.read'}))
            require((p.tenant, p.subject, p.owner, p.role, p.task_owner_id) ==
                    ('main', incoming.subject, 'Vincent', 'owner', 'ceo'), 'current_owned_generate_principal_required')
            record = base.owned.current_owned(incoming, native_plan_id)
            require(record['schema'] == 'native-owned-production-plan.v1' and record['owner'] ==
                    {'tenant': p.tenant, 'subject': p.subject, 'native_owner_id': 'ceo'} and
                    record['native_plan']['id'] == native_plan_id and record['native_plan_digest'] == digest(record['native_plan']) and
                    record['native_plan']['digest'] == digest(record['native_plan']['jobs']), 'current_owned_native_plan_required')
            task = record['task']
            context = base.contexts.task_context(p, {'origin': 'marketing', 'task_id': task['task_id']})
            require(context['task_revision'] == task['task_revision'] and context['canonical_origin']['canonical_task_key'] == task['canonical_task_key'] and
                    not [v for v in context.get('blockers', []) if v['code'] not in {'native_plan_binding_missing', 'native_production_link_missing'}],
                    'current_native_task_context_required')
            ids = context['linked_records']['ids']; state = base.contexts.sources
            require(ids.get('profile_id') and ids.get('test_id'), 'current_native_account_test_binding_required')
            test = state.test(p, ids['test_id']); decision = test['evaluation']
            require(test['test']['profile_id'] == ids['profile_id'], 'native_account_test_changed')
            permission = base.sources.get('core/business_state.py', 'creative_permission')(decision)
            require(permission.get('allowed') is True, 'native_stage_blocks_asset_generation')
            require(decision.get('stage') in {'account_qualification', 'stage_a', 'stage_b', 'stage_c1', 'stage_c2', 'usr_repair', 'pvr_repair', 'production'},
                    'native_ofm_stage_unresolved')
            queue = {v['queue_id']: v for v in record['queue_items']}
            linked = set(ids.get('ec_ids') or [ids.get('ec_id')]); parents, children, seen = [], [], set(); creative_mode = None
            for saved in record['native_plan']['jobs']:
                owned = queue.get(saved['id']); require(owned is not None, 'owned_native_queue_binding_missing')
                item = owned['item']; ec = item['execution_concept_id']
                require(ec in linked and ec not in seen, 'one_owned_parent_per_ec_required'); seen.add(ec)
                card = state.card(p, ec); work = card.get('workspace') or {}; creative = state.creative_digest(card)
                require(card.get('status') == 'approved' and not work.get('archived_at') and not work.get('deleted_at') and
                        creative == work.get('creative_digest') == owned['ec'].get('creative_digest') and
                        work.get('creative_revision') == owned['ec'].get('creative_revision') and card.get('episode_card'), 'current_approved_native_ec_required')
                require(any(a.get('test_id') == ids['test_id'] and a.get('profile_id') == ids['profile_id'] and
                            a.get('creative_digest') == creative and a.get('creative_revision') == work['creative_revision']
                            for a in work.get('test_assignments', [])), 'current_native_ec_test_assignment_required')
                route = state.route(item)
                require(route == saved.get('production_route') and (route.get('engine'), route.get('method')) == ('wan3', 'wan_reference_video') and
                        item.get('engine_policy') == 'locked' and not any(route.get(k) for k in ('warnings', 'missing_inputs', 'route_audit')), 'locked_native_c5_wan_route_required')
                require(saved.get('intent') == item.get('intent') and saved.get('intent') in {'direct_copy', 'reference_led', 'remix', 'matched_retest', 'original_creative'},
                        'native_creative_intent_changed')
                require(creative_mode is None or creative_mode == saved['intent'], 'one_native_creative_mode_per_plan_required'); creative_mode = saved['intent']
                require(decision.get('stage') not in {'account_qualification', 'stage_a'} or saved['intent'] == 'direct_copy', 'early_stage_direct_copy_required')
                iterative = saved.get('iterative_context') or {}
                require((iterative.get('test_id'), iterative.get('stage'), iterative.get('execution_concept_id'), iterative.get('ofm_action')) ==
                        (ids['test_id'], decision.get('stage'), ec, decision.get('next_action')), 'saved_native_ofm_context_changed')
                plan, binding_reference = self.plans.current(p, record, owned)
                plan = self.sources.validate_saved(plan, lambda row: self.plans.verify_asset(p, owned, row))
                require(plan['ec_id'] == ec and binding_reference, 'current_owned_c5_child_plan_required')
                variants = [v['id'] for v in card.get('variants', [])]
                require(len(variants) == len(set(variants)) == 3 and item.get('reel_variant_id') in variants, 'native_three_offline_variants_required')
                keys = []
                for segment in plan['segments']:
                    req = segment['request']; key = saved['id'] + ':' + segment['id']; refs = []
                    require(req['model'] == 'wan/3-0-video' and req['method'] == 'multimodal_reference' and len(req['reference_images']) == 3 and
                            req['settings'] == {'resolution': '720P', 'aspect_ratio': '9:16', 'duration': req['settings']['duration'],
                                                'audio': True, 'nsfw_checker': False}, 'native_c5_reference_plan_changed')
                    require([v.get('role') for v in req['reference_images']] == ['Image 1 face identity', 'Image 2 body proportions',
                            'Image 3 accepted replacement appearance and room'] and req['reference_video'].get('role') == 'Video 1 source motion only',
                            'native_c5_explicit_image_role_order_changed')
                    for role, row in zip(('face_identity', 'body_proportions', 'accepted_appearance', 'source_motion'),
                                         req['reference_images'] + [req['reference_video']]): refs.append(self.inputs.read(p, owned, row, role))
                    motion = refs[-1]['probe']
                    errors = self.sources.limits()['validate_prepared_clip'](motion, segment={
                        'input_seconds': req['reference_video']['duration_seconds'], 'output_seconds': req['settings']['duration'],
                        'clip_sha256': req['reference_video']['sha256']})
                    require(not errors, 'native_muted_motion_timing_or_caps_failed')
                    model_input = {'prompt': req['prompt'], 'reference_images': [v['url'] for v in refs[:3]],
                        'reference_videos': [refs[-1]['url']], 'duration': req['settings']['duration'], 'resolution': '720p', 'aspect_ratio': '9:16',
                        'generate_audio': True, 'enable_prompt_expansion': False}
                    self.validate_app_input(model_input)
                    require(isinstance(self.app, AppEvidencePort), 'actual_app_price_evidence_reader_missing')
                    estimate = self.app.estimate(p, MODEL, model_input)
                    require(isinstance(estimate, dict) and estimate.get('tool') == PRICE and estimate.get('event_id') and
                            estimate.get('model') == MODEL and estimate.get('input_digest') == digest(model_input) and
                            type(estimate.get('observed_at')) in (int, float) and self.clock() - 300 <= estimate['observed_at'] <= self.clock(),
                            'current_exact_app_price_estimate_required')
                    amount = micros(estimate['estimate_usd'])
                    children.append({'key': key, 'queue_id': saved['id'], 'ec_id': ec, 'child_id': segment['id'],
                        'native_child_fingerprint': segment['request_fingerprint'].lower(), 'source_start_seconds': segment['source_start_seconds'],
                        'source_end_seconds': segment['source_end_seconds'], 'input_seconds': str(motion['duration']), 'output_seconds': req['settings']['duration'],
                        'input_digest': digest(model_input), 'model_input': model_input, 'originals': [{k: v[k] for k in
                            ('role', 'original', 'qa_reference', 'probe', 'upload_event_id', 'upload_expires_at')} for v in refs],
                        'estimate_micros': amount, 'price_event_id': estimate['event_id'], 'price_observed_at': estimate['observed_at'],
                        'required_qa': list(self.sources.checks()), 'depends_on': keys[-1:] if plan['segment_dependency']['mode'] == 'a_then_b' else []})
                    keys.append(key)
                parents.append({'ec_id': ec, 'queue_id': saved['id'], 'queue_revision': digest(item), 'creative_digest': creative,
                    'creative_revision': work['creative_revision'], 'episode_digest': digest(card['episode_card']), 'native_child_plan_digest': plan['digest'].lower(),
                    'binding_reference': binding_reference, 'dependency': copy.deepcopy(plan['segment_dependency']), 'child_keys': keys,
                    'single_master_seconds': plan['single_master']['output_seconds'], 'reel_variant_ids': variants,
                    'master_qa': sorted(set(self.sources.checks()) | set(self.sources.limits()['STITCH_CHECKS']))})
            require(1 <= len(parents) <= 3 and 1 <= len(children) <= 5, 'native_c5_handoff_size_bound')
            require(base.owned.current_owned(incoming, native_plan_id) == record, 'native_authority_changed_during_planning')
            return {'schema': SCHEMA, 'native_plan_id': native_plan_id, 'native_plan_snapshot_digest': record['native_plan_digest'],
                'owner': {'tenant': p.tenant, 'subject': p.subject, 'native_owner_id': 'ceo'}, 'task': copy.deepcopy(task),
                'source_manifest_digest': self.sources.digest, 'app_contract_digest': self.sources.pins['connected_app_contracts_sha256'],
                'model': MODEL, 'tool': RUN, 'parents': parents, 'children': children,
                'estimated_total_micros': sum(v['estimate_micros'] for v in children), 'remote_hard_cap': False,
                'pricing_notice': 'estimate_not_guaranteed_final_charge', 'server_can_invoke_connected_app': False}

    def validate_app_input(self, value):
        exact(value, {'prompt', 'reference_images', 'reference_videos', 'duration', 'resolution', 'aspect_ratio', 'generate_audio', 'enable_prompt_expansion'})
        model = next(v for v in self.sources.app_contract()['wan']['model_schemas'] if v['model'] == MODEL)
        require(model['read_succeeded'] is True, 'authenticated_wan_app_schema_missing'); props = model['schema']['properties']
        require(isinstance(value['prompt'], str) and value['prompt'].strip() == value['prompt'] and
                value['prompt'].startswith('Generate single shot. Edit Video 1:') and '[' not in value['prompt'] and len(value['prompt']) <= 32000,
                'exact_native_wan_prompt_required')
        require(type(value['duration']) is int and props['duration']['minimum'] <= value['duration'] <= props['duration']['maximum'] and
                value['resolution'] == '720p' and value['aspect_ratio'] == '9:16' and value['generate_audio'] is True and value['enable_prompt_expansion'] is False,
                'exact_wan_app_settings_required')
        require(isinstance(value['reference_images'], list) and isinstance(value['reference_videos'], list) and
                len(value['reference_images']) == 3 <= props['reference_images']['maxItems'] and
                len(value['reference_videos']) == 1 <= props['reference_videos']['maxItems'] and
                all(isinstance(v, str) and v.startswith('https://') for v in value['reference_images'] + value['reference_videos']),
                'ordered_wan_app_references_required')
