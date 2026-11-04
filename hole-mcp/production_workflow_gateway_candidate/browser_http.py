"""Fixed in-process adapters; no network listener or new public route.

Browsers may send one normal Range header for video metadata. HTTP permits
ignoring it and serving the complete original with200. Validate it, then let
the unchanged full-stream/hash/current-proof reader own the response.
"""
from dataclasses import replace
import re

from production_workflow_review_candidate.review import WorkflowOriginalPreviewHTTP

RANGE=re.compile(r'bytes=(?:[0-9]{1,12}-[0-9]{0,12}|-[0-9]{1,12})')


class FullOriginalVideoPreview:
    def __init__(self,preview):
        if type(preview) is not WorkflowOriginalPreviewHTTP:raise ValueError('actual_workflow_original_preview_required')
        self.preview=preview
    def handle(self,request):
        ranges=[value for key,value in request.headers if key.lower()=='range']
        if ranges:
            if len(ranges)!=1 or request.method!='GET' or not isinstance(ranges[0],str) or not RANGE.fullmatch(ranges[0]):
                return self.preview.error(400)
            suffix=ranges[0][6:]
            first,last=suffix.split('-',1)
            if (first and last and int(last)<int(first)) or not first and int(last)==0:
                return self.preview.error(400)
            request=replace(request,headers=tuple((key,value) for key,value in request.headers if key.lower()!='range'))
        return self.preview.handle(request)
