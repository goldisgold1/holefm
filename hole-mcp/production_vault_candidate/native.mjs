/** Cold AST extraction of pinned, actual native helpers and route bodies. */
import {readFileSync,lstatSync} from 'node:fs';
import {join} from 'node:path';
import {createRequire} from 'node:module';
import {stripTypeScriptTypes} from 'node:module';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {fail} from './contracts.mjs';
export const sha=v=>createHash('sha256').update(v).digest('hex');
export const PINS=Object.freeze({
 'server/generate.ts':'ab985dc6a66c969c2d48e53c1045dcf5f8acb5cf6dafc240ea9d866f7cd5ac31',
 'server/store.ts':'e208a80b1a0a494ab7dfe7f292a19aef4cdad1d5ca69afc9d27a2b701a5f7332',
 'server/accounts.ts':'d5bb889e20a563c85665f20f5844fe1f1b84b2b815f07b7299bded6a1ac640ab',
 'server/scopes.ts':'7d0539a51081c97475bb78f839c2443c499043ccee5c819125ff759ea03bd633',
 'shared/generate-prompts.json':'8ed1579baf75fe88d7e1110a892f96bcab77138898e2e6dc5025824130f48b38',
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
 const compiled=`(function nativeSaved(env){const {store,mediaDir,thumbDir,join,unlinkSync,readFileSync,nativeGenerateURL,me,z,randomUUID}=env;${selected.join('\n').replaceAll('import.meta.url','nativeGenerateURL')}\nreturn {assets,asset,jobs,settings,prompts,defaults:DEFAULT_SETTINGS,handlers:new Map([${[...found].map(([k,v])=>`[${JSON.stringify(k)},${v}]`).join(',')}])};})`;
 const build=Function('return '+stripTypeScriptTypes(compiled,{mode:'strip'}))();
 const storeModule=await import(pathToFileURL(join(sourceRoot,'server/store.ts')).href);
 const accounts=await import(pathToFileURL(join(sourceRoot,'server/accounts.ts')).href);check();
 return Object.freeze({Store:storeModule.Store,allowed:accounts.allowed,publicUser:accounts.publicUser,z,check,sourcePins:Object.freeze(pins),handlerPins:Object.freeze(functionPins),
  bind:env=>build({...env,z,nativeGenerateURL:pathToFileURL(join(sourceRoot,'server/generate.ts')).href})});
}
