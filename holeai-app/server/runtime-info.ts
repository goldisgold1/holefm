import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';

export function runtimeInfo(){
  const files=['app.ts','brain.ts','engine.ts','index.ts','model-response.ts','pipeline.ts','playbooks.ts','rules.ts','store.ts','runtime-info.ts','../shared/types.ts','../public/holeai-bridge.js','../src/main.tsx','../src/playground.tsx','../src/brain-inspector.tsx'];
  const hash=createHash('sha256');for(const file of files){hash.update(file);hash.update(readFileSync(resolve(import.meta.dirname,file)));}
  return {sourceHash:hash.digest('hex').slice(0,16),startedAt:Date.now(),pid:process.pid};
}
