"""
Command Center — the single front door that ties the whole system into one loop.

The features are one pipeline, not a pile of tools:
    RESEARCH  →  DECIDE  →  CREATE  →  MEASURE  →  (back to research)
Every dashboard is a VIEW of one canonical tagged dataset in state/. This page shows the loop,
the current state, and links every dashboard so you always know where you are.

build_home() → reports/index.html
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import state as S

ROOT = Path(__file__).resolve().parent.parent
REPORTS = ROOT / "reports"


def stats() -> dict:
    import config_loader as C
    ours = {("@" + x.lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}
    comps = S.get_competitors().get("accounts", {})
    formats = S.get_formats().get("formats", [])
    # competitor-only view: our own accounts belong to the Funnel/Insights side, never the market counts
    examples = [e for f in formats for e in f.get("outlier_examples", [])
                if (e.get("handle") or "").lower() not in ours]
    scanned = [h for h in S.scanned_handles() if h.lower() not in ours]
    # our accounts (insights)
    ins = ROOT / "state" / "insights"
    our = [p.name for p in ins.iterdir() if p.is_dir()] if ins.exists() else []
    fits = [e.get("us_fit") for e in examples if isinstance(e.get("us_fit"), (int, float))]
    return {
        "competitors": len(scanned),
        "formats": len([f for f in formats
                        if any((e.get("handle") or "").lower() not in ours for e in f.get("outlier_examples", []))]),
        "outliers": len(examples), "our_accounts": len(our),
        "field_us": round(sum(fits) / len(fits)) if fits else None,
        "competitor_list": [{"handle": h, "niche": (comps.get(h, {}) or {}).get("niche", {}).get("label")
                             if isinstance(comps.get(h, {}).get("niche"), dict) else None} for h in scanned],
        "our_list": [f"@{h}" for h in our],
    }


def _dashboards() -> list[dict]:
    """Discover generated dashboards + niche cards in reports/."""
    out = []
    named = [("index vs.", None),
             ("Competitive Landscape", "landscape.html"),
             ("Market Intelligence", "market_intel.html"),
             ("Our Accounts (Insights)", "insights_dashboard.html")]
    for title, fn in named:
        if fn and (REPORTS / fn).exists():
            out.append({"title": title, "file": fn})
    for p in sorted(REPORTS.glob("niche_*.html")):
        out.append({"title": f"Niche card — {p.stem.replace('niche_','@')}", "file": p.name})
    return out


def build_home(out_path: str | None = None) -> str:
    st = stats()
    dashes = _dashboards()

    def esc(s):
        return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    tiles = "".join(f'<div class="tile"><div class="tv">{esc(v)}</div><div class="tl">{esc(k)}</div></div>'
                    for k, v in [("Competitors", st["competitors"]), ("Formats", st["formats"]),
                                 ("Outlier reels", st["outliers"]), ("Our accounts", st["our_accounts"]),
                                 ("Field US-fit", (str(st["field_us"]) + "/100") if st["field_us"] is not None else "—")])
    dash_links = "".join(
        f'<a class="dash" href="{esc(d["file"])}"><b>{esc(d["title"])}</b><span>{esc(d["file"])}</span></a>'
        for d in dashes) or '<div class="sub">No dashboards yet — run a scan + study, then /landscape, /market, /niche.</div>'
    comp_rows = "".join(
        f"<tr><td>{esc(c['handle'])}</td><td>{esc(c.get('niche') or '—')}</td></tr>"
        for c in st["competitor_list"]) or "<tr><td colspan=2 class=sub>none scanned yet</td></tr>"
    our_chips = " ".join(f'<span class="chip">{esc(h)}</span>' for h in st["our_list"]) or '<span class="sub">none scanned</span>'

    STAGES = [
        ("① RESEARCH", "#7c5cff", "understand the market", ["/scan @competitor — reels + views + model frames (AdsPower)",
         "/study — tag every reel: format · us_fit · niche · face", "/landscape /market /niche — views of the tags"]),
        ("② DECIDE", "#4a9eff", "what to make", ["us_fit gate (will it pull Americans?)",
         "niche fit + face-convert", "measure.best_formats — what converts for us"]),
        ("③ CREATE", "#37c871", "make it", ["/recreate /batch /agent — recreate winners with our model",
         "spend gate · Stage-0 identity QC · lane routing"]),
        ("④ MEASURE", "#ff9f43", "did it work", ["/insights — our accounts' real performance (AdsPower)",
         "feeds /measure → formats.json learns → informs next research"]),
    ]
    loop = ""
    for i, (name, col, sub, items) in enumerate(STAGES):
        arrow = '<div class="arrow">→</div>' if i < len(STAGES) - 1 else '<div class="arrow">↺</div>'
        lis = "".join(f"<li>{esc(x)}</li>" for x in items)
        loop += (f'<div class="stage"><div class="sname" style="color:{col}">{esc(name)}</div>'
                 f'<div class="ssub">{esc(sub)}</div><ul>{lis}</ul></div>{arrow}')

    html = f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Reels — Command Center</title>
<style>
:root{{--bg:#141413;--card:#1e1e1c;--line:#2e2e2b;--txt:#eceae3;--mut:#9a978d;--acc:#7c5cff}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font:14px/1.55 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px;max-width:1080px;margin:0 auto}}
h1{{font-size:26px;font-weight:800}}h1 span{{color:var(--acc)}}
.meta{{color:var(--mut);font-size:12px;margin:4px 0 20px}}
h2{{font-size:14px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin:22px 0 12px}}
.tiles{{display:grid;grid-template-columns:repeat(5,1fr);gap:12px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px}}
.tv{{font-size:22px;font-weight:800;color:var(--acc)}}.tl{{color:var(--mut);font-size:11px}}
.loop{{display:flex;align-items:stretch;gap:8px;overflow-x:auto;padding-bottom:6px}}
.stage{{flex:1;min-width:210px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
.sname{{font-weight:800;font-size:14px}}.ssub{{color:var(--mut);font-size:11px;margin-bottom:8px}}
.stage ul{{list-style:none;font-size:12px;color:#cfccc3}}.stage li{{padding:3px 0;border-top:1px solid var(--line)}}
.arrow{{display:flex;align-items:center;color:var(--mut);font-size:20px;padding:0 2px}}
.dashes{{display:grid;grid-template-columns:repeat(2,1fr);gap:12px}}
.dash{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;text-decoration:none;color:var(--txt)}}
.dash:hover{{border-color:var(--acc)}}.dash b{{display:block;color:var(--acc)}}.dash span{{color:var(--mut);font-size:11px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:16px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
td{{padding:6px 8px;border-bottom:1px solid var(--line)}}
.sub{{color:var(--mut);font-size:12px}}
.chip{{display:inline-block;background:#2c2c29;color:#b7b4aa;padding:3px 9px;border-radius:20px;font-size:12px;margin:2px}}
@media(max-width:820px){{.tiles{{grid-template-columns:repeat(2,1fr)}}.dashes,.grid2{{grid-template-columns:1fr}}.loop{{flex-direction:column}}.arrow{{transform:rotate(90deg)}}}}
</style></head><body>
<h1>Reels — <span>Command Center</span></h1>
<div class="meta">One pipeline, one dataset. Research → Decide → Create → Measure → repeat. · reels-expert</div>
<div class="tiles">{tiles}</div>
<h2>The loop</h2>
<div class="loop">{loop}</div>
<h2>Dashboards</h2>
<div class="dashes">{dash_links}</div>
<h2>State</h2>
<div class="grid2">
  <div class="card"><b>Competitors tracked</b><table>{comp_rows}</table></div>
  <div class="card"><b>Our accounts</b><div style="margin-top:8px">{our_chips}</div>
    <p class="sub" style="margin-top:10px">Scan them with <code>/insights</code>; scan competitors with <code>/scan @handle</code> → <code>/study</code>.</p></div>
</div>
</body></html>"""
    out = Path(out_path) if out_path else (REPORTS / "index.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    print("home ->", build_home())
