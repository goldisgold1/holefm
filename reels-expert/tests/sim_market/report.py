"""Builds results.json (all experiments merged), report_tables.md (the tables) and path_to_200k.png (one picture for the owner).

  .venv/bin/python tests/sim_market/report.py --res /tmp/mkt_sim/full --inputs /root/ap1129/MKT/inputs.json --out /tmp/mkt_sim/full
PIL only (matplotlib is not installed on the server).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

LV = ["5000", "20000", "50000", "100000", "200000"]
LVN = {"5000": "$5K", "20000": "$20K", "50000": "$50K", "100000": "$100K", "200000": "$200K"}
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FB = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def pct(x):
    return "-" if x is None else f"{100 * x:.0f}%"


def num(x, d=0):
    if x is None:
        return "-"
    return f"{x:,.{d}f}"


def load(res):
    out = {}
    for x in ("sanity", "a", "b", "c", "d", "e"):
        p = Path(res) / f"results_{x}.json"
        if p.exists():
            out[x] = json.loads(p.read_text())
    return out


def tables(R):
    md = []
    if "a" in R:
        md.append("### A. PMF search (one new model, 2 accounts, 26 weeks)\n")
        md.append("| setting | find rate (true fit) | declared fit | weeks to fit (median, p25-p75) | Reels to fit | credits to fit | wrong kill | viable still holding | face-and-body verdict when nothing works | weeks to verdict | wrong keep | false fit when nothing works (by money) |")
        md.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
        for k, s in R["a"]["result"].items():
            md.append(f"| {k} | {pct(s['find_rate'])} | {pct(s['declared_fit_rate_viable'])} | {s['weeks_to_fit_median']} ({s['weeks_to_fit_p25']}-{s['weeks_to_fit_p75']}) | "
                      f"{num(s['reels_to_fit_median'])} | {num(s['credits_to_fit_median'])} | {pct(s['wrong_kill_rate'])} | {pct(s['viable_still_holding'])} | "
                      f"{pct(s['verdict_rate_nonviable'])} | {s['weeks_to_verdict_median']} | {pct(s['wrong_keep_rate'])} | {pct(s['false_fit_rate_nonviable'])} ({pct(s.get('false_fit_nonviable_passed_by_money'))}) |")
        md.append("")
    if "b" in R:
        for tr in ("today_views", "target_views"):
            md.append(f"### B. Threshold sweep at {tr.replace('_', ' ')} (1 change at a time)\n")
            md.append("| setting | find rate | weeks to fit | wrong kill | wrong keep | false fit (nothing works) |")
            md.append("|---|---|---|---|---|---|")
            for s in R["b"]["result"][tr]:
                md.append(f"| {s['setting']} | {pct(s['find_rate'])} | {s['weeks_to_fit_median']} | {pct(s['wrong_kill_rate'])} | {pct(s['wrong_keep_rate'])} | {pct(s['false_fit_rate_nonviable'])} |")
            md.append("")
        md.append("### B2. Weeks for one try to reach the visit hold (analytic, her 2 accounts)\n")
        md.append("| views a Reel | pace | profile visits / reach | weeks to 300 visits | weeks to 1,000 visits | weeks to 3,000 views |")
        md.append("|---|---|---|---|---|---|")
        for r in R["b"]["result"]["visits_hold_weeks"]:
            md.append(f"| {num(r['views_per_reel'])} | {r['pace']} | {r['pv_per_reach']:.1%} | {r['weeks_to_300']} | {r['weeks_to_1000']} | {r['weeks_to_3000_views']} |")
        md.append("")
    if "c" in R:
        c = R["c"]["result"]
        md.append("### C1. Working back from $200K a month (sales fixed at the targets on record)\n")
        md.append("| profile visits | views a Reel | pace | subs / month | link taps / month | profile visits / month | views / month | Reels / day | accounts | models (10 accounts each) |")
        md.append("|---|---|---|---|---|---|---|---|---|---|")
        for r in c["back_calc"]:
            md.append(f"| {r['pv_rate']} | {r['views']} | {r['pace']} | {num(r['subs_month'])} | {num(r['link_taps_month'])} | {num(r['profile_visits_month'])} | {num(r['views_month'])} | {num(r['reels_day'])} | {num(r['accounts'])} | {r['models_at_10_accounts']} |")
        md.append("")
        for tr in ("today_views", "target_views"):
            md.append(f"### C2. Probability of reaching each level ({tr.replace('_', ' ')}; machine's own scale logic; capacity assumed to follow)\n")
            md.append("| level | low: 3 / 6 / 12 months | base: 3 / 6 / 12 months | high: 3 / 6 / 12 months | binding constraint (base) |")
            md.append("|---|---|---|---|---|")
            for L in LV:
                cells = []
                for s in ("low", "base", "high"):
                    v = c[f"{tr}_{s}"]["levels"][L]
                    cells.append(f"{pct(v['p_3m'])} / {pct(v['p_6m'])} / {pct(v['p_12m'])}")
                md.append(f"| {LVN[L]} | " + " | ".join(cells) + f" | {c[f'{tr}_base']['levels'][L]['binding']} |")
            md.append("")
        for tr, st in (("today_views", "base"), ("target_views", "base"), ("target_views", "high")):
            md.append(f"### C3. Resources at each level ({tr.replace('_', ' ')}, {st} guesses; median of runs at the first month at the level, or month 12 if never reached)\n")
            md.append("| level | snapshot | models (fit) | accounts | Reels/day | sources/week | credits/month | $/month (credits) | Review h/week all | 1 in 5 | phone readings/day | owner decisions/week | need/capacity today (factory, review, owner, accounts, analyst, spend) |")
            md.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
            for L in LV:
                v = c[f"{tr}_{st}"]["levels"][L]
                r = v["resources_median"]
                rt = v["need_over_capacity_median"]
                md.append(f"| {LVN[L]} | {v['snapshot']} | {num(r['models'])} ({num(r['models_fit'])}) | {num(r['accounts'])} | {num(r['reels_day'], 1)} | {num(r['sources_week'])} | {num(r['credits_month'])} | {num(r['usd_month'])} | "
                          f"{num(r['review_h_week_all'], 1)} | {num(r['review_h_week_1in5'], 1)} | {num(r['phone_readings_day'])} | {num(r['owner_decisions_week'], 1)} | "
                          + ", ".join(f"{k} {num(x, 1)}" for k, x in rt.items()) + " |")
            md.append("")
        if "today_views_base_factory_capped" in c:
            s = c["today_views_base_factory_capped"]
            md.append(f"Factory capped at today's measured output (base, today's views): NET month 12 median ${num(s['net_month12_median'])} "
                      f"(p10 ${num(s['net_month12_p10'])}, p90 ${num(s['net_month12_p90'])}); P($20K in 12 months) {pct(s['levels']['20000']['p_12m'])}; "
                      f"P($200K in 12 months) {pct(s['levels']['200000']['p_12m'])}.\n")
        md.append("### C4. Break-even: what one input alone must reach for $200K a month (plan pace 4 a day, others at base)\n")
        md.append("| models | accounts | NET at base | views a Reel (median) needed | profile visits / reach needed | subs per 1,000 visits needed | $ per sub a month needed | chain multiplier needed |")
        md.append("|---|---|---|---|---|---|---|---|")
        for r in c["break_even"]:
            md.append(f"| {r['models']} | {r['accounts']} | ${num(r['net_at_base'])} | {num(r['views_median_needed'])} | {r['pv_per_reach_needed']:.2%} | {r['subs_per_1000_visits_needed']} | ${r['usd_per_sub_month_needed']} | {r['multiplier_needed_on_the_chain']}x |")
        md.append("")
    if "d" in R:
        d = R["d"]["result"]
        md.append(f"### D. Tornado (base, today's views; NET month 12 median; base = ${num(d['base']['net12'])}, P($200K in 12 m) = {pct(d['base']['p200k_12m'])})\n")
        md.append("| input | low value -> NET m12 (P $20K / P $200K) | high value -> NET m12 (P $20K / P $200K) | swing |")
        md.append("|---|---|---|---|")
        for b in d["bars"]:
            lo, hi = b["low"], b["high"]
            md.append(f"| {b['input']} | {lo['value']} -> ${num(lo['net12'])} ({pct(lo['p20k_12m'])} / {pct(lo['p200k_12m'])}) | {hi['value']} -> ${num(hi['net12'])} ({pct(hi['p20k_12m'])} / {pct(hi['p200k_12m'])}) | ${num(b['swing'])} |")
        md.append("")
    if "e" in R:
        for tr, rows in R["e"]["result"].items():
            md.append(f"### E. Failure injection at month 4 ({tr.replace('_', ' ')})\n")
            md.append("| failure | NET month 5 loss vs control | NET month 12 (loss) | P($20K, 12 m) | P($200K, 12 m) | months to $200K (median) | back on track by month 12 |")
            md.append("|---|---|---|---|---|---|---|")
            for r in rows:
                md.append(f"| {r['failure']} | {r.get('net_month5_loss_pct', '-')}% | ${num(r['net12_median'])} ({r.get('net12_loss_pct', '-')}%) | {pct(r['p20k_12m'])} | {pct(r['p200k_12m'])} | {r['month_200k_median'] or '-'} | {r.get('recovered_by_month12', '-')} |")
            md.append("")
    if "sanity" in R:
        s = R["sanity"]["result"]
        md.append("### Sanity: month one of the simulation vs the measured last 30 days\n")
        md.append("| | simulated month 1 (median) | measured |")
        md.append("|---|---|---|")
        sm, me = s["sim_month1"], s["measured_30d"]
        md.append(f"| Reels posted | {num(sm['reels_posted_median'])} | {me['reels_posted']} |")
        md.append(f"| median views a Reel | {num(sm['median_views_per_reel'])} | {me['median_views_per_reel']} |")
        md.append(f"| link taps per 1M views | {num(sm['link_taps_per_1m_views'])} | {me['ig_link_taps_per_1m_views']} (calibrated) |")
        md.append(f"| NET with sales at the targets | ${num(sm['net_fixed_sales_median'])} (p10-p90 ${num(sm['net_fixed_sales_p10_p90'][0])}-${num(sm['net_fixed_sales_p10_p90'][1])}) | IG-traced ${me['ig_traced_net']}; 0 IG signups |")
        md.append("")
    return "\n".join(md)


def picture(R, must, out_png, inputs):
    W_, H_ = 1080, 1880
    img = Image.new("RGB", (W_, H_), (250, 249, 246))
    d = ImageDraw.Draw(img)
    f = lambda s, b=False: ImageFont.truetype(FB if b else F, s)
    ink, mute, line = (28, 30, 34), (98, 104, 112), (220, 218, 212)
    green, amber, red, blue = (46, 125, 80), (196, 128, 20), (186, 50, 46), (40, 92, 160)
    y = 44
    d.text((48, y), "Path to $200K a month", font=f(54, True), fill=ink); y += 70
    d.text((48, y), "The machine's real rules, played thousands of times against a", font=f(27), fill=mute); y += 36
    d.text((48, y), "market built from 3,133 scraped Reels. A test of the rules, not a forecast.", font=f(27), fill=mute); y += 58
    c = R["c"]["result"]
    d.text((48, y), "Chance to reach it within 12 months", font=f(32, True), fill=ink); y += 44
    d.text((250, y), "today's views", font=f(24, True), fill=mute)
    d.text((580, y), "target views", font=f(24, True), fill=mute); y += 30
    d.text((250, y), "146 a Reel (measured)", font=f(20), fill=mute)
    d.text((580, y), "3,194 a Reel (the plan)", font=f(20), fill=mute); y += 36
    x0, bw = 250, 290
    for L in LV:
        d.text((48, y + 8), LVN[L], font=f(34, True), fill=ink)
        for j, tr in enumerate(("today_views", "target_views")):
            base = c[f"{tr}_base"]["levels"][L]["p_12m"]
            lo, hi = c[f"{tr}_low"]["levels"][L]["p_12m"], c[f"{tr}_high"]["levels"][L]["p_12m"]
            bx = x0 + j * (bw + 40)
            d.rounded_rectangle((bx, y + 6, bx + bw, y + 46), 8, fill=(234, 232, 226))
            d.rounded_rectangle((bx, y + 6, bx + max(6, int(bw * hi)), y + 46), 8, fill=(206, 220, 236))
            if base > 0:
                d.rounded_rectangle((bx, y + 6, bx + max(6, int(bw * base)), y + 46), 8, fill=blue)
            d.text((bx + 10, y + 12), f"{100 * base:.0f}%", font=f(24, True), fill=(255, 255, 255) if base > 0.15 else ink)
            rng_t = f"range {100 * lo:.0f}-{100 * hi:.0f}%"
            tw = d.textlength(rng_t, font=f(18))
            d.rounded_rectangle((bx + bw - tw - 14, y + 12, bx + bw - 4, y + 40), 6, fill=(250, 249, 246))
            d.text((bx + bw - tw - 8, y + 15), rng_t, font=f(18), fill=ink)
        y += 54
        rt = c["target_views_high"]["levels"][L]["need_over_capacity_median"]
        over = sorted([(v, k) for k, v in rt.items() if v and v > 1], reverse=True)
        names = {"factory": "Reel factory", "review": "Review hours", "owner": "owner decisions", "accounts": "new accounts",
                 "analyst": "Analyst reads", "spend": "spend cap"}
        txt = ("runs out first: " + ", then ".join(f"{names[k]} ({v:.0f}x)" for v, k in over[:2])) if over else "no tracked resource runs out"
        d.text((x0, y), txt, font=f(22), fill=amber)
        y += 50
    d.text((48, y), "Dark bar = base guesses; light bar = low to high guesses.", font=f(21), fill=mute); y += 30
    d.text((48, y), "Capacity is assumed to grow with the plan. 'Runs out first' = need", font=f(21), fill=mute); y += 28
    d.text((48, y), "over today's capacity when the level is reached (target views, high guesses).", font=f(21), fill=mute); y += 46
    d.line((48, y, W_ - 48, y), fill=line, width=2); y += 26
    d.text((48, y), "What must be true", font=f(36, True), fill=ink); y += 54
    tag = {"MEASURED-OK": green, "MEASURED-SHORT": amber, "UNKNOWN-MEASURE-THIS": red}
    short = {"MEASURED-OK": "OK", "MEASURED-SHORT": "SHORT", "UNKNOWN-MEASURE-THIS": "MEASURE IT"}
    for item, now, status in must:
        col = tag[status]
        d.rounded_rectangle((48, y, 238, y + 40), 10, fill=col)
        d.text((60, y + 7), short[status], font=f(22, True), fill=(255, 255, 255))
        d.text((256, y), item, font=f(26, True), fill=ink)
        d.text((256, y + 34), now, font=f(22), fill=mute)
        y += 84
    y += 4
    d.line((48, y, W_ - 48, y), fill=line, width=2); y += 18
    for s in ("Sales after the link tap fixed at the targets on record (12% subs, $20 a fan).",
              "Real data: views, clusters, trends, looks, our copy gap (18 pairs).",
              "Guesses: profile visits, link taps, US share, bans. Builder MKT, Nov 29."):
        d.text((48, y), s, font=f(21), fill=mute)
        y += 30
    img = img.crop((0, 0, W_, min(H_, y + 30)))
    img.save(out_png, optimize=True)


def must_list(R, inputs):
    a = R.get("a", {}).get("result", {})
    tv = a.get("today_views", {})
    return [
        ("Views a Reel near 3,194 (the plan's target)", "today 146 (median, 30 days): 22x short", "MEASURED-SHORT"),
        ("Profile visits 2.5% of reach", "never measured: API gives 0, no phone readings", "UNKNOWN-MEASURE-THIS"),
        ("Link taps 1 in 3 profile visits", "only the product is known: 1,150 per 1M views vs 4,125", "MEASURED-SHORT"),
        ("Factory posts 4 Reels an account a day", "measured 1.2 a day in total (2 in the last 14 days)", "MEASURED-SHORT"),
        ("Phone readings every day", "0 days on record: verdicts hold or skip clusters", "MEASURED-SHORT"),
        ("US share 30%+ per batch", "no per-Reel reading; 26% of IG card clicks were US", "UNKNOWN-MEASURE-THIS"),
        ("New accounts pass Qualification", "2 of 13 passed (15%)", "MEASURED-SHORT"),
        ("Enough sources in the market", "3,133 Reels, 33 clusters; C5 alone has 609", "MEASURED-OK"),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--res", default="/tmp/mkt_sim/full")
    ap.add_argument("--inputs", default="/tmp/mkt_sim/inputs.json")
    ap.add_argument("--out", default="/tmp/mkt_sim/full")
    a = ap.parse_args()
    R = load(a.res)
    inputs = json.loads(Path(a.inputs).read_text()) if Path(a.inputs).exists() else {}
    out = Path(a.out)
    (out / "results.json").write_text(json.dumps({k: v for k, v in R.items()}, indent=1, default=float))
    (out / "report_tables.md").write_text(tables(R))
    if "c" in R:
        picture(R, must_list(R, inputs), str(out / "path_to_200k.png"), inputs)
    print("ok", list(R))


if __name__ == "__main__":
    main()
