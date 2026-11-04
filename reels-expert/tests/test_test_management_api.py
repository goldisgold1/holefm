"""Exercise the real HTTP adapter without starting the production dashboard."""
import ast
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / 'dashboard/app.py').read_text(encoding='utf-8')
TREE = ast.parse(SOURCE)
FUNCTION = next(n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name == '_test_management_request')
NS = {}
exec(compile(ast.Module(body=[FUNCTION], type_ignores=[]), str(ROOT / 'dashboard/app.py'), 'exec'), NS)
request = NS['_test_management_request']


class ManagementError(ValueError):
    def __init__(self, message, code='CONFLICT', status=409):
        super().__init__(message)
        self.code, self.status = code, status


class TestManagementAPI(unittest.TestCase):
    def setUp(self):
        self.tm = types.SimpleNamespace(
            ManagementError=ManagementError,
            view=Mock(return_value={'ok': True, 'test_id': 'camp_0001'}),
            list_archived=Mock(return_value={'ok': True, 'tests': []}),
            apply=Mock(return_value={'ok': True, 'test_id': 'camp_0001', 'revision': 'new'}),
        )
        self.modules = patch.dict(sys.modules, {'test_management': self.tm})
        self.modules.start()
        self.addCleanup(self.modules.stop)

    def test_read_has_no_write(self):
        data, status = request('GET', {'test_id': ['camp_0001']})
        self.assertEqual(status, 200)
        self.assertTrue(data['ok'])
        self.tm.view.assert_called_once_with('camp_0001')
        self.tm.apply.assert_not_called()

    def test_archive_list_has_no_write(self):
        self.assertEqual(request('GET', {'archived': ['1']}), ({'ok': True, 'tests': []}, 200))
        self.tm.apply.assert_not_called()

    def test_ambiguous_or_missing_query_rejected(self):
        for query in ({}, {'archived': ['0']}, {'test_id': ['camp_0001'], 'archived': ['1']}):
            self.assertEqual(request('GET', query)[1], 400)
        self.tm.view.assert_not_called()

    def test_invalid_body_or_extra_fields_cannot_write(self):
        for body in (None, [], 'bad', {'test_id': 'camp_0001', 'ofm_validation': {'fixed_conditions_valid': True}}):
            self.assertEqual(request('POST', body=body)[1], 400)
        self.tm.apply.assert_not_called()

    def test_update_preserves_concurrency_and_retry_contract(self):
        body = {'test_id': 'camp_0001', 'action': 'update', 'patch': {'planned_start': '2026-10-20'},
                'expected_revision': 'old', 'request_id': 'request-1', 'reason': 'Correct plan'}
        data, status = request('POST', body=body)
        self.assertEqual(status, 200)
        self.assertEqual(data['revision'], 'new')
        self.tm.apply.assert_called_once_with('camp_0001', 'update', patch=body['patch'],
            expected_revision='old', request_id='request-1', reason='Correct plan')

    def test_domain_errors_keep_http_status_and_code(self):
        self.tm.apply.side_effect = ManagementError('Test changed; reload', 'STALE_REVISION', 409)
        self.assertEqual(request('POST', body={'test_id': 'camp_0001', 'action': 'update'}),
                         ({'error': 'Test changed; reload', 'code': 'STALE_REVISION'}, 409))

    def test_unsupported_method_cannot_write(self):
        self.assertEqual(request('DELETE')[1], 405)
        self.tm.apply.assert_not_called()

    def test_live_handlers_mount_adapter_and_disable_purge(self):
        # Compile the actual matching route blocks, not a copy of the implementation.
        handler = next(n for n in TREE.body if isinstance(n, ast.ClassDef) and any(
            isinstance(x, ast.FunctionDef) and x.name == 'do_POST' for x in n.body))
        methods = {n.name: n for n in handler.body if isinstance(n, ast.FunctionDef)}
        for method in ('do_GET', 'do_POST'):
            route = next(n for n in ast.walk(methods[method]) if isinstance(n, ast.If)
                         and ast.unparse(n.test) == "u.path == '/api/test-management'")
            wrapper = ast.FunctionDef(name='route', args=ast.arguments(posonlyargs=[], args=[ast.arg(arg=x) for x in
                ['self', 'q', 'body']], kwonlyargs=[], kw_defaults=[], defaults=[]), body=route.body, decorator_list=[])
            module = ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[]))
            scope = {'_test_management_request': request}
            exec(compile(module, '<route>', 'exec'), scope)
            fake = types.SimpleNamespace(_json=lambda *a: a)
            result = scope['route'](fake, {'test_id': ['camp_0001']}, {'test_id': 'camp_0001', 'action': 'restore'})
            self.assertEqual(result[1], 200)
        delete = next(n for n in ast.walk(methods['do_POST']) if isinstance(n, ast.If)
                      and ast.unparse(n.test) == "act == 'delete'")
        self.assertNotIn('delete_campaign', ast.unparse(ast.Module(body=delete.body, type_ignores=[])))
        self.assertIn('USE_TEST_MANAGEMENT', ast.unparse(delete))


if __name__ == '__main__':
    unittest.main()
