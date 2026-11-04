/** Record completed synthetic tests and actual source pins; never contacts VPS. */
import {readFileSync,writeFileSync,readdirSync} from 'node:fs';
import {join,dirname,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {TOOLS} from '../creator_profile_candidate/policy.mjs';
const here=dirname(fileURLToPath(import.meta.url)),root=resolve(here,'..');
const sha=x=>createHash('sha256').update(x).digest('hex');
const write=(name,value)=>writeFileSync(join(here,name),JSON.stringify(value,null,2)+'\n');
const output=readFileSync(join(here,'test-output.txt'),'utf8');
const n=Number(/\btests\s+(\d+)/.exec(output)?.[1]),passed=Number(/\bpass\s+(\d+)/.exec(output)?.[1]),failed=Number(/\bfail\s+(\d+)/.exec(output)?.[1]);
if(n!==33||passed!==n||failed!==0)throw new Error('complete_passing_fixture_log_required');
const refs=[
  '_inspect/holeai/server/accounts.ts','_inspect/holeai/server/scopes.ts','_inspect/holeai/server/store.ts',
  '_inspect/holeai/server/front.ts','_inspect/holeai/server/self-sso.ts',
  'full_shared_patch/connector/hole_mcp/oauth.py','full_shared_patch/self/src/server/http.ts',
  'full_shared_patch/self/src/server/store.ts','full_shared_patch/self/src/main/database.ts',
  'full_shared_patch/self/src/shared/company.ts','creator_profile_candidate/policy.mjs',
  'creator_writes_candidate/native_access.mjs','creator_writes_candidate/writer.mjs',
];
const sources=Object.fromEntries(refs.map(path=>[path,sha(readFileSync(join(root,path)))]));
write('source-manifest.json',{actual_local_source_sha256:sources,vps_parity_verified:false,live_sources_must_be_rechecked:true,
  runtime_imports_only:['native accounts.ts','native scopes.ts','native company.ts'],native_app_constructors_called:false});
write('server-contract.json',{
  active:false,profile:'creator-v1',current_callback:'resolver.forBearer(verified_HTTP_Bearer_header)',
  approved_server_config:{identity:['issuer','resource','max_token_lifetime_seconds','public_keys (public PEM only)','revoked_jti'],
    native_paths:['holeai_data_root','tenant_registry_path','grant_database','self_data_root (optional)'],
    tenants:['exact approved tenant id','active'],clients:['id','active','profile','scopes','allowed_tools','redirect_uris'],
    enrollment:['subject','tenant_id','user_id','native_role','active','profile','client_ids','scopes','allowed_tools','self_binding (optional)'],
    approved_grant:['id','active','subject','client_id','scopes','allowed_tools','binding_digest=SHA256(native grants.binding)','self_account_id (optional)']},
  jwt_client_id_optional:true,authoritative_client:'actual native grants.client_id',
  permitted_read_scopes:['profile.read','chatting.read','generation.read','self.read'],tools:TOOLS.map(t=>t.name),
  self_binding:{fields:['enabled','tenant_id','subject','account_id'],native_email:'subject.toLowerCase()+@holeai.sso',
    active_account_and_canonical_existing_workspace_required:true,unverified:'hold Self only'},
  writer_context:{default:false,scope:'creator.self.tasks.write',requires:'separate enable flag, exact new grant/client/tools and personal_self_writer enrollment'},
  bounds:{records:10000,row_bytes:262144,aggregate_bytes:4194304,grant_token_characters:16000},
  native_readonly:true,grant_creation:false,browser_first_consent_wired:false,persistent_enrollment_created:false,
  owner_v8_changed:false,no_tenant_or_owner_tool_argument:true,
});
const own=Object.fromEntries(readdirSync(here).filter(n=>!['verification-results.json','frozen-manifest.json'].includes(n)).map(name=>[name,sha(readFileSync(join(here,name)))]));
write('frozen-manifest.json',{sha256:own,source_manifest_sha256:sha(readFileSync(join(here,'source-manifest.json')))});
write('verification-results.json',{recorded_at:new Date().toISOString(),state:'inactive_creator_native_authority_candidate',
  tests_passed:passed,failed,source_files_pinned:refs.length,source_kind:'synthetic fixtures and actual local native code',
  current_resolver_functional:true,eight_read_profile_fixture_verified:true,native_self_saved_factory_functional:true,
  native_grant_client_authoritative:true,server_consent_preview_creates_grants:0,
  private_keys_are_test_only_generated_in_memory_and_never_saved:true,
  live_db_or_config_or_grant_or_key_reads:false,live_changes:false,new_grants:false,provider_calls:false,owner_v8_changed:false,
  frozen_manifest_sha256:sha(readFileSync(join(here,'frozen-manifest.json')))});
process.stdout.write(JSON.stringify({tests_passed:passed,failed,active:false,frozen_manifest_sha256:sha(readFileSync(join(here,'frozen-manifest.json')))})+'\n');
