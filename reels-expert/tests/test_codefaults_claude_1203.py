"""codefaults-1203 (Vincent Dec 3: "code faults go to u not the coder bot"): one owner for code faults, Claude.

- A Doctor cause with owner "code" (incl. the failroute answer_* causes, and a cause the Doctor names for the "coder" bot) is a row on
  Claude's list (state/claude_list.json, core/claude_list.py): one row per dedupe key, evidence refs, first / last seen.
- No "Fix with Claude" card on Vincent's (ceo) list and no per-cause HUD text: he sees one count ("N code faults with Claude").
- The Coder bot gets no wake for a code cause: its detector candidates are held, and plan_wakes / the sweep never send it one.
- A row is closed by Claude's fix note or when the Doctor no longer sees the cause; it reopens within 7 days as "came back".
- Counts per ICT day: opened, fixed, cleared, came_back.
Temp files only; no live state is read or written; no wake is sent.
Run: .venv/bin/python -m unittest tests.test_codefaults_claude_1203"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="codefaults-"))
os.environ["DOCTOR_STATE_DIR"] = str(TMP)
os.environ["FACTORY_SETTINGS"] = str(TMP / "factory_settings.json")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import claude_list as CL  # noqa: E402
import doctor as DR  # noqa: E402
import wake_dispatch as WD  # noqa: E402

NOW = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)
LIVE = Path(__file__).resolve().parent.parent / "state"


def cause(cid, owner="code", n=3, level=1, **kw):
    return {"id": cid, "station": "plan", "owner": owner, "recheck": None, "model": "M1", "n": n, "oldest_h": 5, "level": level,
            "label": f"label {cid}", "fix": f"fix {cid}", "refs": [f"ref-{cid}-1", f"ref-{cid}-2"], "sample": "s", "holders": [], **kw}


def row(key, n=1, level=1):
    return {"key": key, "label": f"label {key}", "fix": "fix it", "station": "plan", "n": n, "level": level, "refs": [f"r-{key}"],
            "source": "doctor"}


class ClaudeList(unittest.TestCase):
    def setUp(self):
        self.assertNotEqual(TMP.resolve(), LIVE.resolve())
        self.path = Path(tempfile.mkdtemp(prefix="cl-", dir=TMP)) / "claude_list.json"

    def test_one_row_per_key_first_seen_kept_last_seen_moves(self):
        CL.sync([row("a")], NOW, self.path)
        CL.sync([row("a", n=5)], NOW + timedelta(minutes=10), self.path)
        d = json.loads(self.path.read_text())
        self.assertEqual(len(d["rows"]), 1)
        r = d["rows"]["a"]
        self.assertEqual((r["status"], r["n"], r["refs"]), ("open", 5, ["r-a"]))
        self.assertEqual(r["first_seen"], NOW.isoformat())
        self.assertEqual(r["last_seen"], (NOW + timedelta(minutes=10)).isoformat())
        self.assertEqual(d["days"]["2026-12-03"]["opened"], 1)

    def test_gone_cause_closes_by_doctor_and_comes_back_within_7_days(self):
        CL.sync([row("a")], NOW, self.path)
        CL.sync([], NOW + timedelta(hours=1), self.path)
        r = json.loads(self.path.read_text())["rows"]["a"]
        self.assertEqual((r["status"], r["closed_by"]), ("closed", "doctor"))
        CL.sync([row("a")], NOW + timedelta(days=2), self.path)
        d = json.loads(self.path.read_text())
        r = d["rows"]["a"]
        self.assertEqual((r["status"], r["came_back"]), ("open", 1))
        self.assertEqual(d["days"]["2026-12-05"]["came_back"], 1)
        self.assertEqual(d["days"]["2026-12-03"]["cleared"], 1)

    def test_claude_fix_note_closes_and_a_still_present_cause_reopens_as_came_back(self):
        CL.sync([row("a")], NOW, self.path)
        CL.close("a", "fixed the write path", NOW + timedelta(minutes=5), self.path)
        d = json.loads(self.path.read_text())
        r = d["rows"]["a"]
        self.assertEqual((r["status"], r["closed_by"], r["fix_note"]), ("closed", "claude", "fixed the write path"))
        self.assertEqual(d["days"]["2026-12-03"]["fixed"], 1)
        CL.sync([row("a")], NOW + timedelta(minutes=10), self.path)
        r = json.loads(self.path.read_text())["rows"]["a"]
        self.assertEqual((r["status"], r["came_back"]), ("open", 1))

    def test_back_after_more_than_7_days_is_a_new_open_not_came_back(self):
        CL.sync([row("a")], NOW, self.path)
        CL.sync([], NOW + timedelta(hours=1), self.path)
        CL.sync([row("a")], NOW + timedelta(days=9), self.path)
        d = json.loads(self.path.read_text())
        self.assertEqual((d["rows"]["a"]["status"], d["rows"]["a"]["came_back"]), ("open", 0))
        self.assertEqual(d["days"]["2026-12-12"].get("opened"), 1)
        self.assertFalse(d["days"]["2026-12-12"].get("came_back"))

    def test_close_of_unknown_or_closed_row_refuses(self):
        CL.sync([row("a")], NOW, self.path)
        with self.assertRaises(KeyError):
            CL.close("nope", "x", NOW, self.path)
        with self.assertRaises(ValueError):
            CL.close("a", "", NOW, self.path)                  # a fix needs its note

    def test_open_rows_worst_first(self):
        CL.sync([row("small", n=1, level=1), row("late", n=2, level=3), row("big", n=50, level=1)], NOW, self.path)
        self.assertEqual([r["key"] for r in CL.open_rows(self.path)], ["late", "big", "small"])

    def test_dry_sync_writes_nothing(self):
        res = CL.sync([row("a")], NOW, self.path, dry=True)
        self.assertFalse(self.path.exists())
        self.assertEqual(res["open"], 1)

    def test_write_is_atomic_no_temp_left(self):
        CL.sync([row("a")], NOW, self.path)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir() if not p.name.startswith(".")), ["claude_list.json"])


class DoctorRouting(unittest.TestCase):
    def fns(self, log):
        return {"now": NOW, "wake": lambda key, bot, ref, note: log.append(("wake", bot, key)),
                "card": lambda owner, title, body, key: log.append(("card", owner, title))}

    def test_code_cause_opens_no_card_and_wakes_no_one(self):
        cs = [cause("answer_write_guard"), cause("caption_gate")]
        DR.stamp_due(cs, {}, NOW)
        log = []
        DR.route(cs, {}, {}, self.fns(log))
        self.assertEqual([x for x in log if x[0] == "card" and x[1] == "dev"], [])
        self.assertEqual([x for x in log if x[0] == "wake"], [])

    def test_overdue_code_cause_is_not_on_the_cos_card(self):
        cs = [cause("caption_gate"), cause("pvr", owner="Vincent")]
        DR.stamp_due(cs, {}, NOW)
        cs[0]["overdue"] = cs[1]["overdue"] = True
        log = []
        DR.route(cs, {}, {}, self.fns(log))
        cos = [x for x in log if x[0] == "card" and x[1] == "chief"]
        self.assertEqual(len(cos), 1)                                  # the person's overdue cause still goes to the COS
        self.assertIn("1 stuck past due", cos[0][2])                  # ...but the code cause is Claude's, not the COS's

    def test_a_cause_owned_by_the_coder_bot_becomes_code(self):
        cs = DR.code_to_claude([cause("parked", owner="coder")])
        self.assertEqual(cs[0]["owner"], "code")
        DR.stamp_due(cs, {}, NOW)
        log = []
        DR.route(cs, {}, {}, self.fns(log))
        self.assertEqual(log, [])

    def test_vincent_sees_one_count_no_per_cause_text(self):
        cs = [cause("a1"), cause("a2"), cause("pvr", owner="Vincent")]
        tv = DR.texts_for("Vincent", cs, NOW)
        ids = [t["id"] for t in tv]
        self.assertTrue(any(i.startswith("doctor:pvr:") for i in ids))
        self.assertFalse(any(i.startswith("doctor:a1:") or i.startswith("doctor:a2:") for i in ids))
        cnt = [t for t in tv if t["id"].startswith("doctor:claude_list:")]
        self.assertEqual(len(cnt), 1)
        self.assertIn("2 code faults with Claude", cnt[0]["body"])
        self.assertEqual(cnt[0]["level"], "low")
        self.assertFalse(any("claude_list" in t["id"] for t in DR.texts_for("Elle", cs, NOW)))

    def test_claude_rows_from_code_causes_and_held_coder_wakes(self):
        cs = [cause("answer_tool_error", n=4, level=2), cause("render_no_card", display=True), cause("pvr", owner="Vincent"),
              {**cause("caption_gate"), "cleared": True}]
        wi = {"items": {
            "i1": {"id": "i1", "key": "unit:reels-rules.service:2026-12-02", "bot": "coder", "event": "coder_fix", "state": "held",
                   "label": "reels-rules failed", "ref": "reels-rules.service", "created_at": "2026-12-02T01:00:00+00:00",
                   "held_reason": WD.CODE_TO_CLAUDE},
            "i2": {"id": "i2", "key": "unit:reels-rules.service:2026-12-03", "bot": "coder", "event": "coder_fix", "state": "held",
                   "label": "reels-rules failed", "ref": "reels-rules.service", "created_at": "2026-12-03T01:00:00+00:00",
                   "held_reason": WD.CODE_TO_CLAUDE},
            "i3": {"id": "i3", "key": "tracker:servers_sync:coder:2026-11-23T02:16:06+00:00:r19", "bot": "coder", "event": "tracker_red",
                   "state": "held", "held_reason": WD.CODE_TO_CLAUDE, "created_at": "2026-12-03T01:00:00+00:00"},
            "i4": {"id": "i4", "key": "oneoff:x", "bot": "coder", "state": "done"},
            "i5": {"id": "i5", "key": "oneoff:y", "bot": "analyst", "state": "held"}}}
        rows = {r["key"]: r for r in DR.claude_rows(cs, wi)}
        self.assertEqual(sorted(rows), ["code:answer_tool_error|M1", "code:render_no_card|M1", "wake:tracker:servers_sync:coder",
                                        "wake:unit:reels-rules.service"])
        self.assertEqual(rows["code:answer_tool_error|M1"]["refs"][:2], ["ref-answer_tool_error-1", "ref-answer_tool_error-2"])
        self.assertEqual(rows["code:answer_tool_error|M1"]["level"], 2)
        self.assertEqual(rows["wake:unit:reels-rules.service"]["n"], 2)
        self.assertEqual(sorted(rows["wake:unit:reels-rules.service"]["refs"]), ["i1", "i2"])


EP = {b: {"url": "https://example.invalid/hook", "key": "x", "enabled": True} for b in WD.BOTS}


class CoderNeverWoken(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(WD, "stopped_bots", lambda: {})
        p.start()
        self.addCleanup(p.stop)
        p2 = mock.patch.object(WD, "launch_hold", lambda: None)
        p2.start()
        self.addCleanup(p2.stop)

    def cfg(self):
        c = json.loads(json.dumps(WD.DEFAULTS))
        c["pace_bots"] = []
        return c

    def test_coder_candidates_are_held_for_claude(self):
        out = WD.hold_rules([{"key": "unit:x.service:2026-12-03", "bot": "coder", "event": "coder_fix"},
                             {"key": "a", "bot": "analyst", "event": "x"}], {})
        self.assertEqual(out[0]["held"], WD.CODE_TO_CLAUDE)
        self.assertNotIn("held", out[1])

    def test_a_ready_coder_item_is_never_sent_the_others_still_are(self):
        old = WD._iso(NOW - timedelta(hours=2))
        d = {"items": {i: {"id": i, "key": f"k:{i}", "bot": b, "event": "oneoff_task", "state": "ready", "attempts": 1,
                           "ready_since": old, "urgent": True} for i, b in (("c1", "coder"), ("a1", "analyst"))},
             "bots": {b: {} for b in WD.BOTS}}
        send, _ = WD.plan_wakes(d, self.cfg(), NOW, EP, (True, "on"))
        bots = [w["bot"] for w in send]
        self.assertIn("analyst", bots)
        self.assertNotIn("coder", bots)
        self.assertIn("Claude", d["bots"]["coder"]["would"]["why"])

    def test_the_sweep_skips_the_coder(self):
        woke = WD._iso(NOW - timedelta(hours=30))
        now = datetime(2026, 12, 3, 0, 30, tzinfo=timezone.utc)
        d = {"items": {i: {"id": i, "key": f"k:{i}", "bot": b, "event": "oneoff_task", "state": "woken", "attempts": 1,
                           "woken_at": woke} for i, b in (("c3", "coder"), ("a3", "analyst"))},
             "bots": {b: {} for b in WD.BOTS}, "sweep_day": None}
        out = WD.sweep_wakes(d, self.cfg(), now, EP, (True, "on"), [])
        bots = [w["bot"] for w in out]
        self.assertIn("analyst", bots)
        self.assertNotIn("coder", bots)


if __name__ == "__main__":
    unittest.main()
