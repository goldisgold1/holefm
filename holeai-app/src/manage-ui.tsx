// Management pages, one clean look (owner 2026-10-13: "we need all of our management uis to be clean like that, it's vibe coded
// rn", Fanvue as the model): a quiet page header, pill toolbars, white cards with a hairline border, light tables, media grids
// like the Vault window, stat tiles and a detail panel of cards. Every Stacked and Telegram Management page sits inside
// `.stk.mg`, so these rules restyle their shared pieces in one place, on the dashboard's own colour tokens.
export function ManageStyles(){
  return <style>{`
    #holeai-extension-host .mg{--mg-line:rgb(var(--border-rgb)/.9);--mg-soft:rgb(var(--muted-rgb)/.6);--c-selling:#22c55e;--c-ladder:#eab308;--c-pacing:#06b6d4;--c-chat:var(--sec,#6366f1)}
    #holeai-extension-host .mg .stk-head{align-items:center;padding:22px 24px 4px}
    #holeai-extension-host .mg .stk-head-ic{width:40px;height:40px;border-radius:12px;box-shadow:none}
    #holeai-extension-host .mg .stk-head h1{margin:0 0 2px;font-size:22px;font-weight:700;letter-spacing:-.015em}
    #holeai-extension-host .mg .stk-head p{font-size:12.5px}
    #holeai-extension-host .mg .stk-preview{border:0;border-radius:999px;min-height:32px;padding:0 14px;background:color-mix(in srgb,var(--warn) 13%,transparent);color:color-mix(in oklab,var(--warn) 80%,var(--text));font-weight:600}
    #holeai-extension-host .mg .stk-notice{margin:12px 24px 0;padding:10px 14px;border:0;border-radius:12px;background:color-mix(in srgb,var(--c-chat) 9%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-chat) 22%,transparent);font-size:12.5px}
    #holeai-extension-host .mg .stk-pad{padding:16px 24px 32px}
    #holeai-extension-host .mg .stk-split{padding:16px 24px 24px;gap:16px}
    #holeai-extension-host .mg .stk-split>.stk-main{padding-right:0}
    /* Toolbars: a search field, pill tabs and pill selects in one row. */
    #holeai-extension-host .mg .stk-toolbar{gap:8px;margin-bottom:14px}
    #holeai-extension-host .mg .stk-toolbar>input,#holeai-extension-host .mg .mg-search{height:38px;min-height:0;padding:0 14px;border:0;border-radius:12px;background:var(--mg-soft);box-shadow:none;font-size:13px}
    #holeai-extension-host .mg .stk-toolbar>input:focus{background:var(--card);box-shadow:inset 0 0 0 1.5px var(--c-chat);outline:none}
    #holeai-extension-host .mg .stk-toolbar>select,#holeai-extension-host .mg .stk-toolbar>button{height:36px;min-height:0;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .stk-toolbar>select{width:auto!important;flex:none;padding:0 30px 0 14px}
    #holeai-extension-host .mg .stk-toolbar>button{flex:none;width:auto}
    #holeai-extension-host .mg .stk-toolbar>input{flex:1;min-width:180px;width:auto!important}
    #holeai-extension-host .mg .stk-side select,#holeai-extension-host .mg .stk-side .stk-toolbar>select{flex:1;width:auto}
    #holeai-extension-host .mg .stk-tabs{gap:2px;padding:3px;border:0;border-radius:999px;background:var(--mg-soft)}
    #holeai-extension-host .mg .stk-tabs button{min-height:0;height:30px;padding:0 14px;border:0;border-radius:999px;background:transparent;color:var(--muted);font-size:12.5px;font-weight:500}
    #holeai-extension-host .mg .stk-tabs button.active{background:var(--card);color:var(--text);font-weight:600;box-shadow:0 1px 2px rgb(0 0 0/.12)}
    /* Cards. */
    #holeai-extension-host .mg .card{margin:0 0 14px;padding:18px 20px;border:0;border-radius:16px;background:var(--card);box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .card>h2,#holeai-extension-host .mg .card .v3-heading h2{margin:0 0 4px;font-size:16px;font-weight:650;letter-spacing:-.01em}
    #holeai-extension-host .mg .card h3{margin:18px 0 8px;font-size:11.5px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;color:var(--muted)}
    #holeai-extension-host .mg .card>p.muted{margin:0 0 14px;font-size:12.5px}
    #holeai-extension-host .mg .card label{font-size:12px;color:var(--muted);font-weight:500}
    #holeai-extension-host .mg .card :is(input:not([type=checkbox]):not([type=radio]):not([type=range]),select,textarea){border-radius:10px;font-size:13px}
    #holeai-extension-host .mg .card label.check{color:var(--text);font-size:12.5px}
    #holeai-extension-host .mg .card>button.primary,#holeai-extension-host .mg .stk-form>button.primary{min-height:38px;padding:0 20px;border-radius:999px;font-weight:600}
    #holeai-extension-host .mg .stk-cols{gap:16px}
    #holeai-extension-host .mg .stk-form{position:sticky;top:0}
    #holeai-extension-host .mg .stk-fieldset{margin:12px 0;padding:10px 14px;border:0;border-radius:12px;background:rgb(var(--muted-rgb)/.45)}
    #holeai-extension-host .mg .stk-fieldset legend{float:left;width:100%;margin:0 0 6px;padding:0;font-size:11.5px;font-weight:600;letter-spacing:.04em;text-transform:uppercase}
    /* Tables: a light header, roomy rows, a soft hover. */
    #holeai-extension-host .mg .mg-table-card{padding:4px 0 0;overflow:hidden}
    #holeai-extension-host .mg .stk-table{width:100%;border-collapse:separate;border-spacing:0;font-size:12.5px}
    #holeai-extension-host .mg .stk-table th{padding:10px 14px;border-bottom:1px solid var(--mg-line);background:transparent;color:var(--muted);font-size:11px;font-weight:600;letter-spacing:.05em;text-transform:uppercase;text-align:left;white-space:nowrap}
    #holeai-extension-host .mg .stk-table td{padding:11px 14px;border-bottom:1px solid rgb(var(--border-rgb)/.55);vertical-align:middle}
    #holeai-extension-host .mg .stk-table tbody tr:last-child td{border-bottom:0}
    #holeai-extension-host .mg .stk-table td b{font-weight:600}
    #holeai-extension-host .mg .stk-table td small{color:var(--muted);font-size:11.5px}
    #holeai-extension-host .mg .stk-table tbody tr:hover{background:rgb(var(--muted-rgb)/.35)}
    #holeai-extension-host .mg .stk-table tr.active{background:color-mix(in srgb,var(--c-chat) 8%,transparent)}
    #holeai-extension-host .mg .stk-table .pill{display:inline-flex;align-items:center;height:22px;padding:0 9px;border:0;border-radius:999px;background:rgb(var(--muted-rgb));font-size:11px;font-weight:600;text-transform:capitalize}
    #holeai-extension-host .mg .stk-table .pill.stk-status-active,#holeai-extension-host .mg .pill.mg-good{background:color-mix(in srgb,var(--good) 14%,transparent);color:var(--good)}
    #holeai-extension-host .mg .stk-table .pill:is(.stk-status-canceled,.stk-status-past_due),#holeai-extension-host .mg .pill.mg-bad{background:color-mix(in srgb,var(--danger) 12%,transparent);color:var(--danger)}
    #holeai-extension-host .mg .stk-table .pill.stk-status-expiring,#holeai-extension-host .mg .pill.mg-warn{background:color-mix(in srgb,var(--warn) 14%,transparent);color:var(--warn)}
    #holeai-extension-host .mg .stk-row-actions button{min-height:28px;padding:0 11px;border-radius:999px;font-size:11.5px}
    #holeai-extension-host .mg .card .stk-table{margin-top:12px}
    #holeai-extension-host .mg .mg-fan{display:flex;align-items:center;gap:10px;min-width:0}
    #holeai-extension-host .mg .mg-fan>span:last-child{display:flex;flex-direction:column;min-width:0}
    #holeai-extension-host .mg .mg-money{font-weight:650;font-variant-numeric:tabular-nums}
    /* The detail panel beside a table: a stack of cards like the inbox's Tools. */
    #holeai-extension-host .mg .stk-side{width:360px;padding:0;border:0;border-radius:16px;background:color-mix(in srgb,rgb(var(--muted-rgb)) 30%,var(--card));box-shadow:inset 0 0 0 1px var(--mg-line);display:flex;flex-direction:column}
    #holeai-extension-host .mg .stk-side>.v3-heading{display:flex;align-items:center;justify-content:space-between;padding:16px 16px 6px;margin:0}
    #holeai-extension-host .mg .stk-side>.v3-heading h2{margin:0;font-size:16px;font-weight:700}
    #holeai-extension-host .mg .stk-side>.v3-heading button{display:grid;place-items:center;width:30px;height:30px;min-height:0;padding:0;border:0;border-radius:50%;background:rgb(var(--muted-rgb))}
    #holeai-extension-host .mg .mg-side-body{display:flex;flex-direction:column;gap:10px;padding:8px 12px 16px;overflow-y:auto}
    #holeai-extension-host .mg .stk-side>:not(.v3-heading):not(.mg-side-body){margin-left:16px;margin-right:16px}
    #holeai-extension-host .mg .stk-people li{padding:9px 0;font-size:12.5px}
    /* Media grids (Vault, posts). */
    #holeai-extension-host .mg .stk-grid{grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:12px}
    #holeai-extension-host .mg .stk-asset{padding:0;border:0;border-radius:14px;background:transparent}
    #holeai-extension-host .mg .stk-asset .stk-thumb{border:0;border-radius:14px;background:rgb(var(--muted-rgb))}
    #holeai-extension-host .mg .stk-asset figcaption{padding:7px 2px 0}
    #holeai-extension-host .mg .stk-asset figcaption b{font-size:12.5px}
    #holeai-extension-host .mg .stk-asset figcaption small{font-size:11px;color:var(--muted)}
    #holeai-extension-host .mg .stk-asset-x{top:8px;right:8px;display:grid;place-items:center;width:26px;height:26px;min-height:0;padding:0;border:0;border-radius:50%;background:rgb(0 0 0/.55);color:#fff}
    #holeai-extension-host .mg .stk-uploads li{border:0;border-radius:10px;background:var(--mg-soft)}
    /* AI selling rows. */
    #holeai-extension-host .mg .stk-ai-sell-head{padding:14px 18px}
    #holeai-extension-host .mg .stk-ai-sell-head button{min-height:34px;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .stk-ai-row{padding:12px;border:0;border-radius:14px;background:var(--card);box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .stk-ai-row.on{box-shadow:inset 0 0 0 1.5px color-mix(in srgb,var(--good) 55%,transparent)}
    #holeai-extension-host .mg .stk-ai-row .stk-thumb{border:0;border-radius:10px}
    /* Stat tiles and bars (Earnings). */
    #holeai-extension-host .mg .stk-stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:14px}
    #holeai-extension-host .mg .stk-stats .card{display:flex;flex-direction:column;gap:2px;margin:0;padding:16px 18px}
    #holeai-extension-host .mg .stk-stats .card small:first-child{font-size:11px;font-weight:600;letter-spacing:.05em;color:var(--muted)}
    #holeai-extension-host .mg .stk-stats .card strong{font-size:26px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
    #holeai-extension-host .mg .stk-stats .card:first-child{background:color-mix(in srgb,var(--c-selling) 7%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-selling) 28%,transparent)}
    #holeai-extension-host .mg .stk-bar{grid-template-columns:130px 1fr 90px;font-size:12.5px}
    #holeai-extension-host .mg .stk-bar i{height:10px;border-radius:5px;background:linear-gradient(90deg,var(--c-selling),color-mix(in srgb,var(--c-selling) 60%,#06b6d4))}
    /* Posts list, tiers. */
    #holeai-extension-host .mg .stk-posts li{padding:14px;border:0;border-radius:14px;background:var(--card);box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .stk-posts li>button{min-height:30px;border-radius:999px;font-size:12px}
    #holeai-extension-host .mg .stk-posts .stk-thumb{border:0;border-radius:12px}
    #holeai-extension-host .mg .stk-tier{padding:12px 0;border-bottom:1px solid rgb(var(--border-rgb)/.6)}
    #holeai-extension-host .mg .stk-tier small{color:var(--muted);font-size:12px}
    #holeai-extension-host .mg .stk-inline button{min-height:28px;border-radius:999px}
    /* The media tray in forms (posts, links): "+" then the picked items, like the message box. */
    #holeai-extension-host .mg .mg-tray{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:10px 0}
    #holeai-extension-host .mg .mg-tray .cx-add,#holeai-extension-host .mg .mg-tray .cx-thumb{width:68px;height:68px}
    #holeai-extension-host .mg .mg-tray small{color:var(--muted);font-size:12px}
    /* Mass messages: list chips for the audience, the reach, when, and the message box. */
    #holeai-extension-host .mg .mg-chips{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .mg .mg-chips button{display:inline-flex;align-items:center;gap:6px;min-height:0;height:32px;padding:0 12px;border:0;border-radius:999px;background:rgb(var(--muted-rgb));color:var(--text);font-size:12.5px;font-weight:600}
    #holeai-extension-host .mg .mg-chips button em{font-style:normal;font-size:11px;opacity:.6;font-variant-numeric:tabular-nums}
    #holeai-extension-host .mg .mg-chips button.on{background:var(--text);color:var(--card)}
    #holeai-extension-host .mg .mg-chips button.on.out{background:color-mix(in srgb,var(--danger) 14%,transparent);color:var(--danger)}
    #holeai-extension-host .mg .mg-reach{display:flex;align-items:center;gap:7px;margin:12px 0 0;padding:9px 12px;border-radius:10px;background:color-mix(in srgb,var(--c-chat) 8%,var(--card));font-size:12.5px;font-weight:600}
    #holeai-extension-host .mg .mg-reach.bad{background:color-mix(in srgb,var(--danger) 10%,var(--card));color:var(--danger)}
    #holeai-extension-host .mg .mg-when{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    #holeai-extension-host .mg .mg-when input{width:auto!important;height:34px;min-height:0;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .mg-box{margin:14px -6px -4px}
    #holeai-extension-host .mg .mg-box .cx{padding:0 6px 4px;background:transparent}
    #holeai-extension-host .mg .mg-box .cx-box textarea{min-height:84px}
    #holeai-extension-host .mg .mg-drafts{display:flex;flex-direction:column;gap:8px;margin:14px 0 0;padding:12px;border-radius:12px;background:color-mix(in srgb,var(--c-chat) 7%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-chat) 18%,transparent)}
    #holeai-extension-host .mg .mg-drafts-head{display:flex;align-items:center;gap:6px;flex-wrap:wrap;font-size:13px}
    #holeai-extension-host .mg .mg-drafts-head svg{color:var(--c-chat)}#holeai-extension-host .mg .mg-drafts-head small{color:var(--muted);font-size:11.5px}
    #holeai-extension-host .mg .mg-drafts-row{display:flex;gap:6px;min-width:0}
    #holeai-extension-host .mg .mg-drafts-row select{width:auto!important;flex:none;height:34px;min-height:0;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .mg-drafts-row input{flex:1;min-width:0;width:auto!important;height:34px;min-height:0;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .mg-drafts-row button{flex:none;height:34px;min-height:0;padding:0 14px;border-radius:999px;font-size:12.5px}
    #holeai-extension-host .mg .mg-drafts .stk-draft{border:0;border-radius:12px;background:var(--card);box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .mg-drafts>button:not(.stk-draft){min-height:32px;border-radius:999px;font-size:12.5px}
    /* Tracking links: totals, the chart with its legend, the breakdown. */
    #holeai-extension-host .mg .mg-kpis{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-bottom:14px}
    #holeai-extension-host .mg .mg-kpi{display:flex;flex-direction:column;gap:4px;padding:16px 18px;border-radius:16px;background:var(--card);box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .mg-kpi span{font-size:12.5px;font-weight:600;color:var(--muted)}
    #holeai-extension-host .mg .mg-kpi b{font-size:26px;font-weight:700;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
    #holeai-extension-host .mg .mg-kpi.sales{background:color-mix(in srgb,var(--c-selling) 7%,var(--card));box-shadow:inset 0 0 0 1px color-mix(in srgb,var(--c-selling) 28%,transparent)}
    #holeai-extension-host .mg .mg-chart{padding:14px 18px 10px}
    #holeai-extension-host .mg .mg-chart-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px}
    #holeai-extension-host .mg .mg-chart-head select{width:auto!important;height:32px;min-height:0;padding:0 28px 0 12px;border-radius:999px;font-size:12.5px;font-weight:600}
    #holeai-extension-host .mg .mg-legend{display:flex;flex-wrap:wrap;gap:6px}
    #holeai-extension-host .mg .mg-legend button{display:inline-flex;align-items:center;gap:6px;min-height:0;height:28px;padding:0 11px;border:0;border-radius:999px;background:rgb(var(--muted-rgb)/.7);color:var(--text);font-size:12px;font-weight:500}
    #holeai-extension-host .mg .mg-legend button i{width:8px;height:8px;border-radius:50%}
    #holeai-extension-host .mg .mg-legend button.off{opacity:.45;text-decoration:line-through}
    #holeai-extension-host .mg .mg-card-title{padding:12px 16px 4px}#holeai-extension-host .mg .mg-card-title h2{margin:0;font-size:15px;font-weight:650}
    #holeai-extension-host .mg .mg-dot{flex:none;width:9px;height:9px;border-radius:50%}
    #holeai-extension-host .mg .mg-track-form{padding:16px 18px}
    #holeai-extension-host .mg .mg-track-fields{display:grid;grid-template-columns:1fr 1.4fr auto;gap:10px;align-items:end}
    #holeai-extension-host .mg .mg-track-fields label{margin:0}
    #holeai-extension-host .mg .mg-track-fields button{min-height:38px;padding:0 20px;border-radius:999px}
    #holeai-extension-host .mg .stk-row-actions button svg{display:block}
    @media(max-width:900px){#holeai-extension-host .mg .mg-kpis{grid-template-columns:1fr 1fr}#holeai-extension-host .mg .mg-track-fields{grid-template-columns:1fr}}
    /* Empty states. */
    #holeai-extension-host .mg .stk-empty{margin:4px 0;padding:48px 16px;border-radius:16px;background:rgb(var(--muted-rgb)/.3)}
    /* Telegram pages. */
    #holeai-extension-host .mg .tgm-item{border:0;border-radius:14px;box-shadow:inset 0 0 0 1px var(--mg-line)}
    #holeai-extension-host .mg .tgm-item.on{box-shadow:inset 0 0 0 1.5px color-mix(in srgb,var(--good) 55%,transparent)}
    #holeai-extension-host .mg .stk-main.stk-pad>.card:first-child{margin-top:0}
    @media(max-width:1100px){#holeai-extension-host .mg .stk-side{width:320px}}
    @media(max-width:760px){
      #holeai-extension-host .mg .stk-head{padding:14px 12px 2px}
      #holeai-extension-host .mg .stk-pad,#holeai-extension-host .mg .stk-split{padding:12px 12px 24px}
      #holeai-extension-host .mg .stk-split{flex-direction:column}
      #holeai-extension-host .mg .stk-side{width:auto}
      #holeai-extension-host .mg .stk-stats{grid-template-columns:1fr 1fr}
      #holeai-extension-host .mg .stk-form{position:static}
    }
  `}</style>;
}
