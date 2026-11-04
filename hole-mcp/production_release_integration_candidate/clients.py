"""Fixed namespace over existing R5 endpoints; no socket or role creation."""
from contextlib import contextmanager
import secrets
import time

from .protocol import NS,MAX,envelope,closed,bounded,fail


class WorkflowRPC:
    def __init__(self,endpoint,*,check_sources,timeout=28):
        if not callable(getattr(endpoint,'open',None)) or not callable(check_sources) or type(timeout)is not int or not 1<=timeout<=28:raise ValueError('existing_pinned_production_endpoint_required')
        self.endpoint,self.guard,self.timeout=endpoint,check_sources,timeout

    def message(self,kind,context,operation,arguments):
        return envelope({'namespace':NS,'kind':kind,'call_id':secrets.token_hex(16),'deadline':time.monotonic()+self.timeout,
                         'context':context,'operation':operation,'arguments':arguments})

    @contextmanager
    def stream(self,row):
        envelope(row);self.guard()
        with self.endpoint.open(deadline=row['deadline']) as channel:
            channel.send(row)
            yield channel
            self.guard()

    def call(self,kind,context,operation,arguments):
        row=self.message(kind,context,operation,arguments)
        with self.stream(row) as channel:response=channel.receive()
        bounded(response)
        if not isinstance(response,dict) or response.get('namespace')!=NS or response.get('kind')!='result' or response.get('call_id')!=row['call_id'] or type(response.get('ok'))is not bool:fail('production_response_invalid',503)
        closed(response,{'namespace','kind','call_id','ok','data'} if response['ok'] else {'namespace','kind','call_id','ok','code','status'})
        if not response['ok']:fail(response['code'],response['status'])
        return response['data']

    def authority(self,context):return self.call('authority',context,'current',{})
