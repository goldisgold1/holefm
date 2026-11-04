// Scores a human test (tools/eval/human-test.ts): the human rate is the share of cards where the owner picked the bot's
// reply as the human one, or could not tell. Prints numbers only.
//   npx tsx tools/eval/human-score.ts <results.json> <key.json>
import {readFileSync,writeFileSync} from 'node:fs';
import {dirname,resolve} from 'node:path';

const [resultsPath,keyPath]=process.argv.slice(2);
if(!resultsPath||!keyPath)throw new Error('Pass <results.json> <key.json>');
const {picks}=JSON.parse(readFileSync(resultsPath,'utf8')) as {picks:Record<string,'A'|'B'|'same'>};
const key=JSON.parse(readFileSync(keyPath,'utf8')) as Record<string,{bot:'A'|'B';her:number;bot_bubbles:number}>;
const ids=Object.keys(picks).filter(id=>key[id]);
const fooled=ids.filter(id=>picks[id]==='same'||picks[id]===key[id].bot).length,unsure=ids.filter(id=>picks[id]==='same').length;
const score={picked:ids.length,of:Object.keys(key).length,humanRate:ids.length?Number((fooled/ids.length).toFixed(3)):0,botPickedAsHuman:fooled-unsure,cantTell:unsure,
  herBubbles:Number((ids.reduce((n,id)=>n+key[id].her,0)/Math.max(1,ids.length)).toFixed(2)),botBubbles:Number((ids.reduce((n,id)=>n+key[id].bot_bubbles,0)/Math.max(1,ids.length)).toFixed(2))};
writeFileSync(resolve(dirname(keyPath),'score.json'),JSON.stringify(score,null,2));
console.log(score);
console.log(`Human rate ${Math.round(score.humanRate*100)}% (target 40%+): the bot passed as you in ${fooled} of ${ids.length} moments.`);
