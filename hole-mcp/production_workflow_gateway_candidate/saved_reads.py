"""Pure saved-receipt validation for model reads; browser writes stay native.

The frozen browser _fresh path appends a security revocation on source drift.
That behavior is correct for its browser workflow, but a saved MCP status read
must not append anything. Bind this reviewed derivative to the actual service
instance; the upload runtime's exact service type remains unchanged.
"""
from contextlib import contextmanager
from types import MethodType

from production_approval_candidate.contracts import ApprovalError
from production_approval_candidate.service import ReviewService
from production_bootstrap_candidate.browser import GrantReviewService
from production_workflow_review_candidate.review import WorkflowReviewService


@contextmanager
def saved_current_fresh(service,row,access,*,phase):
    if phase != 'current':
        with ReviewService._fresh(service,row,access,phase=phase) as value:yield value
        return
    expected=service.store.package(row).validate(access)
    try:
        import json
        with service.source.guard(access,row['purpose'],json.loads(row['target_json']),phase=phase) as current:
            current.validate(access)
            if current.package_digest!=expected.package_digest:
                raise ApprovalError('review_source_changed')
            service._live_access(row,access)
            yield current
    except ApprovalError:raise
    except Exception:raise ApprovalError('live_source_authority_unavailable',503) from None


def install_saved_read_policy(service):
    if type(service) not in {WorkflowReviewService,GrantReviewService}:
        raise ValueError('actual_review_service_required')
    existing=getattr(service,'_fresh')
    if getattr(existing,'__func__',None) not in {ReviewService._fresh,saved_current_fresh}:
        raise ValueError('unreviewed_review_current_policy')
    service._fresh=MethodType(saved_current_fresh,service)
    return service


def check_saved_read_policy(service):
    if (type(service) not in {WorkflowReviewService,GrantReviewService}
            or getattr(getattr(service,'_fresh',None),'__func__',None) is not saved_current_fresh):
        raise ValueError('saved_read_purity_policy_required')
