"""Private typed production dispatch and bounded streaming browser results."""
import hashlib
import re
import time

from hole_mcp.write_transport import request_authorization
from production_workflow_gateway_candidate.factory import WorkflowBundle
from production_workflow_gateway_candidate.worker import OriginalRequestWorker
from production_approval_candidate.http_component import Request,response
from .access import RemoteWorkflowAccess
from .protocol import NS,MAX,CHUNK,envelope,closed,bounded,error,identity_matches,principal,b64,decode64,fail


class ProductionDispatch:
    namespace=NS
    role='marketing'
    def __init__(self,base,bundle,guard,*,app_worker=None,enabled=False,approved_tools=None):
        if (type(enabled)is not bool or not isinstance(bundle,WorkflowBundle) or not callable(guard)
            or not isinstance(bundle.services.access,RemoteWorkflowAccess)):raise ValueError('actual_remote_original_workflow_bundle_required')
        if app_worker is not None and (not isinstance(app_worker,OriginalRequestWorker) or app_worker.access is not bundle.services.access or app_worker.engine is not bundle.services.engine):raise ValueError('same_original_application_worker_required')
        if app_worker is not None:
            from dataclasses import replace
            from .worker_tools import WorkerCatalog
            bundle=replace(bundle,catalog=WorkerCatalog(bundle.catalog,app_worker,guard))
        self.base,self.bundle,self.guard,self.enabled,self.app_worker=base,bundle,guard,enabled,app_worker
        self.authorize_uids,self.delegate_uids=base.authorize_uids,base.delegate_uids
        self.allowed_uids=self.delegate_uids
        self.approved_tools=frozenset(bundle.catalog.rows if approved_tools is None and bundle.catalog is not None else approved_tools or ())
        if bundle.catalog is not None and not self.approved_tools<=bundle.catalog.rows.keys():raise ValueError('exact_present_production_names_required')
        if self.authorize_uids or len(self.allowed_uids)!=1:raise ValueError('unchanged_marketing_gateway_peer_required')

    def ready(self,row,peer):
        if peer not in self.allowed_uids:fail('forbidden',403)
        self.guard();envelope(row)
        if not self.enabled:fail('activation_required',503)

    def dispatch(self,row,peer):
        self.ready(row,peer)
        if row['kind'] not in {'tool','list','app_worker'} or row['context']['mode']!='token':fail()
        access=self.bundle.services.access
        with access.original(row['context']) as p:
            context=row['context']
            if context['expected'] is not None:identity_matches(principal(context['expected']),p,narrow_tools=True)
            if row['kind']=='list':
                if row['operation']!='list' or row['arguments']!={} or context['name']!='__list__':fail()
                return [value for value in self.bundle.catalog.list(p) if value.get('name') in self.approved_tools]
            if row['kind']=='tool':
                if row['operation']!=context['name'] or row['operation'] not in self.approved_tools:fail('unknown_tool',404)
                value=self.bundle.catalog.call_result(p,row['operation'],row['arguments'])
                self.guard();bounded(value);return value
            from .worker_tools import NAME
            if row['operation']!='advance' or self.app_worker is None or context['name']!=NAME or NAME not in self.approved_tools:fail('private_application_worker_disabled',503)
            from .worker import advance_once
            return advance_once(self.app_worker,row['context']['authorization'],p,row['arguments'],guard=self.guard)

    def browser(self,row,peer):
        self.ready(row,peer)
        if row['kind']!='browser' or row['context']!={} or row['operation']!='http':fail()
        args=row['arguments'];closed(args,{'method','path','headers','body'})
        if (args['method'] not in {'GET','HEAD','POST'} or not isinstance(args['path'],str) or len(args['path'])>512
            or not isinstance(args['headers'],list) or len(args['headers'])>32):fail()
        headers=[]
        for pair in args['headers']:
            if not isinstance(pair,list) or len(pair)!=2 or any(not isinstance(x,str) for x in pair):fail()
            if pair[0].lower() in {'authorization','transfer-encoding'}:fail('browser_bearer_forbidden',400)
            headers.append(tuple(pair))
        return self.bundle.http.handle(Request(args['method'],args['path'],tuple(headers),decode64(args['body'],4096)))


def serve_channel(dispatch,channel,peer,row):
    """Called only after root's unchanged R5 kernel worker/caller proof."""
    call_id=row.get('call_id','') if isinstance(row,dict) else ''
    try:
        envelope(row)
        if hasattr(channel,'deadline'):channel.deadline=min(channel.deadline,row['deadline'])
        if row['kind']=='browser':
            serve_browser(dispatch,channel,peer,row)
            return
        value=dispatch.dispatch(row,peer)
        dispatch.guard()
        channel.send(bounded({'namespace':NS,'kind':'result','call_id':call_id,'ok':True,'data':value}))
    except Exception as exc:
        channel.send({'namespace':NS,'kind':'result','call_id':call_id,'ok':False,**error(exc)})


def serve_browser(dispatch,channel,peer,row):
    sent=False
    try:
        response=dispatch.browser(row,peer)
        if type(response.status)is not int or not 100<=response.status<=599:fail('production_http_response_invalid',503)
        headers=list(response.headers)
        if len(headers)>32 or any(not isinstance(k,str) or not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,64}',k) or len(v)>8192 or any(not 0x20<=ord(x)<=0x7e for x in v) or k.lower() in {'set-cookie','location','authorization','transfer-encoding'} for k,v in headers):fail('production_http_response_invalid',503)
        lengths=[v for k,v in headers if k.lower()=='content-length']
        if len(lengths)!=1 or not lengths[0].isdigit() or int(lengths[0])>512*1024*1024:fail('production_http_size_bound',503)
        declared=int(lengths[0])
        channel.send({'namespace':NS,'kind':'http_head','call_id':row['call_id'],'status':response.status,'headers':headers})
        sent=True;total=0;seq=0;hashed=hashlib.sha256()
        stream=(response.body,) if isinstance(response.body,bytes) else response.body
        try:
            for block in (() if row['arguments']['method']=='HEAD' else stream):
                if not isinstance(block,bytes):fail('production_http_response_invalid',503)
                for offset in range(0,len(block),CHUNK):
                    dispatch.guard()
                    if time.monotonic()>=row['deadline']:fail('production_deadline',503)
                    part=block[offset:offset+CHUNK];total+=len(part);seq+=1
                    if total>declared or seq>12000:fail('production_http_size_bound',503)
                    hashed.update(part)
                    channel.send({'namespace':NS,'kind':'http_chunk','call_id':row['call_id'],'sequence':seq,'data':b64(part)})
        finally:
            if callable(getattr(stream,'close',None)):stream.close()
        if row['arguments']['method']!='HEAD' and total!=declared:fail('production_http_length_changed',503)
        channel.send({'namespace':NS,'kind':'http_end','call_id':row['call_id'],'sequence':seq+1,'bytes':total,'sha256':hashed.hexdigest()})
    except Exception as exc:
        # No raw exception, cookie, token, grant/session ID or private path.
        channel.send({'namespace':NS,'kind':'http_error','call_id':row['call_id'],'started':sent,**error(exc)})
