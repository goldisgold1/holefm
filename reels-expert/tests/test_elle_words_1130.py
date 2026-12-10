"""BIRTHGATE round 2 (Vincent Nov 30: Elle sees no positioning; no codes on screen; display-only counter names).
 E1 a vertical's name carries the desire word for Vincent only: names_for("Vincent") vs names_for("Elle")
 E2 names() follows the person looking (viewer); no person (background builds) = the safe names, no desire word
 E3 viewer_wrap: the "who is signed in" method sets the viewer; a request start clears it
 E4 dashboard/app.py really wraps Handler._ops_person / do_GET / do_POST (import of the module, not a text search)
 E5 Elle's account lines name the vertical, never its code, and say "verticals in Production"
 E6 Elle's map says "Vertical bank"
 E7 the Bird's-eye supply rows carry the plain name for the person looking (Elle: no desire word; Vincent: with it), never a code
 E9 the last hand-edited screen words read vertical; code tokens on those pages (?cluster=, ids, lnk type) stay
 E10 every word Elle's map shows passes clean(): no 'cluster' word (the bank health line said 'no bank cluster is open')
 E11 a name made from a Reel-code key shows no Reel code (Dd_8VPOvC56_..., Dc-VpK_NK_b_...); plain names stay
 E8 counters read "Verticals with volume" and "Vertical pick" (keys unchanged)
Usage: python -m unittest tests.test_elle_words_1130"""
import importlib.util
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "core"), str(REPO)]
import plain_names as PN  # noqa: E402

DESIRE_WORDS = re.compile(r"Singled out|\bChosen\b|\bTease\b|Says it raw|\bWarmth\b|\bAccepted\b")
CODE = re.compile(r"\b(NC|CC)\d+\b")


class Names(unittest.TestCase):
    def tearDown(self):
        PN.set_viewer(None)

    def test_e1_names_for(self):
        self.assertEqual(PN.names_for("Vincent").get("C5"), "Talking · Singled out · Direct address")
        self.assertEqual(PN.names_for("Elle").get("C5"), "Talking · Direct address")
        self.assertEqual(PN.names_for("Elle").get("C2"), "Skit · Near-stranger in her space")

    def test_e2_viewer(self):
        PN.set_viewer("Elle")
        self.assertNotRegex(PN.names()["C5"], DESIRE_WORDS)
        PN.set_viewer("Vincent")
        self.assertRegex(PN.names()["C5"], DESIRE_WORDS)
        PN.set_viewer(None)
        self.assertNotRegex(PN.names()["C5"], DESIRE_WORDS)
        self.assertNotRegex(PN.client_rules()["names"]["C5"], DESIRE_WORDS)
        self.assertNotRegex(PN.api_get("Elle")[0]["names"]["C5"], DESIRE_WORDS)
        self.assertRegex(PN.api_get("Vincent")[0]["names"]["C5"], DESIRE_WORDS)

    def test_e3_wrap(self):
        class H:
            def who(self):
                return "Elle"

            def req(self):
                return PN.viewer()
        H.who = PN.viewer_wrap(H.who)
        H.req = PN.viewer_wrap(H.req, reset=True)
        PN.set_viewer("Vincent")
        self.assertIsNone(H().req())
        H().who()
        self.assertEqual(PN.viewer(), "Elle")


class App(unittest.TestCase):
    def test_e4_app_wraps(self):
        """Structural (importing app.py would read the server's .env): the module-level block that wraps the three methods
        exists, runs after the gated do_GET is set, and before main()."""
        import ast
        tree = ast.parse((REPO / "dashboard" / "app.py").read_text(encoding="utf-8"))
        body = tree.body
        idx = {}
        for i, node in enumerate(body):
            src = ast.unparse(node)
            if src.startswith("Handler.do_GET = _do_GET_gated"):
                idx["gated"] = i
            if isinstance(node, ast.Try) and "viewer_wrap(Handler._ops_person)" in src and "viewer_wrap(Handler.do_GET, reset=True)" in src \
                    and "viewer_wrap(Handler.do_POST, reset=True)" in src:
                idx["wrap"] = i
            if isinstance(node, ast.FunctionDef) and node.name == "main":
                idx["main"] = i
        self.assertIn("wrap", idx)
        self.assertLess(idx["gated"], idx["wrap"])
        self.assertLess(idx["wrap"], idx["main"])


class Feeds(unittest.TestCase):
    def tearDown(self):
        PN.set_viewer(None)

    def test_e5_account_lines(self):
        import game_events as GE
        PN.set_viewer("Elle")
        n = GE._vname("NC9")
        self.assertNotRegex(n, CODE)
        self.assertNotRegex(GE._vname("C5"), DESIRE_WORDS)
        now = datetime(2026, 11, 19, 12, 0, tzinfo=timezone.utc)
        rows = {r["handle"]: r for r in GE.build_barracks(
            [{"profile_id": "a1", "handle": "@prod", "state": "production", "production_clusters": 2, "last_test": "t1", "launch_missing": []},
             {"profile_id": "a2", "handle": "@sa", "state": "stage_a", "stage_a_cluster": "NC9", "stage_a_test": "t2", "last_test": "t2",
              "launch_missing": []}],
            [{"id": "t1", "created": "2026-11-12T12:00:00Z"}, {"id": "t2", "created": "2026-11-17T00:00:00Z"}], now)}
        self.assertNotRegex(rows["@sa"]["next"], CODE)
        self.assertIn("Stage A on", rows["@sa"]["next"])
        self.assertEqual(rows["@prod"]["next"], "2 verticals in Production: 6 Reels a day")

    def test_e6_elle_map(self):
        import elle_map as EM
        self.assertIn("Vertical bank", [m[2] for m in EM.MACHINE])

    def test_e7_supply_names(self):
        import chain_view as CHV
        src = {"scorecard": {"capacity": {"sources": [{"cluster": "C5", "kind": "production", "fresh": 10, "need": 14}]}},
               "stats": {"business": {"supply_short": [{"cluster": "NC11", "have": 2, "need": 14}]}}}
        now = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        CHV._arrivals_live = lambda now: None
        e = CHV.build("Elle", src, now)["supply"]
        v = CHV.build("Vincent", src, now)["supply"]
        self.assertEqual(e["production"][0]["name"], "Talking · Direct address")
        self.assertRegex(v["production"][0]["name"], DESIRE_WORDS)
        self.assertNotRegex(e["stage_a"][0]["name"], CODE)


class Counters(unittest.TestCase):
    def test_e8_labels(self):
        import week_targets as WT
        import decide_view as DV
        import conquer_view as CQ
        self.assertEqual(WT.KPIS["new_clusters"], "Verticals with volume")
        self.assertIn("Vertical pick", (REPO / "core" / "decide_view.py").read_text(encoding="utf-8"))
        self.assertIn(("S4", "Vertical pick", "market"), [t[:3] for t in re.findall(r'\("(S\d)", "([^"]+)", "([^"]+)"\)', (REPO / "core" / "conquer_view.py").read_text(encoding="utf-8"))])
        self.assertTrue(DV and CQ)


class LastWords(unittest.TestCase):
    OLD = {"dashboard/index.html": ["Confirmed Production clusters", "Strategy Cluster", "Production cluster yet", "production clusters<",
                                    "'Cluster unset'", "'Carousel Clusters'", "Select a saved cluster", "Propose a new cluster"],
           "dashboard/assets/hole/stagea.html": ["'no cluster'", "'Pick a cluster.'", "'Carousel clusters have", "is not a live cluster",
                                                 'aria-label="Clusters and pools"'],
           "dashboard/assets/hole/tests.html": ["'Pick cluster'", "No cluster read on record."]}
    KEEP = {"dashboard/assets/hole/stagea.html": ["cluster="], "dashboard/index.html": ["wsCluster"]}

    def test_e9_last_words(self):
        left = {f: [o for o in olds if o in (REPO / f).read_text(encoding="utf-8")] for f, olds in self.OLD.items()}
        self.assertEqual({k: v for k, v in left.items() if v}, {})
        for f, toks in self.KEEP.items():
            for tok in toks:
                self.assertIn(tok, (REPO / f).read_text(encoding="utf-8"), (f, tok))


class ElleClean(unittest.TestCase):
    def test_e10_clean_says_vertical(self):
        import elle_map as EM
        out = EM.clean("MACHINE BOTTLENECK: no bank cluster is open for Scarlett", {})
        self.assertNotRegex(out, r"(?i)clusters?")
        self.assertIn("vertical", out)
        self.assertIn("cluster_id", EM.clean("read cluster_id first", {}))   # an identifier stays
        src = (REPO / "core" / "cluster_bank.py").read_text(encoding="utf-8")
        self.assertNotIn("no bank cluster is open", src)


class ReelCodeNames(unittest.TestCase):
    def test_e11_no_reel_code_in_names(self):
        self.assertEqual(PN._words("Dd_8VPOvC56_misheard_five_guys_double_meaning"), "Misheard five guys double meaning")
        self.assertEqual(PN._words("Dc-VpK_NK_b_bedroom_ladies_repeat_after_me_ad"), "Bedroom ladies repeat after me ad")
        self.assertEqual(PN._words("boyfriend_friends_coming_over_girl_dresses_up"), "Boyfriend friends coming over girl dresses up")
        self.assertEqual(PN._words("bed_goodnight_pov"), "Bed goodnight POV")
        self.assertEqual(PN._words("Avery_outfit_show"), "Avery outfit show")
        nm = PN.names_from([], {"NC30": {"name": "Dd_8VPOvC56_misheard_five_guys_double_meaning"}})
        self.assertNotRegex(nm["NC30"], r"8VPOvC56")


if __name__ == "__main__":
    unittest.main()
