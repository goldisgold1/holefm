from __future__ import annotations

def creative_permission(decision: dict | None) -> dict:
    """Classify whether the current OFM action permits generating for this Test ID.

    Stage transitions and metric repairs must be bound as their own test/window
    before creative is queued.  ``WAIT`` permits generation only when the
    declared content sample itself is short; waiting for age or metrics does not.
    """
    if not decision:
        return {'allowed': True, 'code': 'UNTETHERED_CREATIVE', 'reason': 'This item is not bound to an Iterative OFM test.'}
    gate = str(decision.get('gate_status') or '').upper()
    action = str(decision.get('next_action') or '').upper()
    stage = str(decision.get('stage') or '').lower()
    missing = [str(value or '').lower() for value in decision.get('missing') or []]
    if gate == 'WAIT' and action == 'FINISH_DECLARED_SAMPLE':
        count_short = any((value.startswith('reels ') or value.startswith('matched pairs ') for value in missing))
        if count_short:
            return {'allowed': True, 'code': 'FINISH_CURRENT_SAMPLE', 'ofm_action': action, 'reason': 'The declared test is missing content units; generate only the remaining fixed slots.'}
        return {'allowed': False, 'code': 'WAIT_FOR_EQUAL_AGE_READ', 'ofm_action': action, 'reason': 'The content sample is present; wait for its declared equal-age read.'}
    if action == 'PRODUCE_FRESH_ECS' and stage in {'stage_b', 'production'}:
        return {'allowed': True, 'code': 'FRESH_PRODUCTION_ECS', 'ofm_action': action, 'reason': 'The active proven recipe permits fresh Execution Concepts.'}
    if action == 'PRODUCE_FRESH_ECS' and stage in {'stage_a', 'usr_repair', 'pvr_repair'} and (str(decision.get('evidence_result') or '').upper() == 'A_PASS'):
        return {'allowed': False, 'code': 'START_PRODUCTION_FROM_A_PASS', 'ofm_action': action, 'reason': 'Stage A passed. Start a clean Production Test ID before creating fresh episodes.'}
    if gate in {'INVALID', 'UNSCORED', 'OWNER_REVIEW_REQUIRED', 'MATURING'}:
        return {'allowed': False, 'code': f'OFM_{gate}', 'ofm_action': action, 'reason': decision.get('reason') or 'The current evidence state does not permit generation.'}
    transition_actions = {'RUN_STAGE_A', 'RUN_STAGE_B', 'RUN_ACCOUNT_QUALIFICATION_V2', 'RUN_USR_REPAIR', 'RUN_PVR_REPAIR', 'CHANGE_CLUSTER_OR_EC', 'RUN_FRESH_ECS', 'RUN_NEW_STAGE_A_TEST', 'SEND_CHANGED_STORY_TO_STAGE_B'}
    if action in transition_actions:
        return {'allowed': False, 'code': 'BIND_NEXT_TEST_WINDOW', 'ofm_action': action, 'reason': 'Create and activate the required next Test ID/window before queuing its creative.'}
    return {'allowed': False, 'code': 'NON_GENERATIVE_NEXT_ACTION', 'ofm_action': action, 'reason': 'The current next action is not a generation action for this Test ID.'}
