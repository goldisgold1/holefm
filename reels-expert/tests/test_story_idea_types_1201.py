"""fix1201 batchB 6 (Vincent Dec 1 2026): Story ideas sorted by type, once, with the existing label reader path.
 T1  todo: typed ideas never again; a failed read waits 6 h and stops after 3 tries (an outage uses no try); unsent ideas first
 T2  clean: an answer outside selfie / cta_selfie / scenery_daily / highlight / unsure = unsure (closed list)
 T3  tick: reads up to the run's max, writes type + type_read on the idea, books spend + count in its own ledger; a second tick
     reads nothing more (once)
 T4  the shared daily caps (Reel + carousel labels + these reads) reached = no call
 T5  the provider out: the Reel labels' fresh outage, or this reader's own outage under an hour old = no call; an outage during
     a run stops it, uses no try and is remembered
 T6  switched off (switches.story_idea_types false) = nothing; T7 dry = no call, no write
 T8  agreement: the type vs the purpose a person sent the idea as, with counts
 T9  a video is read from its cover frame; an idea with no picture on the server = an error with one try used
 T10 the prompt carries the rulebook and the scraper's facts; the schema's type enum is the closed list
Pure: temp folders, a stub reader, a stub library; nothing live is read or written, no network.
Usage: python -m unittest tests.test_story_idea_types_1201"""
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="sit-"))
os.environ["SIT_STATE_DIR"] = str(TMP / "state")
REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "core"))
import story_idea_types as SIT  # noqa: E402
import upstream_switches as US  # noqa: E402

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
SET = {"label_model": "flash-lite-test", "label_price_in_per_m": 0.25, "label_price_out_per_m": 1.5,
       "label_spend_cap_usd_day": 2.0, "label_max_per_day": 600}


def _png(p: Path):
    from PIL import Image
    p.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1080, 1920), (200, 180, 160)).save(p, "JPEG")


class Lib:
    """A stub story_inspo: the store is a temp JSON, the library a temp folder."""
    def __init__(self, root: Path, items: dict, handles=None):
        self.LIB = root / "lib"
        self.path = root / "story_inspo.json"
        self.path.write_text(json.dumps({"items": items, "handles": handles or {"ann": {"handle": "ann", "active": True}}}))

    def _read(self):
        return json.loads(self.path.read_text())

    @contextmanager
    def _locked(self):
        d = self._read()
        yield d
        self.path.write_text(json.dumps(d))


def item(iid, **kw):
    return {"id": iid, "handle": "ann", "media_type": "image", "file": f"ann/{iid}.jpg", "cover": None, "taken_at": "2026-11-20T00:00:00+00:00",
            "detected": {}, "highlights": [], "labels": {}, **kw}


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="sit-case-", dir=TMP))
        SIT.STATE = self.root / "state"
        SIT.STORE, SIT.LOCK, SIT.RUN_LOCK = SIT.STATE / "story_idea_types.json", SIT.STATE / ".l", SIT.STATE / ".rl"
        self.calls = []
        self.answer = {"evidence": "her face fills the frame", "her_face": "clear", "call_to_action": "none", "type": "selfie"}
        SIT.GEMINI_HOOK = lambda text, imgs: (self.calls.append((text, len(imgs))) or json.dumps(self.answer),
                                              {"promptTokenCount": 1000, "candidatesTokenCount": 50})
        SIT.SETTINGS_HOOK = lambda: dict(SET)
        SIT.REEL_STATE_HOOK = lambda: {"spend": {}, "count": {}, "runs": []}
        self._shared = SIT._shared_spend
        SIT._shared_spend = lambda now: (0.0, 0)
        self._sw = US.switches
        US.switches = lambda *a, **k: {}

    def tearDown(self):
        SIT.GEMINI_HOOK = SIT.SETTINGS_HOOK = SIT.REEL_STATE_HOOK = SIT.INSPO_HOOK = None
        SIT._shared_spend = self._shared
        US.switches = self._sw

    def lib(self, items, **kw):
        L = Lib(self.root, {i["id"]: i for i in items}, **kw)
        for i in items:
            for rel in (i.get("file"), i.get("cover")):
                if rel and not i.get("_nofile"):
                    _png(L.LIB / rel)
        SIT.INSPO_HOOK = L
        return L

    def tick(self, **kw):
        return SIT.tick(now=NOW, log=lambda *a: None, **kw)


class T(Base):
    def test_t1_todo(self):
        old = (NOW - timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
        new = (NOW - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        items = {
            "a": item("a", type="selfie"),
            "b": item("b", type_read={"error": "RuntimeError: x", "tries": 1, "at": new}),
            "c": item("c", type_read={"error": "RuntimeError: x", "tries": 3, "at": old}),
            "d": item("d", type_read={"error": "RuntimeError: Gemini 429: quota", "tries": 3, "at": old}),
            "e": item("e", sent={"purpose": "selfie"}, taken_at="2026-11-30T00:00:00+00:00"),
            "f": item("f", taken_at="2026-11-01T00:00:00+00:00"),
            "g": item("g", taken_at="2026-11-25T00:00:00+00:00"),
        }
        got = [i["id"] for i in SIT.todo(items, {"ann": {"active": True}}, NOW)]
        self.assertEqual(got, ["g", "d", "f", "e"])   # newest first, the idea already sent last; b waits, c is out of tries

    def test_t2_clean_closed_list(self):
        self.assertEqual(SIT.clean({"type": "meme"})["type"], "unsure")
        self.assertEqual(SIT.clean(json.dumps({"type": "cta_selfie", "evidence": "x"}))["type"], "cta_selfie")

    def test_t3_tick_once(self):
        L = self.lib([item("a"), item("b"), item("c")])
        out = self.tick(max_n=2)
        self.assertEqual(len(out["typed"]), 2, out)
        st = L._read()["items"]
        typed = [k for k, v in st.items() if v.get("type") == "selfie"]
        self.assertEqual(len(typed), 2)
        tr = st[typed[0]]["type_read"]
        self.assertEqual((tr["model"], tr["by"], tr["evidence"]), ("flash-lite-test", "reader", "her face fills the frame"))
        led = SIT.load()
        day = SIT._day(NOW)
        self.assertEqual(led["count"][day], 2)
        self.assertGreater(led["spend"][day], 0)
        self.assertEqual(SIT.spent_today(NOW), (led["spend"][day], 2))
        n = len(self.calls)
        self.tick(max_n=5)
        self.tick(max_n=5)
        self.assertEqual(len(self.calls), n + 1)   # only the one left; the typed ones are never read again

    def test_t4_shared_cap(self):
        self.lib([item("a")])
        SIT._shared_spend = lambda now: (2.0, 10)
        out = self.tick()
        self.assertIn("spend cap", out["skipped"])
        SIT._shared_spend = lambda now: (0.1, 600)
        out = self.tick()
        self.assertIn("label cap", out["skipped"])
        self.assertEqual(self.calls, [])

    def test_t5_provider_out(self):
        L = self.lib([item("a"), item("b")])
        fresh = (NOW - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
        SIT.REEL_STATE_HOOK = lambda: {"runs": [{"at": fresh, "skipped": "the label provider is out of credit or down: the rest waits"}]}
        self.assertIn("out of credit", self.tick()["skipped"])
        self.assertEqual(self.calls, [])
        SIT.REEL_STATE_HOOK = lambda: {"runs": []}

        def boom(text, imgs):
            self.calls.append(1)
            raise RuntimeError("Gemini 429: prepayment credits are depleted")
        SIT.GEMINI_HOOK = boom
        out = self.tick()
        self.assertEqual(len(self.calls), 1, out)   # stopped at the first outage
        tr = [v["type_read"] for v in L._read()["items"].values() if v.get("type_read")]
        self.assertEqual([t["tries"] for t in tr], [0])
        self.assertTrue(SIT.load().get("outage_at"))
        self.assertIn("out of credit", self.tick()["skipped"])   # its own outage under an hour old: no call
        self.assertEqual(len(self.calls), 1)

    def test_t6_switch_off(self):
        self.lib([item("a")])
        US.switches = lambda *a, **k: {"story_idea_types": False}
        self.assertIn("switched off", self.tick()["skipped"])
        self.assertEqual(self.calls, [])

    def test_t7_dry(self):
        L = self.lib([item("a"), item("b")])
        before = L.path.read_text()
        out = self.tick(dry=True)
        self.assertEqual(sorted(out["would_read"]), ["a", "b"])
        self.assertEqual(self.calls, [])
        self.assertEqual(L.path.read_text(), before)
        self.assertFalse(SIT.STORE.exists())

    def test_t8_agreement(self):
        items = {"a": item("a", type="selfie", sent={"purpose": "selfie"}), "b": item("b", type="selfie", sent={"purpose": "cta_selfie"}),
                 "c": item("c", type="cta_selfie", sent={"purpose": "cta_selfie"}), "d": item("d", type="scenery_daily")}
        a = SIT.agreement(items)
        self.assertEqual((a["answer_key"], a["agree"], a["rate"]), (3, 2, 0.667))
        self.assertEqual(a["per_type"]["cta_selfie"], {"key": 2, "agree": 1})

    def test_t9_video_cover_and_missing(self):
        L = self.lib([item("v", media_type="video", file="ann/v.mp4", cover="ann/v.cover.jpg"), item("m", _nofile=True)])
        (L.LIB / "ann" / "v.mp4").unlink()   # only the cover is needed for a video
        out = self.tick()
        self.assertEqual([t["id"] for t in out["typed"]], ["v"], out)
        st = L._read()["items"]
        self.assertEqual(st["m"]["type_read"]["tries"], 1)
        self.assertNotIn("type", st["m"])

    def test_t10_prompt_and_schema(self):
        p = SIT.prompt(item("a", detected={"link_sticker": {"url": "x"}}, highlights=["about"]))
        for w in ("cta_selfie", "scenery_daily", "highlight", "unsure", "NOT this", "found a link sticker", "kept it in a highlight"):
            self.assertIn(w, p)
        self.assertEqual(SIT.schema()["properties"]["type"]["enum"], list(SIT.ANSWERS))


if __name__ == "__main__":
    unittest.main()
