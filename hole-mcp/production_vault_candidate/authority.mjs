/** Optional existing-authorizer factory; a Vault writer never needs bearer/DB keys. */
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {CreatorNativeResolver} from '../creator_native_authority_candidate/resolver.mjs';
import {readDatabase} from '../creator_native_authority_candidate/common.mjs';
import {sha} from './native.mjs';
import {TOOLS,fail} from './contracts.mjs';
import {pick} from './common.mjs';
const ROOT=fileURLToPath(new URL('../',import.meta.url));
const DIRECT=Object.freeze({
 'creator_native_authority_candidate/resolver.mjs':'41b6e526e7185664cdefd0330f3ccb58c992d90cd87b3910da974aee639b89f4',
 'creator_native_authority_candidate/common.mjs':'ffd0c04f11699d090c82953a589c13489c572a22860377479bfdfdb778c315cc',
 'creator_native_authority_candidate/self_saved.mjs':'5038d3cdaa0b48492d84a6a1203b9e47b38a91e9676dddf0e81a987cd18c61c4',
 'creator_profile_candidate/policy.mjs':'a5e7982f6cf7037434f6e545d5fad0107b52e9d158ee0d886099641f08f202ce',
});
export class ExistingVaultAuthority{
 constructor({config,native,enabled=false,clock=()=>Date.now()/1000}={}){
  this.config=structuredClone(config);this.native=native;this.enabled=enabled;this.clock=clock;
  this.parser=new CreatorNativeResolver({config:this.config,enabled,clock});
 }
 check(){
  if(this.enabled!==true||this.config?.enabled!==true)fail('vault_authority_disabled');
  this.native.check();for(const [p,h]of Object.entries(DIRECT))if(sha(readFileSync(join(ROOT,p)))!==h)fail('native_authority_source_changed',503);
 }
 proof(bearer,name){
  this.check();if(!TOOLS[name])fail('unknown_tool',404);
  const c=this.parser.claims(bearer),config=this.config,b=config.binding,g=config.approved_grants?.[c.grant_id];
  if(!b||!b.active||c.sub!==b.subject||c.tenant!==b.tenant||b.subject!==b.tenant+'.'+b.user_id||!['owner','member'].includes(b.native_role)||
   !g?.active||g.subject!==b.subject||g.id!==c.grant_id)fail('exact_grant_not_enrolled');
  const row=readDatabase(config.grant_database,db=>db.prepare('SELECT id,subject,binding,client_id,redirect_uri,resource,scope,expires,revoked FROM grants WHERE id=?').get(c.grant_id));
  if(!row||row.revoked!==0||row.id!==g.id||row.subject!==b.subject||row.expires<=this.clock()||row.resource!==config.resource||c.exp>row.expires||
   !/^[a-f0-9]{64}$/.test(row.binding??'')||sha(row.binding)!==g.binding_digest)fail('native_grant_revoked',401);
  const client=config.clients?.[row.client_id];
  if(!client?.active||client.id!==row.client_id||g.client_id!==row.client_id||!client.redirect_uris?.includes(row.redirect_uri)||
   c.client_id!==undefined&&c.client_id!==row.client_id||c.azp!==undefined&&c.azp!==row.client_id)fail('native_client_binding_mismatch',401);
  const granted=row.scope.split(' ');
  if(JSON.stringify([...granted].sort())!==JSON.stringify([...c.scope_rows].sort())||!granted.every(s=>g.scopes?.includes(s)&&config.scopes?.includes(s)&&client.scopes?.includes(s)))fail('native_grant_scope_mismatch');
  const native=this.parser.nativeUser(config.native_database,b.user_id,row.binding,this.clock());
  if(native.user.role!==b.native_role||c.exp>native.session_expires||!this.native.allowed(this.native.publicUser(native.user),'/api/generate/assets',TOOLS[name].read?'GET':'POST'))fail('native_generate_access_denied');
  const allowed=(config.allowed_tools??[]).filter(t=>g.allowed_tools?.includes(t)&&client.allowed_tools?.includes(t));
  if(!allowed.includes(name)||!granted.includes(TOOLS[name].scope))fail('insufficient_scope');
  return {active:true,tenant:b.tenant,subject:b.subject,user_id:b.user_id,client_id:row.client_id,grant_id:row.id,
   session_hash:sha('vault-original-grant-session.v1\0'+row.id+'\0'+row.binding),scopes:granted,allowed_tools:allowed,user:this.native.publicUser(native.user)};
 }
 forBearer(bearer){
  // Resource-server/authorizer only. Supply its fixed bounded callback remotely
  // to a separate native writer; do not mount grant/native-user DBs there.
  return (identity,name)=>{const current=this.proof(bearer,name);for(const key of ['tenant','subject','user_id','client_id','grant_id','session_hash'])if(current[key]!==identity[key])fail('identity_binding_mismatch');return current;};
 }
 identity(bearer,name='generation_vault_asset_detail'){return pick(this.proof(bearer,name),['tenant','subject','user_id','client_id','grant_id','session_hash']);}
}
