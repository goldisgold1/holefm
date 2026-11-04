import sys
from dataclasses import replace
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'full_shared_patch/connector'))
from hole_mcp.catalog import Catalog
from hole_mcp.security import Audit, Fault, Principal
from chat_parity_candidate.catalog_bridge import TOOLS, install, supported, disabled_proposal


class Backend:
    def __init__(self, enabled=True):
        self.config = {'chat_parity': {'enabled': enabled, 'approved_tools': list(TOOLS)}}
        self.calls = []
        self.eligible = True
    def chat_parity_eligible(self, name, principal):
        return self.eligible and principal.tenant == 'main' and principal.subject == 'main.v'
    def chat_parity_call(self, name, principal, args):
        self.calls.append((name, principal.subject, args))
        return {'sent': False, 'provider_action_performed': False, '_freshness': {'provider_observed_at': None}}
    def supported(self, name, principal):
        return supported(self, name, principal)


def catalog(backend):
    c = object.__new__(Catalog)
    import threading
    c.backend, c.tools, c.audit, c._mutation_lock = backend, {}, Audit(), threading.Lock()
    install(c)
    return c


P = Principal('main.v', 'main', 'Vincent', frozenset(t['scope'] for t in TOOLS.values()),
              role='owner', creator_ids=('c1',), allowed_tools=frozenset(TOOLS))


class BridgeTests(unittest.TestCase):
    def test_disabled_config_registers_nothing(self):
        self.assertEqual(catalog(Backend(False)).tools, {})
        self.assertFalse(disabled_proposal()['chat_parity']['enabled'])

    def test_exact_metadata_and_per_tool_scope(self):
        c = catalog(Backend())
        self.assertEqual(len(c.tools), 6)
        for name, tool in c.tools.items():
            self.assertEqual(tool.metadata()['annotations'], TOOLS[name]['annotations'])
            self.assertEqual(tool.metadata()['securitySchemes'][0]['scopes'], [TOOLS[name]['scope']])
            self.assertFalse(tool.schema['additionalProperties'])

    def test_missing_scope_prevents_mutation_before_dispatch(self):
        b = Backend(); c = catalog(b)
        with self.assertRaises(Fault) as error:
            c.call(replace(P, scopes=frozenset({'chatting.history.read'})), 'chatting_saved_draft_reject', {})
        self.assertEqual(error.exception.code, 'insufficient_scope')
        self.assertEqual(b.calls, [])

    def test_native_ineligible_principal_cannot_discover(self):
        b = Backend(); c = catalog(b)
        self.assertEqual(c.list(replace(P, tenant='other', subject='other.v')), [])
        self.assertEqual(c.list(replace(P, subject='main.e', role='member')), [])

    def test_exact_tool_allowlist_none_does_not_expand_discovery(self):
        b = Backend(); c = catalog(b)
        self.assertEqual(c.list(replace(P, allowed_tools=None)), [])
        self.assertEqual(c.list(replace(P, allowed_tools=frozenset())), [])

    def test_disabled_at_call_time_does_not_use_prior_discovery(self):
        b = Backend(); c = catalog(b); self.assertEqual(len(c.list(P)), 6)
        b.config['chat_parity']['enabled'] = False
        with self.assertRaises(Fault):
            c.call(P, 'chatting_saved_drafts', {'creator_id': 'c1'})
        self.assertEqual(b.calls, [])

    def test_native_eligibility_rechecked_at_call_time(self):
        b = Backend(); c = catalog(b); b.eligible = False
        with self.assertRaises(Fault):
            c.call(P, 'chatting_saved_drafts', {'creator_id': 'c1'})
        self.assertEqual(b.calls, [])

    def test_unknown_generic_operation_not_dispatched(self):
        b = Backend(); c = catalog(b)
        with self.assertRaises(Fault):
            c.call(P, 'chatting_arbitrary_http', {'route': '/api/users'})
        self.assertEqual(b.calls, [])

    def test_unknown_tenant_argument_is_schema_error(self):
        b = Backend(); c = catalog(b)
        with self.assertRaises(Fault) as error:
            c.call(P, 'chatting_saved_drafts', {'creator_id': 'c1', 'tenant': 'other'})
        self.assertEqual(error.exception.code, 'invalid_arguments')
        self.assertEqual(b.calls, [])

    def test_standard_mcp_envelope_preserves_distinct_freshness(self):
        b = Backend(); c = catalog(b)
        out = c.call(P, 'chatting_saved_drafts', {'creator_id': 'c1'})
        self.assertIn('server_time', out)
        self.assertIsNone(out['freshness']['provider_observed_at'])
        self.assertFalse(out['freshness']['provider_refresh_performed'])
        self.assertFalse(out['data']['sent'])
        self.assertEqual(b.calls[0][0], 'chatting_saved_drafts')

    def test_install_collision_fails_instead_of_replacing_existing_tool(self):
        c = catalog(Backend())
        with self.assertRaises(ValueError):
            install(c)

    def test_unknown_backend_error_is_sanitized(self):
        b = Backend(); c = catalog(b)
        b.chat_parity_call = lambda *args: (_ for _ in ()).throw(ValueError('PRIVATE DATABASE PATH AND TOKEN'))
        with self.assertRaises(Fault) as error:
            c.call(P, 'chatting_saved_drafts', {'creator_id': 'c1'})
        self.assertNotIn('PRIVATE', str(error.exception))


if __name__ == '__main__':
    unittest.main()
