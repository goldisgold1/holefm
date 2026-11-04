// Before going public (launch list): the reference snapshots, demo pages and their images need a sign-in; what the sign-in
// screen itself loads (the app, its icons, the bridge) stays open.
import test from 'node:test';
import assert from 'node:assert/strict';
import {resolve} from 'node:path';
import staticFiles from '@fastify/static';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';

const PW='owner-password-123';
test('reference snapshots and demo pages need a sign-in; the sign-in screen\'s own files do not',async()=>{
  const store=new Store(':memory:'),{app}=await createApplication(store);
  await app.register(staticFiles,{root:resolve(import.meta.dirname,'..','public')});await app.ready();
  try{
    const get=(url:string,cookie?:string)=>app.inject({method:'GET',url,headers:{host:'127.0.0.1',...(cookie?{cookie}:{})}});
    for(const url of ['/reference/index.html','/demo/index.html','/demo.html','/reference/html/010-onlyfans-ai-mode-default.html'])
      assert.equal((await get(url)).statusCode,401,`${url}: signed out`);
    for(const url of ['/favicon.ico','/holeai-bridge.js','/manifest.webmanifest'])assert.equal((await get(url)).statusCode,200,`${url}: the sign-in screen needs it`);
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const cookie=String(login.headers['set-cookie']).split(';')[0];
    assert.equal((await get('/reference/index.html',cookie)).statusCode,200,'signed in: open');
    assert.equal((await get('/referenced-but-not-reference.txt')).statusCode,404,'only those folders are gated');
  }finally{await app.close();store.close();}
});
