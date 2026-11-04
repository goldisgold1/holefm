// Her facts (Persona): any subset of the fields saves; unknown fields are refused (owner report 2026-10-11:
// "Her facts were not saved: creatorInfo.studies: Invalid input: expected string, received undefined").
import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {Store} from '../server/store.ts';
import {createApplication} from '../server/app.ts';
import {INITIAL_CONFIG,type Creator} from '../shared/types.ts';

test('Her facts save with only some fields filled, and keep what was saved before',async()=>{
  const store=new Store(':memory:'),{app,engine}=await createApplication(store);await app.ready();
  try{
    const login=await app.inject({method:'POST',url:'/api/auth/setup',headers:{host:'127.0.0.1'},payload:{password:randomUUID()}}),cookie=String(login.headers['set-cookie']).split(';')[0],csrf=login.json().csrf;
    const put=(payload:unknown)=>app.inject({method:'PUT',url:'/api/creators/facts-owner/config',headers:{host:'127.0.0.1',cookie,'x-holeai-csrf':csrf},payload:payload as object});
    const owner:Creator={id:'facts-owner',name:'Scarlett',platform:'Local',revision:1,config:{...INITIAL_CONFIG}};
    store.put('creator',owner.id,owner,owner.id);
    assert.equal((await put({creatorInfo:{age:'21'}})).statusCode,200,'one field is enough');
    assert.equal((await put({creatorInfo:{age:'21',pets:'a grey cat called mochi',never:''}})).statusCode,200,'an empty field is fine');
    assert.deepEqual(engine.creator(owner.id).config.creatorInfo,{age:'21',pets:'a grey cat called mochi',never:''});
    assert.equal((await put({creatorInfo:{shoeSize:'38'}})).statusCode,400,'unknown fields are refused');
  }finally{await app.close();store.close();}
});
