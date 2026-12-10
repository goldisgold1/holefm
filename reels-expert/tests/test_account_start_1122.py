"""coohud-1122 Task 4: [+ Start new account]. One account per request_id (double click = one account); the pinned
funnels.create_profile is only called (stubbed here), never edited. Temp state + stubs only.
Run: sudo -u admin python3 tests/test_account_start_1122.py [path/to/account_demand.py]"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = Path(sys.argv.pop(1)) if len(sys.argv) > 1 else ROOT / "core" / "account_demand.py"
os.environ["ACCOUNT_DEMAND_STATE_DIR"] = tempfile.mkdtemp()
sys.path[:0] = [str(ROOT / "core")]
spec = importlib.util.spec_from_file_location("account_demand", SRC)
AD = importlib.util.module_from_spec(spec); sys.modules["account_demand"] = AD; spec.loader.exec_module(AD)

PROFILES = [{"id": "ig_19", "label": "IG19 scarlett_2_rosie"}, {"id": "ig_21", "label": "IG21 scarlett_4_rosie", "archived": True},
            {"id": "instagram_scarlett_is_rose_ig_10", "label": "Scarlett_is_rose ( IG 10)"}, {"id": "ig_main", "label": "IG Main"},
            {"id": "bonus_fb1", "label": "Facebook (FB1)", "bonus_of": "ig_19"}]


def src(target=4, qualified=2):
    acc = [{"profile_id": f"q{i}", "qualified": True, "state": "production"} for i in range(qualified)]
    return {"accounts": acc, "model_of": lambda pid: "M1", "profiles": [], "tests": [], "classify": lambda p, t: {},
            "pool": None, "first": "M1", "statuses": {"M1": "live"}, "names": {"M1": "Scarlett"},
            "plan": [{"model": "M1", "name": "Scarlett", "accounts_target": target, "accounts_target_next": None}]}


class Start(unittest.TestCase):
    def setUp(self):
        p = Path(os.environ["ACCOUNT_DEMAND_STATE_DIR"]) / "account_demand.json"
        if p.exists():
            p.unlink()
        self.made, self.assigned = [], []

    def create(self, payload):
        self.made.append(dict(payload))
        return {"id": payload["id"], "label": payload["label"]}

    def assign(self, pid, who, model=None):
        self.assigned.append((pid, who, model))

    def go(self, person="Elle", rid="req-000001", s=None, create=None, assign=None):
        return AD.start(person, "M1", rid, create=create or self.create, assign=assign or self.assign, profiles=PROFILES,
                        src=s or src())

    def test_who_may_start(self):
        with self.assertRaises(PermissionError):
            self.go("Rosie")
        self.assertTrue(self.go("Vincent", "req-vincent1")["ok"])

    def test_next_number_and_payload(self):
        self.assertEqual(AD.next_number(PROFILES), 22)
        out = self.go()
        self.assertEqual(self.made, [{"id": "ig_22", "label": "IG22 Scarlett (new)", "platform": "instagram"}])
        self.assertEqual(self.assigned, [("ig_22", "Elle", "M1")])
        self.assertEqual((out["profile_id"], out["replayed"]), ("ig_22", False))
        self.assertIn("profile_id=ig_22", out["checklist"])

    def test_double_click_creates_once(self):
        a = self.go(rid="dbl-click-1")
        b = self.go(rid="dbl-click-1")
        self.assertEqual(len(self.made), 1)
        self.assertEqual((b["replayed"], b["profile_id"]), (True, a["profile_id"]))

    def test_target_reached_refuses(self):
        with self.assertRaises(ValueError) as cm:
            self.go(s=src(target=2, qualified=2))
        self.assertEqual(str(cm.exception), "target reached: no new account needed")
        self.assertEqual(self.made, [])

    def test_bad_request_id(self):
        for rid in ("", "short", "has space 123", "x" * 121, "semi;colon1"):
            with self.assertRaises(ValueError):
                self.go(rid=rid)

    def test_failed_create_leaves_no_start(self):
        def boom(payload):
            raise ValueError("account ID already exists: ig_22")
        with self.assertRaises(ValueError):
            self.go(rid="req-boom-1", create=boom)
        self.assertEqual(AD.load()["starts"], {})
        self.go(rid="req-boom-1")                 # a retry with the same id works once create works
        self.assertEqual(len(self.made), 1)

    def test_assign_failure_still_records_the_start(self):
        def bad_assign(pid, who, model=None):
            raise ValueError("no account")
        out = self.go(rid="req-assign-1", assign=bad_assign)
        self.assertIn("model_error", out)
        again = self.go(rid="req-assign-1", assign=bad_assign)
        self.assertTrue(again["replayed"]); self.assertEqual(len(self.made), 1)


class Api(unittest.TestCase):
    """The dashboard dispatch (dashboard/app.py one-liners) calls api_get / api_post with the signed-in person."""
    def setUp(self):
        p = Path(os.environ["ACCOUNT_DEMAND_STATE_DIR"]) / "account_demand.json"
        if p.exists():
            p.unlink()
        self.made = []
        self.kw = {"src": src(), "create": lambda pl: self.made.append(pl) or {"id": pl["id"], "label": pl["label"]},
                   "assign": lambda pid, who, model=None: None, "profiles": PROFILES}

    def test_get_who(self):
        self.assertEqual(AD.api_get(None, src=src())[1], 401)
        self.assertEqual(AD.api_get("Rosie", src=src())[1], 401)
        body, code = AD.api_get("Elle", src=src())
        self.assertEqual((code, body["can_set_target"], body["models"][0]["make"]), (200, False, 4))
        self.assertTrue(AD.api_get("Vincent", src=src())[0]["can_set_target"])

    def test_post_start_double_click(self):
        b = {"action": "start_account", "model": "M1", "request_id": "click-abc-1"}
        r1, c1 = AD.api_post("Elle", b, **self.kw)
        r2, c2 = AD.api_post("Elle", b, **self.kw)
        self.assertEqual((c1, c2, len(self.made), r2["replayed"]), (200, 200, 1, True))
        self.assertEqual(AD.api_post("Rosie", b, **self.kw)[1], 401)

    def test_post_set_target_and_override(self):
        self.assertEqual(AD.api_post("Elle", {"action": "set_target", "model": "M1", "n": 5, "words": "five"}, **self.kw)[1], 403)
        self.assertEqual(AD.api_post("Vincent", {"action": "set_target", "model": "M1", "n": 5, "words": "we need 5"}, **self.kw)[1], 200)
        self.assertEqual(AD.api_post("Elle", {"action": "override", "model": "M1", "make": 2, "why": ""}, **self.kw)[1], 400)
        r, c = AD.api_post("Elle", {"action": "override", "model": "M1", "make": 2, "why": "two phones free"}, **self.kw)
        self.assertEqual(c, 200)
        self.assertEqual(AD.view(src=src())["models"][0]["make"], 2)
        self.assertEqual(AD.api_post("Elle", {"action": "nope"}, **self.kw)[1], 400)

    def test_override_counts_down_as_accounts_start(self):
        AD.set_override("Elle", "M1", 3, "three phones", src=src())
        s2 = src(); s2["accounts"] = s2["accounts"] + [{"profile_id": "new1", "qualified": False, "state": "not_started"}]
        self.assertEqual(AD.view(src=s2)["models"][0]["make"], 2)


if __name__ == "__main__":
    unittest.main()
