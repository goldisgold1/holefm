"""ap1129 OWNER1 Fix B: one owner check (core/autopilot_scope.owner_of / step_of / checker / keep) asked by every list.
Temp scope + temp models only (AUTOPILOT_SCOPE state dir patched); no live state is written. Run:
  sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest tests.test_owner_check_1129"""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import autopilot_scope as AS  # noqa: E402

# O1: what the audit's Part 1 (rules of record) says each human step is; checked with every stage auto AND every stage manual.
HUMAN = {"start_model": "Vincent", "face_body": "Vincent", "positioning": "Vincent", "look_version": "Vincent", "profile_version": "Vincent",
         "accounts": "Elle", "find_creators": "Vincent+Elle", "handle_cleanup": "Vincent", "add_sources": "Elle", "review": "Elle",
         "remake": "Elle", "stories": "Elle", "carousels": "Elle", "phone_reads": "unsettled", "funnel": "Vincent", "sales": "Vincent",
         "money": "Vincent", "rules": "Vincent", "week_plan": "Vincent", "code": "bot", "money_alarm": "Vincent", "render_cap": "Vincent",
         "replace_account": "Vincent", "posting_pause": "Vincent", "stop_line": "Vincent"}
# O2: steps tied to a scope stage: (manual owner, auto owner)
STAGED = {"qualification": ("Vincent", "exception card only"), "stage_a": ("Vincent", "autopilot"), "look": ("Vincent", "exception card only"),
          "profile": ("Vincent", "exception card only"), "production": ("Vincent", "exception card only")}
# O4: the real titles on his / her screens today (renders /root/ap1129/OWNER1/before) -> the step (PATTERN-BASED table)
TITLES = [
    ("Fix with Claude: jobs still offered to the retired Grok Producer (1)", "code"),
    ("Fix with Claude: Gemini: 162 source Reels are ready but not sorted", "code"),
    ("The fix loop failed: the same kind of fault came back (a switch, cap or guard is not enforced on every path)", "code"),
    ("The pre-post checks part has needed 8 fixes in 30 days: rebuild it or keep patching?", "code"),
    ("Wake system kill switch is ON: no bot has been woken today", "code"),
    ("Top up WaveSpeed (1080p upscale) — $1 needed", "money_alarm"),
    ("Sign in Google Drive for backups and Reels", "money_alarm"),
    ("Reconnect Google (3 Gmail accounts + Calendar)", "money_alarm"),
    ("Log the HoleBots into the 6,000-credit Higgsfield account", "money_alarm"),
    ("Top up Gemini and turn on auto top-up", "money_alarm"),
    ("Higgsfield credits under the 150 floor: Reel renders stopped", "money_alarm"),
    ("Phone readings", "phone_reads"), ("Get the reads back with Elle", "phone_reads"), ("The Insights phone stopped reading", "phone_reads"),
    ("Get the Pixel reads back today", "phone_reads"),
    ("4 Reels need a remake", "remake"),
    ("No week plan this week", "week_plan"), ("Weekly review: plan next week + Accept", "week_plan"),
    ("Check NET + spend", "money"),
    ("Vivian · Open the studio: Face & body", "face_body"), ("Vivian: photos (full body, face close-up, body sheet) + hair words", "face_body"),
    ("Scarlett · Pick her wardrobe + hairstyle", "look_version"),
    ("Scarlett · Write her profile (0 of 7) · Elle puts it up", "profile_version"),
    ("Vivian: position, who she is for", "positioning"),
    ("Sourcing: replace 18 flagged + add 5 handles", "handle_cleanup"),
    ("Add creators on Sourcing + approve good source Reels", "find_creators"),
    ("URGENT: Get more sources / approve more Reels", "find_creators"),
    ("NC9 needs 13 more sources for Stage A: add creators who post this format", "find_creators"),
    ("Add 5 new handles on Sourcing", "find_creators"),
    ("New creator handles for C2: 1.6 weeks of sources left (need ~11)", "find_creators"),
    ("Creator suggestions for short clusters (2026-W48): add only the ones you want", "find_creators"),
    ("Source Reels", "add_sources"),
    ("Start qualification on Vivian first account once her setup is green", "qualification"),
    ("Approve next Stage A test: @scarlett.rose.i → NC9 bed_goodnight_pov", "stage_a"),
    ("Start Stage A on a new cluster", "stage_a"),
    ("Vivian: her accounts + her paid page linked", "accounts"),
    ("Set up account: IG19 scalett_2_rosie", "accounts"), ("Start 2 accounts today", "accounts"),
    ("Reels Review: tick or fix the next Reels", "review"),
    ("Send carousels to their clusters: 6 needed next week", "carousels"),
    ("Story Maker: send more inspiration handles (Story runway 7.0 days, target 14)", "stories"),
    # unknown = None = shown as before
    ("Decisions", None), ("Check-in", None), ("Open the War Room", None), ("Apify token", None), ("Wake up", None),
    ("Sources has not moved since the order", None), ("Accounts & logins with Rosie", None), ("Daily workflow", None),
    ("Get approved Reels posted: clear what holds autopost today", None),
    ("Test: Direct Everyday Address × Chosen-Viewer Invitation x Talking Head · Production (owner override)", None),
]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="owner1129-"))
        (self.tmp / "models.json").write_text(json.dumps({"models": {"M1": {"name": "Scarlett"}, "M2": {"name": "Vivian"}}}))
        self._state = AS.STATE
        AS.STATE = self.tmp

    def tearDown(self):
        AS.STATE = self._state
        shutil.rmtree(self.tmp, ignore_errors=True)

    def set_all(self, mode):
        AS._write({"v": 1, "models": {m: {s: {"mode": mode, "by": "Vincent", "at": "t"} for s in AS.STAGES} for m in ("M1", "M2")}, "log": []}, False)


class O1O2Owner(Base):
    def test_o1_human_steps_in_every_mode(self):
        for mode in ("auto", "manual"):
            self.set_all(mode)
            for step, who in HUMAN.items():
                self.assertEqual(AS.owner_of("M1", step), who, f"{step} with every stage {mode}")
                self.assertEqual(AS.owner_of(None, step), who)

    def test_o1_every_step_cites_a_rule(self):
        for step, row in AS.OWNER_STEPS.items():
            self.assertTrue(str(row[3]).strip(), step)

    def test_o2_staged_steps_follow_the_scope(self):
        self.set_all("auto")
        for step, (man, auto) in STAGED.items():
            self.assertEqual(AS.owner_of("M1", step), auto, step)
        self.set_all("manual")
        for step, (man, auto) in STAGED.items():
            self.assertEqual(AS.owner_of("M1", step), man, step)

    def test_o2_no_model_means_every_model(self):
        self.set_all("auto")
        AS.set_mode("M2", "stage_a", "manual", "Vincent")
        self.assertEqual(AS.owner_of("M1", "stage_a"), "autopilot")
        self.assertEqual(AS.owner_of(None, "stage_a"), "Vincent")   # one model still manual = still his

    def test_o3_unknown_step_and_unreadable_scope_show(self):
        self.assertIsNone(AS.owner_of("M1", "nonsense"))
        show = AS.checker()
        self.assertTrue(show("Vincent", "Open the War Room")["show"])
        (self.tmp / "autopilot_scope.json").write_text("{half")
        self.assertEqual(AS.owner_of("M1", "stage_a"), "Vincent")   # unreadable = manual = his = shown
        self.assertTrue(AS.checker()("Vincent", "Approve next Stage A test: @a -> NC9")["show"])


class O4Patterns(Base):
    def test_o4_titles_map_to_steps(self):
        bad = [(t, AS.step_of(t), want) for t, want in TITLES if AS.step_of(t) != want]
        self.assertEqual(bad, [])

    def test_o4_one_table(self):
        self.assertEqual(len({s for s, _ in AS.STEP_WORDS}), len(AS.STEP_WORDS))   # one row per step
        self.assertTrue({s for s, _ in AS.STEP_WORDS} <= set(AS.OWNER_STEPS))


class O5Flip(Base):
    def test_o5_flip_reruns_old_items_without_a_data_edit(self):
        import game_events as GE
        plan = self.tmp / "day_plans.json"
        plan.write_text(json.dumps({"steps": [{"id": "t-q", "title": "Start qualification on Vivian first account once her setup is green"},
                                              {"id": "t-p", "title": "Vivian: position, who she is for"}]}))
        h0 = hashlib.sha1(plan.read_bytes()).hexdigest()
        ids = lambda: [s["id"] for s in GE.owner_pass("Vincent", json.loads(plan.read_text())["steps"], [])]   # noqa: E731
        self.assertEqual(ids(), ["t-p"])                                     # defaults: qualification auto -> not his
        AS.set_mode("M1", "qualification", "manual", "Vincent")
        self.assertEqual(ids(), ["t-q", "t-p"])                              # flipped back to manual -> his again
        AS.set_mode("M1", "qualification", "auto", "Vincent", override="test")
        self.assertEqual(ids(), ["t-p"])
        self.assertEqual(hashlib.sha1(plan.read_bytes()).hexdigest(), h0)    # no data edit

    def test_o5_inbox_flip(self):
        import inbox as IB
        it = [{"key": "sa-x", "title": "Approve next Stage A test: @scarlett.rose.i → NC9 bed_goodnight_pov", "group": "decisions"},
              {"key": "pb", "title": "NC9 needs 13 more sources for Stage A: add creators who post this format", "group": "tasks"}]
        self.assertEqual([i["key"] for i in IB.owner_filter(it, "Vincent")], ["pb"])
        AS.set_mode("M1", "stage_a", "manual", "Vincent")
        self.assertEqual([i["key"] for i in IB.owner_filter(it, "Vincent")], ["sa-x", "pb"])


class O6Inbox(Base):
    def test_o6_code_cards_and_lifted_hold_leave_his_list(self):
        import inbox as IB
        lifted = {"on": "Oct 29", "active": False}
        it = [{"key": "a", "title": "Fix with Claude: bot wakes never sent (route or cap) (5)"},
              {"key": "b", "title": "Test: Direct Everyday Address × Chosen-Viewer Invitation x Talking Head · Production (owner override)", "hold": lifted},
              {"key": "c", "title": "Test: something · Production (owner override)", "hold": {"on": "Nov 2", "active": True}},
              {"key": "d", "title": "Top up WaveSpeed (1080p upscale) — $1 needed"},
              {"key": "e", "title": "Something nobody mapped"}]
        hid = []
        self.assertEqual([i["key"] for i in IB.owner_filter(it, "Vincent", hid)], ["c", "d", "e"])
        self.assertEqual(len(hid), 2)

    def test_o6_hold_text_from_the_real_record(self):
        import today_view as TV
        det = ("HELD BY VINCENT (2026-10-29 09:02 ICT): \"Wait until ...\". C2 Production on @scarlett.isz.rose stays held ... Only Vincent "
               "lifts this.\nLIFTED by COS 2026-10-29 17:05 ICT: condition met (Producer picks widget live)")
        self.assertEqual(TV.hold_of(det), {"on": "Oct 29", "active": False})

    def test_o6_elle_sees_no_money_positioning_or_week_plan(self):
        rows = [{"title": t} for t in ("Check NET + spend", "Vivian: position, who she is for", "No week plan this week",
                                        "Decide the creator feed's budget", "Add 5 new handles on Sourcing", "Reels Review: tick or fix the next Reels")]
        self.assertEqual([r["title"] for r in AS.keep("Elle", rows)], ["Add 5 new handles on Sourcing", "Reels Review: tick or fix the next Reels"])

    def test_o6_doctor_rows_on_decide(self):
        import decide_view as DV
        doc = [{"id": "x1", "owner": "Vincent", "label": "Reels Review waiting 2 days", "fix": "f", "level": 2},
               {"id": "x2", "owner": "Vincent", "label": "Sources has not moved since the order", "fix": "f", "level": 1}]
        got = [c["title"] for c in DV.cards("Vincent", [], doc)["cards"]]
        self.assertEqual(got, ["Sources has not moved since the order"])


class O7Hud(Base):
    def setUp(self):
        super().setUp()
        import hud_focus as HF
        self.HF = HF
        self.saved = (HF.MITS_HOOK, HF.WEEKS_HOOK, HF.TAGS_HOOK, HF.ENV_HOOK, HF.STORE)
        ds = date(2026, 11, 29).isoformat()
        slots_v = {"1": {"text": "Get the reads back with Elle: no test can be judged until the Pixel reads return", "why": "Removes the breach: x"},
                   "2": {"text": "Add creators on Sourcing + approve good source Reels (Sources is the tightest step)", "why": "Removes the tightest step"},
                   "3": {"text": "Source Reels: watch the top ones, send the good ones on", "why": "routine"}}
        slots_e = {"1": {"text": "Get the Pixel reads back today: phone online", "why": "Removes the breach: y"}}
        HF.MITS_HOOK = lambda: {ds: {"Vincent": {"slots": slots_v}, "Elle": {"slots": slots_e}}}
        HF.WEEKS_HOOK = lambda: {}
        HF.TAGS_HOOK = lambda: {}
        HF.ENV_HOOK = lambda: set()
        HF.STORE = self.tmp / "hud_focus.json"
        self.day = date(2026, 11, 29)

    def tearDown(self):
        HF = self.HF
        HF.MITS_HOOK, HF.WEEKS_HOOK, HF.TAGS_HOOK, HF.ENV_HOOK, HF.STORE = self.saved
        super().tearDown()

    def test_o7_phone_reads_one_line(self):
        st = [s for s in self.HF.steps("Vincent", self.day) if not s["id"].startswith("fnudge-")]
        reads = [s for s in st if AS.step_of(s["title"] + " " + s.get("how", "")) == "phone_reads"]
        self.assertEqual([s["id"] for s in reads], ["fblk-reads"])   # the blocker (its Nudge button rides on it); MIT 1 dup gone
        self.assertTrue(any(s["id"].startswith("fnudge-reads") for s in self.HF.steps("Vincent", self.day)))

    def test_o7_not_his_mit_left_out(self):
        mine = [m.get("text", "") for m in self.HF.build("Vincent", self.day)["mine"]]
        self.assertFalse(any(t.startswith("Source Reels") for t in mine))   # R-SOURCES-OWNER: Elle's
        self.assertTrue(any(t.startswith("Add creators") for t in mine))

    def test_o7_week_line_only_for_vincent(self):
        self.assertIn("fweek-none", [s["id"] for s in self.HF.steps("Vincent", self.day)])
        self.assertNotIn("fweek-none", [s["id"] for s in self.HF.steps("Elle", self.day)])
        self.assertIn("fblk-reads", [s["id"] for s in self.HF.steps("Elle", self.day)])


class O8Lists(Base):
    def test_o8_remake_card_is_elles(self):
        import today_view as TV
        sp = {"money": [{"title": "4 Reels need a remake"}, {"title": "Top up WaveSpeed (1080p upscale) — $1 needed"}], "tests": [], "pos": [], "rules": []}
        self.assertEqual([c["title"] for c in TV.owner_split("Vincent", sp)["money"]], ["Top up WaveSpeed (1080p upscale) — $1 needed"])

    def test_o8_heist_steps_the_autopilot_runs(self):
        import game_events as GE
        hs = [{"title": "Launch Vivian", "model": "M2", "steps": [{"text": "Vivian: position, who she is for", "owner": "Vincent"},
                                                                  {"text": "Start qualification on Vivian first account once her setup is green", "owner": "rosie"},
                                                                  {"text": "Vivian: her accounts + her paid page linked", "owner": "Elle"}]}]
        out = GE.drop_autopilot_steps(hs)
        self.assertEqual([s["text"][:12] for s in out[0]["steps"]], ["Vivian: posi", "Vivian: her "])
        self.assertEqual(out[0]["autopilot_steps"], 1)

    def test_o8_mit_picks_skip_other_owners(self):
        import daily_mits as DM
        saved = DM.candidates
        try:
            DM.candidates = lambda p, d: [{"text": "Source Reels: watch the top ones and send the good ones on", "why": "", "src": "x", "subjects": ["a"]},
                                          {"text": "Get the reads back with Elle: no test can be judged", "why": "", "src": "x", "subjects": ["reads"]},
                                          {"text": "Decide the creator feed's budget (Sources is the tightest step)", "why": "", "src": "x", "subjects": ["b"]}]
            got = [x["text"][:12] for x in DM.propose("Vincent", "2026-11-29")]
        finally:
            DM.candidates = saved
        self.assertEqual(got, ["Get the read", "Decide the c"])

    def test_o8_a_failing_check_hides_nothing(self):
        saved = AS.checker
        try:
            AS.checker = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
            rows = [{"title": "Fix with Claude: x"}, {"title": "Source Reels"}]
            self.assertEqual(AS.keep("Vincent", rows), rows)
        finally:
            AS.checker = saved


if __name__ == "__main__":
    unittest.main()
