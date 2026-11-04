"""One fresh signed authority check per fixed native callback, never cached."""
from task_bridge_transport_candidate.personal_port import PersonalRegistryReadOnlyPort
from company_activation_candidate.node_port import FixedNativeCompanyPort
from .protocol import closed,same,fail

class FreshAuthorityCallbacks:
    def _callback(self,identity,row):
        closed(row,{'kind','id','op','args'})
        if row['kind']!='callback' or type(row['id']) is not int or not 1<=row['id']<=48:fail('private_protocol_invalid',503)
        op,args=row['op'],row['args']
        if op in {'current','native_team'}:
            if args!={}:fail('private_protocol_invalid',503)
        elif op=='source':closed(args,{'task_id'})
        else:fail('private_protocol_invalid',503)
        # AuthorizerClient validates the signed operation's closed response,
        # original envelope identity and principal. The authorizer rechecks
        # current native actor, original grant and all exact-tool scopes here.
        value=self.access.client.call(op,args);same(identity,value['identity'])
        if op=='current':return value['identity']
        if op=='native_team':return value['data']
        closed(value['data'],{'packet','team','source'});return value['data']['packet']

class CompanyReadPort(FreshAuthorityCallbacks,PersonalRegistryReadOnlyPort):pass
class CompanyWritePort(FreshAuthorityCallbacks,FixedNativeCompanyPort):pass
