import {spawnSync} from 'node:child_process';
import {readFileSync,writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {resolve,dirname} from 'node:path';
import {ROLES,MODES} from '../_inspect/holeai/server/accounts.ts';
import {TEAM_ROLES,ROLE_DEFAULTS,PERMISSIONS} from '../_inspect/holeai/server/scopes.ts';
import {TOOLS} from './policy.mjs';
const here=dirname(fileURLToPath(import.meta.url)),root=dirname(here);
const save=(name,data)=>writeFileSync(resolve(here,name),JSON.stringify(data,null,2)+'\n');
const result=spawnSync(process.execPath,['--test','creator_profile_candidate/test_policy.mjs'],{cwd:root,encoding:'utf8',timeout:30000});
writeFileSync(resolve(here,'test-output.txt'),(result.stdout??'')+(result.stderr??''));
const tests=Number(/(?:tests|# tests)\s+(\d+)/.exec(result.stdout??'')?.[1]??0);
const failed=Number(/(?:fail|# fail)\s+(\d+)/.exec(result.stdout??'')?.[1]??0);
const report={at:new Date().toISOString(),runtime:process.version,platform:process.platform,
  tests,passed:tests-failed,failed,exit_code:result.status,fixture_only:true,
  live_changes:false,grants_created:0,real_provider_calls:0,onboarded_users:0};
save('verification-results.json',report);
if(result.status!==0){process.stdout.write(result.stdout??'');process.stderr.write(result.stderr??'');process.exit(result.status??1);}
save('tools.json',TOOLS.map(({scope,operation,...metadata})=>metadata));
save('role-inventory.json',{source:'current reviewed native source snapshot; no live account roster or private data',
  mode_entitlements:MODES,native_user_roles:['owner','member'],legacy_title_presets:ROLES,
  employee_team_roles:TEAM_ROLES,employee_permission_keys:PERMISSIONS,employee_presets:ROLE_DEFAULTS,
  important_semantics:{agency_owner:'Native role=owner inside a non-main workspace; never main platform administrator.',
    employee:'Native role=member; permissions + assigned accountIds decide native routes. Titles/roles do not substitute for current permission keys.',
    legacy_member:'Native modes/title decide routes where no employee permissions array is present.',
    empty_account_ids:'Native empty accountIds means all current creators in only the authenticated tenant. Consent must disclose this; no cross-tenant selector.',
    generate_assets:'Native gen_asset/gen_job/gen_character/gen_collection carry userId; creator membership does not make another user media accessible.',
    provider_keys:'Member WaveSpeed uses Keys.getOwn(userId), no owner fallback. Tenant owner uses only that tenant store/connection; main env keys are excluded by native non-main boot.',
    self:'Personal account is derived from native SSO; shared Company tasks and ambiguous parent provenance remain excluded.',
    native_get_side_effects:'Do not call boot/createGenerate, auth/status, stacked/accounts, business sync or Generate jobs refresh as saved-data readers.'},
  implemented_slice:{tools:TOOLS.map(t=>t.name),scopes:[...new Set(TOOLS.map(t=>t.scope))],mutations:false,paid_generation:false},
  future_write_boundary:'Separate creator writer enrollment/operation activation; existing scope alone never unlocks a new writer.'});
const sources=['accounts.ts','scopes.ts','front.ts','generate.ts','keys.ts','index.ts','app.ts','self-sso.ts','team.ts']
  .map(n=>'_inspect/holeai/server/'+n)
  .concat(['full_shared_patch/self/src/shared/company.ts','full_shared_patch/connector/self_task_writes.mjs']);
const sha=p=>createHash('sha256').update(readFileSync(resolve(root,p))).digest('hex');
save('source-manifest.json',{native_source: Object.fromEntries(sources.map(p=>[p,sha(p)])),
  candidate:Object.fromEntries(['policy.mjs','test_policy.mjs','verify.mjs'].map(n=>[n,sha('creator_profile_candidate/'+n)])),
  live_sources_must_be_rechecked_before_activation:true,default_enabled:false});
console.log(JSON.stringify(report));
