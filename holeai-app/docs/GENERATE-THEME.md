# Generate mode (HoleA.I desktop app) → HoleAI chatting theme

**App:** `Documents/Hole AI` (hole-ai-desktop v1.4.30, Electron + React + Tailwind). It already uses TikTok Sans, our font.

**Its colours today** (counted in `src/App.tsx`, 3,936 classNames):

| Palette | Uses | What it is |
|---|---|---|
| zinc | about 4,600 | surfaces, borders, text |
| sky | about 415 | accents |
| violet | about 260 | second accent |
| emerald, red, amber | about 260 each | ok, error, warning |
| black / white | about 350 | page and contrast |

## The change: one file, every screen
Remap those palettes in `tailwind.config.js` to the dashboard's dark tokens. The class names stay, so the 28,000-line App.tsx is untouched and it is undone by reverting one file.

```js
// tailwind.config.js (theme.extend.colors): the HoleAI chatting theme's dark tokens
const blue={50:'#e6f7fe',100:'#c2ecfc',200:'#8fdcf9',300:'#5ccdf6',400:'#29bef3',500:'#00aff0',600:'#008cc0',700:'#006990',800:'#004660',900:'#002330',950:'#00151d'};
module.exports={content:['./index.html','./src/**/*.{js,ts,jsx,tsx}'],theme:{extend:{colors:{
  zinc:{50:'#f7f7f8',100:'#e1e4e8',200:'#c9ced4',300:'#adb3ba',400:'#8b949e',500:'#6e7681',600:'#4f555b',700:'#40454a',800:'#31363b',900:'#1a1a1a',950:'#141414'},
  sky:blue, violet:blue,                       // one accent, the dashboard's blue
  emerald:{300:'#85e89d',400:'#34d058',500:'#28a745',600:'#22863a',700:'#176f2c'}, // good
  red:{300:'#f97583',400:'#ea4a5a',500:'#d73a49',600:'#cb2431',700:'#b31d28'},       // danger
  amber:{300:'#ffdf5d',400:'#d29922',500:'#b08800',600:'#9a6700',700:'#735c0f'},     // warning
}}},plugins:[]};
```

Plus the app's root background: the shell gradient `linear-gradient(to bottom,#4a4616,#0a1423)` behind a `#141414` content card with 16px corners, as in the chatting dashboard.

## Checking it together (about 15 minutes)
1. Make sure Codex is not working in `Documents/Hole AI`, then apply the config on a new git branch.
2. `npm run dev`, then go through Generate, Inpaint Lab, the prompt writer and the sanitizer next to the chatting dashboard.
3. Fix anything the remap misses (hard-coded hex colours, if any), then build a release the usual way.
