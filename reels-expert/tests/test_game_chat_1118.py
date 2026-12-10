"""game-chat-1118 (Vincent: "if the task shows an owner, can we relay to the bots and have a convo with it, like in HoleBot?
build it and make it clean"): every team bot gets a chat thread on the HUD phone; replying in a thread goes straight to that
bot; your own messages show in the thread; the task owner's thread is there before anyone wrote. Stubs only.
Run: python3 tests/test_game_chat_1118.py [core/game_events.py] [core/game_reply.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path
ROOT = Path("/home/admin/reels-expert")
GE_SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
GR_SRC = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "game_reply.py"
T = Path(tempfile.mkdtemp()); os.environ["GAME_EVENTS_STATE_DIR"] = str(T); os.environ["GAME_REPLY_STATE_DIR"] = str(T)
sys.path[:0] = [str(ROOT / "core")]
bad = 0
def case(n, ok, got=""):
    global bad; bad += not ok; print("PASS" if ok else "FAIL", n, "" if ok else str(got)[:400])
def load(name, src):
    spec = importlib.util.spec_from_file_location(name, src); m = importlib.util.module_from_spec(spec); sys.modules[name] = m; spec.loader.exec_module(m); return m
GE = load("game_events", GE_SRC)
GR = load("game_reply", GR_SRC)
for fn in ("bot_name", "d_texts_chat"):
    if not hasattr(GE, fn):
        case(f"game_events.{fn} exists", False, "missing"); sys.exit(1)
now = datetime.now(timezone.utc)
case("bot names read like people", GE.bot_name("chief") == "Chief of Staff" and GE.bot_name("image_producer") == "Image Producer" and GE.bot_name("strategist") == "Strategist")
rows = GE.d_texts_cos({"rows": [{"id": "abcd1234ef", "at": (now - timedelta(minutes=5)).isoformat(), "from": "strategist", "text": "On it: scraping NC9 now."}]})
case("any team bot's text can be answered from the HUD (kind cos), in its own thread", rows and rows[0]["reply_to"]["kind"] == "cos" and rows[0]["thread"] == "cos:strategist" and rows[0]["from"] == "Strategist", rows)
loop = {"models": {"M1": {"order": {"step": "sources", "bot": "strategist", "stage": "S2 Sources", "ask": "get usable sources", "text": "x"}}}}
chat = GE.d_texts_chat({"loop": loop, "sent": [{"at": (now - timedelta(minutes=2)).isoformat(), "bot": "strategist", "text": "Why is NC9 still 1/14?", "id": "m-1"}]})
starter = [t for t in chat if t["id"] == "text:chat-strategist"]
case("the owner's thread exists before anyone wrote, quiet (seen, not new)", starter and starter[0]["seen"] is True and not starter[0].get("new") and starter[0]["reply_to"] == {"kind": "cos", "ref": "chat-strategist"} and "S2 Sources" in starter[0]["body"], starter)
mine = [t for t in chat if t["from"] == "You → Strategist"]
case("your own message shows in the bot's thread, not answerable, not unread", mine and mine[0]["thread"] == "cos:strategist" and mine[0]["reply_to"] is None and mine[0]["seen"] is True and mine[0]["body"] == "Why is NC9 still 1/14?", mine)
# replying routes to the right bot
sent = []
def fake_send(text, reply_to="", to="chief"):
    sent.append({"text": text, "reply_to": reply_to, "to": to}); return 200, {"success": True, "runUuid": "r1"}
live = rows + starter
out, code = GR.reply({"id": rows[0]["id"], "mutationId": "mut-0001", "text": "Add C3 sources first"}, answer_fn=None, texts_fn=lambda: live, cos_fn=fake_send)
case("a reply in the Strategist's thread goes to the Strategist with its reply id", code == 200 and sent[-1] == {"text": "Add C3 sources first", "reply_to": "abcd1234ef", "to": "strategist"}, (code, out, sent))
out2, code2 = GR.reply({"id": "text:chat-strategist", "mutationId": "mut-0002", "text": "What do you need from me?"}, answer_fn=None, texts_fn=lambda: live, cos_fn=fake_send)
case("a first message from the starter goes to the bot with no reply id", code2 == 200 and sent[-1] == {"text": "What do you need from me?", "reply_to": "", "to": "strategist"}, (code2, out2, sent))
st = json.loads((T / "game_replies.json").read_text()) if (T / "game_replies.json").exists() else GR.state()
case("sent messages are kept for the thread", [s["text"] for s in st.get("sent_log", [])][-2:] == ["Add C3 sources first", "What do you need from me?"] and st["sent_log"][-1]["bot"] == "strategist", st.get("sent_log"))
case("unread ignores the quiet starter and your own messages", GE.unread_count(chat) == 0, GE.unread_count(chat))
# Nov 18 (Vincent: "why cant i text COS on the phone?"): the Chief of Staff thread is always there, quiet, even with no COS text this week
quiet = GE.d_texts_chat({"loop": {}, "sent": []})
cos = [x for x in quiet if x["id"] == "text:chat-chief"]
case("the COS thread always exists (quiet, answerable, routes to the COS)", len(cos) == 1 and cos[0]["thread"] == "cos:chief" and cos[0]["from"] == "Chief of Staff" and cos[0]["seen"] is True and cos[0]["reply_to"] == {"kind": "cos", "ref": "chat-chief"}, quiet)
both = GE.d_texts_chat({"loop": {"models": {"M1": {"order": {"bot": "chief", "stage": "S1", "ask": "x"}}}}, "sent": []})
case("never two COS starters when the COS also owns the step", len([x for x in both if x["id"] == "text:chat-chief"]) == 1, both)
sent2 = []
o3, c3 = GR.reply({"id": "text:chat-chief", "mutationId": "mut-0009", "text": "Status on NC9?"}, answer_fn=None, texts_fn=lambda: quiet, cos_fn=lambda text, ref, **kw: (sent2.append({"text": text, **kw}), (200, {"success": True}))[1])
case("a message in the COS thread goes to the COS", c3 == 200 and sent2 and sent2[-1]["text"] == "Status on NC9?" and "to" not in sent2[-1], (c3, o3, sent2))
sys.exit(1 if bad else 0)
