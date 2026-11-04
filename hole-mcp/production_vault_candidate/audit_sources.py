"""Read only native source; produce isolated parity and capability inventory."""
from pathlib import Path
import hashlib,json,re,datetime,shutil
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SOURCE=ROOT/'_inspect/holeai'
DESKTOP=Path('C:/Users/Administrator/Documents/New project/creator-chatbot')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
paths=['server/generate.ts','server/store.ts','server/accounts.ts','server/scopes.ts','server/tools.ts','server/app.ts','server/index.ts','shared/generate-prompts.json']
parity={}
for p in paths:
    a,b=SOURCE/p,DESKTOP/p
    if not b.is_file()or sha(a)!=sha(b):raise SystemExit('Current desktop source differs; inspect before freezing: '+p)
    parity[p]={'snapshot_sha256':sha(a),'desktop_sha256':sha(b),'equal':True}
reference=HERE/'native_reference';reference.mkdir(exist_ok=True)
host=DESKTOP/'apps/holeai-tools/host'
for name in ['host.cjs','electron-shim.cjs']:shutil.copyfile(host/name,reference/name)
report={'schema':'native-vault-desktop-parity.v1','observed_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'source_snapshot':'_inspect/holeai','desktop_source':str(DESKTOP),'sources':parity,'vps_current_parity_verified':False,
        'tools_host_source':{name:sha(host/name)for name in ['host.cjs','electron-shim.cjs']},'data_or_config_read':False}
(HERE/'desktop-parity.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
mapped={
 ('GET','/api/generate/assets'):['generation_vault_assets'],('PATCH','/api/generate/assets/:id'):['generation_vault_asset_update'],('POST','/api/generate/assets/delete'):['generation_vault_assets_delete'],('POST','/api/generate/assets/collect'):['generation_vault_assets_collect'],
 ('GET','/api/generate/collections'):['generation_vault_collections','generation_vault_collection_detail'],('POST','/api/generate/collections'):['generation_vault_collection_create'],('PATCH','/api/generate/collections/:id'):['generation_vault_collection_update'],('DELETE','/api/generate/collections/:id'):['generation_vault_collection_delete'],
 ('GET','/api/generate/characters'):['generation_vault_characters','generation_vault_character_detail'],('POST','/api/generate/characters'):['generation_vault_character_create'],('PATCH','/api/generate/characters/:id'):['generation_vault_character_update'],('DELETE','/api/generate/characters/:id'):['generation_vault_character_delete'],
 ('GET','/api/generate/prompts'):['generation_vault_prompts','generation_vault_prompt_detail'],('PUT','/api/generate/prompts/:id'):['generation_vault_prompt_put'],('GET','/api/generate/settings'):['generation_vault_settings'],('PUT','/api/generate/settings'):['generation_vault_settings_update'],('DELETE','/api/generate/jobs/:id'):['generation_vault_job_delete']}
notes={
 '/api/generate/assets/upload':'Native addMedia writes original bytes, image thumbnail and metadata; import/upload is a separate explicit action, not implemented by saved CRUD.',
 '/api/generate/media/:id':'Trusted internal NativeVaultOriginals + Python NativeOriginalStream implemented, with ownership/FD/hash/size proof. No arbitrary HTTP/Range/path passthrough.',
 '/api/generate/media/:id/thumb':'Native stored preview/redirect is not an original-byte/hash/QA proof; preview consumption must use the original handle or separately reviewed typed thumbnail reader.',
 '/api/generate/recipes':'Calls per-user WaveSpeed models; separate provider discovery, excluded from reads.',
 '/api/generate/compose':'Provider submit/upload and chained jobs; separate approved Studio workflow worker, not a saved CRUD action.',
 '/api/generate/run':'Arbitrary native model input/provider run; not exposed by this adapter. Fixed approved workflows are separate.',
 '/api/generate/jobs':'Native GET refreshes providers, downloads outputs and may submit next chain; deliberately replaced by exact saved jobs normalization/detail without refresh.',
 '/api/generate/jobs/:id/retry':'Provider submission and possible spend; separate explicit approved action, not a saved read.'}
rows=[]
for index,line in enumerate((SOURCE/'server/generate.ts').read_text(encoding='utf-8').splitlines(),1):
    m=re.search(r"app\.(get|post|put|patch|delete)\('([^']+)'",line)
    if not m:continue
    method,path=m.group(1).upper(),m.group(2);tools=mapped.get((method,path),[])
    status='implemented_inactive'if tools else'trusted_original_reader_inactive'if path=='/api/generate/media/:id'else'saved_read_replacement_inactive'if method=='GET'and path=='/api/generate/jobs'else'separate_action_or_excluded'
    rows.append({'native_method':method,'native_path':path,'source':f'_inspect/holeai/server/generate.ts:{index}','status':status,'tools':tools,
                 'note':notes.get(path,'Exact native saved route body with stricter owner/index, closed args, CAS, retry/audit and output bounds.')})
for helper in ['jobs','asset','settings','prompts']:
    for index,line in enumerate((SOURCE/'server/generate.ts').read_text(encoding='utf-8').splitlines(),1):
        if re.search(r'(?:const|function) '+helper+r'\b',line):
            rows.append({'native_helper':helper,'source':f'_inspect/holeai/server/generate.ts:{index}','status':'implemented_inactive','tools':['generation_vault_jobs_saved','generation_vault_job_detail']if helper=='jobs'else[], 'note':'Exact cold extracted helper, without createGenerate construction/provider refresh.'});break
for index,line in enumerate((SOURCE/'server/app.ts').read_text(encoding='utf-8').splitlines(),1):
    m=re.search(r"app\.(get|post)\('(/api/generate/[^']+)'",line)
    if m:rows.append({'native_method':m.group(1).upper(),'native_path':m.group(2),'source':f'_inspect/holeai/server/app.ts:{index}','status':'separate_action_or_excluded','tools':[],
                     'note':'Provider model discovery or external publishing/destination scope. No raw platform/key/admin selector exposed by saved Vault CRUD.'})
hosttext=(reference/'host.cjs').read_text(encoding='utf-8')
channels=re.search(r'const WEB_CHANNELS=new Set\(\[(.*?)\]\)',hosttext,re.S).group(1)
for channel in re.findall(r"'([^']+)'",channels):
    rows.append({'native_channel':channel,'source':'production_vault_candidate/native_reference/host.cjs:73','status':'excluded_credential_management'if'key'in channel else'separate_provider_action','tools':[],
                 'note':'Native web host allowlist exists; no child host is started and no generic IPC/provider request is exposed here.'})
for index,line in enumerate(hosttext.splitlines(),1):
    for path in re.findall(r"route === '([^']+)'",line):rows.append({'native_tools_route':path,'source':f'production_vault_candidate/native_reference/host.cjs:{index}','status':'excluded_generic_host_surface','tools':[],
                 'note':'Host environment/events/file/proxy/crypto/conversion route is not a native Vault record capability. No path, URL, key or shell tool is exposed.'})
inventory={'schema':'native-vault-coverage.v1','activation':False,'native_routes_and_helpers':rows,
 'existing_connector_source_examined':['full_shared_patch/connector/hole_mcp/catalog.py','full_shared_patch/connector/hole_mcp/extended.py','full_shared_patch/connector/node_reader.mjs'],
 'runtime_tools_probed':False,'baseline_note':'No live tool probe or activation occurred. Creator-profile asset read candidate remains a separate inactive surface.',
 'native_gaps':['Native gen_prompt PK(kind,id) makes per-user seeded override IDs collide; adapter blocks any foreign existing ID rather than overwriting it. A native key/schema migration is separate.',
 'Native asset/character/job deletion is permanent, not archive. Missing/foreign delete targets block up front rather than native partial swallow-and-continue.',
 'Native tools.ts explicitly leaves ffmpeg/Python/exiftool file editing in desktop. Broad /tools/proxy,/file,/ipc and credential CRUD remain excluded; generation worker owns typed local editing workflows.',
 'Native saved asset metadata has no original SHA or video/audio duration proof. SHA comes only from the guarded original reader; format probe/QA and upload consent are separate.',
 'No approved source-owning Vault writer role/DB/media permission activation is assumed. A gateway process must not gain native workspace RW by installing this library.']}
(HERE/'coverage.json').write_text(json.dumps(inventory,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'source_equal_files':len(parity),'native_entries':len(rows),'host_channels':len(re.findall(r"'([^']+)'",channels)),'vps_parity_verified':False}))
