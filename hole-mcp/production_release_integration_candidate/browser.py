"""Existing gateway Handler hook; original byte streams never buffer in full."""
import hashlib
import re

from .protocol import NS,CHUNK,b64,decode64,closed,fail

PATH=re.compile(r'^/production/(?:review/review_[a-f0-9]{32}|workflow-originals/review_[a-f0-9]{32}/[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}/[a-f0-9]{64}|local-rv-original/review_[a-f0-9]{32}/[a-f0-9]{64})$')
FORWARD={'host','cookie','origin','sec-fetch-site','range','content-type','content-length'}


class BrowserProxy:
    def __init__(self,client,*,enabled=False,origin='https://ai.holeacquisition.com'):
        if type(enabled)is not bool or origin!='https://ai.holeacquisition.com':raise ValueError('fixed_original_review_origin_required')
        self.client,self.enabled,self.origin=client,enabled,origin

    @staticmethod
    def _error(handler,status=503):
        body=b'Production review unavailable'
        handler.send_response(status)
        for key,value in [('Content-Type','text/plain; charset=utf-8'),('Content-Length',str(len(body))),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff')]:handler.send_header(key,value)
        handler.end_headers()
        if handler.command!='HEAD':handler.wfile.write(body)
        handler.close_connection=True

    def try_handle(self,handler):
        if not isinstance(handler.path,str) or not handler.path.startswith('/production/'):return False
        if not self.enabled:self._error(handler,404);return True
        started=False
        try:
            if not PATH.fullmatch(handler.path) or handler.command not in {'GET','HEAD','POST'}:fail('not_found',404)
            raw=list(handler.headers.raw_items());headers={}
            if len(raw)>32:fail('invalid_headers',400)
            for key,value in raw:
                lower=key.lower()
                if lower in headers or len(key)+len(value)>8192 or any(x in key+value for x in '\r\n\x00'):fail('invalid_headers',400)
                headers[lower]=value
            if any(key in headers for key in {'authorization','transfer-encoding'}):fail('browser_bearer_forbidden',400)
            if headers.get('host')!='ai.holeacquisition.com' or headers.get('origin') not in {None,self.origin} or headers.get('sec-fetch-site') not in {None,'same-origin','none'}:fail('same_origin_required',403)
            if handler.command=='POST' and headers.get('origin')!=self.origin:fail('same_origin_required',403)
            length=headers.get('content-length','0')
            if not length.isdigit() or int(length)>4096 or handler.command!='POST' and int(length)!=0:fail('bounded_form_required',400)
            body=handler.rfile.read(int(length))
            if len(body)!=int(length):fail('bounded_form_required',400)
            row=self.client.message('browser',{},'http',{'method':handler.command,'path':handler.path,'headers':[[k,v] for k,v in raw if k.lower() in FORWARD],'body':b64(body)})
            with self.client.stream(row) as channel:
                head=channel.receive()
                if not isinstance(head,dict) or head.get('namespace')!=NS or head.get('call_id')!=row['call_id']:fail('production_http_response_invalid',503)
                if head.get('kind')=='http_error':fail(head.get('code','production_operation_unavailable'),head.get('status',503))
                closed(head,{'namespace','kind','call_id','status','headers'})
                if head['kind']!='http_head' or type(head['status'])is not int or not 100<=head['status']<=599 or not isinstance(head['headers'],list) or len(head['headers'])>32:fail('production_http_response_invalid',503)
                lengths=[]
                for pair in head['headers']:
                    if not isinstance(pair,(tuple,list)) or len(pair)!=2:fail('production_http_response_invalid',503)
                    k,v=pair
                    if (not isinstance(k,str) or not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9-]{1,64}',k)
                        or len(v)>8192 or any(not 0x20<=ord(x)<=0x7e for x in v)
                        or k.lower() in {'set-cookie','location','authorization','transfer-encoding'}):fail('production_http_response_invalid',503)
                    if k.lower()=='content-length':lengths.append(v)
                if len(lengths)!=1 or not lengths[0].isdigit() or int(lengths[0])>512*1024*1024:fail('production_http_size_bound',503)
                declared=int(lengths[0]);sequence=0;total=0;hashed=hashlib.sha256()
                started=True
                handler.send_response(head['status'])
                for k,v in head['headers']:handler.send_header(k,v)
                handler.end_headers()
                while True:
                    value=channel.receive()
                    if not isinstance(value,dict) or value.get('namespace')!=NS or value.get('call_id')!=row['call_id']:fail('production_http_response_invalid',503)
                    if value.get('kind')=='http_error':fail('production_original_stream_closed',503)
                    if value.get('kind')=='http_end':
                        closed(value,{'namespace','kind','call_id','sequence','bytes','sha256'})
                        if value['sequence']!=sequence+1 or value['bytes']!=total or value['sha256']!=hashed.hexdigest() or handler.command!='HEAD' and total!=declared:fail('production_http_length_changed',503)
                        break
                    closed(value,{'namespace','kind','call_id','sequence','data'})
                    if value['kind']!='http_chunk' or value['sequence']!=sequence+1:fail('production_http_response_invalid',503)
                    part=decode64(value['data'],CHUNK);sequence+=1;total+=len(part)
                    if sequence>12000 or total>declared or handler.command=='HEAD':fail('production_http_size_bound',503)
                    hashed.update(part);handler.wfile.write(part)
            return True
        except Exception as exc:
            if not started:self._error(handler,getattr(exc,'status',503))
            else:handler.close_connection=True
            return True
