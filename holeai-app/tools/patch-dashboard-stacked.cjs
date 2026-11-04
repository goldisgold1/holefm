// Adds Stacked Mode beside OnlyFans and Fanvue in the retained dashboard bundle (public/demo-app). Idempotent:
// a patched bundle is left alone. The Stacked pages open in HoleAI's host (holeai-bridge.js → src/stacked-workspace.tsx).
// Usage: node tools/patch-dashboard-stacked.cjs [bundle.js]
const fs = require('fs'), path = require('path');
const dir = path.join(__dirname, '..', 'public', 'demo-app', 'assets');
const file = process.argv[2] ?? path.join(dir, fs.readdirSync(dir).find(f => /^index-.*\.js$/.test(f)));
let s = fs.readFileSync(file, 'utf8');
const MARK = '/*holeai-stacked*/';
if (s.includes(MARK)) { console.log('already patched:', path.basename(file)); process.exit(0); }
const LOGO = '"/holeai-stacked-mark.svg"';
const STK = `${MARK}STK=[{key:"st-messages",label:"Messages",icon:"messages",path:"/messages"},{key:"st-fans",label:"Fans",icon:"profile",path:"/fans"},{key:"st-lists",label:"Lists",icon:"collections",path:"/lists"},{key:"st-vault",label:"Vault",icon:"vault",path:"/vault"},{key:"st-posts",label:"Posts",icon:"newpost",path:"/posts"},{key:"st-mass",label:"Mass Messages",icon:"queue",path:"/mass"},{key:"st-earnings",label:"Earnings",icon:"statements",path:"/earnings"},{key:"st-links",label:"Links",icon:"statistics",path:"/links"},{key:"st-memberships",label:"Memberships",icon:"bank",path:"/memberships"},{key:"st-settings",label:"Stacked Settings",icon:"settings",path:"/settings"}]`;
const patches = [
  // Platform from an account id prefix (st_ = Stacked page).
  ['const Cfe=t=>t&&t.startsWith("fv_")?"fanvue":"onlyfans"', 'const Cfe=t=>t&&t.startsWith("st_")?"stacked":t&&t.startsWith("fv_")?"fanvue":"onlyfans"'],
  ['return e||(t.id.startsWith("fv_")?"fanvue":"onlyfans")}', 'return e||(t.id.startsWith("st_")?"stacked":t.id.startsWith("fv_")?"fanvue":"onlyfans")}'],
  // Brand: name, colour and tile mark.
  ['{id:"fanvue",name:"Fanvue",color:"#22c55e",ink:{light:"#15803d",dark:"#4af26a"},logo:Pie,mark:"tile"},', `{id:"fanvue",name:"Fanvue",color:"#22c55e",ink:{light:"#15803d",dark:"#4af26a"},logo:Pie,mark:"tile"},{id:"stacked",name:"Stacked",color:"#f59e0b",ink:{light:"#b45309",dark:"#fbbf24"},logo:${LOGO},mark:"tile"},`],
  ['const c$e={onlyfans:{src:Rie,alt:"OnlyFans"},fanvue:{src:Pie,alt:"Fanvue"}};', `const c$e={onlyfans:{src:Rie,alt:"OnlyFans"},fanvue:{src:Pie,alt:"Fanvue"},stacked:{src:${LOGO},alt:"Stacked"}};`],
  ['iH={onlyfans:"OnlyFans",fanvue:"Fanvue"};', 'iH={onlyfans:"OnlyFans",fanvue:"Fanvue",stacked:"Stacked"};'],
  ['children:i==="onlyfans"||i==="fanvue"?l.jsx(fC,{p:i})', 'children:i==="onlyfans"||i==="fanvue"||i==="stacked"?l.jsx(fC,{p:i})'],
  // Mode list, its pages, the default page and the remembered mode.
  ['SY=[...Nce,...Ece,...FE,...z$],rI=[{key:"onlyfans",label:"OnlyFans",mgmt:"OnlyFans Management"},{key:"fanvue",label:"Fanvue",mgmt:"Fanvue Management"}],J0=t=>t==="fanvue"?z$:FE,ey=t=>t==="fanvue"?"fv-messages":"messages"',
    `${STK},SY=[...Nce,...Ece,...FE,...z$,...STK],rI=[{key:"onlyfans",label:"OnlyFans",mgmt:"OnlyFans Management"},{key:"fanvue",label:"Fanvue",mgmt:"Fanvue Management"},{key:"stacked",label:"Stacked",mgmt:"Stacked Management"}],J0=t=>t==="stacked"?STK:t==="fanvue"?z$:FE,ey=t=>t==="stacked"?"st-messages":t==="fanvue"?"fv-messages":"messages"`],
  ['function TY(){try{return localStorage.getItem("wc-platform")==="fanvue"?"fanvue":"onlyfans"}catch{return"onlyfans"}}', 'function TY(){try{const p=localStorage.getItem("wc-platform");return p==="fanvue"||p==="stacked"?p:"onlyfans"}catch{return"onlyfans"}}'],
  ['const ue={onlyfans:0,fanvue:0};for(const We of t)ue[Bo(We)]++;', 'const ue={onlyfans:0,fanvue:0,stacked:0};for(const We of t)ue[Bo(We)]=(ue[Bo(We)]??0)+1;'],
  // HoleAI's Mass Messages page is wired to Stacked mass messages, so it shows in Stacked Mode too.
  ['.filter(ue=>r==="onlyfans"||!_Y.has(ue.key))', '.filter(ue=>r==="onlyfans"||r==="stacked"||!_Y.has(ue.key))'],
  // Opening a fan's chat from Fan Center lands on that fan in the Stacked inbox.
  ['const kn=We==="fanvue"?"/messages":`/my/chats/chat/${ue}`;', 'const kn=We==="stacked"?`/messages/${ue}`:We==="fanvue"?"/messages":`/my/chats/chat/${ue}`;'],
  // Creator Management: filter pages by their platform, Stacked included.
  ['K.filter(Y=>Y.platform==="Fanvue"==(t==="fanvue"))', 'K.filter(Y=>(Y.platform==="Fanvue"?"fanvue":Y.platform==="Stacked"?"stacked":"onlyfans")===t)'],
  ['children:"Link an OnlyFans or Fanvue page"})]})]})]})}function Z5e', 'children:"Link an OnlyFans or Fanvue page; Stacked pages come from your API key"})]})]})]})}function Z5e'],
];
for (const [from, to] of patches) {
  const count = s.split(from).length - 1;
  if (count !== 1) throw new Error(`Expected one match, found ${count}: ${from.slice(0, 80)}`);
  s = s.replace(from, () => to);
}
const backup = path.join(__dirname, '..', 'output', 'source-backups', `${path.basename(file)}.before-stacked`);
fs.mkdirSync(path.dirname(backup), { recursive: true });
if (!fs.existsSync(backup)) fs.copyFileSync(file, backup);
fs.writeFileSync(file, s);
console.log(`patched ${path.basename(file)} (${patches.length} changes); original kept at ${path.relative(process.cwd(), backup)}`);
