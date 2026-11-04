"""Fixed Company-only native child; the original token stays in Python."""
from pathlib import Path
import json
from hole_mcp.security import Fault
from task_bridge_candidate.node_port import FixedNativeTaskPort

FILES = frozenset('company_activation_candidate/' + name for name in
                  ('node_stdio.mjs', 'port.mjs', 'sharing.mjs', 'hub_guard.mjs', 'required-native-files.json'))


class FixedNativeCompanyPort(FixedNativeTaskPort):
    def __init__(self, *args, company_enabled=False, check_transport_sources=None, **kwargs):
        if company_enabled is not True or not callable(check_transport_sources):
            raise ValueError('Explicit reviewed Company activation and modern transport source guard required')
        super().__init__(*args, **kwargs)
        required = set(json.loads(Path(__file__).with_name('required-native-files.json').read_text(encoding='utf-8')))
        if set(self.native_pins) != required:
            raise ValueError('The complete reviewed current Company native closure is required')
        self.script = Path(__file__).with_name('node_stdio.mjs')
        self.check_transport_sources = check_transport_sources
        if not FILES <= self.code_pins.keys():
            raise ValueError('The complete current fixed Company runtime must be pinned')
        self.config.update(companyEnabled=True)

    def _check(self):
        if self.script != Path(__file__).with_name('node_stdio.mjs'):
            raise Fault('native_source_changed', 'The fixed Company entrypoint changed', 503)
        self.check_transport_sources()
        super()._check()

    def sharing_context(self, identity, packet, self_task_id):
        return self._call(identity, 'sharing_context', {'packet': packet, 'self_task_id': self_task_id})

    def share(self, identity, packet, mutation):
        return self._call(identity, 'share', {'packet': packet, 'mutation': mutation})

    def assign(self, identity, packet, team, mutation):
        return self._call(identity, 'assign', {'packet': packet, 'team': team, 'mutation': mutation})

    def item_context(self, identity, args):
        return self._call(identity, 'item_context', args)

    def item_share(self, identity, args):
        return self._call(identity, 'item_share', args)

    def item_unshare(self, identity, args):
        return self._call(identity, 'item_unshare', args)

    def assignees(self, identity, team):
        return self._call(identity, 'assignees', {'team': team})
