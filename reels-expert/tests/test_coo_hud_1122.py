"""COO HUD plan Task 5 (Nov 22): Elle's view core/coo_hud.py. Pure: one fixture SRC with the Nov 22 values, no live store."""
import copy
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import coo_hud as CH  # noqa: E402

NOW = datetime(2026, 11, 22, 3, 30, tzinfo=timezone.utc)   # 10:30 ICT, Nov 21 22:30 New York
IG19, ROSE_I, ISZ, FB1 = "ig_19", "ig_zernio_a", "ig_zernio_b", "bonus_fb1"


def review_snap(waiting, n=None):
    return {"built_at": NOW.timestamp() - 40, "waiting": waiting, "items": [{"rv_id": f"r{i}"} for i in range(n or 0)]}


SRC = {
    "now_s": NOW.timestamp(),
    "review": {"stage_a": review_snap(9), "production": review_snap(7), "stories": review_snap(47), "carousels": review_snap(0),
               "remakes": review_snap(5), "qual": review_snap(0, 3), "bonus": None},
    "bonus": {"waiting": 2, "accounts": [{"id": FB1, "label": "FB1 Scarlett Rose", "platform": "facebook", "reels_today": 0,
                                           "reels_target": 3, "stories_today": 0, "stories_target": 3,
                                           "route": "AdsPower poster waiting", "bank": 12}], "live": False},
    "demand": {"at": "2026-11-22T03:00:00Z", "models": [
        {"model": "M1", "name": "Scarlett", "target": 4, "qualified": 2, "on_way": 1, "need": 2, "raw": 14, "make": 13,
         "show": True, "title": "Make 13 new accounts (target 4: 2 qualified, 1 on the way)",
         "math": "Pass rate 14% (2 of 14 passed) → make 14 to get 2 more qualified, 1 already on the way.",
         "rate": {"rate": "1/7", "pct": 14, "source": "measured", "passed": 2, "failed": 12}, "override": None,
         "target_source": "goals", "passed_all": 2, "failed_all": 12, "net": 999},
        {"model": "M2", "name": "Vivian", "target": None, "qualified": 0, "on_way": 0, "need": 0, "raw": 0, "make": 0,
         "show": False, "title": "", "math": "", "rate": {"pct": 50, "source": "default"}, "override": None}]},
    "post_accounts": [
        {"id": IG19, "label": "IG19 scarlett_2_rosie", "platform": "instagram", "stage": None,
         "carousel": "setup checklist open: x", "story": "setup checklist open: x"},
        {"id": ROSE_I, "label": "Scarlett Rose — @scarlett.rose.i", "platform": "instagram", "stage": "stage_a",
         "carousel": None, "story": None},
        {"id": ISZ, "label": "Scarlett Rose — @scarlett.isz.rose", "platform": "instagram", "stage": "stage_b",
         "carousel": None, "story": None},
        {"id": FB1, "label": "FB1 Scarlett Rose", "platform": "facebook", "stage": "bonus",
         "carousel": "carousels go to Instagram accounts only", "story": None}],
    "gone": {"profiles": [{"id": "ig_3", "label": "Scarlett Rose — Instagram 3", "archived": True, "failed": False, "why": ""},
                          {"id": "ig_7", "label": "IG7", "archived": True, "failed": True, "why": "banned at setup"}],
             "excluded": {"ig_7": {"by": "Elle", "at": "2026-11-22T04:00:00Z", "why": "banned at setup, not a read"}}},
    "warming": {},
    "barracks": [{"handle": "IG19 scarlett_2_rosie", "stage": "Setup", "day": 17, "next": "Finish setup", "owner": "Elle",
                  "state": "red"},
                 {"handle": "@scarlett.rose.i", "stage": "Stage A", "day": 21, "next": "Stage A on C1", "owner": "Analyst",
                  "state": "ok"}],
    "checklist": {"accounts": [{"profile_id": IG19, "rows": (
        [{"label": f"item {i}", "confirmed": True, "required": True} for i in range(8)]
        + [{"label": "tracking ready", "confirmed": False, "required": True},
           {"label": "position reuse", "confirmed": False, "required": True},
           {"label": "posting schedule", "confirmed": False, "required": True}])}]},
    "checks": {ROSE_I: {"state": "server_only", "server": {"health": "PASS"}},
               ISZ: {"state": "warn", "server": {"health": "WARN", "detail": "reach collapse"}}},
    "supply": {"next": [{"cluster": "NC9", "have": 1, "need": 14}, {"cluster": "NC11", "have": 0, "need": 14},
                        {"cluster": "NC13", "have": 0, "need": 14}, {"cluster": "NC1", "have": 20, "need": 14}]},
    "carousel_need": [{"cluster": "CC4", "state": "confirmed", "need": 2}, {"cluster": "CC5", "state": "confirmed", "need": 2},
                      {"cluster": "CC6", "state": "confirmed", "need": 2}, {"cluster": "CC1", "state": "proposed", "need": None}],
    "story_need": {"types": [{"type": "scenery_daily", "need": 14}, {"type": "selfie", "need": 14},
                             {"type": "cta_selfie", "need": 0}], "total": 28},
    "looks": {"entries": {"a": {"family": "outfit", "status": "active"}, "b": {"family": "outfit", "status": "active"},
                          "c": {"family": "outfit", "status": "active"}, "d": {"family": "background", "status": "retired"},
                          "e": {"family": "background", "status": "active"}}},
    "reel_posts": [
        {"kind": "reel", "platform": "instagram", "profile_id": ISZ, "status": "cancelled", "scheduled_for": "2026-11-15T18:15:00-05:00",
         "error": "post gate hold"},
        {"kind": "reel", "platform": "instagram", "profile_id": ROSE_I, "status": "published", "scheduled_for": "2026-11-12T21:15:00-05:00"},
        {"kind": "reel", "platform": "instagram", "profile_id": "ig_3", "status": "failed", "scheduled_for": "2026-11-01T21:15:00-05:00"},
        {"kind": "bonus", "content_type": "story", "platform": "instagram", "profile_id": ISZ, "status": "published",
         "scheduled_for": "2026-11-21T10:00:00-05:00"}],
    "carousel_posts": [],
    "publish": [{"content": "CTA selfie Story", "route": "phone", "music": True, "sticker": True, "state": "rule pending",
                 "color": "grey", "late": [], "why": "app only", "money": 1}],
    "pixel_posts": [{"saved_at": "2026-10-26T10:00:00Z", "dry_run": True}],
    "music": [{"id": "t1", "track": "Espresso", "artist": "Sabrina Carpenter", "use": ["story"], "state": "not tried yet",
               "last_used": {}, "active": True}],
    "story_reads": {ISZ: {"2026-11-20": {"posted": 0, "by": "dashboard", "at": "2026-11-20T15:00:00Z"},
                          "2026-11-21": {"posted": 0, "by": "zernio-sync", "at": "2026-11-21T15:00:00Z"}},
                    ROSE_I: {"2026-10-24": {"posted": 0, "by": "dashboard", "at": "2026-10-24T15:00:00Z"}}},
    "mits": {"days": {"2026-11-22": {"Elle": {"slots": {"1": {"text": "Get the Pixel reads back today"}}}}}},
    "plans": {"days": {"2026-11-22": {"Elle": [{"id": "review", "start": "09:30", "title": "Review finished Reels (carried 9 days)",
                                                 "card_title": "Review finished Reels"},
                                                {"id": "x", "start": "11:00", "title": "Review new Reels"}]}},
              "rolled": {"Elle": {"review": 9, "w-pulse": 3, "w-accounts": 2}}},
    "problems": [
        {"id": "p1", "title": "Pixel phone offline: turn on Wireless debugging", "owner": "coo", "status": "open",
         "decision_type": "account_status"},
        {"id": "p2", "title": "Launch the funnel test on IG21?", "owner": "coo", "status": "open", "decision_type": "funnel_test"},
        {"id": "p3", "title": "Raise the money cap", "owner": "ceo", "status": "open", "decision_type": "money"},
        {"id": "p4", "title": "Old one", "owner": "coo", "status": "solved", "decision_type": "login"}],
    "ops": {"tiles": [{"key": "accounts", "label": "Accounts live / qualified", "value": "3 / 2", "bad": False, "note": "n"},
                      {"key": "reels", "label": "Reels posted vs plan", "value": "0 / 28", "bad": True, "note": "26 due"}]},
}


def infer(p, role):   # stands in for decision_type.infer
    return p.get("decision_type"), "bot"


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


class T(unittest.TestCase):
    def b(self, src=None):
        return CH.build(copy.deepcopy(SRC if src is None else src), NOW, infer=infer)

    def test_keys_in_page_order(self):
        self.assertEqual(list(self.b()), ["ok", "person", "read_ict", "review", "bonus", "demand", "accounts", "burners", "inputs",
                                          "posts", "publishing", "taps", "day", "weekly", "outputs"])

    def test_numbers_equal_their_source(self):
        v = self.b()
        tabs = {t["key"]: t for t in v["review"]["tabs"]}
        self.assertEqual(list(tabs), list(CH.REVIEW_TABS))
        self.assertEqual((tabs["stories"]["waiting"], tabs["remakes"]["waiting"]), (47, 5))
        self.assertIsNone(tabs["bonus"]["waiting"])                 # no snapshot yet: not a 0
        self.assertEqual(v["review"]["reels_waiting"], 16)
        self.assertEqual(v["bonus"]["waiting"], 2)
        self.assertEqual(v["bonus"]["accounts"][0]["route"], "AdsPower poster waiting")
        self.assertEqual({k: v["inputs"][k] for k in ("reels_short", "carousels_needed", "stories_needed")},
                         {"reels_short": 3, "carousels_needed": 6, "stories_needed": 28})
        self.assertEqual(v["inputs"]["looks"][0], {"family": "Outfits", "live": 3, "gap": None})
        ig19 = next(a for a in v["accounts"] if a["id"] == IG19)
        self.assertEqual((ig19["checklist"]["done"], ig19["checklist"]["total"]), (8, 11))
        self.assertEqual(ig19["checklist"]["left"], ["tracking ready", "position reuse", "posting schedule"])
        self.assertEqual((ig19["stage"], ig19["day"], ig19["owner"], ig19["state"]), ("Setup", 17, "Elle", "red"))
        self.assertEqual(v["accounts"][0]["id"], IG19)              # red first
        isz = next(a for a in v["accounts"] if a["id"] == ISZ)
        self.assertEqual((isz["stage"], isz["carousels"], isz["stories"], isz["status"]), ("Production", True, True, "warn"))
        fb = next(a for a in v["accounts"] if a["id"] == FB1)
        self.assertEqual((fb["stage"], fb["carousels"], fb["stories"]), ("Bonus", False, True))
        self.assertEqual(CH._short("Facebook @Scarlett Rose ( FB1)"), "Facebook @Scarlett Rose ( FB1)")   # a Page name, not a handle
        self.assertEqual(CH._short("Scarlett Rose — @scarlett.isz.rose"), "@scarlett.isz.rose")
        tiles = {t["label"]: t for t in v["weekly"]["ops"]}
        self.assertEqual(tiles["Reels posted vs plan"]["value"], "0 / 28")
        steps = {s["key"]: s for s in v["weekly"]["steps"]}
        self.assertEqual((steps["w-pulse"]["carried"], steps["w-accounts"]["carried"], steps["w-review"]["carried"]), (3, 2, 0))
        self.assertFalse(v["publishing"]["phone"]["poster_on"])
        self.assertFalse(v["publishing"]["phone"]["online"])        # the open "Pixel phone offline" problem
        self.assertEqual(v["publishing"]["music"][0]["track"], "Espresso")
        self.assertEqual(v["day"]["mits"], ["Get the Pixel reads back today", None, None])
        self.assertEqual(v["day"]["blocks"][0], {"start": "09:30", "title": "Review finished Reels", "carried": 9})
        self.assertEqual(v["posts"]["reels"][0]["status"], "cancelled")   # failed / cancelled first
        self.assertEqual(v["posts"]["reels"][0]["when_ny"], "Nov 15 18:15")
        self.assertEqual(v["posts"]["reels"][0]["why"], "post gate hold")
        self.assertEqual(v["posts"]["totals"]["reels"], {"published": 1, "cancelled": 1, "failed": 1})
        self.assertIn("Scarlett Rose — Instagram 3", [r["account"] for r in v["posts"]["reels"]])   # an archived account keeps its name
        self.assertEqual(v["posts"]["stories"][0]["account"], "@scarlett.isz.rose")
        self.assertTrue(v["posts"]["snapchat"]["future"])
        taps = {t["id"]: t for t in v["taps"]}
        self.assertTrue(taps[ISZ]["due"])
        self.assertEqual(taps[ISZ]["last_read"], "2026-11-20")      # a zernio read never counts as hers
        self.assertNotIn(FB1, taps)                                  # Instagram Story accounts only

    def test_no_forbidden_key_anywhere(self):
        src = copy.deepcopy(SRC)
        bad = {"bank": 1, "net": 2, "positioning": {"x": 1}, "money": 3, "funnel_test": 1, "chat": "hi"}

        def salt(o):
            if isinstance(o, dict):
                for v in list(o.values()):
                    salt(v)
                o.update(bad)
            elif isinstance(o, list):
                for v in o:
                    salt(v)
        salt(src)
        keys = set(walk(CH.build(src, NOW, infer=infer)))
        self.assertFalse(keys & CH.FORBIDDEN, keys & CH.FORBIDDEN)

    def test_funnel_test_decision_is_not_hers(self):
        d = self.b()["day"]["decisions"]
        self.assertEqual([x["title"] for x in d], ["Pixel phone offline: turn on Wireless debugging"])
        self.assertEqual(d[0]["type"], "Account Status")

    def test_demand_card_only_when_show(self):
        dm = self.b()["demand"]
        self.assertEqual([r["model"] for r in dm["models"]], ["M1"])
        self.assertEqual(dm["models"][0]["make"], 13)
        self.assertEqual(dm["models"][0]["rate"], {"pct": 14, "source": "measured", "passed": 2, "failed": 12})
        self.assertEqual(dm["hidden"], [{"model": "M2", "name": "Vivian"}])
        h = dm["history"]
        self.assertEqual(h["left_out"], 1)
        self.assertEqual([(a["id"], bool(a["left_out"])) for a in h["accounts"]], [("ig_3", False), ("ig_7", True)])
        self.assertEqual(h["accounts"][1]["left_out"]["why"], "banned at setup, not a read")

    def test_missing_record_says_not_on_record(self):
        v = CH.build({}, NOW, infer=infer)
        self.assertEqual(list(v)[:3], ["ok", "person", "read_ict"])
        for k in ("review", "bonus", "demand", "inputs", "posts", "publishing", "day", "weekly"):
            self.assertIn(k, v)
        self.assertEqual(v["bonus"]["note"], CH.NOR)
        self.assertEqual(v["demand"]["note"], CH.NOR)
        self.assertIsNone(v["inputs"]["reels_short"])
        self.assertEqual(v["accounts"], [])
        self.assertEqual(v["day"]["mits"], [None, None, None])

    def test_sources_never_builds_and_keeps_every_key(self):
        def boom():
            raise RuntimeError("would build")
        readers = {k: boom for k in CH.READERS}
        s = CH.sources(NOW, readers=readers, memo=False)
        keys = (set(CH.READERS) - {"pa_data"}) | {"post_accounts", "warming", "auth"}
        self.assertEqual(set(s) - {"now_s", "errors"}, keys)
        self.assertTrue(all(s[k] is None for k in keys))
        self.assertEqual(len(s["errors"]), len(CH.READERS))
        v = CH.build(s, NOW, infer=infer)
        self.assertIn("weekly", v)

    def test_review_reader_peeks_only(self):
        calls = []

        class RC:   # stands in for core/review_cache: peek only, never get / counts / refresh
            TABS = CH.REVIEW_TABS

            @staticmethod
            def peek(t):
                calls.append(t)
                return None

            def __getattr__(self, n):
                raise AssertionError(n)
        out = CH._read_review(RC)
        self.assertEqual(calls, list(CH.REVIEW_TABS))
        self.assertEqual(set(out), set(CH.REVIEW_TABS))

    def test_api_get(self):
        load = lambda: copy.deepcopy(SRC)   # noqa: E731
        self.assertEqual(CH.api_get(None, load, NOW, infer=infer)[1], 401)
        self.assertEqual(CH.api_get("Rosie", load, NOW, infer=infer)[1], 401)
        e, c = CH.api_get("Elle", load, NOW, infer=infer)
        self.assertEqual((c, e["viewer"], e["can_switch"], e["can_set_target"]), (200, "Elle", False, False))
        v, c = CH.api_get("Vincent", load, NOW, infer=infer)
        self.assertEqual((c, v["can_switch"], v["can_set_target"]), (200, True, True))

    def test_api_post(self):
        seen = []

        def ad_post(viewer, body):
            seen.append((viewer, body["action"]))
            if body["action"] == "set_target" and viewer != "Vincent":
                return {"error": "Vincent only"}, 403
            return {"ok": True}, 200
        self.assertEqual(CH.api_post("Rosie", {"action": "override"}, ad_post=ad_post)[1], 401)
        self.assertEqual(CH.api_post(None, {"action": "override"}, ad_post=ad_post)[1], 401)
        self.assertEqual(CH.api_post("Elle", {"action": "set_target", "model": "M1", "n": 5, "words": "x"}, ad_post=ad_post)[1], 403)
        self.assertEqual(CH.api_post("Elle", {"action": "dance"}, ad_post=ad_post)[1], 400)
        self.assertEqual(CH.api_post("Elle", {"action": "start_account", "model": "M1", "request_id": "abcdef12"},
                                     ad_post=ad_post)[1], 200)
        self.assertEqual(CH.api_post("Elle", {"action": "exclude", "profile_id": "ig_7", "on": True, "why": "banned"},
                                     ad_post=ad_post)[1], 200)
        self.assertEqual(seen, [("Elle", "start_account"), ("Elle", "exclude")])        # Elle's set_target is refused here, never forwarded
        self.assertEqual(CH.api_post("Vincent", {"action": "set_target", "model": "M1", "n": 5, "words": "five"},
                                     ad_post=ad_post)[1], 200)


class Gaps(unittest.TestCase):
    """gaps-1122: (1) the view is served at once from memory / disk and refreshed by ONE background thread; (2) logins from
    control_center._account_auth (status words only, never a secret) + burner health; (3) Story taps entry (Vincent / Elle)."""

    def setUp(self):
        import tempfile
        from unittest import mock
        self.tmp = tempfile.TemporaryDirectory()
        self.p = mock.patch.object(CH, "VIEW_DIR", Path(self.tmp.name))
        self.p.start()
        CH._VIEW.clear(); CH._VIEW_BUSY.clear(); CH._MEMO.clear()

    def tearDown(self):
        for t in [t for t in __import__("threading").enumerate() if t.name == "coo-view-refresh"]:
            t.join(5)
        self.p.stop()
        CH._VIEW.clear(); CH._VIEW_BUSY.clear(); CH._MEMO.clear()
        self.tmp.cleanup()

    # ---- (1) serve at once, refresh once
    def test_first_read_builds_then_memory_answers(self):
        from unittest import mock
        calls = []

        def build(person):
            calls.append(person)
            return {"ok": True, "n": len(calls)}
        with mock.patch.object(CH, "_view_build", build):
            self.assertEqual(CH.view_payload("Elle")["n"], 1)     # nothing at all yet: the one wait
            self.assertEqual(CH.view_payload("Elle")["n"], 1)     # fresh: memory, no build
        self.assertEqual(calls, ["Elle"])
        self.assertTrue(list(Path(self.tmp.name).glob("*.json")))   # a disk copy for after a restart

    def test_old_view_answers_at_once_and_one_thread_refreshes(self):
        import threading
        from unittest import mock
        gate, calls = threading.Event(), []

        def build(person):
            calls.append(person)
            gate.wait(5)
            return {"ok": True, "n": len(calls)}
        CH._view_store("Elle", {"ok": True, "n": 0})
        with CH._MLOCK:
            CH._VIEW["Elle"] = (0.0, CH._VIEW["Elle"][1])          # older than the TTL
        with mock.patch.object(CH, "_view_build", build):
            t0 = __import__("time").time()
            outs = [CH.view_payload("Elle")["n"] for _ in range(5)]
            self.assertLess(__import__("time").time() - t0, 1.0)   # never waits for the build
            self.assertEqual(outs, [0] * 5)
            gate.set()
            for t in [t for t in threading.enumerate() if t.name == "coo-view-refresh"]:
                t.join(5)
        self.assertEqual(len(calls), 1)                            # ONE refresh, however many reads
        self.assertEqual(CH.view_payload("Elle")["n"], 1)

    def test_disk_copy_answers_after_a_restart(self):
        import threading
        from unittest import mock
        CH._view_store("Vincent", {"ok": True, "n": "disk"})
        CH._VIEW.clear()                                           # the restart
        gate, calls = threading.Event(), []

        def build(person):
            calls.append(person)
            gate.wait(5)
            return {"ok": True, "n": "new"}
        with mock.patch.object(CH, "_view_build", build):
            self.assertEqual(CH.view_payload("Vincent")["n"], "disk")
            gate.set()
            for t in [t for t in threading.enumerate() if t.name == "coo-view-refresh"]:
                t.join(5)
        self.assertEqual(calls, ["Vincent"])                       # age 0 = refreshed at once
        self.assertEqual(CH.view_payload("Vincent")["n"], "new")

    def test_failed_build_is_never_kept(self):
        from unittest import mock
        with mock.patch.object(CH, "_view_build", lambda p: (_ for _ in ()).throw(RuntimeError("x"))):
            with self.assertRaises(RuntimeError):
                CH.view_payload("Elle")
        self.assertNotIn("Elle", CH._VIEW)

    def test_api_get_live_path_uses_the_cache(self):
        from unittest import mock
        calls = []

        def build(person):
            calls.append(person)
            return CH._decorate(CH.build(copy.deepcopy(SRC), NOW, infer=infer), person)
        with mock.patch.object(CH, "_view_build", build):
            self.assertEqual(CH.api_get("Rosie")[1], 401)
            e, c = CH.api_get("Elle")
            e2, _ = CH.api_get("Elle")
            v, _ = CH.api_get("Vincent")
        self.assertEqual((c, e["viewer"], e["can_switch"], v["viewer"], v["can_set_target"]), (200, "Elle", False, "Vincent", True))
        self.assertEqual(calls, ["Elle", "Vincent"])               # Rosie never builds; Elle's second read is memory

    # ---- (2) logins + burners
    def auth_src(self):
        src = copy.deepcopy(SRC)
        src["auth"] = {IG19: {"login_required": True, "has_reads": True, "sources": [{"label": "Instagram Insights"}]},
                       ROSE_I: {"login_required": False, "has_reads": True, "sources": []},
                       ISZ: {"login_required": False, "has_reads": False, "sources": []}}
        src["burners"] = {"total": 3, "ready": 1, "burners": [{"id": "b1", "name": "Burner 1", "state": "ready"},
                                                               {"id": "b2", "name": "Burner 2", "state": "needs sign-in"},
                                                               {"id": "b3", "name": "Burner 3", "state": "cooling down"}]}
        return src

    def test_logins_status_words(self):
        acc = {a["id"]: a for a in CH.build(self.auth_src(), NOW, infer=infer)["accounts"]}
        self.assertEqual(acc[IG19]["logins"], {"status": "needs login", "sources": ["Instagram Insights"]})
        self.assertEqual(acc[ROSE_I]["logins"], {"status": "ok", "sources": []})
        self.assertEqual(acc[ISZ]["logins"]["status"], "unknown")   # nothing read yet: never a guessed ok
        self.assertEqual(acc[FB1]["logins"]["status"], "unknown")   # no auth record for it
        self.assertEqual(acc[ROSE_I]["state"], "ok")
        self.assertEqual(acc[IG19]["state"], "red")
        b = CH.build({}, NOW, infer=infer)
        self.assertEqual(b["burners"]["note"], CH.NOR)

    def test_burner_health(self):
        b = CH.build(self.auth_src(), NOW, infer=infer)["burners"]
        self.assertEqual({k: b[k] for k in ("total", "ready", "needs_sign_in", "cooling")},
                         {"total": 3, "ready": 1, "needs_sign_in": 1, "cooling": 1})
        self.assertEqual(b["rows"][1], {"name": "Burner 2", "state": "needs sign-in"})

    def test_auth_reader_copies_status_only(self):
        class CC:
            @staticmethod
            def _account_auth(pid):
                return {"login_required": pid == "a", "cookie": "SECRET", "password": "x",
                        "sources": [{"source": "instagram", "label": "Instagram Insights", "token": "t", "reason": "r"}]}

        class S:
            @staticmethod
            def get_my_reels(pid):
                return {"reels": [{"x": 1}], "cookies": "SECRET"} if pid == "a" else {}
        out = CH._auth_for(["a", "b"], CC=CC, S=S)
        self.assertEqual(out["a"], {"login_required": True, "has_reads": True, "sources": [{"label": "Instagram Insights"}]})
        self.assertFalse(out["b"]["has_reads"])
        self.assertNotIn("SECRET", repr(out))
        self.assertFalse(set(walk(out)) & {"cookie", "cookies", "password", "token"})

    # ---- (3) Story taps entry
    def taps(self, viewer, body, seen=None, old=None):
        seen = [] if seen is None else seen

        def record(pid, day, *, by, **values):
            seen.append((pid, day, by, values))
            return {"profile_id": pid, "day": day, **values, "by": by, "at": "2026-11-22T03:30:00Z"}
        return CH.taps_post(viewer, body, now=NOW, record=record, read=lambda: old or {}, known=lambda: {ISZ, ROSE_I})

    def test_taps_who(self):
        for who in (None, "Rosie", "Dot"):
            self.assertEqual(self.taps(who, {"profile_id": ISZ, "day": "2026-11-21", "taps": 3})[1], 403)

    def test_taps_bad_input(self):
        for body in ({"profile_id": ISZ, "day": "2026-11-21", "taps": "abc"}, {"profile_id": ISZ, "day": "2026-11-21", "taps": -1},
                     {"profile_id": ISZ, "day": "2026-11-21", "taps": 100001}, {"profile_id": ISZ, "day": "2026-11-21", "taps": 1.5},
                     {"profile_id": ISZ, "day": "2026-11-21", "taps": True}, {"profile_id": ISZ, "day": "2026-11-21"},
                     {"profile_id": ISZ, "day": "2026-11-22", "taps": 3},        # tomorrow in New York
                     {"profile_id": ISZ, "day": "21/11/2026", "taps": 3}, {"profile_id": "ig_nope", "day": "2026-11-21", "taps": 3},
                     {"day": "2026-11-21", "taps": 3}):
            seen = []
            self.assertEqual(self.taps("Elle", body, seen)[1], 400, body)
            self.assertEqual(seen, [], body)

    def test_taps_saved_through_the_writer(self):
        seen = []
        old = {ISZ: {"2026-11-21": {"posted": 2, "views": 40, "link_taps": 0, "by": "zernio (no link sticker)"}}}
        out, code = self.taps("Elle", {"profile_id": ISZ, "day": "2026-11-21", "taps": "12"}, seen, old)
        self.assertEqual(code, 200)
        self.assertEqual(seen, [(ISZ, "2026-11-21", "Elle (COO HUD)", {"posted": 2, "views": 40, "link_taps": 12})])
        self.assertEqual((out["by"], out["link_taps"]), ("Elle (COO HUD)", 12))
        self.assertTrue(out["at"])
        out, code = self.taps("Vincent", {"profile_id": ROSE_I, "day": "2026-11-20", "taps": 0}, seen)
        self.assertEqual((code, seen[-1][2], seen[-1][3]), (200, "Vincent (COO HUD)", {"link_taps": 0}))

    def test_taps_show_on_the_next_read(self):
        from unittest import mock
        src = copy.deepcopy(SRC)
        with CH._MLOCK:
            CH._MEMO["src"] = (__import__("time").time(), src)
        CH._view_store("Elle", {"ok": True, "old": True})
        new_reads = copy.deepcopy(SRC["story_reads"])
        new_reads[ISZ]["2026-11-21"] = {"link_taps": 12, "by": "Elle (COO HUD)", "at": "2026-11-22T03:30:00Z"}
        with mock.patch.dict(CH.READERS, {"story_reads": lambda: new_reads}), \
                mock.patch.object(CH, "build", lambda s, now, infer=None: {"ok": True, "taps": s["story_reads"][ISZ]["2026-11-21"]}):
            self.taps("Elle", {"profile_id": ISZ, "day": "2026-11-21", "taps": 12})
        v = CH._VIEW["Elle"][1]
        self.assertEqual(v["taps"]["link_taps"], 12)               # the new number, not the old view



# ---------------------------------------------------------------- ap1128 Task 0.6 (builder D): Elle's answers carry no positioning or money numbers
# The COO view's own list (core/coo_hud.FORBIDDEN) plus the fields her PMF answer and her HUD feed used to carry.
import json  # noqa: E402
FORBIDDEN = CH.FORBIDDEN | {"goal_month_usd", "desire", "pv_rate", "pv_target", "vpr"}
LANE_WHY = "Waiting to mature: 3 of 9 Reels mature for the first window; so far under target: US 26.6% (target 30%), PVR 1.2% (target 2.5%)."
LADDER = [{"id": "M1", "name": "Scarlett", "status": "live", "desire": "Attentive crush", "goal_month_usd": 5000, "pos": None,
           "flow": {"node": "reel_persona", "strip": [1], "ladder": "position", "pvr": 1.2}, "steps": [{"key": "craft", "state": "done"}]}]


class ElleAnswers(unittest.TestCase):
    def pmf(self, person):
        import pmf_ladder as PL
        from unittest import mock
        with mock.patch.object(PL, "_json", lambda p, d: {"models": {"M1": {"id": "M1"}}, "accounts": {}} if str(p).endswith("models.json") else d), \
                mock.patch.object(PL, "_bank_items", lambda: []), mock.patch.object(PL, "_flight", lambda person: {}), \
                mock.patch.object(PL, "_money", lambda f: {}), mock.patch.object(PL, "_pos_funnel", lambda m, a: {}), \
                mock.patch.object(PL, "qual_options", lambda b: [{"cluster": "C2"}]), \
                mock.patch.object(PL, "ladders", lambda *a, **k: copy.deepcopy(LADDER)):
            return PL.api_get(person)

    def test_elle_pmf_answer_has_no_goal_or_desire(self):
        out, code = self.pmf("Elle")
        self.assertEqual(code, 200)
        keys = set(walk(out))
        self.assertFalse(keys & FORBIDDEN, keys & FORBIDDEN)
        self.assertEqual(out["models"][0]["flow"], {"node": "reel_persona", "strip": [1], "ladder": "position"})
        self.assertEqual(out["models"][0]["steps"], LADDER[0]["steps"])           # the rest of her answer is untouched

    def test_vincent_pmf_answer_is_unchanged(self):
        out, code = self.pmf("Vincent")
        self.assertEqual(code, 200)
        self.assertEqual(json.dumps(out["models"], sort_keys=True), json.dumps(LADDER, sort_keys=True))
        self.assertEqual(out["qual_options"], [{"cluster": "C2"}])

    def stats(self):
        return {"coo": {"review_waiting": 3}, "read_at": "2026-11-22T03:00:00Z", "doctor": [],
                "business": {"accounts_working": 1, "accounts_setup": 2, "production_clusters": 2, "stage_a": 0, "decisions_waiting": 2,
                             "supply_short": [], "vpr": 240, "pv_rate": 1.2, "pv_target": 2.5},
                "lines": {"M1": []}, "gold": {"posted": 2},
                "tests": [{"model": "M1", "name": "Scarlett", "lanes": [
                    {"handle": "@a", "state": "running", "test": {"id": "camp_0015", "stage": "Production", "cluster": "C2", "window": "w",
                                                                  "why": LANE_WHY, "verdict": "Not yet"}, "next": None},
                    {"handle": "@b", "state": "running", "test": {"id": "t2", "stage": "Stage A", "why": "PVR 0.4% (target 2.5%).", "verdict": ""}},
                    {"handle": "@c", "state": "idle", "test": None, "next": None}]}],
                "bank": {"net": 1}, "positioning": {"x": 1}, "steering": {"mode": "x"}}

    def feed(self, stats):
        import game_events as GE
        from unittest import mock
        with mock.patch.object(GE, "_stored_stats", lambda: stats), mock.patch.object(GE, "objective", lambda *a, **k: None), \
                mock.patch.object(GE, "_stored_map", lambda: None), mock.patch.object(GE, "_heists", lambda x: []), \
                mock.patch.object(GE, "_planner", lambda p: None), mock.patch.object(GE, "_plained", lambda o: o), \
                mock.patch.object(GE, "d_texts_doctor", lambda c, p: []):
            GE._PEOPLE_CACHE.clear()
            return GE.payload_person("Elle", mits=[], now=NOW, doctor=[])

    def test_elle_feed_has_no_profile_visit_or_views_numbers(self):
        st = self.stats()
        out = self.feed(st)
        self.assertIs(out["money"], False)                         # the feed's own "no money here" flag, not a number
        keys = set(walk({k: v for k, v in out.items() if k != "money"}))
        self.assertFalse(keys & FORBIDDEN, keys & FORBIDDEN)
        b = out["stats"]["business"]
        self.assertEqual(b["accounts_working"], 1)
        self.assertEqual(b["decisions_waiting"], 2)

    def test_elle_test_lanes_keep_the_reason_without_the_rate(self):
        lanes = self.feed(self.stats())["stats"]["tests"][0]["lanes"]
        why = lanes[0]["test"]["why"]
        self.assertNotIn("PVR", why)
        self.assertNotIn("1.2%", why)
        self.assertNotIn("2.5%", why)
        self.assertIn("Waiting to mature: 3 of 9 Reels mature", why)
        self.assertIn("US 26.6% (target 30%)", why)
        self.assertIn("profile visits", why)
        self.assertEqual(lanes[1]["test"]["why"], "Profile visits.")
        self.assertIsNone(lanes[2]["test"])

    def test_the_shared_stats_are_not_changed_for_vincent(self):
        st = self.stats()
        before = json.dumps(st, sort_keys=True)
        self.feed(st)
        self.assertEqual(json.dumps(st, sort_keys=True), before)


if __name__ == "__main__":
    unittest.main()
