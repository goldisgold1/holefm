/** Imports only actual pure native account/scopes/company modules after pins. */
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {fail,sha} from './common.mjs';

export const NATIVE_PINS=Object.freeze({
  accounts:'d5bb889e20a563c85665f20f5844fe1f1b84b2b815f07b7299bded6a1ac640ab',
  scopes:'7d0539a51081c97475bb78f839c2443c499043ccee5c819125ff759ea03bd633',
  company:'b77dfac0fefaaf352ddeab7f6df58926ea382db6c958e2643b7a9d44692d5ca1',
});
export class PinnedNativePolicy{
  constructor({holeaiSource,companySource}={}){this.paths={accounts:join(holeaiSource??'', 'server/accounts.ts'),scopes:join(holeaiSource??'','server/scopes.ts'),company:companySource};}
  assertSources(){
    for(const [key,path] of Object.entries(this.paths)){
      let raw;try{raw=readFileSync(path);}catch{fail('native_policy_source_unavailable',503);}
      if(sha(raw)!==NATIVE_PINS[key])fail('native_policy_source_changed',503);
    }
  }
  async load(){
    this.assertSources();
    const [accounts,company]=await Promise.all([import(pathToFileURL(this.paths.accounts).href),import(pathToFileURL(this.paths.company).href)]);
    return Object.freeze({allowed:accounts.allowed,publicUser:accounts.publicUser,isCompanyRecord:company.isCompanyRecord,
      assertSources:()=>this.assertSources()});
  }
}
