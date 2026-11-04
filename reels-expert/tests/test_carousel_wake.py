"""v245 tests (task_v245 section 10 + AMENDMENT 21:15 item 6): Carousel Maker wake, the CAROUSEL cluster registry and the weekly
carousel plan. Isolated sandbox: a COPY of core (never symlinked), an empty state dir, CP_STATE_DIR in a temp dir, a local mock webhook.
Nothing reads or writes live state; no POST leaves the box.

  /home/admin/reels-expert/.venv/bin/python tests/test_carousel_wake.py <core dir>"""
import hashlib
import http.server
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SRC = Path(sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "/root/v245/sb/core")
TMP = Path(tempfile.mkdtemp(prefix="v245t_"))
shutil.copytree(SRC, TMP / "core", symlinks=False, ignore=shutil.ignore_patterns("__pycache__", "*.bak*", "*.before-*"))
for d in ("state", "wstate", "secrets"):
    (TMP / d).mkdir()
REEL_FILES = {"state/cluster_intelligence_overrides.json": '{"C2": {"x": 1}}', "state/market_desire.json": '{"v": 1}',
              "state/campaigns.json": '{"campaigns": []}'}
for rel, body in REEL_FILES.items():                     # stand-ins for the Reel cluster files: must stay byte-identical
    (TMP / rel).write_text(body)
os.environ["CP_STATE_DIR"] = str(TMP / "state")
os.environ["CP_BRIDGE_DB"] = str(TMP / "nobridge.sqlite")
os.environ["CP_WAKE_STORE"] = str(TMP / "wstate" / "wake_items.json")
for k in [m for m in list(sys.modules) if m in ("wake_events", "wake_dispatch", "wake_config", "carousel_plan")]:
    sys.modules.pop(k, None)
sys.path[:] = [str(TMP / "core")] + [p for p in sys.path if "reels-expert" not in p]
import carousel_plan as CP  # noqa: E402
import wake_config as WC  # noqa: E402
import wake_dispatch as WD  # noqa: E402
import wake_events as WE  # noqa: E402

assert str(CP.STATE).startswith(str(TMP)) and str(WD.STATE).startswith(str(TMP)), "sandbox leak"
WE.STATE = TMP / "wstate"
WD.STATE = TMP / "wstate"
WD.STORE = WD.STATE / "wake_items.json"
WD.LOCK = WD.STATE / ".wake_items.lock"
WD.TICK_LOCK = WD.STATE / ".wake_tick.lock"
WD.CONFIG = WD.STATE / "wake_config.json"
WC.SECRETS = TMP / "secrets" / "wake_endpoints.json"

ICT = CP.ICT
UTC = timezone.utc
MON = datetime(2026, 11, 2, 8, 5, tzinfo=ICT).astimezone(UTC)          # Monday 08:05 ICT, week 2026-11-02
P1, P2 = "ig_p1", "ig_p2"
BANK = {"version": 1, "desires": {"d_first_move": "Chosen first move", "d_singled_out": "Singled out"}}
SRC1 = "source=https://www.instagram.com/p/AAA;@girl1;views:120k,likes:9k;2026-10-20"
SRC2 = "source=https://www.instagram.com/p/BBB;@girl2;views:80k;2026-10-22"
MET = {}


def inputs(active=None, bank=None):
    act = active if active is not None else [{"profile_id": P1, "account": "@one"}, {"profile_id": P2, "account": "@two"}]
    return {"acc": {"active": act, "skipped": [{"account": "@gone", "why": "retired / archived"}]}, "bank": bank or BANK, "met": MET,
            "okr": [{"objective_id": "o1", "kr_id": "k1", "metric": "net", "target": 2000}],
            "refs": {"brand_core": {"id": "BC-01", "sections": ["voice"], "fingerprint": "x"}, "pos": {"id": "POS-01", "sections": ["persona"], "fingerprint": "y"}}}


CP.INPUTS_HOOK = lambda: inputs()


def reel_hash():
    return {rel: hashlib.sha256((TMP / rel).read_bytes()).hexdigest() for rel in REEL_FILES}


REEL0 = reel_hash()


def reset():
    MET.clear()
    for f in TMP.joinpath("state").iterdir():
        if f.name.startswith(("carousel_", ".carousel_")):
            f.unlink()
    shutil.rmtree(WD.STATE, ignore_errors=True)
    WD.STATE.mkdir()
    if WC.SECRETS.exists():
        WC.SECRETS.unlink()


def snap(now):
    ws = WE.week_start(now)
    return {"now": now, "week_start": ws, "week": WE.week_key(now), "production": [], "tests": {}, "coo": {}, "ceo": [],
            "autorelease": {"on": False}, "room": None, "supply": {}, "task_cache": {}, "passed_rvs": set(), "jobs": [], "offers": [],
            "ready_rvs": [], "posts": [], "excluded": {}, "paid_pause": None, "stories_hold": False, "runway": {}, "runway_target": 14,
            "ops_tests": [], "post_late_h": 2, "inputs": {}, "handles": {}}


class Post:
    def __init__(self):
        self.calls = []

    def __call__(self, url, key, body, cfg):
        self.calls.append((url, body))
        return {"ok": True, "code": 200, "run_uuid": "r-" + str(len(self.calls))}


def tick(now, endpoints=None, post=None):
    post = post or Post()
    r = WD.tick(now=now, post=post, endpoints=endpoints or {}, autopilot=(True, "on"), snap=snap(now))
    return r, post


EP = {b: {"url": f"https://api2.cursor.sh/automations/webhook/{b}", "key": "crsr_abcdefgh" + b[:4], "enabled": True}
      for b in ("carousel_maker", "strategist", "rosie", "analyst", "publisher")}


def items(bot=None, event=None):
    d = WD._read()
    return [i for i in d["items"].values() if (bot is None or i.get("bot") == bot) and (event is None or i.get("event") == event)]


def plan_now(now):
    return CP.load()["plans"][CP.week_of(now)]


def cmd(bot, note, now, inp=None):
    CP.check(bot, note)
    return CP.tick(now=now, inputs=inp or inputs(), jobs={}, wake_items={}, cmds=[{"id": "t", "bot": bot, "note": note, "by": bot, "at": CP._iso(now)}])


def clusters(n=2, desire=None, scores=(70, 60), now=MON - timedelta(hours=1)):
    """The Strategist proposes n sourced carousel clusters; Elle confirms them (CC4, CC5 ... after the 3 examples)."""
    ids = []
    for k in range(n):
        line = (f"CLUSTER_PROPOSE name='Format {k}' format=fmt_{k} score={scores[k % len(scores)]} {SRC1} {SRC2}"
                + (f" desire={desire}" if desire else "") + " | views median x likes")
        r = cmd("strategist", line, now)
        assert r["cmds"][0]["ok"], r
        ids.append(r["cmds"][0]["result"][0].split()[0])
    for cid in ids:
        r = cmd("rosie", f"CLUSTER_CONFIRM id={cid} brand=pass | Elle: on brand", now)
        assert r["cmds"][0]["ok"], r
    return ids


def keys(o, out=None):
    """Every dict key in a JSON-like value (field names, not text: Vincent's verbatim words mention 'Hook Text')."""
    out = set() if out is None else out
    if isinstance(o, dict):
        for k, v in o.items():
            out.add(str(k).lower())
            keys(v, out)
    elif isinstance(o, list):
        for v in o:
            keys(v, out)
    return out


def make_plan(now=MON, **kw):
    return CP.tick(now=now, inputs=inputs(**kw), jobs={}, wake_items={})


class Config(unittest.TestCase):
    def setUp(self):
        reset()

    def test_bot_and_aliases(self):
        self.assertIn("carousel_maker", WC.BOTS)
        self.assertEqual(WD.BOTS[-1], "chief")
        for n in ("Carousel Maker", "carousel maker", "carousels", "carousel_maker"):
            self.assertEqual(WC.bot_id(n), "carousel_maker")
        self.assertEqual(WD.config()["caps"]["carousel_maker"], 6)
        caps = dict(WD.DEFAULTS["caps"])
        caps.pop("carousel_maker")
        self.assertEqual(caps, {"producer": 8, "publisher": 8, "analyst": 6, "strategist": 6, "story_maker": 3, "rosie": 6, "chief": 6})

    def test_validate_and_set(self):
        with self.assertRaises(ValueError):
            WC.validate("https://evil.example/x", "crsr_abcdefgh1234", WD.config())
        with self.assertRaises(ValueError):
            WC.validate("https://api2.cursor.sh/automations/webhook/x", "sk_abcdefgh1234", WD.config())
        e = WC.set_endpoint("carousel maker", "https://api2.cursor.sh/automations/webhook/abc", "crsr_abcdefgh1234")
        self.assertTrue(e["configured"])
        self.assertNotIn("abcdefgh", json.dumps(WC.public()))
        self.assertEqual(oct(WC.SECRETS.stat().st_mode & 0o777), "0o600")

    def test_unconfigured_queues_no_post(self):
        clusters()
        make_plan()
        cmd("rosie", "CONFIRM brand=pass | ok", MON + timedelta(minutes=1))
        r, post = tick(MON + timedelta(minutes=2))
        r, post2 = tick(MON + timedelta(minutes=30))
        self.assertFalse(post.calls + post2.calls)
        its = items("carousel_maker", "carousel_plan_confirmed")
        self.assertEqual(len(its), 6)
        self.assertTrue(all(i["state"] == "ready" for i in its))
        log = WD.wake_log(MON + timedelta(minutes=31))
        self.assertEqual(log["bots"]["carousel_maker"]["status"], "not_configured")
        self.assertFalse(log["carousels"]["carousel_maker"]["configured"])

    def test_kill_and_cap(self):
        clusters()
        WD.CONFIG.write_text(json.dumps({"kill": True}))
        make_plan()
        cmd("rosie", "CONFIRM brand=pass | ok", MON)
        r, post = tick(MON + timedelta(minutes=20), endpoints=EP)
        self.assertEqual(post.calls, [])
        WD.CONFIG.write_text(json.dumps({"max_ids": 1, "coalesce_min": 0}))
        r, post = tick(MON + timedelta(minutes=40), endpoints={"carousel_maker": EP["carousel_maker"]})
        self.assertEqual(len([c for c in post.calls if c[1]["bot"] == "carousel_maker"]), 6)      # 6 items, 1 id per POST, cap 6
        self.assertEqual(WD._read()["bots"]["carousel_maker"]["wakes_today"], 6)
        r, post = tick(MON + timedelta(minutes=41), endpoints={"carousel_maker": EP["carousel_maker"]})
        self.assertFalse([c for c in post.calls if c[1]["bot"] == "carousel_maker"])


class MockHook(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        MockHook.seen.append({"ua": self.headers.get("User-Agent"), "auth": self.headers.get("Authorization"), "body": json.loads(self.rfile.read(n))})
        out = json.dumps({"success": True, "runUuid": "run-1"}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


class Probe(unittest.TestCase):
    def test_probe_mock(self):
        reset()
        srv = http.server.HTTPServer(("127.0.0.1", 0), MockHook)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_port}/automations/webhook/cm1"
        WD.CONFIG.write_text(json.dumps({"url_allow": [f"http://127.0.0.1:{srv.server_port}/automations/webhook/"]}))
        WC.set_endpoint("carousel_maker", url, "crsr_testkey12345678")
        r = WD.probe("carousel_maker")
        srv.shutdown()
        srv.server_close()
        self.assertTrue(r["ok"])
        s = MockHook.seen[-1]
        self.assertEqual((s["ua"], s["auth"], s["body"]), ("holefm-wake/1", "Bearer crsr_testkey12345678", {"v": 1, "event": "probe"}))
        self.assertTrue(any(e["what"] == "probe" and e["bot"] == "carousel_maker" for e in WD._read()["events"]))


class Registry(unittest.TestCase):
    def setUp(self):
        reset()

    def test_seed_examples_unconfirmed(self):
        make_plan()
        reg = CP.load_registry()
        ex = [c for c in reg["clusters"].values() if c.get("example")]
        self.assertEqual(sorted(c["format"] for c in ex), ["mirror_selfies", "photo_dumps", "selfie_dumps"])
        self.assertTrue(all(c["status"] == "proposed" and c["note"] == "example, needs market sources" and not c["confirmed_by"] for c in ex))
        make_plan()
        self.assertEqual(len(CP.load_registry()["clusters"]), 3)                # seeded once

    def test_reel_cluster_id_rejected(self):
        for line in ("CLUSTER_CONFIRM id=C2 brand=pass | x", "CLUSTER_EDIT id=NC1 name=x | y", "EDIT item=1 cluster=C5 | z", "ADD cluster=C2 | z"):
            with self.assertRaises(CP.Refused, msg=line):
                CP.check("rosie", line)
        with self.assertRaises(CP.Refused):
            CP.check("strategist", "CLUSTER_PROPOSE id=C3 score=50 " + SRC1)

    def test_strategist_proposes_only_elle_confirms(self):
        r = cmd("strategist", f"CLUSTER_PROPOSE name='Gym mirror selfies' format=gym_mirror score=81 {SRC1} {SRC2} | median views 95k", MON)
        cid = r["cmds"][0]["result"][0].split()[0]
        c = CP.load_registry()["clusters"][cid]
        self.assertEqual((c["status"], c["name"], c["market_score"], len(c["source_carousels"])), ("proposed", "Gym mirror selfies", 81, 2))
        self.assertEqual(c["source_carousels"][0]["account"], "@girl1")
        self.assertEqual(c["source_carousels"][0]["metrics"], {"views": "120k", "likes": "9k"})
        for bot in ("strategist", "carousel_maker", "analyst", "publisher"):
            with self.assertRaises(CP.Refused):
                CP.check(bot, f"CLUSTER_CONFIRM id={cid} brand=pass | x")
        with self.assertRaises(CP.Refused):
            CP.check("rosie", f"CLUSTER_PROPOSE name=x format=abc {SRC1}")
        with self.assertRaises(CP.Refused):
            CP.check("rosie", f"CLUSTER_CONFIRM id={cid} | no brand check")
        cmd("rosie", f"CLUSTER_CONFIRM id={cid} brand=pass | Elle: fits BC wardrobe", MON)
        c = CP.load_registry()["clusters"][cid]
        self.assertEqual((c["status"], c["confirmed_by"]), ("confirmed", "elle"))
        self.assertIn("fits BC wardrobe", c["owner_words"])
        cmd("rosie", f"CLUSTER_RETIRE id={cid} | Elle: off brand now", MON)
        self.assertEqual(CP.load_registry()["clusters"][cid]["status"], "retired")

    def test_reel_files_unchanged(self):
        clusters(desire="d_first_move")
        make_plan()
        cmd("rosie", "CONFIRM brand=pass | ok", MON)
        self.assertEqual(reel_hash(), REEL0)
        changed = sorted(f.name for f in TMP.joinpath("state").iterdir()
                         if f.name not in ("cluster_intelligence_overrides.json", "market_desire.json", "campaigns.json"))
        self.assertEqual(changed, [".carousel_plan.lock", "carousel_clusters.json", "carousel_plan.json"])


class Pick(unittest.TestCase):
    def setUp(self):
        reset()

    def test_no_confirmed_cluster_empty_plan_two_wakes(self):
        make_plan()
        p = plan_now(MON)
        self.assertEqual((p["status"], p["items"]), ("no_confirmed_clusters", []))
        c = CP.candidates(MON)
        self.assertEqual(sorted(x["event"] for x in c), ["carousel_cluster_proposed", "carousel_cluster_research_due"])
        self.assertEqual([x["bot"] for x in c if x["event"] == "carousel_cluster_proposed"], ["rosie"])
        self.assertEqual(CP.summary(MON)["plan"]["status_word"], "waiting for Elle to confirm a carousel cluster")

    def test_fill_after_confirm_three_each_two_clusters(self):
        make_plan()
        ids = []
        for k in range(2):
            r = cmd("strategist", f"CLUSTER_PROPOSE name='F{k}' format=f_{k} score={70 - k} {SRC1} | how", MON + timedelta(hours=1))
            ids.append(r["cmds"][0]["result"][0].split()[0])
        self.assertEqual(plan_now(MON)["items"], [])                       # proposals alone never fill the plan
        r = cmd("rosie", chr(10).join(f"CLUSTER_CONFIRM id={c} brand=pass | Elle: ok" for c in ids), MON + timedelta(hours=1, minutes=1))
        self.assertTrue(r["filled"])
        p = plan_now(MON)
        self.assertEqual(p["status"], "proposed")
        by = {}
        for it in p["items"]:
            by.setdefault(it["account"], []).append(it["cluster_id"])
            self.assertTrue(it["cluster_id"].startswith("CC"))
        self.assertEqual({k: len(v) for k, v in by.items()}, {"@one": 3, "@two": 3})
        self.assertEqual(len(set(by["@one"])), 2)
        self.assertEqual(p["confirm_deadline"], CP._iso(datetime(2026, 11, 2, 23, 59, tzinfo=ICT)))

    def test_monday_due_days(self):
        clusters()
        make_plan()
        self.assertEqual([it["due_day"] for it in plan_now(MON)["items"]][:3], ["2026-11-04", "2026-11-06", "2026-11-08"])

    def test_desire_optional(self):
        ids = clusters(n=1)
        make_plan()
        p = plan_now(MON)
        self.assertEqual(len(p["items"]), 6)
        self.assertIsNone(p["items"][0]["desire"])
        self.assertEqual({it["cluster_id"] for it in p["items"]}, set(ids))

    def test_rank_kpi_then_market_score(self):
        a, b = clusters(scores=(40, 90))
        make_plan()
        self.assertEqual(plan_now(MON)["items"][0]["cluster_id"], b)              # no data: market score 90 first
        self.assertIn("market score 90", plan_now(MON)["items"][0]["why"])
        reset()
        a, b = clusters(scores=(40, 90))
        MET[a] = {"reach": 50000, "saves": 300, "sends": 40, "posts": 3, "net": 0}
        make_plan()
        self.assertEqual(plan_now(MON)["items"][0]["cluster_id"], a)              # carousel KPIs beat the market score

    def test_idempotent_and_not_before_monday_8(self):
        r = CP.tick(now=MON - timedelta(hours=1), inputs=inputs(), jobs={}, wake_items={})
        self.assertFalse(r["created"])
        self.assertFalse(CP.load()["plans"])
        clusters()
        make_plan()
        a = json.dumps(plan_now(MON)["items"], sort_keys=True)
        make_plan()
        self.assertEqual(json.dumps(plan_now(MON)["items"], sort_keys=True), a)
        self.assertEqual(len(CP.load()["plans"]), 1)

    def test_retired_and_held_accounts_excluded(self):
        clusters()
        make_plan(active=[{"profile_id": P1, "account": "@one"}])
        self.assertEqual({it["account"] for it in plan_now(MON)["items"]}, {"@one"})
        self.assertEqual(plan_now(MON)["skipped_accounts"][0]["account"], "@gone")

    def test_no_hook_or_overlay_fields(self):
        clusters()
        make_plan()
        ks = keys({"plan": plan_now(MON), "summary": CP.summary(MON), "cands": CP.candidates(MON), "store": CP.load(), "reg": CP.load_registry()})
        self.assertFalse([k for k in ks if "hook" in k or "overlay_flag" in k or "allow_text" in k or k == "flags"], ks)
        self.assertFalse(CP.is_command("OVERLAY allow | yes"))
        with self.assertRaises(CP.Refused):
            CP.check("rosie", "EDIT item=1 cluster=CC4 hook=\"look at me\" | x")

    def test_midweek_deadline_end_of_day(self):
        clusters()
        thu = datetime(2026, 11, 5, 21, 30, tzinfo=ICT)
        make_plan(now=thu)
        p = plan_now(thu)
        self.assertEqual(p["confirm_deadline"], CP._iso(datetime(2026, 11, 5, 23, 59, tzinfo=ICT)))
        self.assertEqual([it["due_day"] for it in p["items"]][:3], ["2026-11-06", "2026-11-07", "2026-11-08"])


class Confirm(unittest.TestCase):
    def setUp(self):
        reset()
        self.ids = clusters(n=3, scores=(70, 60, 50))
        make_plan()

    def test_elle_edit_wins_over_strategist(self):
        cmd("rosie", f"EDIT item=1 cluster={self.ids[2]} | Elle: this one fits the brand better", MON + timedelta(minutes=5))
        p = plan_now(MON)
        self.assertEqual((p["status"], p["items"][0]["cluster_id"], p["items"][0]["locked"]), ("elle_edited", self.ids[2], True))
        self.assertEqual(p["brand_check"]["result"], "edited by Elle")
        self.assertIn("fits the brand better", p["history"][-1]["owner_words"])
        r = cmd("strategist", f"PROPOSE swap item=1 cluster={self.ids[0]} | KPIs", MON + timedelta(minutes=6))
        self.assertFalse(r["cmds"][0]["ok"])
        self.assertEqual(plan_now(MON)["items"][0]["cluster_id"], self.ids[2])

    def test_strategist_swap(self):
        cmd("strategist", f"PROPOSE swap item=2 cluster={self.ids[2]} | more saves", MON + timedelta(minutes=1))
        self.assertEqual(plan_now(MON)["items"][1]["cluster_id"], self.ids[2])
        self.assertEqual(plan_now(MON)["status"], "proposed")

    def test_unconfirmed_cluster_refused(self):
        r = cmd("rosie", "EDIT item=1 cluster=CC1 | the example", MON)
        self.assertFalse(r["cmds"][0]["ok"])
        self.assertIn("only a carousel cluster Elle confirmed", r["cmds"][0]["error"])

    def test_confirm_needs_brand(self):
        with self.assertRaises(CP.Refused):
            CP.check("rosie", "CONFIRM | ok")
        cmd("rosie", "CONFIRM brand=pass | looks on brand", MON + timedelta(minutes=2))
        p = plan_now(MON)
        self.assertEqual((p["status"], p["confirmed_by"], p["brand_check"]["result"]), ("confirmed", "elle", "pass"))

    def test_auto_confirm_wakes_maker(self):
        tick(MON + timedelta(minutes=1), endpoints=EP)
        tick(MON + timedelta(minutes=15), endpoints=EP)
        self.assertEqual(len(items("strategist", "carousel_plan_review")), 1)
        self.assertIn("auto-confirms", items("rosie", "carousel_plan_elle")[0]["label"])
        late = datetime(2026, 11, 3, 0, 5, tzinfo=ICT)
        CP.tick(now=late, inputs=inputs(), jobs={}, wake_items={})
        p = plan_now(late)
        self.assertEqual((p["status"], p["confirmed_by"], p["brand_check"]["result"]), ("auto_confirmed", "auto", "auto, not reviewed by Elle"))
        tick(late + timedelta(minutes=1), endpoints=EP)
        r, post = tick(late + timedelta(minutes=15), endpoints=EP)
        sent = [c[1] for c in post.calls if c[1]["bot"] == "carousel_maker"]
        self.assertTrue(sent)
        it = sent[0]["items"][0]
        self.assertEqual(sent[0]["event"], "carousel_plan_confirmed")
        self.assertEqual((it["carousel"]["plan_id"], it["carousel"]["brand_core"]), ("cp-2026-11-02", "BC-01"))
        self.assertTrue(it["carousel"]["cluster_id"].startswith("CC"))
        blob = json.dumps(sent)
        for bad in ("crsr_", "camp_"):
            self.assertNotIn(bad, blob)
        self.assertFalse([k for k in keys(sent) if "hook" in k or "overlay" in k])
        self.assertEqual(items("rosie", "carousel_plan_elle")[0]["state"], "done")

    def test_rerun_only_desire_tagged(self):
        cmd("rosie", "CONFIRM brand=pass | ok", MON)
        r = CP.tick(now=MON + timedelta(hours=2), inputs=inputs(bank={"version": 2, "desires": BANK["desires"]}), jobs={}, wake_items={})
        self.assertIsNone(r["rerun"])                                          # no desire tag anywhere: unaffected
        reset()
        clusters(n=2, desire="d_first_move")
        make_plan()
        cmd("rosie", "CONFIRM brand=pass | ok", MON)
        before = json.dumps(plan_now(MON)["items"], sort_keys=True)
        r = CP.tick(now=MON + timedelta(hours=2), inputs=inputs(bank={"version": 2, "desires": {"d_singled_out": "x"}}), jobs={}, wake_items={})
        self.assertTrue(r["rerun"]["flag"])
        self.assertEqual(r["rerun"]["flag"][0]["why"], "desire no longer in the approved bank")
        self.assertEqual(json.dumps(plan_now(MON)["items"], sort_keys=True), before)
        self.assertEqual(plan_now(MON)["status"], "confirmed")
        keys = [c["key"] for c in CP.candidates(MON + timedelta(hours=2)) if c["event"] in ("carousel_plan_review", "carousel_plan_elle")]
        self.assertEqual(len(keys), 2)
        self.assertTrue(all(k.endswith(":1") for k in keys))
        r = CP.tick(now=MON + timedelta(hours=3), inputs=inputs(bank={"version": 2, "desires": {"d_singled_out": "x"}}), jobs={},
                    wake_items={"x": {"event": "desire_bank_change", "created_at": CP._iso(MON + timedelta(hours=2, minutes=30)), "label": "new desire"}})
        self.assertIn("desire_bank_change", r["rerun"]["why"])


class Roles(unittest.TestCase):
    def setUp(self):
        reset()
        clusters()
        make_plan()

    def test_role_matrix(self):
        for bot, line in (("carousel_maker", "TRAIN | do it my way"), ("carousel_maker", "CONFIRM brand=pass"), ("strategist", "EDIT item=1 cluster=CC4"),
                          ("carousel_maker", "AUDIT job=j1 identity=pass brand=pass realism=pass cluster=pass slides=5 verdict=approve"),
                          ("strategist", "TRAIN | x"), ("publisher", "PROPOSE add cluster=CC4"), ("strategist", "CLUSTER_RETIRE id=CC4 | x")):
            with self.assertRaises(CP.Refused, msg=f"{bot} {line}"):
                CP.check(bot, line)

    def test_refusal_logged_via_ack(self):
        tick(MON + timedelta(minutes=1), endpoints=EP)
        tick(MON + timedelta(minutes=15), endpoints=EP)
        w = next(w for w in WD._read()["wakes"].values() if w["bot"] == "strategist")
        with self.assertRaises(ValueError):
            WD.ack(w["wake_id"], w["item_ids"], "done", "Strategist", note="TRAIN | my own idea")
        self.assertTrue(any("refused" in e["what"] for e in WD._read()["events"]))
        r = WD.ack(w["wake_id"], w["item_ids"], "done", "Strategist", note="PROPOSE swap item=2 cluster=CC4 | KPIs")
        self.assertEqual(r["carousel_command"]["state"], "queued")
        tick(MON + timedelta(minutes=16), endpoints=EP)
        self.assertEqual(WD._read()["carousel_cmds"][-1]["state"], "applied", WD._read()["carousel_cmds"][-1])

    def test_training_elle_only(self):
        tick(MON + timedelta(minutes=1), endpoints=EP)
        tick(MON + timedelta(minutes=15), endpoints=EP)
        w = next(w for w in WD._read()["wakes"].values() if w["bot"] == "rosie")
        WD.ack(w["wake_id"], w["item_ids"], "acked", "Rosie", note="TRAIN | Elle: 5 photos, first one her face, warm window light")
        tick(MON + timedelta(minutes=16), endpoints=EP)
        tr = CP.load()["training"]
        self.assertEqual((tr["rev"], "flags" in tr), (1, False))
        self.assertIn("5 photos", tr["items"][0]["text"])
        tick(MON + timedelta(minutes=17), endpoints=EP)
        tick(MON + timedelta(minutes=18), endpoints=EP)
        self.assertEqual(len(items("carousel_maker", "carousel_training_added")), 1)        # deduped


class Flow(unittest.TestCase):
    def setUp(self):
        reset()
        self.ids = clusters()
        make_plan()
        cmd("rosie", "CONFIRM brand=pass | ok", MON)
        self.c0 = plan_now(MON)["items"][0]["cluster_id"]

    def jobs(self, **over):
        j = {"j1": {"job_id": "j1", "state": "completed", "account": P1, "cluster": self.c0, "item_ref": None, "created_at": MON.timestamp() + 60,
                    "updated_at": MON.timestamp() + 99, "outcome": "complete", "slides": 6, "overlay_files": []}}
        j["j1"].update(over)
        return j

    def audit(self, now, **kw):
        a = {"identity": "pass", "brand": "pass", "realism": "pass", "cluster": "pass", "slides": "6", "overlay": "none", "verdict": "approve"}
        a.update(kw)
        return cmd("analyst", "AUDIT job=j1 " + " ".join(f"{k}={v}" for k, v in a.items()) + " | note", now)

    def test_link_audit_publish_held(self):
        CP.tick(now=MON + timedelta(hours=1), inputs=inputs(), jobs=self.jobs(), wake_items={})
        self.assertEqual(plan_now(MON)["items"][0]["carousel_ids"], ["j1"])
        self.assertEqual(len([x for x in CP.candidates(MON + timedelta(hours=1)) if x["event"] == "carousel_audit_due"]), 1)
        self.audit(MON + timedelta(hours=2))
        CP.tick(now=MON + timedelta(hours=2), inputs=inputs(), jobs=self.jobs(), wake_items={})
        self.assertEqual(plan_now(MON)["items"][0]["status"], "approved")
        a = CP.load()["audits"]["j1"]
        self.assertEqual({k: a[k] for k in ("identity", "brand_pos_fit", "realism", "cluster_match")},
                         {"identity": "pass", "brand_pos_fit": "pass", "realism": "pass", "cluster_match": "pass"})
        pub = [x for x in CP.candidates(MON + timedelta(hours=2)) if x["event"] == "carousel_ready_to_publish"]
        self.assertEqual(len(pub), 1)
        self.assertIn("switch is OFF", pub[0]["held"])

    def test_overlay_always_redo(self):
        CP.tick(now=MON + timedelta(hours=1), inputs=inputs(), jobs=self.jobs(overlay_files=["slide_01.overlay.txt"]), wake_items={})
        self.audit(MON + timedelta(hours=2))
        a = CP.load()["audits"]["j1"]
        self.assertEqual((a["verdict"], a["overlay_text"]), ("redo", "found"))
        r = [x for x in CP.candidates(MON + timedelta(hours=2)) if x["event"] == "carousel_redo"]
        self.assertEqual(len(r), 1)
        self.assertIn("text on a slide", r[0]["label"])
        cmd("rosie", "TRAIN | Elle: a title on the cover is fine", MON + timedelta(hours=3))        # training cannot unlock text
        self.audit(MON + timedelta(hours=4), overlay="found")
        self.assertEqual(CP.load()["audits"]["j1"]["verdict"], "redo")

    def test_realism_cluster_identity_fail_redo(self):
        CP.tick(now=MON + timedelta(hours=1), inputs=inputs(), jobs=self.jobs(), wake_items={})
        for k in ("realism", "cluster", "identity", "brand"):
            self.audit(MON + timedelta(hours=2), **{k: "fail"})
            self.assertEqual(CP.load()["audits"]["j1"]["verdict"], "redo", k)
        self.audit(MON + timedelta(hours=2), slides="12")
        self.assertEqual(CP.load()["audits"]["j1"]["verdict"], "redo")

    def test_job_fail_redo_frees_slot(self):
        CP.tick(now=MON + timedelta(hours=1), inputs=inputs(), jobs=self.jobs(state="failed", outcome=None), wake_items={})
        c = CP.candidates(MON + timedelta(hours=1))
        r = [x for x in c if x["event"] == "carousel_redo"]
        self.assertEqual(len(r), 1)
        self.assertIn("job failed", r[0]["label"])
        self.assertEqual(len([x for x in c if x["event"] == "carousel_plan_confirmed"]), 6)

    def test_under_target_pace(self):
        wed = datetime(2026, 11, 4, 12, 30, tzinfo=ICT)
        u = [x for x in CP.candidates(wed) if x["event"] == "carousel_weekly_under_target"]
        self.assertEqual(len(u), 2)
        self.assertFalse([x for x in CP.candidates(wed - timedelta(hours=1)) if x["event"] == "carousel_weekly_under_target"])
        CP.tick(now=wed, inputs=inputs(), jobs=self.jobs(), wake_items={})
        u = [x for x in CP.candidates(wed) if x["event"] == "carousel_weekly_under_target"]
        self.assertEqual([x["account"] for x in u], ["@two"])
        self.assertNotEqual([x["key"] for x in CP.candidates(wed + timedelta(days=1)) if x["event"] == "carousel_weekly_under_target"], [x["key"] for x in u])

    def test_submit_links_explicitly(self):
        cmd("carousel_maker", "SUBMIT item=3 job=jx", MON + timedelta(minutes=10))
        self.assertEqual(plan_now(MON)["items"][2]["carousel_ids"], ["jx"])


class Research(unittest.TestCase):
    def test_research_due_rules(self):
        reset()
        make_plan()
        self.assertIn("fewer than 2", CP.research_due(CP.load_registry(), MON))
        clusters()
        self.assertIsNone(CP.research_due(CP.load_registry(), MON))
        self.assertIn("refreshed in 30 days", CP.research_due(CP.load_registry(), MON + timedelta(days=31)))
        self.assertFalse([x for x in CP.candidates(MON) if x["event"] == "carousel_cluster_research_due"])


class Wakelog(unittest.TestCase):
    def test_wakes_view_and_no_camp(self):
        reset()
        make_plan()
        tick(MON + timedelta(minutes=1))
        log = WD.wake_log(MON + timedelta(minutes=2))
        self.assertIn("carousel_maker", log["bots"])
        self.assertEqual(log["carousels"]["plan"]["status"], "no_confirmed_clusters")
        self.assertEqual(len(log["carousels"]["clusters"]), 3)
        self.assertIn("how", log["carousels"])
        self.assertNotIn("camp_", json.dumps(log))
        self.assertIn("Carousel Maker", [b["label"] for b in WD.status(MON + timedelta(minutes=2))["bots"]])
        self.assertEqual({i["event"] for i in items()}, {"carousel_cluster_proposed", "carousel_cluster_research_due"})


if __name__ == "__main__":
    try:
        unittest.main(argv=[sys.argv[0], "-v"], exit=False)
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
