// The cloud server's own domain (owner 2026-10-12: ai.holeacquisition.com behind Caddy on the same VPS).
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';

const HOST='ai.example.test';
async function app(){const store=new Store(':memory:'),built=await createApplication(store,{publicHost:`${HOST}, other.example.test`});await built.app.ready();return {...built,close:async()=>{await built.app.close();store.close();}};}

test('the public domain is served only through the local HTTPS proxy, with Secure cookies and an https origin',async()=>{
  const f=await app();
  try{
    const local={host:HOST},remote='203.0.113.9';
    assert.equal((await f.app.inject({method:'GET',url:'/api/auth/status',headers:local,remoteAddress:'127.0.0.1'})).statusCode,200,'through Caddy on the same machine');
    assert.equal((await f.app.inject({method:'GET',url:'/api/auth/status',headers:local,remoteAddress:remote})).statusCode,403,'never straight from the internet');
    assert.equal((await f.app.inject({method:'GET',url:'/api/auth/status',headers:{host:'other.example.test'},remoteAddress:'127.0.0.1'})).statusCode,200,'a second address works too');
    assert.equal((await f.app.inject({method:'GET',url:'/api/auth/status',headers:{host:'evil.example'},remoteAddress:'127.0.0.1'})).statusCode,403,'another domain is refused');
    const setup=await f.app.inject({method:'POST',url:'/api/auth/setup',headers:{...local,origin:`https://${HOST}`},remoteAddress:'127.0.0.1',payload:{password:randomUUID()}});
    assert.equal(setup.statusCode,200);assert.match(String(setup.headers['set-cookie']),/;\s*Secure/i);
    assert.equal((await f.app.inject({method:'POST',url:'/api/auth/login',headers:{...local,origin:`http://${HOST}`},remoteAddress:'127.0.0.1',payload:{password:'x'}})).statusCode,403,'plain http origin is refused');
    const pc=await f.app.inject({method:'POST',url:'/api/auth/login',headers:{host:'127.0.0.1:8787'},payload:{password:'wrong'}});
    assert.notEqual(pc.statusCode,403,'this PC still works as before');
  }finally{await f.close();}
});
