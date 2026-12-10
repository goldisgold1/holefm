"""poscards-1122 Task 11: static checks on the positioning-cards UI + the route dispatch in dashboard/app.py.

Pure: reads source files only (no server, no live store). Run: sudo -u admin python3 tests/test_poscards_ui_1122.py"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOLE = ROOT / "dashboard" / "assets" / "hole"
PC_JS = HOLE / "hf-poscards.js"
PC_CSS = HOLE / "hf-poscards.css"
SUPPLY = HOLE / "hf-supply.js"
MAP = HOLE / "hf-map.js"
APP = ROOT / "dashboard" / "app.py"
INDEX = ROOT / "dashboard" / "index.html"

ROUTES = ("/api/market/v1/poscards", "/api/market/v1/poscard", "/api/market/v1/drill", "/api/market/v1/codebook",
          "/api/market/v1/digest")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def _method(src: str, name: str) -> str:
    """The body of one Handler method (from 'def name(self' to the next '    def ')."""
    i = src.index(f"    def {name}(self")
    j = src.find("\n    def ", i + 10)
    return src[i:j if j > 0 else len(src)]


class PosCardsJS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read(PC_JS)

    def test_files_exist(self):
        self.assertTrue(PC_JS.is_file())
        self.assertTrue(PC_CSS.is_file())

    def test_fetches_every_route(self):
        for r in ROUTES:
            self.assertIn(r, self.js, r)

    def test_undo_is_a_post_to_the_undo_route(self):
        self.assertRegex(self.js, r"/api/market/v1/digest/undo")
        m = re.search(r"fetch\('/api/market/v1/digest/undo',\s*\{[^}]*method:\s*'POST'", self.js)
        self.assertIsNotNone(m, "Undo must POST /api/market/v1/digest/undo")

    def test_no_banned_dimension_words(self):
        for w in ("ethnicity", "Ethnicity", "age_look", "nationality"):
            self.assertNotIn(w, self.js, w)
        self.assertIsNone(re.search(r"\brace\b", self.js), "the word 'race' must not appear")

    def test_every_img_has_alt(self):
        imgs = re.findall(r"<img\b[^>]*>", self.js)
        self.assertTrue(imgs, "the UI shows stored frames")
        for tag in imgs:
            self.assertIn("alt=", tag, tag)

    def test_public_api(self):
        self.assertIn("window.hfPosCards", self.js)
        for fn in ("mount", "openCard", "openCluster"):
            self.assertRegex(self.js, rf"\b{fn}\b")

    def test_lane_filter_handles_missing_carousel_rows(self):
        self.assertIn("carousel", self.js)
        self.assertIn("reel", self.js)
        self.assertIn("lane", self.js)

    def test_phone_layout_one_column(self):
        css = _read(PC_CSS)
        self.assertIn("max-width:860px", css.replace(" ", ""))
        self.assertNotIn("ethnicity", css)

    def test_no_section_tags(self):   # index.html hides <section> inside pages (dashboard-section-hidden)
        self.assertNotIn("<section", self.js)


class OldKeywordMapGone(unittest.TestCase):
    def test_supply_has_no_keyword_grid_or_ethnicity(self):
        s = _read(SUPPLY)
        self.assertNotIn("'ethnicity'", s)
        self.assertNotIn("ethnicity", s)
        self.assertNotIn("gridHTML(", s)
        self.assertNotIn("galleryHTML(", s)
        self.assertIn("hfPosCards", s)

    def test_map_reads_poscards_and_asks_no_ethnicity(self):
        s = _read(MAP)
        self.assertIn("/api/market/v1/poscards", s)
        self.assertNotIn("ethnicity", s)
        self.assertNotIn("S.grid", s)

    def test_index_loads_the_script_and_css_with_versions(self):
        s = _read(INDEX)
        self.assertRegex(s, r'<script src="/assets/hole/hf-poscards\.js\?v=[^"]+"')
        self.assertRegex(s, r'/assets/hole/hf-supply\.js\?v=poscards')
        self.assertRegex(s, r'/assets/hole/hf-map\.js\?v=poscards')


class RouteDispatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = _read(APP)
        cls.get = _method(cls.src, "do_GET")
        cls.post = _method(cls.src, "do_POST")

    def _after_auth(self, body: str, needle: str):
        auth = body.index("return self._unauth()")
        at = body.index(needle)
        self.assertGreater(at, auth, f"{needle} must sit after the sign-in check")

    def test_get_routes_dispatch_once_each_after_auth(self):
        for r in ("/api/market/v1/poscards", "/api/market/v1/poscard", "/api/market/v1/drill", "/api/market/v1/codebook"):
            self.assertEqual(self.get.count(f'"{r}"'), 1, r)
            self._after_auth(self.get, f'"{r}"')
        self.assertIn("api_get(u.path, q)", self.get)
        self.assertEqual(self.get.count('"/api/market/v1/digest"'), 1)
        self._after_auth(self.get, '"/api/market/v1/digest"')
        self.assertIn("api_digest(", self.get)

    def test_undo_is_post_only_signed_in_person(self):
        self.assertEqual(self.post.count('"/api/market/v1/digest/undo"'), 1)
        self._after_auth(self.post, '"/api/market/v1/digest/undo"')
        blk = self.post[self.post.index('"/api/market/v1/digest/undo"'):][:900]
        self.assertIn("api_undo(self._ops_person()", blk)
        self.assertIn("PermissionError", blk)
        self.assertIn("403", blk)
        self.assertNotIn('"/api/market/v1/digest/undo"', self.get)

    def test_story_inputs_route_get_and_post_after_auth(self):   # R-STORY-SOURCING: core/story_inspo.api decides Vincent / Elle (403)
        for body, method in ((self.get, '"GET"'), (self.post, '"POST"')):
            self.assertEqual(body.count('"/api/story-inputs/v1"'), 1)
            self._after_auth(body, '"/api/story-inputs/v1"')
            blk = body[body.index('"/api/story-inputs/v1"'):][:500]
            self.assertIn(f"SI.api({method}, self._ops_person()", blk)

    def test_review_lists_warm_step_kept(self):   # the lead's unreleased edit (listcache-1122) stays
        self.assertIn('("review lists", lambda: [__import__("review_queue").list_payload(p) for p in ("Vincent", "Elle")])', self.src)


class ApiGetBehaviour(unittest.TestCase):
    """market_poscards.api_get with a built file passed in (pure): the shapes the UI reads."""
    def setUp(self):
        import sys
        sys.path.insert(0, str(ROOT / "core"))
        import market_poscards as MPC
        self.MPC = MPC
        self.f = {"desires": {}, "not_counted": [{"handle": "@a", "why": ["not re-read yet"]}], "pending": [], "totals": {"cards": 1},
                  "cards": {"a": {"handle": "@a", "v": 1}}, "codebook": {"dims": {}},
                  "drill": {"cells": {"d|p|l": [{"cluster": "C5"}]}, "clusters": {"C5": {"cluster": "C5", "reels": []}}}}

    def test_map_strips_heavy_parts(self):
        d, c = self.MPC.api_get("/api/market/v1/poscards", {}, self.f)
        self.assertEqual(c, 200)
        self.assertNotIn("drill", d)
        self.assertNotIn("cards", d)

    def test_card_cluster_cell_codebook(self):
        self.assertEqual(self.MPC.api_get("/api/market/v1/poscard", {"handle": ["@a"]}, self.f)[1], 200)
        self.assertEqual(self.MPC.api_get("/api/market/v1/poscard", {"handle": ["zz"]}, self.f)[1], 404)
        self.assertEqual(self.MPC.api_get("/api/market/v1/drill", {"cluster": ["c5"]}, self.f)[1], 200)
        d, c = self.MPC.api_get("/api/market/v1/drill", {"desire": ["d"], "persona": ["p"], "look": ["l"]}, self.f)
        self.assertEqual((c, d["rows"][0]["cluster"]), (200, "C5"))
        self.assertEqual(self.MPC.api_get("/api/market/v1/codebook", {}, self.f)[1], 200)

    def test_not_built_yet_is_503(self):
        self.assertEqual(self.MPC.api_get("/api/market/v1/poscards", {}, {})[1], 503)


if __name__ == "__main__":
    unittest.main()
