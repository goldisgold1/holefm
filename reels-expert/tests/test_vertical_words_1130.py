"""BIRTHGATE phase B (Vincent Nov 30: "rename it to vertical and redefine it and bring desire to real use"; R-VERTICAL, R-DESIRE-LABEL).
Rules proved here (behaviour, temp data; live files only read):
 W1 plain(): the word a person reads is "vertical"; cluster_id, cluster=C2, CLUSTER_CONFIRM, ids and test-stage codes stay exactly
 W2 the HUD renderer's JavaScript gives the same words as plain() (client_rules)
 W3 a vertical's name reads "format · desire · the bit", with no code in it
 W4 the workshop's main desire is a suggestion: an empty pick never blocks the craft step (and a picked one still shows as picked)
 W5 the daily log notes each Reel's vertical, its desire and the bank version (label only); without the desire source, rows are unchanged
 W7 the store register places state/verticals.json (its test goes red on an unregistered file)
 W6 the Board, Bird's-eye, HUD and COO pages carry no readable "cluster" word (contract tokens allowed)
Usage: python -m unittest tests.test_vertical_words_1130"""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import plain_names as PN  # noqa: E402

WORD = re.compile(r"(?<![A-Za-z0-9_./#$\-{(\[])[Cc]lusters?(?![A-Za-z0-9_\-}()\]=])")
SCREENS = ["dashboard/assets/hole/board.html", "dashboard/assets/hole/birdseye.html", "dashboard/assets/hole/hf-map.js",
           "dashboard/assets/hole/hf-coo-board.js", "dashboard/assets/hole/hf-coo.js", "dashboard/assets/hole/hf-birdseye.js",
           "dashboard/assets/hole/hf-workshop.js"]
LIT = re.compile(r"""(['"`])((?:\\.|(?!\1).)*)\1""")
CODEY = re.compile(r"^\s*([/#.\[?&]|data-|api/|https?:)|/api/|\?[a-z_]+=|querySelector|^[a-z_]+$")


def readable(path: Path) -> list:
    """The readable occurrences the wording pass targets: HTML text, readable attributes, prose string literals (comments skipped)."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith(("//", "/*", "*", "<!--")):
            continue
        for q, body in LIT.findall(s):
            b = re.sub(r"\$\{(?:[^{}]|\{[^{}]*\})*\}", "", body) if q == "`" else body
            # an HTML attribute value inside a string is code (data-pop="cluster|C2"), unless it is a readable one (title, alt, ...)
            b = re.sub(r"""\b(?!(?:title|placeholder|aria-label|alt)\b)[\w-]+\s*=\s*(\\?["'])(?:(?!\1).)*?(?:\1|$)""", "", b)
            if not CODEY.search(b) and (" " in b.strip() or re.fullmatch(r"[A-Z][a-z]+s?", b.strip())):
                out += [s[:120]] * len(WORD.findall(b))
        if path.suffix == ".html":
            for t in re.findall(r">([^<>]+)<", s):
                out += [s[:120]] * len(WORD.findall(t))
    return out


class Words(unittest.TestCase):
    def test_w1_plain_words(self):
        self.assertEqual(PN.plain("Production clusters · weeks left", {}), "Production verticals · weeks left")
        self.assertEqual(PN.plain("Next Stage A Cluster", {}), "Next first test Vertical")
        self.assertEqual(PN.plain("this cluster is ready, a cluster family", {}), "this vertical is ready, a vertical")
        for keep in ("cluster=C2 ok", "CLUSTER_CONFIRM C2", "cluster_id", "C1 C2 stage"):
            self.assertEqual(PN.plain(keep, {}), keep)

    def test_w2_js_parity(self):
        rules = PN.client_rules({})
        samples = ["Production clusters", "a cluster family", "cluster=C5 stays", "Cluster bank"]
        js = ("const r=" + json.dumps(rules["subs"]) + ";const s=" + json.dumps(samples) +
              ";console.log(JSON.stringify(s.map(t=>r.reduce((a,[p,b])=>a.replace(new RegExp(p,'g'),b),t))))")
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out, [PN._subs(t, {}) for t in samples])

    def test_w3_names(self):
        import verticals as VT
        self.assertEqual(VT.display_name("C5"), "Talking to camera · She flirts directly with the viewer · Direct address")   # labeller-1202: plain names
        self.assertEqual(VT.display_name("C2"), "Skit (POV or couple) · Chosen · Near-stranger in her space")   # labeller-1202: the format spelled out
        nm = PN.names_for("Vincent")   # round 2: the desire word is Vincent's view only (test_elle_words_1130)
        self.assertEqual(nm.get("C5"), VT.display_name("C5"))
        self.assertNotRegex(nm.get("C5"), r"\b(N?C|CC)\d+\b")


class Workshop(unittest.TestCase):
    def test_w4_suggestion(self):
        import market_workshop as MW
        import pmf_ladder as PL
        d = MW.done(MW.card({"workshop": {}}))
        self.assertTrue(d["market"])
        self.assertFalse(d["market_picked"])
        d2 = MW.done(MW.card({"workshop": {"desire": {"key": "k", "label": "L"}}}))
        self.assertTrue(d2["market_picked"])
        w = PL._workshop_done({"workshop": {}})
        self.assertTrue(w["market"])


class DailyLog(unittest.TestCase):
    def _src(self, **extra):
        post = {"profile_id": "acc1", "status": "published", "published_at": "2026-11-28T05:00:00Z", "ec_id": "NC8-STA-20261128-EC1",
                "rv_id": "RV1", "post_url": "https://www.instagram.com/reel/ABCDEFGHIJK/"}
        return {"accounts": ["acc1"], "posts": [post], "reads": {}, **extra}

    def test_w5_desire_stamp(self):
        import daily_log as DL
        rows = DL.build_day("2026-11-28", self._src(desires={"C5": "singled_out_a_personal_invitation_to_him"}, desire_version=1,
                                                    resolve=lambda c: {"NC8": "C5"}.get(c, c)))
        r = rows[0]["reels"][0]
        self.assertEqual((r["cluster"], r["vertical"], r["desire"], r["desire_v"]), ("NC8", "C5", "singled_out_a_personal_invitation_to_him", 1))
        old = DL.build_day("2026-11-28", self._src())[0]["reels"][0]
        self.assertNotIn("desire", old)
        self.assertNotIn("vertical", old)


class Register(unittest.TestCase):
    def test_w7_verticals_file_registered(self):
        import store_register as SR
        hit = [d for d in SR.DOMAINS if any(__import__("re").fullmatch(r, "verticals") for r in d[2])]
        self.assertEqual([d[0] for d in hit][:1], ["Sources & clusters"])


class Screens(unittest.TestCase):
    def test_w6_no_cluster_word_on_screens(self):
        left = {s: readable(REPO / s) for s in SCREENS if (REPO / s).exists()}
        left = {k: v for k, v in left.items() if v}
        self.assertEqual(left, {}, json.dumps({k: v[:3] for k, v in left.items()}, ensure_ascii=False)[:1500])


if __name__ == "__main__":
    unittest.main()
