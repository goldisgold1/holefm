"""Fixed root process port with only the reviewed RO-registry derivative."""
from pathlib import Path
from hole_mcp.security import Fault
from task_bridge_candidate.node_port import FixedNativeTaskPort

PREFIX='task_bridge_transport_candidate/'
DERIVATIVE_FILES=frozenset(PREFIX+p for p in ['node_stdio.mjs','overlay/access.mjs','overlay/bridge.mjs','overlay/port.mjs'])

class PersonalRegistryReadOnlyPort(FixedNativeTaskPort):
    def __init__(self,*args,check_transport_sources=None,**kwargs):
        if not callable(check_transport_sources):raise ValueError('Reviewed private transport guard is required')
        self.check_transport_sources=check_transport_sources
        super().__init__(*args,**kwargs)
        self.script=Path(__file__).with_name('node_stdio.mjs')
        if not DERIVATIVE_FILES<=self.code_pins.keys():raise ValueError('The complete fixed readonly-registry derivative must be pinned')
    def _check(self):
        if self.script!=Path(__file__).with_name('node_stdio.mjs'):raise Fault('native_source_changed','The fixed task entrypoint changed',503)
        self.check_transport_sources();super()._check()
