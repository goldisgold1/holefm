// Generate → Tools (owner 2026-10-12): the Hole AI desktop app's tools on the web. Only its AI-API handlers answer the page;
// tools that work on files stay in the desktop app; the proxy reaches only the AI APIs; the page needs a sign-in.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {toolsHost} from '../server/tools.ts';

const PW='owner-password-123';
test('the Tools host answers only signed-in API calls, refuses desktop-only tools and non-API addresses',async()=>{
  const dir=mkdtempSync(join(tmpdir(),'holeai-tools-test-')),store=new Store(':memory:'),{app}=await createApplication(store);
  const tools=toolsHost(resolve(import.meta.dirname,'..'),dir);tools.register(app);await app.ready();
  try{
    await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const login=await app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1'},payload:{password:PW}});
    const cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const as=(method:string,url:string,payload?:unknown,extra:Record<string,string>={})=>app.inject({method:method as any,url,headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf,'content-type':'application/json',...extra},payload:payload===undefined?undefined:JSON.stringify(payload)});

    assert.equal((await app.inject({method:'GET',url:'/api/generate/tools/env',headers:{host:'127.0.0.1'}})).statusCode,401,'signed out');
    assert.equal((await app.inject({method:'GET',url:'/generate/tools/',headers:{host:'127.0.0.1'}})).statusCode,302,'the page sends a signed-out visitor to sign in');

    const env=(await as('GET','/api/generate/tools/env')).json();
    assert.equal(env.mainError,'','the desktop main process loads');
    assert.ok(env.handlers.includes('hole-ai-openai-responses'));
    assert.ok(!('ffmpegPath' in env),'no program paths on the web');

    const desktop=(await as('POST','/api/generate/tools/ipc/hole-ai-reel-finisher-run',{args:[{}]})).json();
    assert.equal(desktop.error.code,'DESKTOP_ONLY','file tools stay in the desktop app');
    assert.equal((await as('POST','/api/generate/tools/fs',{fn:'readFileSync',args:['/etc/passwd']})).statusCode,404,'no file access from the page');
    assert.equal((await as('POST','/api/generate/tools/proc/sync',{cmd:'python',args:['-c','1']})).statusCode,404,'no programs from the page');

    const local=await as('POST',`/api/generate/tools/proxy?url=${encodeURIComponent('http://127.0.0.1:8787/api/creators')}`,undefined,{'x-proxy-method':'GET'});
    assert.equal(local.statusCode,400,'never this machine');
    const other=await as('POST',`/api/generate/tools/proxy?url=${encodeURIComponent('https://example.com/')}`,undefined,{'x-proxy-method':'GET'});
    assert.equal(other.statusCode,400,'only the AI APIs');
    assert.match(other.json().error.message,/reach only their AI APIs/);
  }finally{tools.stop();await app.close();store.close();rmSync(dir,{recursive:true,force:true});}
});
