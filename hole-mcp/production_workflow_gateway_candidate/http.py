"""Closed browser dispatch over actual saved purpose, never a caller selector.

Pure framework adapter: no listener, proxy, OAuth grant or cookie is installed.
The selected frozen service still enforces its exact original owner/grant,
cookie, source, nonce and CSRF policy. Reading a media preview accepts nothing.
"""
import re
from production_approval_candidate.http_component import Request,response
from production_workflow_review_candidate.review import PURPOSES

REVIEW=re.compile(r'^/production/review/(review_[a-f0-9]{32})$')


class WorkflowHTTP:
    def __init__(self,workflow,paid,preview,rv=None,rv_preview=None,*,enabled=False,check_sources):
        if type(enabled)is not bool or not callable(check_sources):raise ValueError('closed_workflow_http_configuration_required')
        self.workflow,self.paid,self.preview,self.rv,self.rv_preview=workflow,paid,preview,rv,rv_preview
        self.enabled,self.check=enabled,check_sources

    def handle(self,request):
        if self.enabled is not True:return response(404,'Not found')
        if not isinstance(request,Request):return response(400,'Invalid request')
        if len(request.path)>512 or '?' in request.path or '#' in request.path:return response(404,'Not found')
        try:
            self.check()
            if request.path.startswith('/production/workflow-originals/'):return self.preview.handle(request)
            if request.path.startswith('/production/local-rv-original/'):
                return self.rv_preview.handle(request) if self.rv_preview is not None else response(404,'Not found')
            found=REVIEW.fullmatch(request.path)
            if found is None:return response(404,'Not found')
            selected=[]
            for component,purposes in ((self.workflow,PURPOSES),(self.paid,{'paid_batch'}),(self.rv,{'accept_local_rv_plan'})):
                if component is None:continue
                with component.service.store.read() as db:
                    row=db.execute('SELECT purpose FROM pending WHERE id=?',(found[1],)).fetchone()
                if row is not None and row['purpose'] in purposes:selected.append(component)
            if len(selected)>1:return response(503,'Review unavailable')
            if not selected:return response(404,'Not found')
            return selected[0].handle(request)
        except Exception:return response(503,'Review unavailable')
