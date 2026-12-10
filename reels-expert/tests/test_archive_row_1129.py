"""SWITCHON2 (Nov 29): the archive list's daily cap, the running-Test skip and Elle's Board row (Rounds section).
Temp state only (ARCHIVE_FLAGS_STATE_DIR set before import); stub sources; no live store is read or written.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_archive_row_1129"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="arow1129-"))
os.environ["ARCHIVE_FLAGS_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import archive_flags as AF  # noqa: E402
import autopilot_scope as AS  # noqa: E402
import today_view as TV  # noqa: E402

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)
BARS = {"reel_us": 30.0, "reel_read_h": 48.0, "carousel_us": 30.0, "carousel_read_h": 168.0, "carousel_min_reach": 100.0}


def iso(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def flat(views=4000):
    return [((NOW - timedelta(days=i)).date().isoformat(), views if i <= 3 else views - 500 * (i - 3)) for i in range(6, -1, -1)]


def reel(code, age_days, acct="acct1", **kw):
    return {"account": acct, "kind": "reel", "url": f"https://www.instagram.com/reel/{code}/",
            "posted_at": iso(NOW - timedelta(days=age_days)), "thumbnail": f"https://t/{code}.jpg", "test_ids": [], **kw}


def rd(us, posted_age):
    return [{"us_pct": us, "at": iso(NOW - timedelta(days=posted_age - 8)), "age_h": 192.0, "source": "stub"}]


def sources(posts, us=None, open_tests=None):
    us = us or {}
    return {"accounts": {"acct1": "one.test", "acct2": "two.test"}, "posts": posts,
            "reads": {p["url"].split("/")[-2]: rd(us.get(p["url"].split("/")[-2], 12.0), 30) for p in posts},
            "series": {p["url"].split("/")[-2]: flat() for p in posts}, "removed": {}, "open_tests": open_tests or {},
            "bars": dict(BARS), "errors": []}


def codes(res):
    return [r["code"] for a in res["accounts"] for r in a["posts"]]


def switch(on):
    p = TMP / "archive_flags.on"
    if on:
        p.write_text(json.dumps({"on": True}))
    elif p.exists():
        p.unlink()


def clear_done():
    (TMP / "archive_flags_done.json").unlink(missing_ok=True)


TEN = [reel(f"R{i:02d}", 30 - i, acct="acct1" if i % 2 else "acct2") for i in range(10)]   # R00 oldest ... R09 newest


class Cap(unittest.TestCase):
    def setUp(self):
        switch(True)
        clear_done()

    def test_cap_is_a_labelled_default_of_6(self):
        self.assertEqual(AF.DAILY_CAP, 6)
        src = (ROOT / "core" / "archive_flags.py").read_text(encoding="utf-8")
        line = next(ln for ln in src.splitlines() if ln.startswith("DAILY_CAP"))
        self.assertIn("default", line.lower())

    def test_cap_6_across_accounts_oldest_first(self):
        r = AF.flags(now=NOW, sources=sources(TEN))
        self.assertEqual(r["n"], 6)
        self.assertEqual(sorted(codes(r)), [f"R{i:02d}" for i in range(6)])
        self.assertEqual({a["account"] for a in r["accounts"]}, {"acct1", "acct2"})
        self.assertEqual(r["cap"]["held_back"], 4)
        self.assertEqual(r["counts"].get("held for a later day (daily cap)"), 4)

    def test_same_age_weakest_first(self):
        posts = [reel("Swk", 20), reel("Sst", 20)]
        r = AF.flags(now=NOW, sources=sources(posts, us={"Swk": 5.0, "Sst": 25.0}))
        self.assertEqual(r["n"], 2)
        AF.DAILY_CAP, keep = 1, AF.DAILY_CAP
        try:
            r = AF.flags(now=NOW, sources=sources(posts, us={"Swk": 5.0, "Sst": 25.0}))
        finally:
            AF.DAILY_CAP = keep
        self.assertEqual(codes(r), ["Swk"])

    def test_marked_today_counts_toward_the_cap(self):
        for c in ("R00", "R01"):
            AF.mark_archived(f"https://www.instagram.com/reel/{c}/", by="Elle", now=NOW - timedelta(hours=1))
        r = AF.flags(now=NOW, sources=sources(TEN))
        self.assertEqual(r["n"], 4)
        self.assertEqual(r["cap"]["done_today"], 2)
        self.assertEqual(sorted(codes(r)), ["R02", "R03", "R04", "R05"])

    def test_marked_yesterday_does_not_count(self):
        AF.mark_archived("https://www.instagram.com/reel/R00/", by="Elle", now=NOW - timedelta(days=2))
        r = AF.flags(now=NOW, sources=sources(TEN))
        self.assertEqual(r["n"], 6)
        self.assertEqual(r["cap"]["done_today"], 0)

    def test_six_done_today_lists_nothing_more(self):
        for i in range(6):
            AF.mark_archived(f"https://www.instagram.com/reel/R{i:02d}/", by="Elle", now=NOW - timedelta(minutes=5))
        r = AF.flags(now=NOW, sources=sources(TEN))
        self.assertEqual(r["n"], 0)
        self.assertEqual(r["cap"]["held_back"], 4)

    def test_running_test_never_listed_and_not_counted(self):
        posts = TEN + [reel("Tin1", 40, test_ids=["camp_9"]), reel("Tin2", 41)]
        r = AF.flags(now=NOW, sources=sources(posts, open_tests={"camp_9": set(), "camp_8": {"Tin2"}}))
        self.assertNotIn("Tin1", codes(r))
        self.assertNotIn("Tin2", codes(r))
        self.assertEqual(r["n"], 6)
        self.assertEqual(r["counts"].get("in a running Test"), 2)
        self.assertFalse(any(row.get("in_test") for a in r["accounts"] for row in a["posts"]))

    def test_closed_test_still_listed(self):
        r = AF.flags(now=NOW, sources=sources([reel("Tcl", 20, test_ids=["camp_7"])]))
        self.assertEqual(codes(r), ["Tcl"])


def flags_on(n=3, done=0):
    rows = [{"code": f"C{i}", "link": f"https://www.instagram.com/reel/C{i}/", "thumbnail": f"https://t/C{i}.jpg", "kind": "reel",
             "account": "one.test", "us_share": 12.0, "reason": "Viewers not American: US share 12.0% (bar 30%)"} for i in range(n)]
    return {"on": True, "n": n, "accounts": [{"account": "acct1", "handle": "one.test", "posts": rows}] if rows else [],
            "cap": {"per_day": 6, "done_today": done, "room": 6 - done, "held_back": 0},
            "done_today": [{"code": f"D{i}", "by": "Elle", "at": "2026-11-29T10:00:00Z"} for i in range(done)]}


class Row(unittest.TestCase):
    def test_row_picture_first_one_line(self):
        row = TV.archive_row(flags_on(3))
        self.assertEqual(row["title"], "Archive these 3 posts")
        self.assertEqual([p["img"] for p in row["pics"]], ["https://t/C0.jpg", "https://t/C1.jpg", "https://t/C2.jpg"])
        self.assertTrue(all(p["link"].startswith("https://www.instagram.com/") for p in row["pics"]))
        self.assertEqual(row["codes"], ["C0", "C1", "C2"])
        self.assertFalse(row["done"])

    def test_one_post_singular(self):
        self.assertEqual(TV.archive_row(flags_on(1))["title"], "Archive this post")

    def test_hidden_when_switch_off(self):
        self.assertIsNone(TV.archive_row({"on": False, "n": 0, "accounts": [], "reason": "switched off"}))
        self.assertIsNone(TV.archive_row(dict(flags_on(3), on=False)))
        self.assertIsNone(TV.archive_row(None))

    def test_hidden_when_list_empty_and_nothing_done(self):
        self.assertIsNone(TV.archive_row(flags_on(0)))

    def test_ticked_when_today_is_done(self):
        row = TV.archive_row(flags_on(0, done=6))
        self.assertTrue(row["done"])
        self.assertEqual(row["title"], "Archived 6 posts today")
        self.assertEqual(row["codes"], [])

    def test_no_numbers_but_n_for_elle(self):
        row = TV.archive_row(flags_on(3))
        txt = json.dumps(row).lower()
        for w in ("us_share", "12.0", "bar 30", "viewers not american", "money", "positioning"):
            self.assertNotIn(w, txt)

    def test_owner_check_routes_it_to_elle(self):
        self.assertEqual(AS.step_of("Archive these 3 posts"), "archive")
        self.assertEqual(AS.step_of("Archived 6 posts today"), "archive")
        self.assertEqual(AS.owner_of("M1", "archive"), "Elle")
        row = TV.archive_row(flags_on(3))
        self.assertEqual(AS.keep("Elle", [row]), [row])
        self.assertEqual(AS.keep("Vincent", [row]), [])

    def test_row_sits_in_rounds(self):
        steps = [{"key": "alerts"}, {"key": "rounds", "rounds": {"routes": [], "fb": []}, "red": False}, {"key": "review"}]
        row = TV.archive_row(flags_on(2))
        out = TV.with_archive(steps, row)
        rnd = next(s for s in out if s["key"] == "rounds")
        self.assertEqual(rnd["rounds"]["archive"], row)
        self.assertTrue(rnd["red"])
        self.assertNotIn("archive", next(s for s in TV.with_archive(steps, None) if s["key"] == "rounds")["rounds"])
        done = TV.archive_row(flags_on(0, done=2))
        self.assertFalse(next(s for s in TV.with_archive(steps, done) if s["key"] == "rounds")["red"])


class Tick(unittest.TestCase):
    def setUp(self):
        switch(True)
        clear_done()
        self.src = sources(TEN)
        self.fl = lambda: AF.flags(now=NOW, sources=self.src)   # noqa: E731

    def test_elle_ticks_the_listed_posts(self):
        listed = codes(self.fl())
        d, c = TV.archive_post("Elle", listed, flags_fn=self.fl, now=NOW)
        self.assertEqual(c, 200, d)
        self.assertEqual(d["marked"], 6)
        done = json.loads((TMP / "archive_flags_done.json").read_text())["done"]
        self.assertEqual(sorted(done), sorted(listed))
        self.assertTrue(all(v["by"] == "Elle" for v in done.values()))
        self.assertEqual(self.fl()["n"], 0)   # the cap is used for today

    def test_refuses_codes_not_on_the_list(self):
        d, c = TV.archive_post("Elle", ["R09"], flags_fn=self.fl, now=NOW)
        self.assertEqual(c, 400)
        self.assertFalse((TMP / "archive_flags_done.json").exists())

    def test_refuses_vincent_and_strangers(self):
        for who in ("Vincent", None, "bot"):
            d, c = TV.archive_post(who, ["R00"], flags_fn=self.fl, now=NOW)
            self.assertEqual(c, 403, who)
        self.assertFalse((TMP / "archive_flags_done.json").exists())

    def test_refuses_when_off(self):
        switch(False)
        d, c = TV.archive_post("Elle", ["R00"], flags_fn=self.fl, now=NOW)
        self.assertEqual(c, 400)
        self.assertFalse((TMP / "archive_flags_done.json").exists())

    def test_refuses_empty(self):
        d, c = TV.archive_post("Elle", [], flags_fn=self.fl, now=NOW)
        self.assertEqual(c, 400)


class BoardJS(unittest.TestCase):
    def test_board_draws_the_row_and_posts_the_tick(self):
        h = (ROOT / "dashboard" / "assets" / "hole" / "board.html").read_text(encoding="utf-8")
        self.assertIn("st.rounds.archive", h)
        self.assertIn("data-arch", h)
        self.assertIn("{archive:", h.replace(" ", "").replace("{archive:", "{archive:"))


if __name__ == "__main__":
    unittest.main()
