"""
Competitive landscape — the "stay ahead of competitors" engine.

The course teaches manual trend-spotting: curate a feed, eyeball which reel formats recur across
accounts, triple down when one hits (knowledge/MARKETING_PLAYBOOK.md §6). We automate and scale that:
scan many competitors, then aggregate ALL scan history + the format taxonomy into a single view of
what the field is doing RIGHT NOW and where it's heading.

Signals we compute:
  - Format leaderboard  : heat = cross-account saturation x performance (recurring + viral = validated demand)
  - Momentum            : rising vs fading, from outlier timestamps (recent window vs prior window)
  - Saturation          : how many distinct competitors run each format
  - US-fit distribution : how American-targeted the landscape is; flags viral-but-primitive "global-slop traps"
  - Per-competitor       : each account's cadence, latest outliers, signature format
  - Top outliers        : the single best-performing reels across the field, with us_fit + link

render_html(aggregate()) writes a self-contained dashboard (no external deps, no server).
"""
from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import state as S
import culture as CULT
import niche as NICHE
import config_loader as C

ROOT = Path(__file__).resolve().parent.parent
RECENT_WINDOW_DAYS = 21  # "now" window for momentum


def _ours() -> set:
    return {("@" + str(x).lstrip("@")).lower() for x in (C.get("market.our_handles", []) or [])}


def _not_ours(handle, ours) -> bool:
    """True if this handle is NOT one of our own accounts (our reels live in Funnel, never the market)."""
    return ("@" + str(handle or "").lstrip("@")).lower() not in ours


def _parse(ts: str):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "").split(".")[0])
    except Exception:
        return None


def _reference_now(examples, scans):
    """Deterministic 'now' = latest timestamp seen in the data (not the wall clock)."""
    stamps = [_parse(e.get("when", "")) for e in examples]
    stamps += [_parse(s.get("when", "")) for hs in scans.values() for s in hs]
    stamps = [s for s in stamps if s]
    return max(stamps) if stamps else None


# ---------------- aggregate ----------------
def aggregate() -> dict:
    ours = _ours()
    # OUR OWN reels live in Funnel Insights, never in the competitor landscape — strip them from every
    # format's outlier_examples + seen_on, and from the scanned-handle list, so we never count ourselves.
    formats = [dict(f,
                    outlier_examples=[e for e in f.get("outlier_examples", []) if _not_ours(e.get("handle"), ours)],
                    seen_on=[h for h in (f.get("seen_on") or []) if _not_ours(h, ours)])
               for f in S.get_formats().get("formats", [])]
    handles = [h for h in S.scanned_handles() if _not_ours(h, ours)]
    scans = {h: S.get_scans(h) for h in handles}
    comps = S.get_competitors().get("accounts", {})

    all_examples = [e for f in formats for e in f.get("outlier_examples", [])]
    now = _reference_now(all_examples, scans)

    def _recency_split(examples):
        """(#recent, #older) using RECENT_WINDOW_DAYS around the reference now."""
        if not now:
            return len(examples), 0
        recent = older = 0
        for e in examples:
            t = _parse(e.get("when", ""))
            if t is None:
                older += 1
                continue
            age = (now - t).days
            if age <= RECENT_WINDOW_DAYS:
                recent += 1
            elif age <= 2 * RECENT_WINDOW_DAYS:
                older += 1
        return recent, older

    # ---- format leaderboard ----
    leaderboard = []
    for f in formats:
        ex = f.get("outlier_examples", [])
        if not ex:
            continue
        accounts = f.get("seen_on") or sorted({e.get("handle") for e in ex if e.get("handle")})
        n_acc = len(accounts) if isinstance(accounts, list) else 0
        mults = [e.get("multiplier") or 0 for e in ex]
        peak = round(max(mults), 1) if mults else 0
        avg_mult = round(sum(mults) / len(mults), 1) if mults else 0
        us = f.get("us_fit_avg")
        recent, older = _recency_split(ex)
        momentum = "rising" if recent > older else ("fading" if recent < older else "steady")
        heat = round(n_acc * peak, 1)  # recurring across accounts AND high-performing = validated
        trap = peak >= 3 and isinstance(us, (int, float)) and us < 40  # viral but pulls wrong country
        leaderboard.append({
            "id": f.get("id"), "name": f.get("name", f.get("id")),
            "lane": f.get("recommended_lane", "?"),
            "accounts": n_acc, "examples": len(ex), "peak": peak, "avg_mult": avg_mult,
            "us_fit": us, "us_band": CULT.band(us) if isinstance(us, (int, float)) else None,
            "momentum": momentum, "recent": recent, "older": older, "heat": heat,
            "global_slop_trap": trap,
            "converts_for_us": f.get("our_avg_plays"),
        })
    leaderboard.sort(key=lambda r: r["heat"], reverse=True)

    # ---- US-fit distribution across the whole field ----
    band_counts = {"strong": 0, "leans": 0, "global_risk": 0, "primitive": 0, "unknown": 0}
    for e in all_examples:
        uf = e.get("us_fit")
        band_counts[CULT.band(uf) if isinstance(uf, (int, float)) else "unknown"] += 1
    known = [e.get("us_fit") for e in all_examples if isinstance(e.get("us_fit"), (int, float))]
    field_us_avg = round(sum(known) / len(known)) if known else None

    # ---- per-competitor ----
    competitors = []
    for h in handles:
        hs = scans.get(h, [])
        latest = hs[-1] if hs else {}
        # signature format = the format this handle appears in most
        fmt_counts = {}
        for f in formats:
            for e in f.get("outlier_examples", []):
                if e.get("handle") == h:
                    fmt_counts[f.get("id")] = fmt_counts.get(f.get("id"), 0) + 1
        sig = max(fmt_counts, key=fmt_counts.get) if fmt_counts else None
        competitors.append({
            "handle": h, "scans": len(hs),
            "baseline": (comps.get(h, {}) or {}).get("baseline") or latest.get("baseline"),
            "signal": latest.get("signal"), "last_scanned": latest.get("when"),
            "latest_sampled": latest.get("sampled"), "latest_outliers": latest.get("outliers"),
            "signature_format": sig,
        })
    competitors.sort(key=lambda c: (c.get("latest_outliers") or 0), reverse=True)

    # ---- top outlier reels across the field ----
    top = sorted(all_examples, key=lambda e: e.get("multiplier") or 0, reverse=True)[:15]
    top_outliers = [{"handle": e.get("handle"), "url": e.get("url"),
                     "multiplier": e.get("multiplier"), "us_fit": e.get("us_fit"),
                     "when": e.get("when")} for e in top]

    return {
        "generated_ref": now.isoformat() if now else None,
        "totals": {"formats": len([f for f in formats if f.get("outlier_examples")]),
                   "competitors": len(handles), "outliers": len(all_examples),
                   "field_us_avg": field_us_avg},
        "leaderboard": leaderboard, "us_distribution": band_counts,
        "competitors": competitors, "top_outliers": top_outliers,
        "traps": [r for r in leaderboard if r["global_slop_trap"]],
        "rising": [r for r in leaderboard if r["momentum"] == "rising"][:5],
        "niches": NICHE.aggregate_niches(formats),
    }


# ---------------- text summary (chat) ----------------
def format_summary(agg: dict) -> str:
    t = agg["totals"]
    if not agg["leaderboard"]:
        return ("**Landscape — no data yet.** Scan some competitors first: `/scan @handle` "
                "(a few accounts), then `/study`, then `/landscape`.")
    L = [f"**Competitive landscape** — {t['formats']} formats · {t['competitors']} competitors · "
         f"{t['outliers']} outliers · field US-fit {t.get('field_us_avg','?')}/100", ""]
    L.append("**Hot formats (heat = cross-account reach × performance):**")
    L.append("| format | heat | accts | peak | US-fit | trend | lane |")
    L.append("|---|---|---|---|---|---|---|")
    arrow = {"rising": "▲", "fading": "▼", "steady": "▬"}
    for r in agg["leaderboard"][:8]:
        uf = f"{r['us_fit']} {r['us_band']}" if r["us_fit"] is not None else "?"
        L.append(f"| {r['name']} | {r['heat']} | {r['accounts']} | {r['peak']}x | {uf} | "
                 f"{arrow.get(r['momentum'],'')} {r['momentum']} | {r['lane']} |")
    if agg["rising"]:
        L.append(f"\n**Rising:** " + ", ".join(f"{r['name']} (▲)" for r in agg["rising"]))
    if agg["traps"]:
        L.append(f"\n**⚠ Global-slop traps** (viral but pull the wrong country — adapt before copying): "
                 + ", ".join(f"{r['name']} ({r['peak']}x, US {r['us_fit']})" for r in agg["traps"]))
    nz = agg.get("niches", {})
    if nz.get("validated_niches"):
        L.append("\n**Validated niches** (≥2 accounts = proven demand): "
                 + ", ".join(f"{c['value']} ({c['accounts']})" for c in nz["validated_niches"][:6]))
    if nz.get("field_face_avg") is not None:
        L.append(f"**Field face-convert:** {nz['field_face_avg']}/100 ({NICHE.band(nz['field_face_avg'])})")
    L.append("\n_Open the dashboard for the full view (per-competitor, US-fit mix, niches, top outliers). `/niche` for the deep niche breakdown._")
    return "\n".join(L)


# ---------------- HTML dashboard (self-contained) ----------------
def render_html(agg: dict) -> str:
    t = agg["totals"]
    BAND_COLOR = {"strong": "#37c871", "leans": "#4a9eff", "global_risk": "#ff9f43",
                  "primitive": "#ff5c5c", "unknown": "#6b6b6b", None: "#6b6b6b"}
    MOM = {"rising": ("▲", "#37c871"), "fading": ("▼", "#ff5c5c"), "steady": ("▬", "#8a8a8a")}

    def esc(s):
        return (str(s) if s is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    max_heat = max([r["heat"] for r in agg["leaderboard"]], default=1) or 1

    # tiles
    tiles = "".join(
        f'<div class="tile"><div class="tv">{esc(v)}</div><div class="tl">{esc(k)}</div></div>'
        for k, v in [("Formats tracked", t["formats"]), ("Competitors", t["competitors"]),
                     ("Outlier reels", t["outliers"]),
                     ("Field US-fit", (str(t.get("field_us_avg")) + "/100") if t.get("field_us_avg") is not None else "—")])

    # leaderboard rows
    rows = ""
    for r in agg["leaderboard"]:
        barw = int(100 * r["heat"] / max_heat)
        uf = r["us_fit"]
        chip = (f'<span class="chip" style="background:{BAND_COLOR[r["us_band"]]}22;color:{BAND_COLOR[r["us_band"]]}">'
                f'{uf} {esc(r["us_band"])}</span>') if uf is not None else '<span class="chip muted">?</span>'
        mrk, mcol = MOM.get(r["momentum"], ("", "#8a8a8a"))
        trap = ' <span class="trap">SLOP TRAP</span>' if r["global_slop_trap"] else ""
        ours = f'<span class="ours">★ converts for us</span>' if r.get("converts_for_us") else ""
        rows += f"""<tr>
          <td><div class="fname">{esc(r['name'])}{trap}{ours}</div><div class="sub">{esc(r['lane'])}</div></td>
          <td class="heatcell"><div class="heatbar"><span style="width:{barw}%"></span></div><b>{r['heat']}</b></td>
          <td>{r['accounts']}</td><td>{r['peak']}x</td><td>{chip}</td>
          <td style="color:{mcol}">{mrk} {esc(r['momentum'])}</td>
        </tr>"""

    # us distribution stacked bar
    dist = agg["us_distribution"]
    dtot = sum(dist.values()) or 1
    seg = ""
    for b in ["strong", "leans", "global_risk", "primitive", "unknown"]:
        pct = 100 * dist[b] / dtot
        if pct > 0:
            seg += f'<span title="{b}: {dist[b]}" style="width:{pct}%;background:{BAND_COLOR[b]}"></span>'
    legend = " ".join(
        f'<span class="lg"><i style="background:{BAND_COLOR[b]}"></i>{b} ({dist[b]})</span>'
        for b in ["strong", "leans", "global_risk", "primitive", "unknown"] if dist[b])

    # competitors
    crows = "".join(
        f"<tr><td>{esc(c['handle'])}</td><td>{esc(c.get('latest_outliers'))}/{esc(c.get('latest_sampled'))}</td>"
        f"<td>{esc(c.get('signature_format') or '—')}</td><td>{esc(c['scans'])}</td>"
        f"<td class='sub'>{esc((c.get('last_scanned') or '')[:10])}</td></tr>"
        for c in agg["competitors"])

    # top outliers
    orows = ""
    for e in agg["top_outliers"]:
        uf = e.get("us_fit")
        band = CULT.band(uf) if isinstance(uf, (int, float)) else None
        chip = (f'<span class="chip" style="background:{BAND_COLOR[band]}22;color:{BAND_COLOR[band]}">US {uf}</span>'
                if uf is not None else '')
        url = esc(e.get("url") or "")
        link = f'<a href="{url}" target="_blank">{url[:52] or "(reel)"}</a>' if url else "(reel)"
        orows += (f"<tr><td>{e.get('multiplier')}x</td><td>{esc(e.get('handle'))}</td>"
                  f"<td>{chip}</td><td class='sub'>{link}</td></tr>")

    # niche card (Face x Persona x Format across the field)
    nz = agg.get("niches", {})
    niche_card = ""
    if nz.get("categories") or nz.get("field_face_avg") is not None:
        FACE_C = {"strong": "#37c871", "workable": "#4a9eff", "off_target": "#ff9f43", "repels": "#ff5c5c"}
        ffa = nz.get("field_face_avg")
        ffa_html = (f'<span class="chip" style="background:{FACE_C.get(NICHE.band(ffa),"#6b6b6b")}22;'
                    f'color:{FACE_C.get(NICHE.band(ffa),"#6b6b6b")}">{ffa}/100 {esc(NICHE.band(ffa))}</span>'
                    if ffa is not None else '<span class="sub">no face scores yet</span>')
        val_badge = '<span class="chip" style="background:#37c87122;color:#37c871">validated</span>'
        thin_badge = '<span class="sub">thin</span>'
        cat_rows = ""
        for c in nz.get("categories", [])[:8]:
            demand = val_badge if c["accounts"] >= 2 else thin_badge
            cat_rows += (f"<tr><td>{esc(c['value'])}</td><td>{c['accounts']}</td>"
                         f"<td>{c['count']}</td><td>{demand}</td></tr>")
        if not cat_rows:
            cat_rows = "<tr><td colspan=4 class='sub'>No niche tags yet — /study tags these.</td></tr>"
        fmt_chips = " ".join(f'<span class="chip muted">{esc(c["value"])} ×{c["count"]}</span>' for c in nz.get("formats_mix", []))
        spec_chips = " ".join(f'<span class="chip muted">{esc(c["value"])} ×{c["count"]}</span>' for c in nz.get("face_spectra", []))
        niche_card = f"""<div class="card"><h2>Niche map <span class="hint">Face × Persona × Format · saturation = proven demand</span></h2>
          <p style="margin-bottom:10px">Field face-convert: {ffa_html} &nbsp; <span class="sub">how soft-feminine-youthful the field's faces read (higher converts)</span></p>
          <table><thead><tr><th>Category</th><th>Accounts</th><th>Outliers</th><th>Demand</th></tr></thead><tbody>{cat_rows}</tbody></table>
          <div style="margin-top:10px"><span class="sub">Format mix:</span> {fmt_chips or '<span class=sub>—</span>'}</div>
          <div style="margin-top:6px"><span class="sub">Face spectrum:</span> {spec_chips or '<span class=sub>—</span>'}</div>
        </div>"""

    empty = not agg["leaderboard"]
    body = ('<div class="empty">No competitor data yet. Run <code>/scan @handle</code> on a few '
            'accounts, then <code>/study</code>, then reopen this dashboard.</div>') if empty else f"""
      <div class="tiles">{tiles}</div>
      <div class="card">
        <h2>Hot formats <span class="hint">heat = cross-account reach × performance</span></h2>
        <table class="lead"><thead><tr><th>Format</th><th>Heat</th><th>Accts</th><th>Peak</th><th>US-fit</th><th>Trend</th></tr></thead>
        <tbody>{rows}</tbody></table>
      </div>
      <div class="grid2">
        <div class="card"><h2>US-fit of the field</h2>
          <div class="stack">{seg}</div><div class="legend">{legend}</div>
          <p class="note">Bigger green/blue = the field is targeting Americans. Lots of red/orange = most competitors are making primitive, globally-drifting content — an opening for us.</p>
        </div>
        <div class="card"><h2>Competitors</h2>
          <table><thead><tr><th>Account</th><th>Outliers</th><th>Signature</th><th>Scans</th><th>Last</th></tr></thead>
          <tbody>{crows}</tbody></table>
        </div>
      </div>
      <div class="card"><h2>Top outlier reels across the field</h2>
        <table><thead><tr><th>Mult</th><th>Account</th><th>US-fit</th><th>Reel</th></tr></thead>
        <tbody>{orows}</tbody></table>
      </div>
      {niche_card}"""

    ref = agg.get("generated_ref") or "—"
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reels — Competitive Landscape</title>
<style>
:root{{--bg:#141413;--card:#1e1e1c;--line:#2e2e2b;--txt:#eceae3;--mut:#9a978d;--acc:#7c5cff;}}
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:var(--bg);color:var(--txt);font:14px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px;max-width:1100px;margin:0 auto}}
h1{{font-size:26px;font-weight:800;letter-spacing:-.5px}}
h1 span{{color:var(--acc)}}
.meta{{color:var(--mut);margin:4px 0 22px;font-size:12px}}
.tiles{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px}}
.tile{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}
.tv{{font-size:28px;font-weight:800;color:var(--acc)}}
.tl{{color:var(--mut);font-size:12px;margin-top:2px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px;margin-bottom:16px}}
.card h2{{font-size:15px;margin-bottom:12px}}
.hint,.note{{color:var(--mut);font-weight:400;font-size:11px}}
.note{{margin-top:10px}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th{{text-align:left;color:var(--mut);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.04em;padding:6px 8px;border-bottom:1px solid var(--line)}}
td{{padding:9px 8px;border-bottom:1px solid var(--line);vertical-align:middle}}
.fname{{font-weight:600}}
.sub{{color:var(--mut);font-size:11px}}
.sub a{{color:var(--acc);text-decoration:none}}
.chip{{padding:2px 8px;border-radius:20px;font-size:11px;font-weight:700}}
.chip.muted{{background:#333;color:#999}}
.heatcell{{white-space:nowrap}}
.heatbar{{display:inline-block;width:80px;height:7px;background:#2c2c29;border-radius:6px;overflow:hidden;vertical-align:middle;margin-right:8px}}
.heatbar span{{display:block;height:100%;background:linear-gradient(90deg,var(--acc),#b39bff)}}
.trap{{background:#ff5c5c22;color:#ff5c5c;font-size:10px;font-weight:800;padding:1px 6px;border-radius:5px;margin-left:6px}}
.ours{{color:#37c871;font-size:10px;font-weight:700;margin-left:6px}}
.stack{{display:flex;height:26px;border-radius:8px;overflow:hidden}}
.stack span{{display:block}}
.legend{{margin-top:10px;display:flex;flex-wrap:wrap;gap:12px}}
.lg{{color:var(--mut);font-size:11px;display:flex;align-items:center;gap:5px}}
.lg i{{width:10px;height:10px;border-radius:3px;display:inline-block}}
.empty{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:40px;text-align:center;color:var(--mut)}}
code{{background:#2c2c29;padding:1px 6px;border-radius:5px;color:var(--acc)}}
@media(max-width:720px){{.tiles{{grid-template-columns:repeat(2,1fr)}}.grid2{{grid-template-columns:1fr}}}}
</style></head><body>
<h1>Reels — <span>Competitive Landscape</span></h1>
<div class="meta">What the field is doing right now · reference time {esc(ref)[:16].replace('T',' ')} · generated by reels-expert</div>
{body}
</body></html>"""


def build_dashboard(out_path: str | None = None) -> str:
    agg = aggregate()
    out = Path(out_path) if out_path else (ROOT / "reports" / "landscape.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html(agg), encoding="utf-8")
    return str(out)


if __name__ == "__main__":
    a = aggregate()
    print(format_summary(a))
    print("\ndashboard:", build_dashboard())
