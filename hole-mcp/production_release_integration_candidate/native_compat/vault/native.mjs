/** Cold AST extraction of pinned, actual native helpers and route bodies. */
import {readFileSync,lstatSync} from 'node:fs';
import {join} from 'node:path';
import {createRequire} from 'node:module';
import {stripTypeScriptTypes} from 'node:module';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {fail} from '../../../production_vault_candidate/contracts.mjs';
export const sha=v=>createHash('sha256').update(v).digest('hex');
export const PINS=Object.freeze({
 "server/index.ts": "b87bc461ab00228b1909bb431eb65cd72f24c94a315f0d11a130404fe2947289",
 "server/accounts.ts": "4918f7f87d99d14cd9455835e471f0cc467f374e273c5d578c1d1fe764ec3b55",
 "server/app.ts": "10b493f392a20aaa703acccc5a49c0ed92710a6657e30467b416e15d405e6fb0",
 "server/front.ts": "5c0a862a37c813763a7542ab16e3753e455b580376950178603d557a704971e5",
 "server/keys.ts": "ffc7e8f70c9ed11360bffdef1ba95a8f0be4dedcec8754c30ba407e60af95639",
 "server/store.ts": "3232c8635cc6162059bae39a6e271021b6d415df759b01f7f49f94a7c0158a5d",
 "server/generate.ts": "b3ec273efa336d6d75df53d92919500bc44933eb035c57fbb8e884df2d898a75",
 "server/team.ts": "f5202eed23e6ac1fa616c7490b36b12cc04aa635ca2cd39a2d446c445144a945",
 "server/scopes.ts": "7d0539a51081c97475bb78f839c2443c499043ccee5c819125ff759ea03bd633",
 "server/wavespeed.ts": "3cf010d5ce78559d70c3157561d5a3a08c779933a7ad83f91c33663890c6e039",
 "server/lock_fd.py": "5a7672b4bbca8749503579afb44a9dd4447de161b5cc6da55b94628d2f98c8b9",
 "server/native_admission.py": "bc20bf52fb5ae883c687674b5e4ed718fef25cb48835f8b0336e8c1cae427682",
 "server/production-native-writers.mjs": "05e066851428d88722eca15cc4fae0bd0772ead56bdb5e84bb18f311876e5c73",
 "server/production-node-admission.mjs": "5c0e70bb3b849cf8742b058118758c1813e68db3e55134c9c8254508fdc9b9ca",
 "server/production-upload.mjs": "9bc629c6b52683b079155fad187295707d031dc25df25dd9b01c8b4741a36939",
 "server/production-writer-runtime.mjs": "418dcb39374f89b980fea2ffa2d883e9f511d8b308d00905a8ce30751e708287",
 "shared/generate-prompts.json": "8ed1579baf75fe88d7e1110a892f96bcab77138898e2e6dc5025824130f48b38",
 "server/production-request-runtime.mjs": "e5bdb1fd0dbdd2c48c1d55eb58a53e1e500be90fe41068d6ec93d9ee0ecb7d74"
});
const ROUTES=[['get','/api/generate/assets'],['patch','/api/generate/assets/:id'],['post','/api/generate/assets/delete'],['post','/api/generate/assets/collect'],
 ['get','/api/generate/collections'],['post','/api/generate/collections'],['patch','/api/generate/collections/:id'],['delete','/api/generate/collections/:id'],
 ['get','/api/generate/characters'],['post','/api/generate/characters'],['patch','/api/generate/characters/:id'],['delete','/api/generate/characters/:id'],
 ['get','/api/generate/prompts'],['put','/api/generate/prompts/:id'],['get','/api/generate/settings'],['put','/api/generate/settings'],['delete','/api/generate/jobs/:id']];
const key=(m,p)=>m.toUpperCase()+' '+p;
export async function loadNative(sourceRoot,{dependencyRoot=sourceRoot,parserRoot=dependencyRoot,extraPins={}}={}){
 if(Object.keys(extraPins).some(k=>Object.hasOwn(PINS,k)))fail('immutable_native_pins_required',503);
 const pins={...PINS,...extraPins},check=()=>{
  for(const [p,h]of Object.entries(pins)){const file=join(sourceRoot,p);let bytes;
   try{if(lstatSync(file).isSymbolicLink())fail('native_source_changed',503);bytes=readFileSync(file);}catch{fail('native_source_changed',503);}
   if(sha(bytes)!==h)fail('native_source_changed',503);
  }
 };
 check();const require=createRequire(join(dependencyRoot,'package.json')),parser=createRequire(join(parserRoot,'package.json')),ts=parser('typescript'),{z}=require('zod');
 if(typeof ts.createSourceFile!=='function')fail('native_ast_runtime_unavailable',503);
 const source=readFileSync(join(sourceRoot,'server/generate.ts'),'utf8'),ast=ts.createSourceFile('generate.ts',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TS);
 const factory=ast.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='createGenerate');
 const register=factory.body.statements.find(n=>ts.isFunctionDeclaration(n)&&n.name?.text==='register');
 if(!factory||!register)fail('native_shape_changed',503);
 const declaration=(nodes,name)=>{
  for(const n of nodes){if(ts.isFunctionDeclaration(n)&&n.name?.text===name)return n.getText(ast);
   if(ts.isVariableStatement(n)&&n.declarationList.declarations.some(d=>d.name.getText(ast)===name))return n.getText(ast).replace(/^export\s+/,'');}
  fail('native_shape_changed',503);
 };
 const selected=[declaration(ast.statements,'DEFAULT_SETTINGS'),...['file','assets','asset','save','removeMedia','jobs','settings','seed','prompts'].map(n=>declaration(factory.body.statements,n)),
  ...['uid','ids','charBody','checkRefs','settingsBody'].map(n=>declaration(register.body.statements,n))];
 const found=new Map(),functionPins={};
 function walk(n){
  if(ts.isCallExpression(n)&&ts.isPropertyAccessExpression(n.expression)&&n.expression.expression.getText(ast)==='app'&&n.arguments[0]&&ts.isStringLiteral(n.arguments[0])){
   const route=key(n.expression.name.text,n.arguments[0].text);
   if(ROUTES.some(([m,p])=>key(m,p)===route)){
    const callback=n.arguments.at(-1);if(!ts.isArrowFunction(callback))fail('native_shape_changed',503);
    let awaited=false;const visit=x=>{if(ts.isAwaitExpression(x))awaited=true;ts.forEachChild(x,visit);};visit(callback);
    if(awaited)fail('native_handler_became_async',503);
    const original=callback.getText(ast);functionPins[route]=sha(original);found.set(route,original.replace(/^async(?=[\s(])/ ,''));
   }
  }
  ts.forEachChild(n,walk);
 }walk(register);
 if(found.size!==ROUTES.length)fail('native_shape_changed',503);
 const compiled=`(function nativeSaved(env){const {store,mediaDir,thumbDir,join,unlinkSync,readFileSync,nativeGenerateURL,me,z,randomUUID,withNativeAdmissionSync}=env;${selected.join('\n').replaceAll('import.meta.url','nativeGenerateURL')}\nreturn {assets,asset,jobs,settings,prompts,defaults:DEFAULT_SETTINGS,handlers:new Map([${[...found].map(([k,v])=>`[${JSON.stringify(k)},${v}]`).join(',')}])};})`;
 const build=Function('return '+stripTypeScriptTypes(compiled,{mode:'strip'}))();
 const storeModule=await import(pathToFileURL(join(sourceRoot,'server/store.ts')).href);
 const accounts=await import(pathToFileURL(join(sourceRoot,'server/accounts.ts')).href);const writers=await import(pathToFileURL(join(sourceRoot,'server/production-native-writers.mjs')).href);check();
 return Object.freeze({Store:storeModule.Store,allowed:accounts.allowed,publicUser:accounts.publicUser,z,check,sourcePins:Object.freeze(pins),handlerPins:Object.freeze(functionPins),
  bind:env=>build({...env,z,withNativeAdmissionSync:writers.withNativeAdmissionSync,nativeGenerateURL:pathToFileURL(join(sourceRoot,'server/generate.ts')).href})});
}
