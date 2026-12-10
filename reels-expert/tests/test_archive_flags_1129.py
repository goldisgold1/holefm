"""ap1129 ARCH: archive flags (core/archive_flags.py). One test per row of the design's "Rules to prove" table
(/root/ap1129/ARCH/DESIGN.md). Stubs only: the sources are built here, the module's state dir is a temp dir (set before import),
no real store is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_archive_flags_1129.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="af1129-"))
os.environ["ARCHIVE_FLAGS_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(ROOT / "core"))
import archive_flags as AF  # noqa: E402

assert str(AF.STATE).startswith(str(TMP)), "state dir must be the temp dir"
bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
BARS = {"reel_us": 30.0, "reel_read_h": 48.0, "carousel_us": 30.0, "carousel_read_h": 168.0, "carousel_min_reach": 100.0,
        "why": "stub bars"}


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def series_flat(views, days=6):
    """A daily cumulative series that stopped growing: same views for the last 3 days."""
    out = []
    for i in range(days, -1, -1):
        d = (NOW - timedelta(days=i)).date().isoformat()
        out.append((d, views if i <= 3 else views - 500 * (i - 3)))
    return out


def series_growing(views, days=6):
    return [((NOW - timedelta(days=i)).date().isoformat(), views - 400 * i) for i in range(days, -1, -1)]


def src(posts, reads=None, series=None, removed=None, open_tests=None):
    return {"accounts": {"acct1": "scarlett.test"}, "posts": posts, "reads": reads or {}, "series": series or {},
            "removed": removed or {}, "open_tests": open_tests or {}, "bars": dict(BARS), "errors": []}


def reel(code, age_days=10, **kw):
    return {"account": "acct1", "kind": "reel", "url": f"https://www.instagram.com/reel/{code}/",
            "posted_at": iso(NOW - timedelta(days=age_days)), "thumbnail": f"https://t/{code}.jpg", "test_ids": [], **kw}


def rd(us, age_days_at_read=8, posted_age_days=10, source="usr_evidence"):
    at = NOW - timedelta(days=posted_age_days - age_days_at_read)
    return [{"us_pct": us, "at": iso(at), "age_h": age_days_at_read * 24.0, "source": source}]


def switch(on):
    p = TMP / "archive_flags.on"
    if on:
        p.write_text(json.dumps({"on": True}))
    elif p.exists():
        p.unlink()


def codes(res):
    return [r["code"] for a in res["accounts"] for r in a["posts"]]


def skip_of(res, code):
    return next((s["skip"] for s in res.get("skipped") or [] if s["code"] == code), None)


switch(True)

# R1 bar
s = src([reel("Aunder"), reel("Bover"), reel("Cequal")],
        reads={"Aunder": rd(18.0), "Bover": rd(41.0), "Cequal": rd(30.0)},
        series={"Aunder": series_flat(4000), "Bover": series_flat(4000), "Cequal": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R1 under the bar is flagged", codes(r) == ["Aunder"], codes(r))
ok("R1 at the bar (30.0) is kept", skip_of(r, "Cequal") and "not under" in skip_of(r, "Cequal"), skip_of(r, "Cequal"))

# R2 no US read
s = src([reel("Dnoread")], series={"Dnoread": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R2 no US read is never flagged", codes(r) == [], codes(r))
ok("R2 no US read is counted with its reason", r["counts"].get("no US read", 0) == 1 and "no US read" in (skip_of(r, "Dnoread") or ""),
   (r["counts"], skip_of(r, "Dnoread")))
s = src([reel("Dnull")], reads={"Dnull": [{"us_pct": None, "at": iso(NOW - timedelta(days=2)), "age_h": 192, "source": "x"}]},
        series={"Dnull": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R2 a read with US share None is not a read", codes(r) == [] and r["counts"].get("no US read") == 1, r["counts"])

# R3 age
s = src([reel("Eyoung", age_days=6)], reads={"Eyoung": rd(10.0, age_days_at_read=3, posted_age_days=6)},
        series={"Eyoung": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R3 under 7 days old is not flagged", codes(r) == [] and "7 days" in (skip_of(r, "Eyoung") or ""), skip_of(r, "Eyoung"))

# R4 still pushed
s = src([reel("Fpush")], reads={"Fpush": rd(12.0)}, series={"Fpush": series_growing(9000)})
r = AF.flags(now=NOW, sources=s)
ok("R4 still pushed is not flagged", codes(r) == [] and "still being pushed" in (skip_of(r, "Fpush") or ""), skip_of(r, "Fpush"))
# the small-trickle floor: +20 views in 48 h on a small post counts as stopped
small = [((NOW - timedelta(days=i)).date().isoformat(), 200 - 10 * i) for i in range(6, -1, -1)]
s = src([reel("Ftrickle")], reads={"Ftrickle": rd(12.0)}, series={"Ftrickle": small})
r = AF.flags(now=NOW, sources=s)
ok("R4 a trickle under the floor counts as stopped", codes(r) == ["Ftrickle"], (codes(r), skip_of(r, "Ftrickle")))

# R5 no readable series
s = src([reel("Gnoseries")], reads={"Gnoseries": rd(12.0)})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R5 no series = listed on age only", codes(r) == ["Gnoseries"], codes(r))
ok("R5 the row says the push was not read", "not read" in str(row.get("push")), row.get("push"))
stale = [((NOW - timedelta(days=i)).date().isoformat(), 5000 - 100 * i) for i in range(9, 4, -1)]
s = src([reel("Gstale")], reads={"Gstale": rd(12.0)}, series={"Gstale": stale})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R5 a stale series (newest > 2 days old) is not read", "not read" in str(row.get("push")), row.get("push"))

# R6 early read
s = src([reel("Hearly")], reads={"Hearly": [{"us_pct": 9.0, "at": iso(NOW - timedelta(days=9)), "age_h": 20.0, "source": "x"}]},
        series={"Hearly": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R6 a Reel read under 48 h after posting is not used", codes(r) == [] and "too early" in (skip_of(r, "Hearly") or ""), skip_of(r, "Hearly"))
s = src([reel("Hlater")], reads={"Hlater": [{"us_pct": 50.0, "at": iso(NOW - timedelta(days=9)), "age_h": 20.0, "source": "x"},
                                            {"us_pct": 14.0, "at": iso(NOW - timedelta(days=2)), "age_h": 192.0, "source": "y"}]},
        series={"Hlater": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R6 the newest read old enough wins", codes(r) == ["Hlater"], codes(r))
car = {"account": "acct1", "kind": "carousel", "url": "https://www.instagram.com/p/Hcar/", "posted_at": iso(NOW - timedelta(days=10)),
       "thumbnail": None, "test_ids": [], "reach": 400}
s = src([car], reads={"Hcar": [{"us_pct": 10.0, "at": iso(NOW - timedelta(days=6)), "age_h": 96.0, "source": "carousel post row", "reach": 400}]})
r = AF.flags(now=NOW, sources=s)
ok("R6 a carousel read under 7 days after posting is not used", codes(r) == [] and "too early" in (skip_of(r, "Hcar") or ""), skip_of(r, "Hcar"))

# R7 already archived
s = src([reel("Iremoved"), reel("Ikeep")], reads={"Iremoved": rd(10.0), "Ikeep": rd(10.0)},
        series={"Iremoved": series_flat(4000), "Ikeep": series_flat(4000)}, removed={"Iremoved": "Pixel archive log"})
r = AF.flags(now=NOW, sources=s)
ok("R7 a post archived elsewhere is left out", codes(r) == ["Ikeep"], codes(r))

# R8 in a running Test (SWITCHON2 Nov 29: never listed; archiving would end its read)
s = src([reel("Jtest", test_ids=["camp_9"])], reads={"Jtest": rd(11.0)}, series={"Jtest": series_flat(4000)},
        open_tests={"camp_9": {"Jtest"}})
r = AF.flags(now=NOW, sources=s)
ok("R8 a post in a running Test is never listed", codes(r) == [], codes(r))
ok("R8 it is counted with its reason", r["counts"].get("in a running Test") == 1 and "running Test" in (skip_of(r, "Jtest") or ""),
   (r["counts"], skip_of(r, "Jtest")))
s = src([reel("Jtest2")], reads={"Jtest2": rd(11.0)}, series={"Jtest2": series_flat(4000)}, open_tests={"camp_9": {"Jtest2"}})
r = AF.flags(now=NOW, sources=s)
ok("R8 a running Test that holds the link (no lineage id) also keeps it off", codes(r) == [], codes(r))
s = src([reel("Jtest3", test_ids=["camp_8"])], reads={"Jtest3": rd(11.0)}, series={"Jtest3": series_flat(4000)},
        open_tests={"camp_8": set()})
r = AF.flags(now=NOW, sources=s)
ok("R8 the Reel's own Test id (lineage) keeps it off too", codes(r) == [], codes(r))
s = src([reel("Jclosed", test_ids=["camp_7"])], reads={"Jclosed": rd(11.0)}, series={"Jclosed": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R8 a closed Test does not keep it off", codes(r) == ["Jclosed"] and row.get("in_test") is False, row)

# R9 switch
switch(False)
s = src([reel("Kone")], reads={"Kone": rd(10.0)}, series={"Kone": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("R9 off: empty list with reason 'switched off'", r["accounts"] == [] and r["reason"] == "switched off" and r["on"] is False, r)
r = AF.flags(dry=True, now=NOW, sources=s)
ok("R9 off + dry=True still computes for reports", codes(r) == ["Kone"] and r["dry"] is True, codes(r))
(TMP / "archive_flags.on").write_text("yes")
r = AF.flags(now=NOW, sources=s)
ok("R9 a switch file that is not {on: true} is off", r["reason"] == "switched off", r.get("reason"))
switch(True)

# R10 mark_archived
done = TMP / "archive_flags_done.json"
if done.exists():
    done.unlink()
switch(False)
try:
    AF.mark_archived("https://www.instagram.com/reel/Kone/", by="Elle", now=NOW)
    ok("R10 refused while off", False)
except AF.Refused:
    ok("R10 refused while off", not done.exists())
switch(True)
try:
    AF.mark_archived("https://www.instagram.com/reel/Kone/", by="  ", now=NOW)
    ok("R10 refused without who", False)
except AF.Refused:
    ok("R10 refused without who", not done.exists())
m1 = AF.mark_archived({"url": "https://www.instagram.com/reel/Kone/?igsh=x", "account": "acct1", "kind": "reel"}, by="Elle", now=NOW)
m2 = AF.mark_archived("https://www.instagram.com/reel/Kone", by="Vincent", now=NOW + timedelta(hours=1))
d = json.loads(done.read_text())
ok("R10 first mark writes who and when", d["done"]["Kone"]["by"] == "Elle" and d["done"]["Kone"]["at"] == iso(NOW), d)
ok("R10 second mark changes nothing", m2.get("already") is True and d["done"]["Kone"]["by"] == "Elle" and len(d["done"]) == 1, (m2, d))
r = AF.flags(now=NOW, sources=s)
ok("R10 a post marked done leaves the list", codes(r) == [] and skip_of(r, "Kone") and "marked archived" in skip_of(r, "Kone"), skip_of(r, "Kone"))
done.write_text("{broken")
r = AF.flags(now=NOW, sources=s)
ok("R10 an unreadable done file refuses to list", r["accounts"] == [] and "done file" in str(r.get("reason")), r.get("reason"))
done.unlink()

# R11 Elle's words
s = src([reel("Lwords")], reads={"Lwords": rd(17.94)}, series={"Lwords": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R11 reason = viewers not American + the share", row.get("reason", "").startswith("Viewers not American") and "17.9%" in row.get("reason", ""),
   row.get("reason"))
need = {"account", "kind", "link", "thumbnail", "posted_at", "us_share", "reason", "since"}
ok("R11 the row has the asked fields", need <= set(row), sorted(set(row)))
forbid = ("money", "revenue", "usd", "$", "positioning", "pos-", "persona", "cluster", "subs", "net")
elle_text = json.dumps({k: row[k] for k in need}).lower()
ok("R11 no money or positioning words or numbers in Elle's fields", not any(w in elle_text for w in forbid), elle_text)
ok("R11 since = 7 days after posting or the read, whichever is later (here the read)", row.get("since") == iso(NOW - timedelta(days=2)),
   row.get("since"))
s = src([reel("Lsince")], reads={"Lsince": rd(17.0, age_days_at_read=3)}, series={"Lsince": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R11 since = day 7 when the read came earlier", row.get("since") == iso(NOW - timedelta(days=3)), row.get("since"))

# R12 carousel reach floor
car = {"account": "acct1", "kind": "carousel", "url": "https://www.instagram.com/p/Mcar/", "posted_at": iso(NOW - timedelta(days=10)),
       "thumbnail": None, "test_ids": []}
s = src([car], reads={"Mcar": [{"us_pct": 5.0, "at": iso(NOW - timedelta(days=2)), "age_h": 192.0, "source": "carousel post row", "reach": 60}]})
r = AF.flags(now=NOW, sources=s)
ok("R12 a carousel under 100 reach has no US read", codes(r) == [] and "no US read" in (skip_of(r, "Mcar") or ""), skip_of(r, "Mcar"))
car2 = dict(car, url="https://www.instagram.com/p/Mcar2/")
s = src([car2], reads={"Mcar2": [{"us_pct": 5.0, "at": iso(NOW - timedelta(days=2)), "age_h": 192.0, "source": "carousel post row", "reach": 300}]})
r = AF.flags(now=NOW, sources=s)
row = next((x for a in r["accounts"] for x in a["posts"]), {})
ok("R12 a carousel at 300 reach, 7+ days, US 5% is flagged (push not read: no series for carousels)",
   codes(r) == ["Mcar2"] and row.get("kind") == "carousel" and "not read" in str(row.get("push")), row)

# R13 a Reel Instagram no longer shows (Zernio sync unavailable) is left out, with that reason
feed = {"reels": [{"url": "https://www.instagram.com/reel/Pgone/", "published_at": iso(NOW - timedelta(days=30)), "sync_status": "unavailable",
                   "metrics": {"views": 1500, "lastUpdated": "2026-10-27T13:35:51Z"}},
                  {"url": "https://www.instagram.com/reel/Plive/", "published_at": iso(NOW - timedelta(days=30)), "sync_status": "synced",
                   "thumbnail_url": "https://t/Plive.jpg", "metrics": {"views": 900}, "lineage": {"test_id": "camp_1"}}]}
rows, gone = AF.feed_rows("acct1", feed)
ok("R13 an unavailable Reel is marked gone with its reason", "Pgone" in gone and "no longer shows" in gone["Pgone"], gone)
ok("R13 a synced Reel stays a post with its thumbnail and Test id",
   [c for c, _ in rows] == ["Plive"] and rows[0][1]["thumbnail"] == "https://t/Plive.jpg" and rows[0][1]["test_ids"] == ["camp_1"], rows)
s = src([reel("Pgone")], reads={"Pgone": rd(10.0)}, series={"Pgone": series_flat(4000)}, removed=gone)
r = AF.flags(now=NOW, sources=s)
ok("R13 a gone Reel is not listed", codes(r) == [] and "no longer shows" in (skip_of(r, "Pgone") or ""), skip_of(r, "Pgone"))

# shape: one entry per account, with handle
s = src([reel("Nshape")], reads={"Nshape": rd(10.0)}, series={"Nshape": series_flat(4000)})
r = AF.flags(now=NOW, sources=s)
ok("shape: per account with its handle", r["accounts"][0]["account"] == "acct1" and r["accounts"][0]["handle"] == "scarlett.test", r["accounts"])

print(f"\n{'ALL PASS' if not bad else str(len(bad)) + ' FAILED: ' + ', '.join(bad)}")
sys.exit(1 if bad else 0)
