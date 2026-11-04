/** Native schema constructor allowed only for disposable offline fixture roots. */
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {loadNative} from '../../production_vault_candidate/native.mjs';
const x=JSON.parse(readFileSync(0,'utf8'));if(!x.root.includes('production_vault_transport_candidate')||!x.root.includes('_test_tmp'))throw Error('Fixture root only');
const native=await loadNative(x.sourceRoot,{dependencyRoot:x.dependencyRoot,parserRoot:x.parserRoot}),store=new native.Store(join(x.root,'workspace.sqlite'));
mkdirSync(join(x.root,'generate'));mkdirSync(join(x.root,'generate/media'));mkdirSync(join(x.root,'generate/thumbs'));
for(const r of x.records)store.put(r.kind,r.id,r.data,r.creator??'');
const bytes=Buffer.from('NATIVE-ORIGINAL-VIDEO-'.repeat(8000)),id=randomUUID(),asset={id,userId:'v',kind:'video',source:'uploaded',name:'Owned source clip',mime:'video/mp4',ext:'mp4',size:bytes.length,createdAt:Date.now(),characterIds:[],collectionIds:[]};
store.put('gen_asset',id,asset,'v');writeFileSync(join(x.root,'generate/media',id+'.mp4'),bytes);store.close();console.log(JSON.stringify({asset_id:id,bytes:bytes.length}));
