"""Exact saved-review-ID dispatch between the two fixed browser components.

No route is activated here. Every component still performs its own original
grant/session/Origin/CSRF/source validation. A collision blocks both components.
"""
import re
from production_approval_candidate.http_component import response

PATH=re.compile(r"^/production/review/(review_[a-f0-9]{32})$")


class RVWorkflowReviewHTTP:
    def __init__(self,workflow_http,local_rv_http,local_rv_preview,*,enabled=False):
        if type(enabled) is not bool:raise ValueError("explicit_review_mux_activation_required")
        self.workflow,self.rv,self.preview,self.enabled=workflow_http,local_rv_http,local_rv_preview,enabled
    def handle(self,request):
        if self.enabled is not True:return response(404,"Not found")
        if request.path.startswith("/production/local-rv-original/"):return self.preview.handle(request)
        match=PATH.fullmatch(request.path)
        if match is None:return response(404,"Not found")
        try:
            selected=[]
            for component in (self.workflow,self.rv):
                with component.service.store.read() as db:
                    saved=db.execute("SELECT id FROM pending WHERE id=?",(match[1],)).fetchone()
                if saved is not None:selected.append(component)
            if len(selected)>1:return response(503,"Review unavailable")
            if not selected:return response(404,"Not found")
            return selected[0].handle(request)
        except Exception:return response(503,"Review unavailable")
