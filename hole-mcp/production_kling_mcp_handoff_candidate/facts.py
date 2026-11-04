"""Read original native/browser facts plus existing exact transfer receipts."""
from dataclasses import replace
import time
from production_reel_workflow_candidate.facts import BrowserVideoFacts,REF_FIELDS
from production_reel_workflow_candidate.contracts import require
from .deadline import remaining


class ConnectedBrowserFacts(BrowserVideoFacts):
    def read(self,p,native_plan_id,job_key,resolved_inputs):
        remaining()
        original=super().read(p,native_plan_id,job_key,resolved_inputs)
        require(original.engine=='kling3_mc' and self.uploads is not None,'connected_kling_transfer_reader_required')
        details=self.projection.project_native_plan(p,native_plan_id)
        bindings=[r for r in details['input_bindings'] if r['job_key']==job_key]
        require(len(bindings)==len(original.inputs)==2,'exact_connected_kling_input_bindings_required')
        current=[]
        for bound,fact in zip(bindings,original.inputs):
            remaining()
            handle=self.originals.open_original(p,bound['native_asset_id'])
            try:ref={k:handle.receipt[k] for k in REF_FIELDS}
            finally:handle.close()
            receipt=self.uploads.receipt(p,bound['native_asset_id'],bound['sha256'])
            require(isinstance(receipt,dict) and receipt.get('schema')=='verified-workflow-upload.v1'
                    and receipt.get('provider')=='wavespeed'
                    and receipt.get('original_bytes_verified')is True and receipt.get('ownership_verified')is True
                    and receipt.get('authorization_reference') and receipt.get('reference')
                    and all(receipt.get(k)==ref[k] for k in REF_FIELDS)
                    and all(ref[k]==bound[k] for k in ('native_asset_id','sha256','bytes','mime'))
                    and type(receipt.get('expires_at'))in(int,float) and receipt['expires_at']>self.clock(),
                    'current_connected_kling_transfer_receipt_required')
            current.append(replace(fact,upload_url=receipt['url'],upload_reference=receipt['reference'],
                upload_sha256=receipt['sha256'],upload_expires_at=receipt['expires_at']))
        self.projection.resolve(p,{'production.read','generation.read','generation.run'})
        routes=[r for r in details['native_routes'] if r['queue_id']==job_key.removeprefix('video-')]
        require(len(routes)==1 and routes[0].get('element_assertion_trust')=='current_owned_native_saved_registry_assertion'
                and routes[0].get('provider_receipt_verified')is False
                and str(routes[0].get('native_saved_element_assertion_reference','')).startswith('native_saved_element_'),
                'original_native_saved_element_assertion_required')
        remaining()
        return replace(original,inputs=tuple(current),element_reference=routes[0]['native_saved_element_assertion_reference'])
