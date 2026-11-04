/** The tools render in the retained iframe. Scope additions here; never change its dashboard CSS. */
export function ToolStyles(){
  return <style>{`
    #holeai-extension-host .v3-actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px}
    #holeai-extension-host .v3-actions small{margin-left:auto}
    #holeai-extension-host .v3-heading{display:flex;align-items:center;justify-content:space-between;gap:8px}
    #holeai-extension-host .needs-approval{color:var(--warn,#e6ad62);border-color:var(--warn,#e6ad62)}
    #holeai-extension-host .v3-details dd{max-width:65%;text-align:right;overflow-wrap:anywhere;white-space:pre-wrap}
    #holeai-extension-host .v3-details dd small{display:block}
    #holeai-extension-host .v3-table-scroll{overflow-x:auto}
    #holeai-extension-host .v3-offers{min-width:320px}
    #holeai-extension-host .v3-offers :is(td,th){font-size:11px;padding:9px 6px}
    #holeai-extension-host .v3-offers .v3-session{display:block;max-width:100px;overflow-wrap:anywhere}
    #holeai-extension-host .draft-bubbles{display:flex;flex-direction:column;align-items:flex-start;gap:8px;margin:12px 0}
    #holeai-extension-host .draft-bubble{margin:0;max-width:100%;padding:10px 12px;background:color-mix(in srgb,#8b5cf6 12%,var(--panel));border:1px solid color-mix(in srgb,#8b5cf6 35%,var(--border));border-radius:10px 10px 4px 10px;overflow-wrap:anywhere}
    #holeai-extension-host .stacked-section{margin-bottom:12px}
    #holeai-extension-host .stacked-section .v3-details{margin:12px 0}
    #holeai-extension-host .stacked-section .v3-age{display:block;margin-top:9px}
    #holeai-extension-host .stacked-scope-list{display:flex;gap:5px;flex-wrap:wrap;margin:8px 0 16px}
    #holeai-extension-host .stacked-link{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:end;gap:10px;margin:12px 0}
    #holeai-extension-host .stacked-link label{margin:0}
    #holeai-extension-host .stacked-link button{margin-bottom:1px}
    #holeai-extension-host .v3-dialog{width:min(480px,calc(100vw - 32px));max-height:80vh;overflow:auto;background:var(--panel,#1a1a1a);color:var(--text,#e1e4e8);border:1px solid var(--border,#40454a);border-radius:12px;padding:24px;box-shadow:0 20px 70px #0008}
    #holeai-extension-host .v3-dialog::backdrop{background:#0009}
    #holeai-extension-host .v3-dialog li{margin:8px 0;overflow-wrap:anywhere}
    #holeai-extension-host .v3-dialog p{line-height:1.5}
    #holeai-extension-host .v3-dialog .v3-actions{justify-content:flex-end}
    #holeai-extension-host .today-card textarea{min-height:84px}
    #holeai-extension-host .today-card .v3-age{display:block;margin-top:9px}
  `}</style>;
}
