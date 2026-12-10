"""opts-1118 break-tests: Decision options reach the HUD as labels, and answering with a label picks that option."""
import importlib.util, os, sys, tempfile
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
import game_events as GE, game_reply as GR
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:300])
t = {"id": "text:dec-k1", "type": "text", "at": "2026-11-18T03:00:00Z", "from": "Strategist", "body": "x", "reply_to": {"kind": "decision", "ref": "k1"},
     "options": [{"i": 0, "label": "Mark done"}, {"i": 1, "label": "Move to tomorrow"}], "new": True}
p = GE.payload(sources={"mits": [], "loop": {}, "sale_health": {}, "sales": [], "verdicts": {}, "portfolio": {}, "models": {}, "weeks": [],
                        "texts_decisions": {"items": []}, "texts_cos": {}, "texts_chat": {}})
orig = GE.texts
GE.texts = lambda *a, **k: ([t], {})
p = GE.payload(sources={"mits": [], "loop": {}, "sale_health": {}, "sales": [], "verdicts": {}, "portfolio": {}, "models": {}, "weeks": []})
GE.texts = orig
case("the HUD gets plain labels", p["texts"][0]["options"] == ["Mark done", "Move to tomorrow"], p["texts"][0].get("options"))
got = []
out, code = GR.reply({"id": "text:dec-k1", "mutationId": "mut-opt-1", "option": "Move to tomorrow"}, answer_fn=lambda a: (got.append(a) or ({"ok": True, "to": "strategist"}, 200)), texts_fn=lambda: [t])
case("answering with a label picks that option number", code == 200 and got and got[0]["option"] == 1, (code, out, got))
out2, code2 = GR.reply({"id": "text:dec-k1", "mutationId": "mut-opt-2", "option": "Something else"}, answer_fn=lambda a: ({"ok": True}, 200), texts_fn=lambda: [t])
case("an unknown label is refused, nothing sent", code2 == 400, (code2, out2))
sys.exit(1 if bad else 0)
