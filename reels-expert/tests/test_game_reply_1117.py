"""empire-hud-1117 Task 5b break-tests: bot texts in `game` (core/game_events.py) + the HUD reply/seen routes (core/game_reply.py).
Temp state dir, stub inbox payloads and a stub answer function; nothing live is read, written or sent.
Run: python3 tests/test_game_reply_1117.py [game_events.py] [game_reply.py]"""
import importlib.util, json, os, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
GE_SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core" / "game_events.py"
GR_SRC = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "core" / "game_reply.py"
TMP = Path(tempfile.mkdtemp())
os.environ["GAME_EVENTS_STATE_DIR"] = str(TMP)
os.environ["SALE_FEED_STATE_DIR"] = str(TMP)
sys.path[:0] = [str(GE_SRC.parent), str(ROOT), str(ROOT / "core")]
ICT = ZoneInfo("Asia/Bangkok")

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m

GE = load("game_events", GE_SRC)
try:
    GR = load("game_reply", GR_SRC)
except Exception as exc:  # noqa: BLE001  red phase: the module is not written yet
    GR = None
    print("game_reply not loadable:", type(exc).__name__, str(exc)[:200])
if GR is not None and hasattr(GR, "gate"):   # gap A (2026-11-17): reply/seen need Self's own HUD token; this suite plays Self
    import hashlib
    _SELF = "selftok_suite_" + "t" * 30
    (TMP / ".hud_reply_token.sha256").write_text(hashlib.sha256(_SELF.encode()).hexdigest())
    _http0 = GR.http
    GR.http = lambda *a, **k: _http0(*a, **{"hud_token": _SELF, **k})

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=ICT)
INBOX = {"built_at": NOW.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "items": [
    {"key": "sa-ig_x-NC9", "title": "Approve next Stage A test: NC9", "what_happened": "The Strategist picked NC9 for ig_x.",
     "bot": "Strategist", "answer_via": "stage_a", "age_h": 2.0, "state": "new", "level": "high",
     "options": [{"label": "Approve NC9", "cluster": "NC9", "recommended": True}, {"label": "Swap to NC10", "cluster": "NC10"}]},
    {"key": "wi_abc123", "title": "Check the posting window", "what_happened": "The COS needs your reply.", "bot": "Chief of Staff",
     "answer_via": "card", "age_h": 5.0, "state": "new", "level": "low",
     "options": [{"label": "Reply below", "action": "reply"}]},
    {"key": "PB-0A1B2C", "title": "Old question already opened", "what_happened": "", "bot": "Analyst", "answer_via": "problem",
     "age_h": 30.0, "state": "seen", "level": "high", "options": []},
]}
def boom():
    raise RuntimeError("source down")
SRC = {"texts_decisions": INBOX, "verdicts": {}, "portfolio": {}, "models": {}, "weeks": [], "mits": [], "sales": [], "sale_health": {},
       "loop": {}}

# ---------------------------------------------------------------- text events (game_events)
tx = getattr(GE, "texts", None)
if not callable(tx):
    case("game_events.texts() exists", False, "missing")
    texts = []
else:
    texts, errs = tx(sources=SRC, now=NOW)
    t0 = next((t for t in texts if t.get("id") == "text:sa-ig_x-NC9"), None)
    case("text event shape: id/type/at/from/body/thread/reply_to", bool(t0) and t0["type"] == "text" and t0["from"] == "Strategist"
         and "NC9" in t0["body"] and t0.get("thread") and t0["reply_to"] == {"kind": "decision", "ref": "sa-ig_x-NC9"} and t0.get("at"), t0)
    case("decision options carry label + the answer key (i)", bool(t0) and [o.get("i") for o in t0.get("options") or []] == [0, 1]
         and t0["options"][0]["label"] == "Approve NC9", (t0 or {}).get("options"))
    # text_source_failure_isolated
    orig = GE.TEXT_SOURCES
    GE.TEXT_SOURCES = (("texts_decisions", GE.d_texts_decisions), ("texts_other", GE.d_texts_decisions))
    GE.DEFAULTS["texts_other"] = boom   # registered like a real source (so _get resolves it), then stubbed per run
    s2 = {**SRC, "texts_other": boom}
    t2, e2 = tx(sources=s2, now=NOW)
    case("text_source_failure_isolated: one broken source, the other's texts still come",
         len(t2) == 3 and "RuntimeError" in str(e2.get("texts_other")) and "texts_decisions" not in e2, (len(t2), e2))
    s3 = {**SRC, "texts_decisions": boom, "texts_other": INBOX}
    t3, e3 = tx(sources=s3, now=NOW)
    case("text_source_failure_isolated: order does not matter",
         len(t3) == 3 and "RuntimeError" in str(e3.get("texts_decisions")) and "texts_other" not in e3, (len(t3), e3))
    GE.TEXT_SOURCES = orig
    GE.DEFAULTS.pop("texts_other", None)
    p = GE.payload(sources=SRC, now=NOW)
    case("payload: game.texts + texts_unread (new, not answered, not seen) = 2", p.get("texts_unread") == 2 and len(p.get("texts") or []) == 3,
         {k: p.get(k) for k in ("texts_unread", "texts_errors")})
    p4 = GE.payload(sources={**SRC, "texts_decisions": boom}, now=NOW)
    case("payload: all text sources down -> texts [] + error, events/objective still built",
         p4.get("texts") == [] and p4.get("texts_errors") and "events" in p4 and "objective" in p4, p4.get("texts_errors"))

# ---------------------------------------------------------------- reply route (game_reply)
calls = []
def answer_ok(ans):
    calls.append(dict(ans))
    return {"ok": True, "key": ans["key"], "author": "Vincent"}, 200
def texts_fn():
    return GE.texts(sources=SRC, now=NOW)[0]

if GR is None:
    for n in ("reply_routes_decision_to_decisions_answer", "same_mutation_twice_one_send", "reply_needs_token", "unknown_id_404",
              "option_reply_uses_option_key", "seen_lowers_unread", "dry_run_sends_nothing", "no_words_no_send"):
        case(n, False, "game_reply missing")
else:
    def http(path, body, authed=True, person="Vincent"):
        return GR.http(path, body, authed=authed, person=person, answer_fn=answer_ok, texts_fn=texts_fn)

    d, c = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "Move it to 18:00", "mutationId": "m-0001-aaaa"})
    case("reply_routes_decision_to_decisions_answer: Vincent's own words to the decisions answer, routed=decision",
         c == 200 and d.get("ok") and d.get("routed") == "decision" and calls == [{"key": "wi_abc123", "text": "Move it to 18:00"}], (c, d, calls))

    n0 = len(calls)
    d2, c2 = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "Move it to 18:00", "mutationId": "m-0001-aaaa"})
    case("same_mutation_twice_one_send: the repeat returns the first result, no second send",
         c2 == 200 and d2.get("ok") and d2.get("routed") == "decision" and len(calls) == n0, (c2, d2, len(calls)))

    n0 = len(calls)
    d3, c3 = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "x", "mutationId": "m-0002-bbbb"}, authed=False)
    case("reply_needs_token: 401 and nothing sent", c3 == 401 and len(calls) == n0, (c3, d3))
    d3b, c3b = http("/api/business-sync/seen", {"ids": ["text:wi_abc123"]}, authed=False)
    case("seen needs the token too: 401", c3b == 401, (c3b, d3b))
    d3c, c3c = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "x", "mutationId": "m-0003-cccc"}, person="Elle")
    case("a signed-in person other than Vincent cannot answer as Vincent: 403, nothing sent", c3c == 403 and len(calls) == n0, (c3c, d3c))

    d4, c4 = http("/api/business-sync/reply", {"id": "text:nope-404", "text": "hello", "mutationId": "m-0004-dddd"})
    case("unknown_id_404: unknown text id -> 404, nothing sent", c4 == 404 and len(calls) == n0, (c4, d4))

    d5, c5 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "option": 1, "mutationId": "m-0005-eeee"})
    case("option_reply_uses_option_key: the picked option's key (i=1) goes to the answer, no made-up text",
         c5 == 200 and calls[-1] == {"key": "sa-ig_x-NC9", "option": 1}, (c5, d5, calls[-1:]))
    n0 = len(calls)
    d6, c6 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "option": 7, "mutationId": "m-0006-ffff"})
    case("an option the text never offered -> 400, nothing sent", c6 == 400 and len(calls) == n0, (c6, d6))
    d7, c7 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "text": "   ", "mutationId": "m-0007-gggg"})
    case("no_words_no_send: no text and no option -> 400 (never invents an answer)", c7 == 400 and len(calls) == n0, (c7, d7))
    d8, c8 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "option": 0, "mutationId": "m-0008-hhhh", "dry_run": True})
    case("dry_run_sends_nothing: routed=decision, would_send shown, no call, no mutation kept",
         c8 == 200 and d8.get("dry_run") and d8.get("routed") == "decision" and len(calls) == n0
         and "m-0008-hhhh" not in (GR.state().get("mutations") or {}), (c8, d8))
    d9, c9 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "text": "x"})
    case("a reply without mutationId -> 400", c9 == 400 and len(calls) == n0, (c9, d9))

    # refused by the answer path -> nothing recorded, the same mutationId may retry
    def answer_refused(ans):
        calls.append(dict(ans))
        return {"error": "This is not in your Inbox any more"}, 404
    dr, cr = GR.http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "text": "go", "mutationId": "m-0009-iiii"}, authed=True,
                     person="Vincent", answer_fn=answer_refused, texts_fn=texts_fn)
    dr2, cr2 = http("/api/business-sync/reply", {"id": "text:sa-ig_x-NC9", "text": "go", "mutationId": "m-0009-iiii"})
    case("a refused answer is not stored as sent: the same mutationId can retry", cr == 404 and cr2 == 200 and dr2.get("ok"), (cr, dr, cr2, dr2))

    # a crash after the send started -> uncertain, never re-sent on the same mutationId
    def answer_crash(ans):
        calls.append(dict(ans))
        raise RuntimeError("connection reset mid-answer")
    n0 = len(calls)
    dx, cx = GR.http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "again", "mutationId": "m-0010-jjjj"}, authed=True,
                     person="Vincent", answer_fn=answer_crash, texts_fn=texts_fn)
    dx2, cx2 = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "again", "mutationId": "m-0010-jjjj"})
    case("an answer that died mid-way is uncertain: the repeat is refused, not re-sent", cx >= 500 and cx2 == 409 and len(calls) == n0 + 1,
         (cx, dx, cx2, dx2, len(calls) - n0))

    # cos / bot kinds: no hole.fm route yet -> ok:false, never a new channel
    def texts_cos():
        return [{"id": "text:cos-1", "type": "text", "from": "Chief of Staff", "body": "Ping", "reply_to": {"kind": "cos", "ref": "1"}},
                {"id": "text:bot-1", "type": "text", "from": "Analyst", "body": "Hi", "reply_to": {"kind": "bot", "ref": "1"}}]
    n0 = len(calls)
    dc, cc = GR.http("/api/business-sync/reply", {"id": "text:bot-1", "text": "ok", "mutationId": "m-0011-kkkk"}, authed=True,
                     person="Vincent", answer_fn=answer_ok, texts_fn=texts_cos)
    case("bot text with no safe route -> ok:false 'no reply route for Analyst yet', nothing sent",
         dc.get("ok") is False and "no reply route for Analyst yet" in str(dc.get("error")) and len(calls) == n0, (cc, dc))

    # seen_lowers_unread (and a reply lowers it too)
    GR2 = GR
    def unread():
        return GE.payload(sources=SRC, now=NOW).get("texts_unread")
    before = unread()   # wi_abc123 was answered above -> already not unread; sa-ig_x-NC9 answered (m-0005) too
    fresh = {**INBOX, "items": INBOX["items"] + [{"key": "PB-NEW001", "title": "New one", "bot": "Analyst", "answer_via": "problem",
                                                   "age_h": 0.5, "state": "new", "options": []}]}
    SRC["texts_decisions"] = fresh
    u1 = unread()
    ds, cs = http("/api/business-sync/seen", {"ids": ["text:PB-NEW001"]})
    u2 = unread()
    case("seen_lowers_unread: marking a text seen drops texts_unread by one, for every client (server-side)",
         cs == 200 and u1 is not None and u2 == u1 - 1, (before, u1, u2, cs, ds))
    ds2, cs2 = http("/api/business-sync/seen", {"ids": ["text:PB-NEW001", "not-a-text", "x" * 300]})
    case("seen is idempotent and ignores junk ids", cs2 == 200 and unread() == u2, (cs2, ds2))

sys.exit(1 if bad else 0)
