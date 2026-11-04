"""One shared authority/ledger for the implemented native Reel and Studio paths."""
from contextlib import contextmanager

from generation_candidate.batch_mcp.engine import BatchError
from .validation import SCHEMA


class WorkflowAuthority:
    def __init__(self, access, studio_source, reel_source, originals, pools, *, paid=None, qa=None, reconciliation=None, enabled=False):
        self.access,self.studio,self.reels,self.originals=access,studio_source,reel_source,originals
        self.pools,self.paid,self.qa,self.reconciliation,self.enabled=pools,paid,qa,reconciliation,enabled
        if type(enabled) is not bool:raise ValueError('explicit_workflow_activation_required')

    def owner(self,p,scope='generation.read'):
        if not self.enabled:raise BatchError('whole_workflow_authority_disabled')
        fresh=self.access.resolve(p,{'production.read','generation.read',scope})
        if (fresh.tenant,fresh.owner,fresh.role,fresh.task_owner_id)!=('main','Vincent','owner','ceo') or fresh.subject!=p.subject:
            raise BatchError('fixed_production_owner_required')
        return fresh

    def snapshot(self,p,native_plan_id):
        self.owner(p)
        source=self.studio if native_plan_id.startswith('studio_') else self.reels
        if source is None:raise BatchError('native_workflow_adapter_missing')
        return source.snapshot(p,native_plan_id)

    @contextmanager
    def guard(self,p,document):
        self.owner(p)
        source=self.studio if document.get('schema')==SCHEMA else self.reels
        if source is None:raise BatchError('native_workflow_adapter_missing')
        with source.guard(p,document):
            yield
            self.owner(p)

    def inspect(self,p,studio_plan_id):
        self.owner(p)
        if self.studio is None:raise BatchError('native_studio_adapter_missing')
        return self.studio.inspect(p,studio_plan_id)

    def approval(self,p,subset,document):
        self.owner(p,'generation.approve')
        if self.paid is None:raise BatchError('genuine_workflow_paid_bridge_missing')
        return self.paid.approval(p,subset,document)

    def paid_costs_current(self,p,native_plan_id):
        self.owner(p,'generation.run')
        source=self.studio if native_plan_id.startswith('studio_') else self.reels
        if source is None:raise BatchError('native_workflow_adapter_missing')
        if hasattr(source,'paid_costs_current'):source.paid_costs_current(p,native_plan_id)
        else:source.snapshot(p,native_plan_id)

    def still_authorized(self,p,approval):
        try:
            self.owner(p,'generation.run')
            return self.paid is not None and self.paid.still_authorized(p,approval) is True
        except Exception:return False

    def asset(self,p,native_asset_id):
        self.owner(p,'generation.plan')
        return self.originals.asset(p,native_asset_id)

    def qa_report(self,p,reference):
        self.owner(p,'generation.qa')
        if self.qa is None:raise BatchError('native_workflow_qa_missing')
        return self.qa.qa_report(p,reference)

    def release_report(self,p,reference):
        self.owner(p,'generation.qa')
        if self.qa is None:raise BatchError('native_workflow_release_missing')
        return self.qa.release_report(p,reference)

    def reconciliation_report(self,p,reference):
        self.owner(p,'generation.run')
        if self.reconciliation is None:raise BatchError('verified_provider_reconciliation_evidence_required')
        return self.reconciliation.reconciliation_report(p,reference)
