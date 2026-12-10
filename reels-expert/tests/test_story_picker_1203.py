"""storycar-1203 part 2: the Story Picker (Vincent Dec 3 2026). Code checks the picks; the bot picks. Temp state, fake library.
  K1 a valid pick is saved, written as the idea's Story input (sent, purpose = slot, by Story Picker), and is idempotent
  K2 refusals with the reason: wrong type, day outside 14 days, filled slot, paused / removed / skipped creator or idea,
     scenery video, unknown account, bad request id
  K3 no repeat of one idea on the same account within 14 days; another account may use it (one master, shared)
  K4 check(): 14 days x 3 slots per account; holes counted; full only when every slot holds a fitting idea
  K5 Elle's overrule: the slot empties, a rejection opens, the idea leaves the inputs (skipped); a refill closes the rejection
  K6 wakes: weekly row on Monday while holes exist, a row per open rejection, both held under R-LAUNCH-HOLD
  K7 the HUD pipeline has every account x 14 days x 3 slots
Run: python3 -m unittest tests.test_story_picker_1203"""
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sp1203_"))
os.environ["SP_STATE_DIR"] = str(TMP)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import story_picker as SP  # noqa: E402

NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)      # Monday 10:00 ICT
D0 = "2026-12-07"


class Lib:
    def __init__(self):
        self.d = {"handles": {"a": {"active": True}, "b": {"active": True}, "p": {"active": True, "paused": {"manual": True}},
                              "gone": {"active": False}}, "items": {}}
        n = 0
        for t, k in (("selfie", 40), ("cta_selfie", 40), ("scenery_daily", 40)):
            for i in range(k):
                n += 1
                iid = f"a:{n}"
                self.d["items"][iid] = {"id": iid, "handle": "a", "type": t, "media_type": "image", "taken_at": f"2026-11-{(i % 28) + 1:02d}"}
        self.d["items"]["v:1"] = {"id": "v:1", "handle": "a", "type": "scenery_daily", "media_type": "video"}
        self.d["items"]["p:1"] = {"id": "p:1", "handle": "p", "type": "selfie", "media_type": "image"}
        self.d["items"]["g:1"] = {"id": "g:1", "handle": "gone", "type": "selfie", "media_type": "image"}
        self.d["items"]["s:1"] = {"id": "s:1", "handle": "b", "type": "selfie", "media_type": "image", "skipped": {"by": "Elle"}}

    def _read(self):
        return self.d

    @contextmanager
    def _locked(self):
        yield self.d

    def media_link(self, iid):
        return {"url": f"https://x/{iid}"}


HOLD = {"v": None}


def setUpModule():
    SP.ACCOUNTS_HOOK = lambda: [{"account": "acc1", "label": "One", "model": "M1"}, {"account": "acc2", "label": "Two", "model": "M1"}]
    SP.HOLD_HOOK = lambda: HOLD["v"]


def tearDownModule():
    shutil.rmtree(TMP, ignore_errors=True)


def fresh():
    for p in TMP.glob("*"):
        p.unlink()
    SP.INSPO_HOOK = Lib()
    return SP.INSPO_HOOK


def ids(lib, t):
    return [k for k, v in lib.d["items"].items() if v.get("type") == t and v["handle"] == "a" and v["media_type"] == "image"]


def fill(lib, acc, start=0):
    n = 0
    for i, day in enumerate(SP.window(NOW)):
        for sl in SP.SLOTS:
            SP.pick_save(acc, day, sl, ids(lib, sl)[start + i], request_id=f"storypicker-{acc}-{day}-{sl}", now=NOW)
            n += 1
    return n


class Picks(unittest.TestCase):
    def test_k1_saved_as_input_and_idempotent(self):
        lib = fresh()
        it = ids(lib, "selfie")[0]
        r = SP.pick_save("acc1", D0, "selfie", it, request_id="storypicker-1", why="mirror selfie, fits", now=NOW)
        self.assertTrue(r["saved"])
        self.assertEqual(lib.d["items"][it]["sent"]["purpose"], "selfie")
        self.assertEqual(lib.d["items"][it]["sent"]["by"], "Story Picker")
        self.assertEqual(lib.d["items"][it]["sent"]["model"], "M1")
        self.assertTrue(SP.pick_save("acc1", D0, "selfie", it, request_id="storypicker-1", now=NOW)["repeat"])

    def test_k2_refusals(self):
        lib = fresh()
        sel, cta = ids(lib, "selfie"), ids(lib, "cta_selfie")
        cases = [(("acc1", D0, "cta_selfie", sel[0]), "typed selfie"),
                 (("acc1", (NOW + timedelta(days=14)).astimezone(SP.ICT).date().isoformat(), "selfie", sel[0]), "outside"),
                 (("acc1", D0, "selfie", "p:1"), "paused"), (("acc1", D0, "selfie", "g:1"), "removed"),
                 (("acc1", D0, "selfie", "s:1"), "skipped"), (("acc1", D0, "scenery_daily", "v:1"), "pictures only"),
                 (("nope", D0, "selfie", sel[0]), "not a Story account"), (("acc1", D0, "lunch", sel[0]), "slot must be")]
        for (a, d, s, i), word in cases:
            with self.assertRaises(SP.Refused, msg=word) as cm:
                SP.pick_save(a, d, s, i, request_id=f"storypicker-{word}", now=NOW)
            self.assertIn(word, str(cm.exception))
        with self.assertRaises(SP.Refused):
            SP.pick_save("acc1", D0, "selfie", sel[0], request_id="bad-id", now=NOW)
        SP.pick_save("acc1", D0, "cta_selfie", cta[0], request_id="storypicker-c0", now=NOW)
        with self.assertRaises(SP.Refused) as cm:
            SP.pick_save("acc1", D0, "cta_selfie", cta[1], request_id="storypicker-c1", now=NOW)
        self.assertIn("already picked", str(cm.exception))

    def test_k3_no_repeat_same_account(self):
        lib = fresh()
        it = ids(lib, "selfie")[0]
        SP.pick_save("acc1", D0, "selfie", it, request_id="storypicker-r1", now=NOW)
        later = SP.window(NOW)[13]
        with self.assertRaises(SP.Refused) as cm:
            SP.pick_save("acc1", later, "selfie", it, request_id="storypicker-r2", now=NOW)
        self.assertIn("no repeat", str(cm.exception))
        self.assertTrue(SP.pick_save("acc2", D0, "selfie", it, request_id="storypicker-r3", now=NOW)["saved"])


class Check(unittest.TestCase):
    def test_k4_full_14_days(self):
        lib = fresh()
        c = SP.check(now=NOW)
        self.assertEqual(len(c["accounts"]["acc1"]["holes"]), 42)
        self.assertFalse(c["ok"])
        self.assertEqual(fill(lib, "acc1"), 42)
        fill(lib, "acc2", start=14)
        c = SP.check(now=NOW)
        self.assertTrue(c["accounts"]["acc1"]["full"], c["accounts"]["acc1"])
        self.assertTrue(c["ok"])
        lib.d["handles"]["a"]["paused"] = {"manual": True}   # a creator paused after the pick: the check names it
        c = SP.check(now=NOW)
        self.assertEqual(len(c["accounts"]["acc1"]["wrong"]), 42)


class Overrule(unittest.TestCase):
    def test_k5_overrule_and_refill(self):
        lib = fresh()
        sel = ids(lib, "selfie")
        SP.pick_save("acc1", D0, "selfie", sel[0], request_id="storypicker-o1", now=NOW)
        with self.assertRaises(PermissionError):
            SP.overrule("acc1", D0, "selfie", by="Story Picker", now=NOW)
        r = SP.overrule("acc1", D0, "selfie", by="Elle", reason="not her vibe", now=NOW)
        self.assertTrue(r["left_inputs"])
        self.assertNotIn("sent", lib.d["items"][sel[0]])
        self.assertEqual(lib.d["items"][sel[0]]["skipped"]["by"], "Elle")
        self.assertEqual(len(SP.check(now=NOW)["open_rejections"]), 1)
        SP.pick_save("acc1", D0, "selfie", sel[1], request_id="storypicker-o2", now=NOW)
        self.assertEqual(SP.check(now=NOW)["open_rejections"], [])


class Wakes(unittest.TestCase):
    def test_k6_weekly_and_refill_rows_held(self):
        lib = fresh()
        HOLD["v"] = None
        rows = SP.wake_rows(NOW)
        self.assertEqual([r["key"] for r in rows], ["storypick:2026-W50"])
        self.assertEqual(SP.wake_rows(NOW + timedelta(days=1)), [])        # Tuesday: no weekly row
        SP.pick_save("acc1", D0, "selfie", ids(lib, "selfie")[0], request_id="storypicker-w1", now=NOW)
        SP.overrule("acc1", D0, "selfie", by="Elle", now=NOW)
        rows = SP.wake_rows(NOW + timedelta(days=1))
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["key"].startswith("storypick-refill:"))
        self.assertTrue(rows[0]["urgent"])
        HOLD["v"] = "production held until launch (R-LAUNCH-HOLD)"
        self.assertTrue(all(r.get("held") for r in SP.wake_rows(NOW)))
        HOLD["v"] = None


class Pipeline(unittest.TestCase):
    def test_k7_hud_view(self):
        lib = fresh()
        fill(lib, "acc1")
        p = SP.pipeline(NOW)
        self.assertEqual(len(p["accounts"]), 2)
        a1 = p["accounts"][0]
        self.assertEqual(len(a1["rows"]), 14)
        self.assertEqual(a1["picked"], 42)
        self.assertEqual(p["accounts"][1]["picked"], 0)
        self.assertTrue(a1["rows"][0]["cells"]["selfie"]["preview"].startswith("https://"))


if __name__ == "__main__":
    unittest.main()
