"""Conquer/HUD projection contracts. Sources are synthetic; providers are never called."""
import copy
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'core'))
import operating_state as OS
import business_view as BV


class ConquerProgress(unittest.TestCase):
    def build(self, phase='in_progress', passed=False):
        row = dict(id='a-test', profile_id='acct-a', handle='@synthetic', stage='stage_a', phase=phase,
                   gate_status='PASS' if passed else 'WAIT', evidence_result='A_PASS' if passed else '',
                   next_action='FINISH_DECLARED_SAMPLE', next_action_label='Finish sample', read=None,
                   phase_reason='Synthetic failure' if phase == 'failed' else None, posts=[])
        source = {'control': {'accounts': [{'id': 'acct-a', 'label': '@synthetic'}], 'business_state': {
            'active_icp': {'id': 'ICP-01'}, 'active_position': {'id': 'POS-01'}, 'active_brand_core': {'id': 'BC-01'}}},
            'camps': {'campaigns': [{'id': 'a-test'}]}, 'ws': {}}
        with patch.object(OS, '_qualified_needed', return_value=3), \
             patch.object(OS, '_sources', return_value=source), patch.object(OS, '_test_row', return_value=row), \
             patch.object(OS, '_tasks', return_value=[]), patch.object(OS, '_goal_tasks', return_value=[]), \
             patch.object(OS, '_testing_map', return_value=[]), patch.object(OS, 'parent_review', return_value={}), \
             patch.dict(sys.modules, {'polaris': types.SimpleNamespace(cached=lambda *_: None), 'team': types.SimpleNamespace(assign=lambda rows: rows)}):
            return OS.build(include_work_plan=False)

    def test_running_stage_a_is_visible_without_counting_a_pass(self):
        state = self.build()
        stage_a = next(step for step in state['journey'] if step['n'] == '4')
        self.assertEqual({'done': 0, 'of': 3, 'needed': None, 'in_progress': 1, 'preparing': 0, 'label': 'passed'}, stage_a['progress'])
        self.assertEqual('stage_a', state['account_progress'][0]['column'])

    def test_planned_and_failed_tests_do_not_show_as_running(self):
        for phase in ('planned', 'failed'):
            with self.subTest(phase=phase):
                state = self.build(phase=phase)
                self.assertEqual(0, next(step for step in state['journey'] if step['n'] == '4')['progress']['in_progress'])
                self.assertEqual(1 if phase == 'planned' else 0, next(step for step in state['journey'] if step['n'] == '4')['progress']['preparing'])

    def test_pass_moves_account_to_production_and_removes_running_badge(self):
        state = self.build(passed=True)
        self.assertEqual('production', state['account_progress'][0]['column'])
        self.assertEqual(1, next(step for step in state['journey'] if step['n'] == '4')['progress']['done'])
        self.assertEqual(0, next(step for step in state['journey'] if step['n'] == '4')['progress']['in_progress'])
        self.assertEqual('PASS', state['tests'][0]['gate_status'])


class SelfBusinessProjection(unittest.TestCase):
    def test_all_dates_and_source_requirements_reach_self_without_ai_work_or_private_fields(self):
        rows = [dict(id='future', title='Future work', owner='you', scheduled_date='2026-11-04', status='planned',
                     done_checks=[{'text': 'Review source evidence', 'done': False}], source_eligible=True),
                dict(id='closed', title='Done work', owner='you', status='done', scheduled_date='2026-09-01'),
                dict(id='ai-only', owner='codex')]
        state = {'tasks': [], 'account_progress': [{'id': 'acct', 'handle': '@synthetic', 'column': 'stage_a', 'private_capture': 'must not leak'}],
                 'tests': [{'id': 'test', 'stage': 'stage_a', 'phase': 'in_progress', 'secret': 'must not leak'},
                           {'id': 'passed', 'stage': 'account_qualification', 'phase': 'in_progress', 'gate_status': 'PASS'},
                           {'id': 'passed-a', 'stage': 'stage_a', 'phase': 'in_progress', 'gate_status': 'PASS'},
                           {'id': 'preparing', 'stage': 'stage_a', 'phase': 'planned', 'gate_status': 'INVALID'}]}
        planning = types.SimpleNamespace(view=lambda **kw: {'revision': 'a'*64, 'week_start': '2026-10-12', 'all_tasks': copy.deepcopy(rows)} if kw.get('include_all') else {})
        with patch.object(OS, 'build', return_value=state), patch.dict(sys.modules, {
            'goals': types.SimpleNamespace(cached_view=lambda: {'week': {}, 'month': {}}),
            'team': types.SimpleNamespace(view=lambda: {}), 'work_planning': planning,
            'polaris': types.SimpleNamespace(cached=lambda *_: None), 'business_revenue': types.SimpleNamespace(cached=lambda: None),
            'team_hours': types.SimpleNamespace(view=lambda: {})}):
            result = BV.build()
        self.assertEqual(['future', 'closed'], [task['id'] for task in result['plan']['tasks']])
        self.assertEqual(rows[0]['done_checks'], result['plan']['tasks'][0]['done_checks'])
        self.assertNotIn('private_capture', result['conquer']['accounts'][0])
        self.assertNotIn('secret', result['conquer']['tests'][0])
        self.assertEqual(['test', 'passed', 'passed-a', 'preparing'], [test['id'] for test in result['conquer']['tests']])
        self.assertEqual(4, len(state['tests']))

    def test_widget_carries_counts_checks_and_gate_reason_without_private_read_fields(self):
        row = {'id': 'preparing', 'phase': 'planned', 'gate_status': 'INVALID',
               'gate_reason': 'Declared fixed conditions changed or were not verified.',
               'validation': {'tracking_valid': True, 'fixed_conditions_valid': False, 'private': 'not public'},
               'pvr': None, 'published': 0, 'total': 9,
               'read': {'rows': 3, 'private': 'not public', 'row_needs': [
                   {'state': 'planned'}, {'state': 'due'}, {'state': 'complete'}]}}
        before = copy.deepcopy(row)
        widget = BV._test_widget(row)
        self.assertEqual(3, widget['assigned'])
        self.assertEqual(2, widget['read72'])
        self.assertEqual(0, widget['published'])
        self.assertFalse(widget['validation']['fixed_conditions_valid'])
        self.assertIsNone(widget['validation']['account_healthy'])
        self.assertEqual(row['gate_reason'], widget['gate_reason'])
        self.assertNotIn('private', str(widget))
        self.assertEqual(before, row)

    def test_missing_widget_readings_stay_unknown(self):
        widget = BV._test_widget({'id': 'unread'})
        for key in ('assigned', 'read72', 'published', 'usr', 'pvr'):
            self.assertIsNone(widget[key])


if __name__ == '__main__':
    unittest.main()
