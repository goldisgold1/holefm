"""Daily log (freeze-1115, R-CHAIN; Imperium system design step 4.1: "log every day, always on yesterday's data", results credited
to the date the input was made). Vincent 2026-11-15: "ok finish them for tmr".

One file per ICT day: state/daily_log/<YYYY-MM-DD>.jsonl. Rows:
  - one per active Instagram account: posts (Reels), stories, views_48h, reach_48h (the frozen 48 h Zernio read of the Reels POSTED
    that day, so a Reel's result always lands on its post day), and reels: [{code, ec_id, rv_id, cluster, engine, views_48h, reach_48h}];
  - one business row: NET that day (state/revenue_daily.json), the changes made that day (state/change_log.json keys), and the inputs:
    creators_added, sources_judged, review_decisions, jobs_done.
ap1128: a Reel is credited to the ICT day Instagram PUBLISHED it (published_at, else sent_at, else at) and carries its test_id.
Per-day stores, read straight from their files (a missing file, day, account or key = None, never an invented 0):
  - state/link_daily.json (UTC days of the link page): link_visits_utc, link_clicks_utc, link_us_clicks_utc on the row with the
    same calendar date. UTC on purpose: it is NOT shifted to the ICT day.
  - state/phone_metrics.json (ICT day of the phone read): profile_visits (a typed number stays when the phone has none), us_pct,
    link_taps (making2-1202 C-RR01: Bio link taps that day, only when the phone read them).
An account archived later keeps its row on the days it published (no empty rows for it).
subsweek-1201 (Vincent Dec 1): per account per ICT week (Mon-Sun), state/daily_log/weeks/<Monday>.jsonl (never among the day
files): link visits / clicks (UTC link days, same calendar dates), new subscribers traced to the account and NET, both from
state/stacked_net.json per fan (join day, account share, confidence label kept; see build_weeks). MONEY: net_usd is Vincent's;
no reader may pass it to Elle's views (Elle sees no money numbers). Readers on Dec 1: none.
Read-only on every source; rewriting a day gives the same bytes.

    python3 -m core.daily_log [--day YYYY-MM-DD] [--backfill N]      (reels-daily-log.timer runs it for yesterday at 02:00 ICT)
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
OUT = STATE / "daily_log"
ICT = timezone(timedelta(hours=7))
QUEUE_DB = "file:/var/lib/dot-bridge/queue.sqlite?mode=ro"
CODE = re.compile(r"instagram\.com/(?:reel|p)/([A-Za-z0-9_-]+)")
CLUSTER = re.compile(r"^((?:N?C|CC)\d+)")


def _ts(v) -> datetime | None:
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(float(v), timezone.utc)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _day(v) -> str | None:
    d = _ts(v)
    return d.astimezone(ICT).date().isoformat() if d else None


def _code(url) -> str | None:
    m = CODE.search(str(url or ""))
    return m.group(1) if m else None


def _is_story(p: dict) -> bool:
    return p.get("content_type") == "story" or "/stories/" in str(p.get("post_url") or "")


def _when(p: dict):
    """ap1128: the moment a post counts from: Instagram's publish time, else the hand-over, else the record time."""
    return p.get("published_at") or p.get("sent_at") or p.get("at")


def _n(v, real: bool = False):
    """A stored count (or a share when real=True); anything else (bool, text, negative, missing) = None, never 0."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        return None
    return float(v) if real else (int(v) if float(v).is_integer() else None)


def _cell(src: dict, store: str, day: str, acc: str) -> dict:
    d = ((src.get(store) or {}).get(day) or {})
    c = d.get(acc) if isinstance(d, dict) else None
    return c if isinstance(c, dict) else {}


def _store_cols(day: str, acc: str, src: dict) -> dict:
    """ap1128: link page (UTC day, same calendar date) and phone read (ICT day) columns."""
    ln, ph = _cell(src, "link", day, acc), _cell(src, "phone", day, acc)
    out = {"link_visits_utc": _n(ln.get("visits")), "link_clicks_utc": _n(ln.get("clicks")),
           "link_us_clicks_utc": _n(ln.get("us_clicks")), "us_pct": _n(ph.get("us_pct"), real=True)}
    pv = _n(ph.get("profile_visits"))
    if pv is not None:
        out["profile_visits"] = pv
    lt = _n(ph.get("link_taps"))   # making2-1202 C-RR01: the phone's Bio link taps that day (the profile step's numerator)
    if lt is not None:
        out["link_taps"] = lt
    return out


def _steer_cols(day: str, acc: str, src: dict) -> dict:
    """steer-1116: the positioning version live that day and the profile visits typed for it (None = nobody typed one)."""
    fn = src.get("version_fn")
    if not fn and "pv" not in src:
        return {}
    try:
        try:   # steer-models-1117: the version of THIS account's model
            v = fn(day, acc) if fn else None
        except TypeError:
            v = fn(day) if fn else None
    except Exception:  # noqa: BLE001
        v = None
    return {"version": v, "profile_visits": ((src.get("pv") or {}).get(day) or {}).get(acc)}


def build_day(day: str, src: dict) -> list[dict]:
    """Pure: the rows for one ICT day from the loaded sources (see load_sources for the keys)."""
    engine = {}   # (ec_id, rv_id) -> model; a bare "RV1" means nothing without its EC
    for r in src.get("ledger") or []:
        if r.get("rv_id") and r.get("model"):
            engine[(r.get("ec_id"), r["rv_id"])] = r["model"]
            if r.get("ec_id") and str(r["rv_id"]).startswith(str(r["ec_id"])):
                engine[(None, r["rv_id"])] = r["model"]
    reads = {}   # (account, code) -> 48 h read
    for acc, posts in (src.get("reads") or {}).items():
        for p in (posts or {}).values():
            c, r48 = _code(p.get("url")), ((p.get("reads") or {}).get("48") or {})
            if c and r48:
                reads[(acc, c)] = r48
    rows = []
    # ap1128: an account archived later keeps its row on the days it published, so a rebuild never drops its Reels
    gone = {p.get("profile_id") for p in src.get("posts") or [] if p.get("status") == "published" and _day(_when(p)) == day}
    for acc in sorted(set(src.get("accounts") or []) | (set(src.get("accounts_archived") or []) & gone)):
        mine = [p for p in src.get("posts") or [] if p.get("profile_id") == acc and p.get("status") == "published"
                and _day(_when(p)) == day]
        reels = []
        for p in sorted((p for p in mine if not _is_story(p)), key=lambda p: str(_when(p))):
            c = _code(p.get("post_url"))
            r48 = reads.get((acc, c)) or {}
            m = CLUSTER.match(str(p.get("ec_id") or ""))
            reels.append({"code": c, "ec_id": p.get("ec_id"), "rv_id": p.get("rv_id"), "cluster": m.group(1) if m else None,
                          "engine": engine.get((p.get("ec_id"), p.get("rv_id"))) or engine.get((None, p.get("rv_id"))), "views_48h": r48.get("views"), "reach_48h": r48.get("reach"),
                          "test_id": p.get("test_id")})
            if "desires" in src:   # BIRTHGATE phase B (R-DESIRE-LABEL): label only, the version noted on the row (Imperium 4.1)
                vt = (src.get("resolve") or (lambda x: x))(reels[-1]["cluster"]) if reels[-1]["cluster"] else None
                reels[-1].update(vertical=vt, desire=(src.get("desires") or {}).get(vt), desire_v=src.get("desire_version"))
        rows.append({"day": day, "account": acc, "posts": len(reels), "stories": sum(1 for p in mine if _is_story(p)),
                     "views_48h": sum(r["views_48h"] or 0 for r in reels), "reach_48h": sum(r["reach_48h"] or 0 for r in reels),
                     "reels": reels, **_steer_cols(day, acc, src)})
        sc = _store_cols(day, acc, src)
        if "profile_visits" in sc or "profile_visits" not in rows[-1]:
            rows[-1]["profile_visits"] = sc.pop("profile_visits", None)
        rows[-1].update(sc)
    net = [d for d in src.get("revenue_days") or [] if d.get("date") == day]
    rows.append({"day": day, "row": "business",
                 "net_usd": round(sum(float(d.get("usd") or 0) for d in net), 2), "tx": sum(int(d.get("tx") or 0) for d in net),
                 "changes": sorted(c.get("key") for c in src.get("changes") or [] if _day(c.get("at")) == day and c.get("key")),
                 "creators_added": sum(len(a.get("added") or []) for a in src.get("adds") or [] if _day(a.get("at")) == day),
                 "sources_judged": sum(1 for t in src.get("judged") or [] if _day(t) == day),
                 "review_decisions": sum(1 for r in src.get("reviews") or [] if _day(r.get("at")) == day),
                 "jobs_done": sum(1 for t in src.get("jobs_done") or [] if _day(t) == day)})
    return rows


def _j(name: str, default):
    try:
        return json.loads((STATE / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _days(name: str) -> dict:
    """ap1128: the "days" map of a per-day store; {} when the file is missing, half-written or the wrong shape."""
    d = _j(name, {})
    d = d.get("days") if isinstance(d, dict) else None
    return d if isinstance(d, dict) else {}


def load_sources() -> dict:
    profiles = [p for p in (_j("accounts.json", {}).get("profiles") or []) if isinstance(p, dict) and p.get("id")]
    acc = [p["id"] for p in profiles if p.get("platform") == "instagram" and not p.get("archived")]
    archived = [p["id"] for p in profiles if p.get("platform") == "instagram" and p.get("archived")]
    posts = _j("reel_posts.json", {})
    posts = posts.get("posts") if isinstance(posts, dict) and "posts" in posts else posts
    posts = list(posts.values()) if isinstance(posts, dict) else (posts or [])
    recs = (_j("source_video_fit.json", {}).get("records") or {})
    reviews = []
    try:
        for line in (STATE / "review_log.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                reviews.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    jobs = []
    try:
        db = sqlite3.connect(QUEUE_DB, uri=True, timeout=5)
        jobs = [r[0] for r in db.execute("select updated_at from jobs where state='completed'")]
    except sqlite3.Error:
        pass
    ledger = []
    try:
        for line in (STATE / "higgsfield_ledger_mirror.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                ledger.append(json.loads(line))
            except ValueError:
                pass
    except OSError:
        pass
    return {"accounts": acc, "accounts_archived": archived, "posts": [p for p in posts if isinstance(p, dict)], "reads": _j("zernio_reel_reads.json", {}),
            "revenue_days": _j("revenue_daily.json", {}).get("days") or [], "changes": _j("change_log.json", {}).get("changes") or [],
            "adds": _j("source_adds.json", {}).get("adds") or [],
            "judged": [r.get("judged_at") for r in (recs.values() if isinstance(recs, dict) else recs) if isinstance(r, dict)],
            "reviews": reviews, "jobs_done": jobs, "ledger": ledger, "version_fn": _version_fn(), "pv": _j("profile_visits.json", {}),
            "link": _days("link_daily.json"), "phone": _days("phone_metrics.json"),
            "sn": _j("stacked_net.json", {}), **_desire_src()}


def _desire_src() -> dict:
    """BIRTHGATE phase B: each vertical's desire label (market_desire cluster_tags, confirmed) + the bank version, and the merge alias
    (a variation reads under its vertical). Unreadable = no desire keys on the rows (the rows stay as before)."""
    try:
        md = _j("market_desire.json", {}) or {}
        tags = md.get("cluster_tags") or {}
        des = {str(k).upper(): ((v or {}).get("desire") or {}).get("confirmed") for k, v in tags.items() if isinstance(v, dict)}
        ver = (((md.get("bank_list") or {}).get("approved") or {}).get("version"))
        merged = {str(k).upper(): str((v or {}).get("into") or "").upper() for k, v in ((_j("source_clusters.json", {}) or {}).get("merged") or {}).items()}

        def res(c):
            c, seen = str(c or "").upper(), set()
            while c in merged and c not in seen:
                seen.add(c)
                c = merged[c]
            return c
        return {"desires": {k: v for k, v in des.items() if v}, "desire_version": ver, "resolve": res}
    except Exception:  # noqa: BLE001
        return {}


def _version_fn():
    try:
        try:
            import steer as _ST
        except ImportError:  # run as python -m core.daily_log
            from core import steer as _ST
        def _for(day, acc=None):   # steer-models-1117: each account row gets its own model's positioning version
            mid = None
            if acc:
                try:
                    mid = _ST._M().of_account(str(acc))
                except Exception:  # noqa: BLE001
                    mid = None
            return _ST.version_on(day, model=mid)
        return _for
    except Exception:  # noqa: BLE001
        return None


def write_day(day: str, src: dict | None = None, out_dir: Path | None = None) -> Path:
    out = Path(out_dir or OUT)
    out.mkdir(parents=True, exist_ok=True)
    rows = build_day(day, src if src is not None else load_sources())
    path = out / f"{day}.jsonl"
    tmp = path.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)
    return path


WEEKS_DIR = "weeks"                       # subsweek-1201: <daily log>/weeks/<ICT Monday>.jsonl
_CONF_RANK = {"high": 0, "medium": 1, "low": 2}   # Stacked NET trace labels (core/stacked_net.py); anything else ranks weakest


def _monday(d) -> str:
    return (d - timedelta(days=d.weekday())).isoformat()


def _weakest(by: dict):
    return max(by, key=lambda c: _CONF_RANK.get(c, 9)) if by else None


def _conf_split(by: dict) -> dict:
    return {c: round(v, 2) for c, v in sorted(by.items(), key=lambda x: _CONF_RANK.get(x[0], 9)) if round(v, 2)}


def build_weeks(src: dict, today: str) -> dict:
    """Pure. subsweek-1201 (Vincent Dec 1): {week_of (ICT Monday): rows} for every week with data up to the week of `today` (ICT).
    Row 1 = the week: real members who joined (all), the part traced to one account, the rest, NET all / traced (stacked_net weeks).
    Then one row per account: link_visits_utc / link_clicks_utc (UTC link days on the calendar dates Mon-Sun, link_days = days found,
    None when none), subs_new (real members by ICT join day x the fan's account share, as core/stacked_net splits the fan) and
    net_usd (the fan's NET that ICT week x the share), each also per Stacked confidence (high = exact link code, medium = Stacked's
    signup that day, low = several links or clicks only) with the weakest label that counted. Shares stay fractions: a split fan is
    never rounded into a whole subscriber. No readable NET trace = None (missing), never 0."""
    t = date.fromisoformat(today)
    last = _monday(t)
    sn = src.get("sn") if isinstance(src.get("sn"), dict) else {}
    fans = sn.get("fans") if isinstance(sn.get("fans"), list) else None
    acc = defaultdict(lambda: {"visits": None, "clicks": None, "days": 0, "subs": defaultdict(float), "net": defaultdict(float)})
    wk_all, wk_traced = defaultdict(int), defaultdict(float)
    for day, rows in (src.get("link") or {}).items():
        try:
            wk = _monday(date.fromisoformat(str(day)))
        except ValueError:
            continue
        for a, c in (rows.items() if isinstance(rows, dict) else ()):
            v, k = _n((c or {}).get("visits")), _n((c or {}).get("clicks"))
            if v is None and k is None:
                continue
            x = acc[(wk, a)]
            x["days"] += 1
            if v is not None:
                x["visits"] = (x["visits"] or 0) + v
            if k is not None:
                x["clicks"] = (x["clicks"] or 0) + k
    for f in fans or []:
        if not isinstance(f, dict):
            continue
        conf = f.get("confidence") or "none"
        split = {a: float(s) for a, s in (f.get("account_ids") or {}).items() if isinstance(s, (int, float)) and not isinstance(s, bool)}
        j = _ts(f.get("joined"))
        if j and f.get("member") and not f.get("test_member"):
            wk = _monday(j.astimezone(ICT).date())
            wk_all[wk] += 1
            for a, s in split.items():
                acc[(wk, a)]["subs"][conf] += s
                wk_traced[wk] += s
        for wk, v in (f.get("net_by_week") or {}).items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                for a, s in split.items():
                    acc[(str(wk), a)]["net"][conf] += float(v) * s
    sn_weeks = {str(r.get("week_of")): r for r in sn.get("weeks") or [] if isinstance(r, dict)}
    weeks = sorted({w for w, _ in acc} | set(wk_all) | (set(sn_weeks) if fans is not None else set()))
    out = {}
    for wk in (w for w in weeks if w <= last):
        end = (date.fromisoformat(wk) + timedelta(days=6)).isoformat()
        done = end < today
        sw = sn_weeks.get(wk) or {}
        rows = [{"row": "week", "week_of": wk, "week_end": end, "complete": done, "trace_at": sn.get("at"),
                 "subs_new_all": wk_all[wk] if fans is not None else None,
                 "subs_traced": round(wk_traced[wk], 2) if fans is not None else None,
                 "subs_not_traced": round(wk_all[wk] - wk_traced[wk], 2) if fans is not None else None,
                 "net_usd_all": round(float(sw.get("net") or 0), 2) if fans is not None else None,
                 "net_usd_traced": round(float(sw.get("traced_account") or 0), 2) if fans is not None else None}]
        for a in sorted(a for w, a in acc if w == wk):
            x = acc[(wk, a)]
            subs, net = {c: v for c, v in x["subs"].items() if round(v, 2)}, {c: v for c, v in x["net"].items() if round(v, 2)}
            rows.append({"row": "account_week", "week_of": wk, "week_end": end, "complete": done, "account": a,
                         "link_visits_utc": x["visits"], "link_clicks_utc": x["clicks"], "link_days": x["days"],
                         "subs_new": round(float(sum(subs.values())), 2) if fans is not None else None,
                         "subs_by_confidence": _conf_split(subs) if fans is not None else None,
                         "subs_confidence": _weakest(subs) if fans is not None else None,
                         "net_usd": round(float(sum(net.values())), 2) if fans is not None else None,
                         "net_by_confidence": _conf_split(net) if fans is not None else None,
                         "net_confidence": _weakest(net) if fans is not None else None})
        out[wk] = rows
    return out


def write_weeks(src: dict, today: str, out_dir: Path | None = None) -> list:
    """subsweek-1201: one file per ICT week under <daily log>/weeks/ (never among the day files); same sources = same bytes."""
    out = Path(out_dir or OUT) / WEEKS_DIR
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for wk, rows in build_weeks(src, today).items():
        p = out / f"{wk}.jsonl"
        tmp = p.with_suffix(".tmp")
        tmp.write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        tmp.replace(p)
        paths.append(p)
    return paths


def run(day: str | None = None, backfill: int = 0) -> list[str]:
    end = datetime.strptime(day, "%Y-%m-%d").date() if day else (datetime.now(ICT) - timedelta(days=1)).date()
    src = load_sources()
    days = [str(write_day((end - timedelta(days=i)).isoformat(), src)) for i in range(backfill, -1, -1)]
    return days + [str(x) for x in write_weeks(src, datetime.now(ICT).date().isoformat())]   # subsweek-1201


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--day")
    ap.add_argument("--backfill", type=int, default=0)
    a = ap.parse_args(argv)
    for p in run(a.day, a.backfill):
        print(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
