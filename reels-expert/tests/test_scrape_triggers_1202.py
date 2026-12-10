"""C-SL01 scrape triggers (Vincent Dec 1 2026: "lets turn it into auto scraping when theres trigger, trigger 1 is every 4 weeks" +
"put that on the list"). core/scrape_triggers.py starts the EXISTING bounded market round (apify_intake.market_round) when a trigger
fires: low stock in a Production vertical, views falling 2 Production windows in a row (trigger D), a new model, fewer than 2 untested
verticals, every 4 weeks. Guards: one round per run, each trigger at most once in 7 days, $2 a round and the month's cap (the
round's own), never live while market_round would refuse, ONE off switch (state/upstream.json settings.scrape_triggers, exactly
true = on; anything else = log "would fire" only).
Temp folders only; the inputs come through the hook, market_round is a fake (or the real one with its plan and ledger stubbed, dry
only); no Apify, no live file. Run: python -m unittest tests.test_scrape_triggers_1202"""
import fcntl, json, os, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="st1202-"))
os.environ["SCRAPE_TRIGGERS_STATE_DIR"] = str(TMP)
for k in ("APIFY_STATE_DIR", "SOURCING_STATE_DIR", "UPBANK_STATE_DIR", "VERTICALS_STATE_DIR", "MODELS_STATE_DIR"):
    os.environ[k] = str(TMP / "other")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import scrape_triggers as ST  # noqa: E402
import apify_intake as AI  # noqa: E402

assert str(ST.STATE).startswith(str(TMP)) and str(AI.STATE).startswith(str(TMP)), "never the live state"

NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
ago = lambda **kw: (NOW - timedelta(**kw)).strftime("%Y-%m-%dT%H:%M:%SZ")


def quiet(**over):
    """Inputs on which nothing fires (every trigger just inside its line)."""
    base = {"errors": {}, "rounds": [{"at": ago(days=3), "targets": None, "creators": 10, "by": "Vincent", "reason": "map"}],
            "switch_off_at": ago(days=14), "stock_at": ago(hours=1),
            "production": {"C2": {"weeks_left": 5.0, "fresh": 70, "need_week": 14, "usable": 80, "creators": ["c2a", "c2b"]},
                           "C5": {"weeks_left": 4.0, "fresh": 56, "need_week": 14, "usable": 400, "creators": ["c5a", "c5b", "c5c"]}},
            "untested": {"M1": {"name": "Scarlett", "bank": ["C2", "C5", "C7", "C8"], "untested": ["C7", "C8"]}},
            "models": {"M1": {"name": "Scarlett", "added_at": None}}, "falling": []}
    base.update(over)
    return base


def all_fire():
    return quiet(rounds=[], switch_off_at=None,
                 production={"C2": {"weeks_left": 5.0, "fresh": 70, "need_week": 14, "usable": 80, "creators": ["c2a", "c2b"]},
                             "C5": {"weeks_left": 1.0, "fresh": 14, "need_week": 14, "usable": 400, "creators": ["c5a", "c5b", "c5c"]}},
                 untested={"M1": {"name": "Scarlett", "bank": ["C2", "C5", "C7"], "untested": ["C7"]}},
                 models={"M1": {"name": "Scarlett", "added_at": None}, "M2": {"name": "Vivian", "added_at": ago(days=2)}},
                 falling=[{"vertical": "C2", "handle": "@acct", "run": 2, "windows": ["w1", "w2"], "creators": ["c2a", "c2b", "c2z"]}])


def row(rows, tid):
    return next(r for r in rows if r["id"] == tid)


CALLS = []
PLAN = {}
RESULT = {}
APIFY = {}


def fake_round(**kw):
    CALLS.append(kw)
    if kw.get("dry"):
        return {"ran": False, "dry": True, **PLAN}
    if RESULT.get("raise"):
        raise RuntimeError("stub: the round broke half-way")
    return dict(RESULT)


def live_calls():
    return [c for c in CALLS if not c.get("dry")]


class Base(unittest.TestCase):
    n = 0

    def setUp(self):
        Base.n += 1
        ST.STATE = TMP / f"case{Base.n}"
        ST.STATE.mkdir(parents=True)
        self.inputs = all_fire()
        # the stock reading is always an hour old at the run's own clock (staleness is tested on evaluate directly)
        ST.INPUTS_HOOK = lambda now: dict(self.inputs, stock_at=(now - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        ST.ROUND_HOOK = fake_round
        ST.APIFY_STATE_HOOK = lambda: dict(APIFY)
        CALLS.clear()
        PLAN.clear()
        PLAN.update({"would_read": ["c5a", "c2a"], "est_usd": 0.5, "cap_usd": 1.5, "cap_from": "the round's cap", "month_spent_usd": 1.0,
                     "month_cap_usd": 20.0, "eligible": 5, "left_out": 0, "skipped": {}})
        RESULT.clear()
        RESULT.update({"ran": True, "creators": 2, "reels": 30, "usd": 0.48})
        APIFY.clear()
        APIFY.update({"on": True, "why": ""})

    def switch(self, value=True, raw=None):
        p = ST.STATE / "upstream.json"
        if raw is not None:
            p.write_text(raw, encoding="utf-8")
        else:
            p.write_text(json.dumps({"switches": {"market_scrape": False}, "settings": ({"scrape_triggers": value} if value is not None else {})}),
                         encoding="utf-8")

    def doc(self):
        return json.loads((ST.STATE / "scrape_triggers.json").read_text(encoding="utf-8"))


class Evaluate(Base):
    """Each trigger fires on its case and stays quiet on the near-miss."""

    def test_quiet_base(self):
        rows = ST.evaluate(quiet(), NOW)
        self.assertEqual([r["id"] for r in rows], list(ST.PRIORITY))
        self.assertEqual([r["id"] for r in rows if r["fire"]], [])

    def test_every_4_weeks(self):
        self.assertTrue(row(ST.evaluate(quiet(rounds=[], switch_off_at=None), NOW), "every_4_weeks")["fire"])   # nothing on record
        full = lambda **kw: [{"at": ago(**kw), "targets": None, "creators": 8}]
        self.assertTrue(row(ST.evaluate(quiet(rounds=full(days=28), switch_off_at=ago(days=40)), NOW), "every_4_weeks")["fire"])
        near = row(ST.evaluate(quiet(rounds=full(days=27, hours=23), switch_off_at=ago(days=40)), NOW), "every_4_weeks")
        self.assertFalse(near["fire"], near["why"])
        # a targeted round or a round that read nobody does not reset the 4-week clock
        r = [{"at": ago(days=1), "targets": ["c5a"], "creators": 3}, {"at": ago(days=2), "targets": None, "creators": 0}] + full(days=30)
        self.assertTrue(row(ST.evaluate(quiet(rounds=r, switch_off_at=ago(days=40)), NOW), "every_4_weeks")["fire"])
        # no round yet: the clock starts when competitor scraping was switched off (the last time the whole market was read)
        self.assertFalse(row(ST.evaluate(quiet(rounds=[], switch_off_at=ago(days=27)), NOW), "every_4_weeks")["fire"])
        self.assertTrue(row(ST.evaluate(quiet(rounds=[], switch_off_at=ago(days=29)), NOW), "every_4_weeks")["fire"])
        self.assertEqual(row(ST.evaluate(quiet(rounds=[], switch_off_at=None), NOW), "every_4_weeks")["targets"], None)  # a full round

    def test_low_stock(self):
        p = quiet()["production"]
        p["C5"]["weeks_left"] = 2.9
        r = row(ST.evaluate(quiet(production=p), NOW), "low_stock")
        self.assertTrue(r["fire"])
        self.assertEqual(r["targets"], ["c5a", "c5b", "c5c"])            # the creators behind the low vertical
        self.assertIn("C5", r["why"])
        p["C5"]["weeks_left"] = 3.0
        self.assertFalse(row(ST.evaluate(quiet(production=p), NOW), "low_stock")["fire"])   # near-miss: exactly 3 weeks
        p["C5"]["weeks_left"], p["C2"]["weeks_left"] = 1.0, 2.0
        both = row(ST.evaluate(quiet(production=p), NOW), "low_stock")
        self.assertEqual(both["targets"], ["c5a", "c2a", "c5b", "c2b", "c5c"])   # lowest first, the two take turns
        p["C5"]["weeks_left"], p["C2"]["weeks_left"] = None, 5.0             # missing is missing, never zero
        self.assertFalse(row(ST.evaluate(quiet(production=p), NOW), "low_stock")["fire"])
        p["C5"]["weeks_left"] = 1.0
        stale = row(ST.evaluate(quiet(production=p, stock_at=ago(hours=ST.STOCK_STALE_H, minutes=1)), NOW), "low_stock")
        self.assertFalse(stale["fire"])
        self.assertEqual(stale["state"], "unknown")
        bad = row(ST.evaluate(quiet(production=p, errors={"production": "ValueError: x"}), NOW), "low_stock")
        self.assertFalse(bad["fire"])

    def test_few_untested(self):
        one = {"M1": {"name": "Scarlett", "bank": ["C2", "C5", "C7"], "untested": ["C7"]}}
        r = row(ST.evaluate(quiet(untested=one), NOW), "few_untested")
        self.assertTrue(r["fire"])
        self.assertIsNone(r["targets"])                                    # a full round (new verticals come from the open piles)
        self.assertFalse(row(ST.evaluate(quiet(), NOW), "few_untested")["fire"])     # near-miss: exactly 2
        self.assertFalse(row(ST.evaluate(quiet(untested=one, errors={"untested": "KeyError"}), NOW), "few_untested")["fire"])

    def test_new_model(self):
        ms = {"M1": {"name": "Scarlett", "added_at": None}, "M2": {"name": "Vivian", "added_at": ago(days=3)}}
        rounds = [{"at": ago(days=5), "targets": None, "creators": 9}, {"at": ago(days=1), "targets": ["x"], "creators": 2}]
        r = row(ST.evaluate(quiet(models=ms, rounds=rounds), NOW), "new_model")
        self.assertTrue(r["fire"], r["why"])
        self.assertIn("Vivian", r["why"])
        rounds.append({"at": ago(days=2), "targets": None, "creators": 9})   # a full round after she was added
        self.assertFalse(row(ST.evaluate(quiet(models=ms, rounds=rounds), NOW), "new_model")["fire"])
        self.assertFalse(row(ST.evaluate(quiet(), NOW), "new_model")["fire"])   # the founding model (no added date) is not new

    def test_views_falling(self):
        f = [{"vertical": "C2", "handle": "@acct", "run": 2, "windows": ["w1", "w2"], "creators": ["c2a", "c2b"]}]
        r = row(ST.evaluate(quiet(falling=f), NOW), "views_falling")
        self.assertTrue(r["fire"])
        self.assertEqual(r["targets"], ["c2a", "c2b"])
        self.assertFalse(row(ST.evaluate(quiet(falling=[]), NOW), "views_falling")["fire"])


class Run(Base):
    def test_switch_off_never_calls_market_round_live(self):
        for setting in (None, False, "true", 1, "raw-bad"):
            CALLS.clear()
            if setting == "raw-bad":
                self.switch(raw="{not json")
            else:
                self.switch(setting)
            out = ST.run(dry=False, now=NOW)
            self.assertEqual(live_calls(), [], f"setting {setting!r} must be off")
            self.assertTrue(all(c.get("dry") for c in CALLS))
            self.assertEqual(out["result"], "would fire")
        (ST.STATE / "upstream.json").unlink()                            # no file at all = off too
        CALLS.clear()
        ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        last = self.doc()["log"][-1]
        self.assertEqual((last["switch"], last["result"]), ("off", "would fire"))
        self.assertEqual(self.doc()["served"], {})                       # nothing armed while off

    def test_one_round_per_run_merged_targets(self):
        self.switch(True)
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(len(live_calls()), 1, "exactly one round in one run")
        call = live_calls()[0]
        self.assertEqual(call["max_usd"], 2.0)
        self.assertEqual(call["by"], ST.BY)
        self.assertEqual(call["targets"], ["c5a", "c2a", "c5b", "c2b", "c5c", "c2z"])   # low stock first, falling views merged in
        self.assertTrue(call["reason"].startswith("[triggers: low_stock,views_falling]"))
        self.assertEqual(sorted(self.doc()["served"]), ["low_stock", "views_falling"])
        self.assertTrue(out["result"].startswith("fired"))
        # the full-shape triggers wait for a later run: the next run serves them with ONE full round
        CALLS.clear()
        ST.run(dry=False, now=NOW + timedelta(hours=1))
        self.assertEqual(len(live_calls()), 1)
        self.assertIsNone(live_calls()[0]["targets"])
        self.assertTrue(live_calls()[0]["reason"].startswith("[triggers: new_model,few_untested,every_4_weeks]"))

    def test_seven_day_repeat_guard(self):
        self.switch(True)
        self.inputs = quiet(production={"C5": {"weeks_left": 1.0, "fresh": 14, "need_week": 14, "usable": 9, "creators": ["c5a"]}})
        ST.run(dry=False, now=NOW)
        self.assertEqual(len(live_calls()), 1)
        CALLS.clear()
        out = ST.run(dry=False, now=NOW + timedelta(days=6, hours=23))
        self.assertEqual(live_calls(), [])
        self.assertIn("low_stock", out["held"])
        CALLS.clear()
        ST.run(dry=False, now=NOW + timedelta(days=7, minutes=1))
        self.assertEqual(len(live_calls()), 1)

    def test_guard_survives_a_lost_trigger_log(self):
        self.switch(True)
        self.inputs = quiet(production={"C5": {"weeks_left": 1.0, "fresh": 14, "need_week": 14, "usable": 9, "creators": ["c5a"]}},
                            rounds=quiet()["rounds"] + [{"at": ago(days=2), "targets": ["c5a"], "creators": 1, "by": ST.BY,
                                                         "reason": "[triggers: low_stock] C5: 1.0 weeks of stock left"}])
        out = ST.run(dry=False, now=NOW)                                 # no trigger log, the round log still holds it
        self.assertEqual(live_calls(), [])
        self.assertIn("low_stock", out["held"])

    def test_never_live_while_market_round_would_refuse(self):
        self.switch(True)
        PLAN.update(would_read=[], eligible=0, skipped={"c5a": "read in the last 7 days"})
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertTrue(out["result"].startswith("would refuse"), out["result"])
        self.assertEqual(self.doc()["served"], {})                       # a refusal arms no guard
        PLAN.update(would_read=["c5a"], eligible=1, skipped={})
        APIFY.update(on=False, why="paused after 3 failed calls")         # Apify itself cannot run
        CALLS.clear()
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertIn("Apify cannot run", out["result"])
        APIFY.update(on=True, why="")
        PLAN.update(month_spent_usd=19.8, est_usd=0.5)                    # the month's cap
        CALLS.clear()
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertIn("month", out["result"])
        PLAN.update(month_spent_usd=1.0, est_usd=0.08, cap_usd=0.15, cap_from="the day's Apify dollars left", eligible=9, left_out=8)
        CALLS.clear()
        out = ST.run(dry=False, now=NOW)                                 # cut short by today's cap: wait for a new day, nothing armed
        self.assertEqual(live_calls(), [])
        self.assertIn("new day", out["result"])
        self.assertEqual(self.doc()["served"], {})
        PLAN.update(cap_from="the month's Apify dollars left")           # the same cut by the month's cap is a smaller round, not a wait
        CALLS.clear()
        ST.run(dry=False, now=NOW)
        self.assertEqual(len(live_calls()), 1)

    def test_clean_refusal_at_run_disarms_an_error_keeps_armed(self):
        self.switch(True)
        RESULT.clear()
        RESULT.update({"ran": False, "why": "a Sourcing run is going: try again in a few minutes"})
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(len(live_calls()), 1)
        self.assertTrue(out["result"].startswith("refused at run"))
        self.assertEqual(self.doc()["served"], {})                       # bought nothing: the next run may try again
        RESULT.clear()
        RESULT.update({"raise": True})
        CALLS.clear()
        out = ST.run(dry=False, now=NOW + timedelta(minutes=5))
        self.assertTrue(out["result"].startswith("round error"))
        self.assertIn("low_stock", self.doc()["served"])                 # may have spent: stays armed, no repeat for 7 days
        CALLS.clear()
        ST.run(dry=False, now=NOW + timedelta(minutes=10))
        self.assertFalse(any(c["reason"].startswith("[triggers: low_stock") for c in live_calls()))

    def test_dry_writes_nothing(self):
        self.switch(True)
        out = ST.run(dry=True, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertFalse((ST.STATE / "scrape_triggers.json").exists())
        self.assertEqual(out["result"], "would fire")
        self.assertEqual(out["round"]["serve"], ["low_stock", "views_falling"])

    def test_every_run_logged_last_200_atomic(self):
        self.switch(None)
        (ST.STATE / "scrape_triggers.json").write_text(json.dumps({"served": {}, "log": [{"n": i} for i in range(250)]}), encoding="utf-8")
        self.inputs = quiet()
        ST.run(dry=False, now=NOW)
        d = self.doc()
        self.assertEqual(len(d["log"]), 200)
        self.assertEqual(d["log"][-1]["result"], "nothing fires")
        self.assertEqual(len(d["log"][-1]["rows"]), 5)
        self.assertEqual([p.name for p in ST.STATE.iterdir() if p.name.endswith(".tmp")], [])

    def test_lock_busy_and_unreadable_log_hold(self):
        self.switch(True)
        fh = open(ST.STATE / ".scrape_triggers.lock", "a+")
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            out = ST.run(dry=False, now=NOW)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
            fh.close()
        self.assertEqual(CALLS, [])
        self.assertIn("held", out)
        (ST.STATE / "scrape_triggers.json").write_text("{broken", encoding="utf-8")
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertIn("held", out)
        self.assertEqual((ST.STATE / "scrape_triggers.json").read_text(encoding="utf-8"), "{broken")   # left for a person to read


class RealRoundCaps(Base):
    """The money guards through the REAL apify_intake.market_round (its plan and ledger stubbed; dry only, live would raise)."""

    def setUp(self):
        super().setUp()
        self.saved = {k: getattr(AI, k) for k in ("settings", "_now", "usage", "round_plan")}
        AI.settings = lambda: dict(AI.DEFAULTS)
        AI._now = lambda: NOW
        AI.round_plan = lambda now=None, targets=None: ([(f"cr{i}", 5) for i in range(40)], {})
        self.ledger = {"days": {}, "fails": 0}
        AI.usage = lambda: json.loads(json.dumps(self.ledger))

        def guarded(**kw):
            CALLS.append(kw)
            if not kw.get("dry"):
                raise AssertionError("test: market_round must not run live here")
            return AI.market_round(**kw)
        ST.ROUND_HOOK = guarded

    def tearDown(self):
        for k, v in self.saved.items():
            setattr(AI, k, v)

    def test_two_dollars_asked_round_cap_wins(self):
        self.switch(None)                                                 # off: the plan only
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertEqual(CALLS[0]["max_usd"], 2.0)
        self.assertEqual(out["plan"]["cap_usd"], 1.5)                    # the round's own cap (TARGET $1.50) is lower than $2
        self.assertLessEqual(out["plan"]["est_usd"], 1.5)
        self.assertGreater(out["plan"]["would_read_n"], 0)

    def test_month_cap_refuses(self):
        self.switch(True)
        self.ledger["days"]["2026-12-01"] = {"usd": 19.97, "results": 0}   # earlier this month: today's own cap is untouched
        out = ST.run(dry=False, now=NOW)
        self.assertEqual(live_calls(), [])
        self.assertTrue(out["result"].startswith("would refuse"), out["result"])
        self.assertEqual(out["plan"]["cap_from"], "the month's Apify dollars left")


if __name__ == "__main__":
    unittest.main()
