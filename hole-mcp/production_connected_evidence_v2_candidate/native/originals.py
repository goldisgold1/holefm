"""Enrich the actual owned native export from current Vault receipts only."""
from copy import deepcopy
import hashlib

from production_wan_apps_handoff_candidate.contracts import require, digest
from production_workflow_gateway_candidate.originals import WorkflowOriginals

FIELDS = ('native_asset_id', 'sha256', 'bytes', 'mime', 'kind', 'metadata_revision')


def original_ref(principal, receipt):
    require(type(receipt) is dict and receipt.get('schema') == 'native-vault-original.v1' and
        receipt.get('ownership_verified') is True and receipt.get('original_bytes_verified') is True and
        (receipt.get('tenant'), receipt.get('subject')) == (principal.tenant, principal.subject), 'actual_owned_native_original_required')
    ref = {k: receipt[k] for k in FIELDS}
    require(type(ref['bytes']) is int and 0 < ref['bytes'] <= 100_000_000 and
        all(type(ref[k]) is str and len(ref[k]) == 64 and all(v in '0123456789abcdef' for v in ref[k]) for k in ('sha256','metadata_revision')) and
        ref['kind'] in {'image', 'video', 'audio'} and ref['mime'].startswith(ref['kind']+'/'), 'current_native_original_metadata_required')
    return ref


def read_original(originals, p, expected, *, max_bytes=100_000_000):
    """Consume the real owner-bound stream; no caller path or receipt enters."""
    handle = originals.open_original(p, expected['native_asset_id'])
    try:
        ref = original_ref(p, handle.receipt)
        require(all(ref[k] == expected[k] for k in FIELDS), 'native_input_original_revision_changed')
        require(ref['bytes'] <= max_bytes, 'bounded_native_input_original_required')
        data = bytearray(); hashed = hashlib.sha256()
        for block in handle.chunks():
            require(type(block) is bytes and 0 < len(block) <= 1024*1024, 'bounded_native_original_chunk_required')
            data.extend(block); require(len(data) <= ref['bytes'], 'native_input_original_bytes_changed'); hashed.update(block)
        require(len(data) == ref['bytes'] and hashed.hexdigest() == ref['sha256'], 'native_input_original_bytes_changed')
        return bytes(data)
    finally: handle.close()


class NativeOwnedWithOriginals:
    def __init__(self, owned, originals, access, guard):
        require(isinstance(originals, WorkflowOriginals) and callable(getattr(owned, 'current_owned', None)) and callable(guard),
                'actual_native_original_enrichment_required')
        self.owned, self.originals, self.access, self.guard = owned, originals, access, guard

    def owner(self, p):
        self.guard()
        native = self.access.resolve(p, {'production.read','generation.read','generation.vault.read'})
        require((native.tenant,native.subject,native.owner,native.role,native.task_owner_id) ==
            ('main',p.subject,'Vincent','owner','ceo'), 'current_native_input_owner_required')
        grant = self.access.for_principal(native)
        require(grant.active is True and (grant.tenant,grant.subject) == (p.tenant,p.subject), 'current_native_input_original_grant_required')
        return digest({'domain':'native-c5-input-original.v2','tenant':p.tenant,'subject':p.subject,'client':grant.client_id,
            'grant':grant.grant_reference,'session':grant.session_binding})

    def current_owned(self, p, native_plan_id):
        binding = self.owner(p); record = self.owned.current_owned(p, native_plan_id)
        require(record.get('schema') == 'native-owned-production-plan.v1' and record.get('owner') ==
            {'tenant':p.tenant,'subject':p.subject,'native_owner_id':'ceo'} and record['native_plan']['id'] == native_plan_id and
            record['native_plan_digest'] == digest(record['native_plan']), 'actual_owned_native_input_plan_required')
        result = deepcopy(record); count = 0
        assets = [a for q in result['queue_items'] for a in q['assets']]
        require(len(assets) <= 48 and all(type(a.get('bytes')) is int and 0 < a['bytes'] <= 100_000_000 for a in assets) and
            sum(a['bytes'] for a in assets) <= 128_000_000, 'bounded_owned_native_inputs_required')
        for queue in result['queue_items']:
            for asset in queue['assets']:
                count += 1; require(count <= 48, 'bounded_owned_native_inputs_required')
                handle = self.originals.open_original(p, asset['native_asset_id'])
                try: ref = original_ref(p, handle.receipt)
                finally: handle.close()
                require(all(ref[k] == asset[k] for k in ('native_asset_id','sha256','bytes','mime')), 'native_input_vault_binding_changed')
                # Older authoritative native exports lack these two fields.
                # They are derived from the current original authority, never
                # guessed from an unowned file or a pasted metadata dictionary.
                for key in ('kind','metadata_revision'):
                    require(key not in asset or asset[key] == ref[key], 'native_input_vault_metadata_changed')
                    asset[key] = ref[key]
        require(self.owned.current_owned(p,native_plan_id) == record and self.owner(p) == binding,
            'native_input_authority_changed_during_enrichment')
        return result
