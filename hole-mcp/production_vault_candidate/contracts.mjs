/** Fixed saved-native Vault operations. No run/retry/refresh/upload or paths. */
export const ID={type:'string',pattern:'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$',maxLength:80};
const text=n=>({type:'string',maxLength:n}),name=n=>({...text(n),minLength:1}),ids={type:'array',items:ID,maxItems:20,uniqueItems:true};
const obj=(properties,required=Object.keys(properties))=>({type:'object',properties,required,additionalProperties:false});
const page={offset:{type:'integer',minimum:0,maximum:10000},limit:{type:'integer',minimum:1,maximum:50}};
const common={expected_revision:{type:'string',pattern:'^[a-f0-9]{64}$'},request_id:{type:'string',pattern:'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}$',maxLength:96},reason:{...text(500),minLength:1}};
const assetPatch=obj({name:name(140),characterIds:ids},[]),collectionBody=obj({name:name(80)});
const charFields={name:name(60),avatarId:ID,referenceIds:{...ids,maxItems:14},notes:text(2000)};
const promptBody=obj({name:name(80),prompt:text(4000),mode:{enum:['sfw','nsfw']},aspect:text(10)},['prompt']);
const partial=p=>obj(p,[]);
const settings=partial({faceSwap:partial({prompt:name(6000),backbone:text(20)}),singleImage:partial({prompt:name(6000),backbone:text(20)}),
 cloneVideo:partial({stillPrompt:name(6000),stillBackbone:text(20),motionPrompt:text(6000),videoModel:text(20),keepSound:{type:'boolean'},orientation:{enum:['video','image']}}),promptLibrary:partial({backbone:text(20),suffix:text(2000)})});
const read=(description,properties={},required=[])=>({description,scope:'generation.vault.read',read:true,inputSchema:obj(properties,required)});
const write=(description,properties,required,destructive=false)=>({description,scope:destructive?'generation.vault.delete':'generation.vault.write',read:false,destructive,inputSchema:obj({...properties,...common},[...required,...Object.keys(common)])});
export const TOOLS=Object.freeze({
 generation_vault_assets:read('Read bounded saved own Vault asset metadata; no bytes/provider refresh.',{...page,source:{enum:['all','generations','uploaded','scraped','edited']},kind:{enum:['all','image','video']},collection_id:ID,character_id:ID,q:text(200)}),
 generation_vault_asset_detail:read('Read one saved own asset with metadata revision; no original-byte/hash or QA assertion.',{asset_id:ID},['asset_id']),
 generation_vault_asset_update:write('Update native saved asset name or own-character tags.',{asset_id:ID,patch:assetPatch},['asset_id','patch']),
 generation_vault_assets_collect:write('Add/remove own assets in one own native collection.',{asset_ids:{...ids,minItems:1},collection_id:ID,remove:{type:'boolean'}},['asset_ids','collection_id','remove']),
 generation_vault_assets_delete:write('Permanently remove selected own native Vault asset records and their files. Retained references are not archived. Requires an explicit destructive call.',{asset_ids:{...ids,minItems:1},confirm_delete:{const:true}},['asset_ids','confirm_delete'],true),
 generation_vault_collections:read('Read own native collections and saved membership counts.',page),
 generation_vault_collection_detail:read('Read one own collection and a bounded saved member page.',{collection_id:ID,...page},['collection_id']),
 generation_vault_collection_create:write('Create one native own Vault collection.',{body:collectionBody},['body']),
 generation_vault_collection_update:write('Rename one native own collection.',{collection_id:ID,body:collectionBody},['collection_id','body']),
 generation_vault_collection_delete:write('Permanently remove one native collection and its own asset memberships; media files remain.',{collection_id:ID,confirm_delete:{const:true}},['collection_id','confirm_delete'],true),
 generation_vault_characters:read('Read saved own native character/reference metadata.',page),
 generation_vault_character_detail:read('Read one saved own native character; reference assets must belong to this same owner.',{character_id:ID},['character_id']),
 generation_vault_character_create:write('Create a native own character using existing own image references.',{body:obj(charFields,['name'])},['body']),
 generation_vault_character_update:write('Update native own character metadata and existing own image references.',{character_id:ID,patch:partial(charFields)},['character_id','patch']),
 generation_vault_character_delete:write('Permanently remove the own native character record. Native behavior retains asset tag IDs; it does not delete media.',{character_id:ID,confirm_delete:{const:true}},['character_id','confirm_delete'],true),
 generation_vault_prompts:read('Read bounded native seed prompts plus this account saved custom/override prompts.',page),
 generation_vault_prompt_detail:read('Read one native saved/seed prompt; external cover URLs omitted.',{prompt_id:ID},['prompt_id']),
 generation_vault_prompt_put:write('Use native prompt upsert for this owner. Global-ID collision with another owner is blocked.',{prompt_id:ID,body:promptBody},['prompt_id','body']),
 generation_vault_settings:read('Read native merged Generate settings and defaults; never credentials or provider model refresh.'),
 generation_vault_settings_update:write('Merge a closed saved native Generate settings patch; does not run a job.',{patch:settings},['patch']),
 generation_vault_jobs_saved:read('Read saved own jobs using native normalization, without GET jobs refresh.',page),
 generation_vault_job_detail:read('Read one saved own job; URLs, diagnostic bodies and unknown secrets are omitted.',{job_id:ID},['job_id']),
 generation_vault_job_delete:write('Delete one native saved job. with_media explicitly deletes owned output media too; it never cancels or retries a provider job.',{job_id:ID,with_media:{type:'boolean'},confirm_delete:{const:true}},['job_id','with_media','confirm_delete'],true),
});
export function fail(code,status=403){throw Object.assign(new Error('The saved native Vault operation was rejected'),{code,status});}
export function validate(schema,value){
 if(schema.const!==undefined&&value!==schema.const)fail('invalid_arguments',400);
 if(schema.enum&&!schema.enum.includes(value))fail('invalid_arguments',400);
 if(schema.type==='object'){
  if(!value||typeof value!=='object'||Array.isArray(value)||Object.getPrototypeOf(value)!==Object.prototype)fail('invalid_arguments',400);
  if(Object.keys(value).some(k=>!Object.hasOwn(schema.properties,k))||schema.required.some(k=>!Object.hasOwn(value,k)))fail('invalid_arguments',400);
  for(const [k,v]of Object.entries(value))validate(schema.properties[k],v);
 }else if(schema.type==='array'){
  if(!Array.isArray(value)||value.length>(schema.maxItems??50)||value.length<(schema.minItems??0)||schema.uniqueItems&&new Set(value).size!==value.length)fail('invalid_arguments',400);
  for(const v of value)validate(schema.items,v);
 }else if(schema.type==='string'){
  if(typeof value!=='string'||value.length>(schema.maxLength??10000)||value.length<(schema.minLength??0)||schema.pattern&&!new RegExp(schema.pattern).test(value)||value.includes('\0'))fail('invalid_arguments',400);
 }else if(schema.type==='integer'&&(!Number.isSafeInteger(value)||value<(schema.minimum??0)||value>(schema.maximum??10000)))fail('invalid_arguments',400);
 else if(schema.type==='boolean'&&typeof value!=='boolean')fail('invalid_arguments',400);
}
export const definitions=()=>Object.entries(TOOLS).map(([name,t])=>({name,description:t.description,inputSchema:structuredClone(t.inputSchema),annotations:{readOnlyHint:t.read,destructiveHint:t.destructive===true,idempotentHint:true,openWorldHint:false},securitySchemes:[{type:'oauth2',scopes:[t.scope]}],_meta:{securitySchemes:[{type:'oauth2',scopes:[t.scope]}]}}));
