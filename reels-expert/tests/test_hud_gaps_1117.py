"""empire-hud-1117 Task 5b gaps (Vincent 2026-11-17 "fix the gaps", then "the notifications need to be instant and the reply is
instant"): A = reply/seen/wait take Self's own HUD token only; B = COS replies over the relay sender "hud", instant, once per
mutationId, capped 60/day; COS -> HUD inbox rows become texts; a long poll wakes the HUD within about a second.
Temp state dir, temp key files, stub HTTP; nothing live is read, written or sent.
Run: python3 tests/test_hud_gaps_1117.py [module dir]"""
import hashlib, importlib.util, json, os, sys, tempfile, threading, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] if "tests" in str(Path(__file__).resolve()) else Path("/home/admin/reels-expert")
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "core"
TMP = Path(tempfile.mkdtemp())
os.environ["GAME_EVENTS_STATE_DIR"] = str(TMP)
os.environ["SALE_FEED_STATE_DIR"] = str(TMP)
HUD_KEY, PC_KEY, SELF_TOKEN = "hudkey_" + "h" * 40, "pckey_" + "p" * 40, "selftok_" + "s" * 40
(TMP / "hud.key").write_text(HUD_KEY)
(TMP / "pc.key").write_text(PC_KEY)
os.environ["HUD_RELAY_KEY_FILE"] = str(TMP / "hud.key")
os.environ["HUD_RELAY_BASE"] = "http://127.0.0.1:9"   # never the live bridge
(TMP / ".hud_reply_token.sha256").write_text(hashlib.sha256(SELF_TOKEN.encode()).hexdigest())
sys.path[:0] = [str(SRC), str(ROOT), str(ROOT / "core")]

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

def load(name):
    p = SRC / f"{name}.py"
    if not p.exists():
        print(f"{name}.py missing in {SRC}")
        return None
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m

GE, GR = load("game_events"), load("game_reply")
HR, GW = load("hud_relay"), load("game_wait")

NOW = datetime.now(timezone.utc)
def iso(d): return d.strftime("%Y-%m-%dT%H:%M:%S.000Z")
DEC = {"built_at": iso(NOW), "items": [{"key": "wi_abc123", "title": "Check the posting window", "bot": "Chief of Staff",
       "answer_via": "card", "age_h": 1.0, "state": "new", "options": [{"label": "Reply below", "action": "reply"}]}]}
COS_ROWS = {"rows": [
    {"at": iso(NOW - timedelta(minutes=3)), "id": "6200d374-e718-40ea-a9ca-d07783d02c12", "from_team": "claude", "from": "chief",
     "to_team": "hud", "to": "inbox", "text": "Vincent, C7 is ready for Production. Go?", "reply_to": "", "hop": 0},
    {"at": iso(NOW - timedelta(minutes=2)), "id": "aaaabbbb-0000-1111-2222-333344445555", "from_team": "claude", "from": "analyst",
     "to_team": "hud", "to": "inbox", "text": "Numbers are in.", "reply_to": "", "hop": 0}]}
STUB = {"texts_decisions": DEC, "texts_cos": COS_ROWS}

def texts_fn():
    return GE.texts(sources=STUB)[0]

answers, posts = [], []
def answer_ok(ans):
    answers.append(ans)
    return {"ok": True, "to": "Chief of Staff"}, 200

def http(path, body=None, token=SELF_TOKEN, cos_fn=None, query=None):
    """New signature (hud_token); on the old one the token cannot be passed, which is exactly the gap."""
    try:
        return GR.http(path, body, authed=True, person="Vincent", answer_fn=answer_ok, texts_fn=texts_fn, hud_token=token,
                       cos_fn=cos_fn, query=query)
    except TypeError:
        return GR.http(path, body, authed=True, person="Vincent", answer_fn=answer_ok, texts_fn=texts_fn)

# ======================================================== gap A: Self's token only
OTHER = "hfm_codex_" + "c" * 30   # what any other Marketing token holder could put in the header
n0 = len(answers)
d, c = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "18:00", "mutationId": "a-0001-aaaa"}, token=OTHER)
case("reply_rejects_other_token_403: authed Marketing token without Self's HUD token -> 403, nothing sent",
     c == 403 and len(answers) == n0, (c, d))
d, c = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "18:00", "mutationId": "a-0002-bbbb"}, token=None)
case("reply_rejects_other_token_403: no HUD token at all -> 403", c == 403 and len(answers) == n0, (c, d))
d, c = http("/api/business-sync/reply", {"id": "text:wi_abc123", "text": "18:00", "mutationId": "a-0003-cccc"})
case("reply_accepts_self_token: Self's own token -> 200 routed decision", c == 200 and d.get("routed") == "decision"
     and len(answers) == n0 + 1, (c, d))
d, c = http("/api/business-sync/seen", {"ids": ["text:wi_abc123"]}, token=OTHER)
case("seen_rejects_other_token_403", c == 403, (c, d))
d, c = http("/api/business-sync/seen", {"ids": ["text:wi_abc123"]})
case("seen with Self's token -> 200", c == 200, (c, d))

# ======================================================== gap B: COS over the hud sender
class StubPost:
    def __init__(self, code=200, exc=None):
        self.code, self.exc = code, exc
    def __call__(self, method, url, key, body, timeout):
        posts.append({"method": method, "url": url, "key": key, "body": body})
        if self.exc:
            raise self.exc
        return self.code, ({"success": True, "runUuid": f"run-{len(posts)}"} if self.code == 200 else {"success": False, "error": "x"})

def cos_fn_with(stub):
    if HR is None:
        return None
    return lambda text, ref, **kw: HR.send(text, ref, http=stub, **kw)   # game-chat-1118: to=<bot>

COS_ID = "text:hud-6200d374-e718-40ea-a9ca-d07783d02c12"
p0 = len(posts)
d, c = http("/api/business-sync/reply", {"id": COS_ID, "text": "Go on C7", "mutationId": "b-0001-aaaa"}, cos_fn=cos_fn_with(StubPost()))
sent = posts[p0:]
case("cos_reply_uses_hud_sender_not_pc: one POST to /relay/claude/chief with the hud key (never the pc key), routed cos",
     c == 200 and d.get("routed") == "cos" and len(sent) == 1 and sent[0]["url"].endswith("/relay/claude/chief")
     and sent[0]["key"] == HUD_KEY and sent[0]["key"] != PC_KEY and sent[0]["body"]["text"] == "Go on C7"
     and sent[0]["body"]["reply_to"] == "6200d374-e718-40ea-a9ca-d07783d02c12", (c, d, sent))

p0 = len(posts)
d, c = http("/api/business-sync/reply", {"id": COS_ID, "text": "Go on C7", "mutationId": "b-0001-aaaa"}, cos_fn=cos_fn_with(StubPost()))
case("cos_reply_once_per_mutation: the same mutationId again -> stored result, no second POST",
     c == 200 and d.get("repeat") and len(posts) == p0, (c, d, len(posts) - p0))

p0 = len(posts)
d1, c1 = http("/api/business-sync/reply", {"id": COS_ID, "text": "And add C9", "mutationId": "b-0002-bbbb"}, cos_fn=cos_fn_with(StubPost()))
d2, c2 = http("/api/business-sync/reply", {"id": COS_ID, "text": "Thanks", "mutationId": "b-0003-cccc"}, cos_fn=cos_fn_with(StubPost()))
case("cos_reply_sent_immediately: two replies a few seconds apart -> two POSTs at once, both 200, nothing queued",
     c1 == 200 and c2 == 200 and len(posts) == p0 + 2 and not d2.get("state") == "queued", (c1, d1, c2, d2, len(posts) - p0))

p0 = len(posts)
d, c = http("/api/business-sync/reply", {"id": COS_ID, "text": "x", "mutationId": "b-0004-dddd"},
            cos_fn=cos_fn_with(StubPost(exc=TimeoutError("read timed out"))))
d2, c2 = http("/api/business-sync/reply", {"id": COS_ID, "text": "x", "mutationId": "b-0004-dddd"}, cos_fn=cos_fn_with(StubPost()))
case("cos reply that died mid-call is uncertain: the repeat gets 409 and is never re-sent", c == 502 and c2 == 409 and len(posts) == p0 + 1,
     (c, d, c2, d2))

p0 = len(posts)
d, c = http("/api/business-sync/reply", {"id": "text:hud-aaaabbbb-0000-1111-2222-333344445555", "text": "ok", "mutationId": "b-0005-eeee"},
            cos_fn=cos_fn_with(StubPost()))
# game-chat-1118 (Vincent: chat with any bot): a reply in another bot's thread now goes to THAT bot, once, with the hud key
case("another bot's hud-inbox text -> one POST to that bot's relay, never the COS",
     c == 200 and len(posts) == p0 + 1 and "/relay/claude/" in posts[-1]["url"] and not posts[-1]["url"].endswith("/chief")
     and posts[-1]["key"] == HUD_KEY, (c, d, posts[p0:]))

# daily cap: fill the 24 h log to 59 earlier sends + the ones above, then send until refused
if GR is not None and hasattr(GR, "COS_DAILY_CAP"):
    st = json.loads((TMP / "game_replies.json").read_text())
    st["cos_sent"] = (st.get("cos_sent") or [])
    st["cos_sent"] += [iso(NOW - timedelta(minutes=30))] * (GR.COS_DAILY_CAP - 1 - len(st["cos_sent"]))
    (TMP / "game_replies.json").write_text(json.dumps(st))
p0 = len(posts)
d60, c60 = http("/api/business-sync/reply", {"id": COS_ID, "text": "60th", "mutationId": "b-0060-zzzz"}, cos_fn=cos_fn_with(StubPost()))
d61, c61 = http("/api/business-sync/reply", {"id": COS_ID, "text": "61st", "mutationId": "b-0061-zzzz"}, cos_fn=cos_fn_with(StubPost()))
case("daily_cap_refuses_61st: the 60th in 24 h goes, the 61st -> 429 with no POST", c60 == 200 and c61 == 429 and len(posts) == p0 + 1,
     (c60, c61, d61, len(posts) - p0))

# ======================================================== COS -> HUD inbox becomes a text
tx = GE.texts(sources={"texts_cos": COS_ROWS})[0]
t = next((x for x in tx if x["id"] == COS_ID), None)
case("hud_inbox_message_becomes_text: the COS row is a text from Chief of Staff, reply_to {kind:cos, ref:<relay id>}",
     bool(t) and t["from"] == "Chief of Staff" and t["reply_to"] == {"kind": "cos", "ref": "6200d374-e718-40ea-a9ca-d07783d02c12"}
     and "C7" in t["body"] and t["type"] == "text", tx)
old = {"rows": [{**COS_ROWS["rows"][0], "id": "11112222-3333-4444-5555-666677778888", "at": iso(NOW - timedelta(days=9))}]}
case("hud inbox rows older than 7 days are not texts", GE.texts(sources={"texts_cos": old})[0] == [], "old row shown")

# ======================================================== long poll
def wait(since, timeout, token=SELF_TOKEN):
    return http("/api/business-sync/wait", None, token=token, query={"since": [since], "timeout": [str(timeout)]})

if GW is None:
    for n in ("wait_returns_on_new_text_under_2s", "wait_times_out_unchanged", "wait_rejects_other_token", "waiters_capped"):
        case(n, False, "game_wait missing")
else:
    GW.start(tick_s=0.2, fingerprint=lambda: "same", fallback_read=lambda: [])   # stub ticker: no live inbox, no bridge
    d0, _ = wait("", 5)
    cur = d0.get("cursor")
    case("an empty cursor is answered at once with changed:true + a cursor", d0.get("changed") is True and cur, d0)

    inbox_rows = {"rows": [dict(COS_ROWS["rows"][0])]}
    def bridge(method, url, key, body, timeout):
        return 200, inbox_rows
    GW.notify(http=bridge)            # first read fills the mirror
    cur = wait("", 1)[0]["cursor"]
    res = {}
    def waiter():
        t0 = time.monotonic()
        res["d"], res["c"] = wait(cur, 10)
        res["s"] = time.monotonic() - t0
    th = threading.Thread(target=waiter); th.start()
    time.sleep(0.4)
    inbox_rows["rows"].append({**COS_ROWS["rows"][0], "id": "99998888-7777-6666-5555-444433332222", "text": "New ping"})
    nd, nc = GW.notify(http=bridge)   # the bridge's poke after the COS answered
    th.join(12)
    case("wait_returns_on_new_text_under_2s: the poke wakes the open wait, changed:true, new cursor",
         res.get("c") == 200 and res["d"].get("changed") is True and res["d"]["cursor"] != cur and res["s"] < 2.0 and nd.get("new") == 1,
         (res, nd))

    time.sleep(0.6)                  # let the ticker see the mirror write, then take a fresh cursor
    cur = wait("", 1)[0]["cursor"]
    t0 = time.monotonic()
    d, c = wait(cur, 1)
    case("wait_times_out_unchanged: nothing new -> changed:false after ~timeout, same cursor",
         c == 200 and d.get("changed") is False and d.get("cursor") == cur and 0.9 <= time.monotonic() - t0 < 2.5, (c, d))

    d, c = wait(cur, 1, token=OTHER)
    case("wait_rejects_other_token: 403", c == 403, (c, d))

    outs = []
    ths = [threading.Thread(target=lambda: outs.append(wait(cur, 3))) for _ in range(GW.MAX_WAITERS)]
    for x in ths: x.start()
    time.sleep(0.5)
    d11, c11 = wait(cur, 3)
    for x in ths: x.join(5)
    case("waiters_capped: 10 open waits -> the 11th gets 429 at once, the 10 still answer 200",
         c11 == 429 and len(outs) == GW.MAX_WAITERS and all(c == 200 for _, c in outs), (c11, d11, [c for _, c in outs]))

    res.clear()
    time.sleep(0.6)
    cur = wait("", 1)[0]["cursor"]
    th = threading.Thread(target=waiter); th.start()
    time.sleep(0.3)
    http("/api/business-sync/seen", {"ids": [COS_ID]})
    th.join(5)
    case("a seen mark from the other client (phone) also wakes the wait", res.get("d", {}).get("changed") is True, res)

sys.exit(1 if bad else 0)
