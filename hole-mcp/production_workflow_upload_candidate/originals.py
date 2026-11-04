"""Fixed native-vault/output namespace composition; no paths or user selectors."""
from .contracts import original,checked_receipt,fail

class WorkflowOriginals:
    def __init__(self,native_originals,accepted_output_originals=None):
        self.native,self.outputs=native_originals,accepted_output_originals
    def open(self,p,ref):
        original(ref)
        is_output=ref['native_asset_id'].startswith('output_')
        source=self.outputs if is_output else self.native
        if source is None:fail('trusted_workflow_original_reader_missing')
        handle=source.open_original(p,ref['native_asset_id']) if is_output else source.open(p,ref)
        try:
            checked_receipt(p,ref,handle.receipt)
            if not callable(handle.chunks) or not callable(handle.close):fail('owned_original_handle_required')
            return handle
        except BaseException:handle.close();raise
