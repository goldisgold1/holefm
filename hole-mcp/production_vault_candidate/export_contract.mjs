/** Source-only contract/AST evidence, no native DB/app/provider construction. */
import {writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {definitions,TOOLS} from './contracts.mjs';
import {loadNative} from './native.mjs';
const HERE=fileURLToPath(new URL('./',import.meta.url)),ROOT=fileURLToPath(new URL('../',import.meta.url)),DEPS=process.env.VAULT_FIXTURE_DEPENDENCY_ROOT??join(ROOT,'full_shared_patch/self');
const native=await loadNative(join(ROOT,'_inspect/holeai'),{dependencyRoot:DEPS,parserRoot:join(ROOT,'full_shared_patch/self')});
writeFileSync(join(HERE,'tool-contract.json'),JSON.stringify({schema:'native-vault-tools.v1',activation:false,tools:definitions(),scopes:['generation.vault.read','generation.vault.write','generation.vault.delete'],native_source_pins:native.sourcePins,native_handler_sha256:native.handlerPins},null,2)+'\n');
writeFileSync(join(ROOT,'production_vault_transport_candidate/tool-schemas.json'),JSON.stringify(TOOLS,null,2)+'\n');
console.log(JSON.stringify({tools:Object.keys(TOOLS).length,native_handler_pins:Object.keys(native.handlerPins).length,active:false}));
