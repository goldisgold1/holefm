/** Load reviewed, current Self domain definitions without running its boot footer. */
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createRequire} from 'node:module';

const cached=new Map();
export async function loadSelfDomain(app) {
  if(cached.has(app)) return cached.get(app);
  let source=readFileSync(join(app,'out/server/index.js'),'utf8');
  const marker='\nconst config = loadConfig();';
  if(source.indexOf(marker)<0||source.indexOf(marker)!==source.lastIndexOf(marker))
    throw Object.assign(new Error('Self domain loader requires review for this release'),{code:'domain_version_changed',status:503});
  source=source.slice(0,source.indexOf(marker));
  const require=createRequire(join(app,'package.json'));
  source=source.replace(/from "(zod|openai)"/g,(_m,name)=>'from '+JSON.stringify(pathToFileURL(require.resolve(name)).href));
  source+='\nexport {AppDatabase, PlanningService, ENTITY_TABLES, parseRow, calendarFields, isCompanyRecord, PROGRESSION_MIGRATION_KEY, AccountingService, HudService, RESISTANCE_TYPES};\n//# sourceURL=hole-mcp-self-domain.js\n';
  const domain=await import('data:text/javascript;base64,'+Buffer.from(source).toString('base64'));
  cached.set(app,domain);return domain;
}
