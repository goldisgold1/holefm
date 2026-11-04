"""Exact existing native original method with a context-bounded timeout.

No copied parser/proof/session implementation. The unmodified reviewed method
runs on this read-only facade; only original_timeout is tightened per request.
"""
from production_release_integration_candidate.native_compat.vault.port import FixedNativeVaultPort
from production_studio_native_context_candidate.context import NativeVaultAssets
from production_reel_workflow_candidate.contracts import require
from .deadline import remaining


class DeadlineVaultReadPort:
    def __init__(self,port):
        require(isinstance(port,FixedNativeVaultPort) and port.originals_enabled is True,
            'same_fixed_native_original_port_required')
        self.base=port
    @property
    def original_timeout(self):return min(self.base.original_timeout,remaining())
    def __getattr__(self,name):
        require(name in {'_validate','_proof','originals_enabled','config','node','root','script','tools'},
            'native_original_read_facade_only')
        return getattr(self.base,name)
    def open_original(self,identity,native_asset_id):
        remaining()
        return FixedNativeVaultPort.open_original(self,identity,native_asset_id)


def bounded_originals(bundle):
    pair=(bundle.services.vaults or {}).get('Vincent')
    require(isinstance(pair,tuple) and len(pair)==2,'same_fixed_owner_original_pair_required')
    proof,port=pair
    return NativeVaultAssets(DeadlineVaultReadPort(port),proof)
