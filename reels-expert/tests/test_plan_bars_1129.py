"""ap1129 PLANBARS (owner Nov 29 "Yes, draw them"): Vincent's battlefield draws the autopilot's planned next first test as a dashed
bar on the timeline he has, the "Approve next first test" cards the autopilot owns leave his list, and the running test's label no
longer runs under the Next box. Each rule fails on a stub that breaks it.
Run: .venv/bin/python -m unittest tests.test_plan_bars_1129
 P1 a lane's Next that is the cluster already running on it (a spent pick) is not drawn as a second Next box
 P2 the planned bar comes only where the model's first-test step is on autopilot (stage_a = auto); manual = nothing drawn
 P3 a person's real pick (a different cluster) keeps its Next box; no planned bar is added on top
 P4 no planned bar on a Production, failed or warm-up lane (nothing planned there in the records)
 P5 the bar says the one real blocker: "waits on this test" while a first test runs; with none running the autopilot opens one at
    its next hourly run ("starts within the hour", the Tests board's own words)
 C1 an "Approve next first test" card (key sa-<account>-<cluster>) leaves the list only when that account's model runs the first-test
    step on autopilot; every other card (Fix with Claude, the held card, a manual model's pick) stays, unchanged, same object
 J1 (board.html) the running test's bar ends before the Next box starts (the overlap on @scarlett.rose.i) and keeps at least 10% of
    the timeline for its name, whether the test started today, days ago or on an unknown day
 J2 (board.html) a planned bar is dashed (class pa8), carries the blocker, stays tappable to plan; exactly one legend mark, and only
    when a planned bar is on the timeline
 J3 (board.html) a payload without the new fields draws today's look: same words as the board before this change, no new marks
 J4 (board.html) the planned bar never has more words than the Next box it replaces
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "core"))
import today_view as TV  # noqa: E402

BOARD = ROOT / "dashboard" / "assets" / "hole" / "board.html"
OLD_BOARD = Path(os.environ.get("PLANBARS_OLD_BOARD", "/root/ap1129/PLANBARS/backup/board.html.orig"))
AUTO = {"M1": {"stage_a": "auto"}, "M2": {"stage_a": "auto"}}
MANUAL = {"M1": {"stage_a": "manual"}}


def row(handle="@scarlett.rose.i", state="stage_a", cluster="NC9", nxt="NC9", verdict=""):
    return {"handle": handle, "state": state,
            "test": {"id": "camp_0029", "cluster": cluster, "stage": "stage_a", "start": None, "verdict": verdict} if cluster else None,
            "next": {"cluster": nxt, "label": "x", "by": "Strategist", "date": None} if nxt else None, "reels": [], "steps": []}


def models(*rows, mid="M1"):
    return [{"model": mid, "name": "Scarlett", "rows": list(rows)}]


class PlanBars(unittest.TestCase):
    def test_p1_spent_pick_not_a_second_next(self):
        m = TV.plan_bars(models(row()), AUTO)
        self.assertIsNone(m[0]["rows"][0]["next"])
        m = TV.plan_bars(models(row()), MANUAL)   # the duplicate is a data fault whatever the mode
        self.assertIsNone(m[0]["rows"][0]["next"])

    def test_p2_only_on_autopilot(self):
        self.assertTrue(TV.plan_bars(models(row()), AUTO)[0]["rows"][0].get("planned"))
        self.assertIsNone(TV.plan_bars(models(row()), MANUAL)[0]["rows"][0].get("planned"))
        self.assertIsNone(TV.plan_bars(models(row()), None)[0]["rows"][0].get("planned"))   # modes unreadable = no guess

    def test_p3_person_pick_kept(self):
        r = TV.plan_bars(models(row(nxt="C7")), AUTO)[0]["rows"][0]
        self.assertEqual(r["next"]["cluster"], "C7")
        self.assertIsNone(r.get("planned"))

    def test_p4_not_on_other_lanes(self):
        for st, cl in (("production", "C2"), ("failed", None), ("qualifying", None), ("setup", None)):
            r = TV.plan_bars(models(row(handle="@x", state=st, cluster=cl, nxt=None)), AUTO)[0]["rows"][0]
            self.assertIsNone(r.get("planned"), st)

    def test_p5_blocker_words(self):
        p = TV.plan_bars(models(row()), AUTO)[0]["rows"][0]["planned"]
        self.assertEqual((p["label"], p["blocker"]), ("Next first test", "waits on this test"))
        p = TV.plan_bars(models(row(cluster=None, nxt=None)), AUTO)[0]["rows"][0]["planned"]
        self.assertEqual(p["blocker"], "starts within the hour")
        p = TV.plan_bars(models(row(verdict="FAIL", nxt=None)), AUTO)[0]["rows"][0]["planned"]   # a decided test is not running
        self.assertEqual(p["blocker"], "starts within the hour")


class Cards(unittest.TestCase):
    def test_c1_only_autopilot_owned_cards_leave(self):
        sa = {"key": "sa-ig_zernio_6ac0704905b4c2dc2d964e85-NC9", "title": "Approve next Stage A test: @scarlett.rose.i → NC9 x",
              "default": "Default by 2026-11-29"}
        sa2 = {"key": "sa-ig_99-C4", "title": "Approve next Stage A test: @other → C4 y"}
        fix = {"key": "prob:1", "title": "Fix with Claude: bot wakes never sent (route or cap) (1)", "problem": "p1"}
        held = {"key": "card:held", "title": "Test: Direct Everyday Address × ... · Production (your call)"}
        acct = {"ig_zernio_6ac0704905b4c2dc2d964e85": "M1", "ig_99": "M3"}
        out = TV.autopilot_cards([sa, fix, sa2, held], acct, {"M1": {"stage_a": "auto"}, "M3": {"stage_a": "manual"}})
        self.assertEqual([c["key"] for c in out], ["prob:1", "sa-ig_99-C4", "card:held"])
        self.assertIs(out[0], fix)
        self.assertEqual(sa["default"], "Default by 2026-11-29")   # the default logic is never touched
        self.assertEqual(len(TV.autopilot_cards([sa, fix], acct, None)), 2)   # modes unreadable = every card stays


JS = r"""
const fs = require('fs'), vm = require('vm')
function load(file){
  const html = fs.readFileSync(file, 'utf8')
  const js = html.slice(html.indexOf('<script>') + 8, html.indexOf('</script>', html.indexOf('<script>')))
  const el = () => ({ innerHTML: '', addEventListener() {}, classList: { toggle() {}, contains() { return false } }, setAttribute() {}, querySelectorAll() { return [] }, appendChild() {} })
  const document = { getElementById: () => el(), addEventListener() {}, querySelectorAll() { return [] }, querySelector() { return null }, documentElement: { scrollHeight: 0 }, createElement: el, title: '' }
  const win = { HF_BOARD_TEST: true, location: { search: '?part=today' }, addEventListener() {}, parent: { postMessage() {} }, document,
    MutationObserver: function () { this.observe = () => {} }, localStorage: { getItem() { return null }, setItem() {} }, sessionStorage: { getItem() { return null }, setItem() {} } }
  win.window = win
  const ctx = vm.createContext({ ...win, URLSearchParams, setInterval() {}, setTimeout() {}, clearTimeout() {}, console, JSON, Math, Number, String, Array, Object, Date })
  vm.runInContext(js, ctx)
  return ctx.window
}
const steps = [{name: 'Sources', state: 'done'}, {name: 'Make', state: 'done'}, {name: 'Post', state: 'now'}, {name: 'Read', state: 'todo'}, {name: 'Verdict', state: 'todo'}]
function pay(planned, start){
  const r0 = {handle: '@scarlett.rose.i', state: 'stage_a', test: {id: 'camp_0029', cluster: 'NC9', stage: 'stage_a', start: start || null}, steps, reels: [], plan: true,
              next: planned ? null : {cluster: 'NC9', label: 'Bed goodnight POV'}}
  if (planned) r0.planned = {label: 'Next first test', blocker: 'waits on this test'}
  const r1 = {handle: '@scarlett.isz.rose', state: 'production', test: {id: 'camp_0011', cluster: 'C2', stage: 'stage_a', start: null}, steps, reels: [], plan: false, next: null}
  return {person: 'Vincent', names: {NC9: 'Bed goodnight POV', C2: 'Familiar stranger'}, strip: [],
          steps: [{key: 'tests', title: 'Test decisions', why: '', pr: '', red: false, battle: {models: [{model: 'M1', name: 'Scarlett', rows: [r0, r1]}], reserves: [], stats: [], calls: [], drafts: []}}]}
}
function rows(h){ return h.split('<div class="ln8').slice(1) }
function boxes(r){ const o = []; const re = /<div class="t8([^"]*)"[^>]*style="left:([\d.]+)%;width:([\d.]+)%"/g; let m; while ((m = re.exec(r))) o.push({cls: m[1], left: +m[2], w: +m[3]}); return o }
function text(h){ return h.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() }
const W = load(process.argv[1]), out = {}   // node -e: argv[1] is the first file
const legacy = W.hfBoardToday(pay(false)), planned = W.hfBoardToday(pay(true))
const iso = d => new Date(Date.now() - d * 864e5).toISOString().slice(0, 10)
out.j1 = true; out.j1_got = []
for (const st of [null, iso(0), iso(3), iso(30)]) for (const p of [false, true]) {   // unknown start, started today (the live case), 3 and 30 days ago
  const b = boxes(rows(W.hfBoardToday(pay(p, st)))[0])
  const ok = b.length === 2 && b[0].left + b[0].w <= b[1].left + 0.001 && b[0].w >= 10   // no overlap, and the running bar keeps room for its name
  if (!ok) { out.j1 = false; out.j1_got.push({start: st, planned: p, boxes: b}) }
}
const pr = rows(planned)[0]
out.j2 = / pa8/.test(pr) && pr.includes('waits on this test') && pr.includes('data-plan="@scarlett.rose.i"') &&
  (planned.match(/class="lg8"/g) || []).length === 1 && !legacy.includes('class="lg8"') && !/ pa8/.test(legacy)
out.legacy_text = text(legacy)
out.j4 = [text(rows(legacy)[0]).split(' ').length, text(pr).split(' ').length + 2]
if (process.argv[2] && fs.existsSync(process.argv[2])) out.old_text = text(load(process.argv[2]).hfBoardToday(pay(false)))
console.log(JSON.stringify(out))
"""


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "-e", JS, str(BOARD), str(OLD_BOARD)], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr[-1500:])
        cls.o = json.loads(r.stdout.strip().splitlines()[-1])

    def test_j1_running_bar_stops_before_next_box(self):
        self.assertTrue(self.o["j1"], self.o["j1_got"])

    def test_j2_planned_bar_dashed_one_legend(self):
        self.assertTrue(self.o["j2"])

    def test_j3_old_payload_same_words(self):
        if "old_text" not in self.o:
            self.skipTest("no copy of the board before this change")
        self.assertEqual(self.o["legacy_text"], self.o["old_text"])

    def test_j4_no_more_words(self):
        old, new = self.o["j4"]   # new counts the two legend words too
        self.assertLessEqual(new, old)


if __name__ == "__main__":
    unittest.main()
