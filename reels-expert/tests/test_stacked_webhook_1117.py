"""empire-hud-1117 Task 6 break-tests: the Stacked webhook receiver (core/stacked_webhook.py), its writes through
core/sale_feed.py, the sale_feed tracker line and the never-run setup script (core/stacked_webhook_setup.py).
Temp state dirs, a TEST secret in a temp file (never the real one), stubbed Stacked reads; no live file, no network.
Run: python3 tests/test_stacked_webhook_1117.py [repo root]"""
import base64, hashlib, hmac, importlib.util, io, json, os, sys, tempfile, time, traceback
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/home/admin/reels-expert")
TMP = Path(tempfile.mkdtemp(prefix="whtest-"))
for d in ("sale", "wh", "ge", "st"):
    (TMP / d).mkdir()
os.environ["SALE_FEED_STATE_DIR"] = str(TMP / "sale")
os.environ["STACKED_WEBHOOK_STATE_DIR"] = str(TMP / "wh")
os.environ["GAME_EVENTS_STATE_DIR"] = str(TMP / "ge")
os.environ["ST_STATE_DIR"] = str(TMP / "st")
SECRET_FILE = TMP / "test-webhook.secret"
os.environ["STACKED_WEBHOOK_SECRET_FILE"] = str(SECRET_FILE)
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

KEY = b"test-only-key-0123456789abcdef!!"
TEST_SECRET = "whsec_" + base64.b64encode(KEY).decode()

bad = 0
def case(name, ok, got=""):
    global bad
    bad += not ok
    print("PASS" if ok else "FAIL", name, "" if ok else str(got)[:400])

def guarded(name):
    def deco(fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001  a missing module / crash is a FAIL, not a stop
            case(name, False, f"{type(exc).__name__}: {exc} | {traceback.format_exc().splitlines()[-3:]}")
        return fn
    return deco

def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m

def sign(body: bytes, msg_id="msg_1", ts=None, key=KEY, prefix="svix"):
    ts = str(int(time.time()) if ts is None else ts)
    sig = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {f"{prefix}-id": msg_id, f"{prefix}-timestamp": ts, f"{prefix}-signature": f"v1,{sig}"}

NOW = datetime.now(timezone.utc).replace(microsecond=0)
def z(d):
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

BUYER = "2a3b4c5d-6e7f-4a8b-9c0d-1e2f3a4b5c6d"
FAN = hashlib.sha256(("holefm-attr:" + BUYER).encode()).hexdigest()[:16]
(TMP / "sale" / "stacked_net.json").write_text(json.dumps({"fans": [{"fan": FAN, "net": 40.0, "account_ids": {"ig_main": 1.0}}]}))

def pay_env(tx, et="payment.succeeded", typ="membership", paid=1099, refunded=None, eid=None, created=None):
    data = {"buyerUserId": BUYER, "creatorUserId": "cr_1", "currency": "usd", "paidUnitAmount": paid,
            "status": "refunded" if et == "payment.refunded" else "succeeded", "transactionId": tx, "type": typ}
    if refunded is not None:
        data["refundedUnitAmount"] = refunded
    return {"id": eid or f"{et}:{tx}" + (f":{refunded}" if et == "payment.refunded" else ""), "type": et,
            "createdAt": created or z(NOW), "data": data}

LISTED = []          # what the stub /net_period returns
FETCHES = []
def fetch(start, end):
    FETCHES.append((start, end))
    return {"transactions": [dict(t) for t in LISTED if start <= datetime.fromisoformat(t["at"].replace("Z", "+00:00")) < end],
            "capped": False}

def rows():
    p = TMP / "sale" / "sale_feed.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else []

SW = SF = None
try:
    SF = load("sale_feed", ROOT / "core" / "sale_feed.py")
    SW = load("stacked_webhook", ROOT / "core" / "stacked_webhook.py")
    SW.RATE_PER_S = 10 ** 6          # the rate cap has its own case below
except Exception as exc:  # noqa: BLE001
    print("IMPORT", type(exc).__name__, exc)

SPAWNED = []
def post(env_or_raw, headers=None, spawn=True, ts=None, msg_id=None):
    raw = env_or_raw if isinstance(env_or_raw, bytes) else json.dumps(env_or_raw).encode()
    h = headers if headers is not None else sign(raw, msg_id or f"msg_{len(SPAWNED)}_{time.time()}", ts)
    return SW.handle(raw, h, spawn=SPAWNED.append if spawn else (lambda ev: None))

BUMPS = []
def process(ev):
    return SW.process(ev, fetch=fetch, bump=lambda why="": BUMPS.append(why), sleep=lambda s: None)


@guarded("no_secret_503")
def _():
    if SECRET_FILE.exists():
        SECRET_FILE.unlink()
    d, c = post(pay_env("pi_A:1"))
    case("no_secret_503: no secret file = 503 'webhook not set up'", c == 503 and "not set up" in json.dumps(d), (c, d))
    case("no_secret_503: nothing accepted, nothing written", not SPAWNED and not rows() and not (TMP / "wh" / "stacked_webhook_seen.json").exists(),
         (SPAWNED, rows()))
    SECRET_FILE.write_text("   \n")
    d, c = post(pay_env("pi_A:1"))
    case("no_secret_503: an empty secret file is still 'not set up'", c == 503, (c, d))
    SECRET_FILE.write_text(TEST_SECRET + "\n")
    os.chmod(SECRET_FILE, 0o600)


@guarded("bad_signature_401")
def _():
    env = pay_env("pi_B:1")
    raw = json.dumps(env).encode()
    h = sign(raw, "msg_b", key=b"wrong-key-wrong-key-wrong-key-00")
    d, c = post(raw, h)
    case("bad_signature_401: signed with another key = 401", c == 401, (c, d))
    h = sign(raw, "msg_b")
    d, c = post(raw.replace(b"1099", b"9999"), h)
    case("bad_signature_401: body changed after signing = 401", c == 401, (c, d))
    d, c = post(raw, {"svix-id": "msg_b", "svix-timestamp": str(int(time.time()))})
    case("bad_signature_401: no signature header = 401", c == 401, (c, d))
    d, c = post(raw, {k: v for k, v in sign(raw, "msg_b").items()} | {"svix-signature": "v1,!!notbase64"})
    case("bad_signature_401: garbage signature = 401", c == 401, (c, d))
    case("bad_signature_401: nothing accepted from the bad ones", not SPAWNED, SPAWNED)
    n = len(SPAWNED)
    d, c = post(raw, sign(raw, "msg_b2"))
    case("bad_signature_401 healthy: the right key = 200 accepted", c == 200 and len(SPAWNED) == n + 1, (c, d))
    raw2 = json.dumps(pay_env("pi_B:2")).encode()
    d, c = post(raw2, sign(raw2, "msg_b3", prefix="webhook"))
    case("unbranded webhook-* headers (Stacked docs) verify too", c == 200, (c, d))
    rot = sign(raw2, "msg_b4")
    rot["svix-signature"] = "v1,AAAA " + rot["svix-signature"]
    d, c = post(json.dumps(pay_env("pi_B:2")).encode(), rot)
    case("a rotated-secret header with several signatures passes on the matching one", c == 200, (c, d))


@guarded("old_timestamp_rejected")
def _():
    env = pay_env("pi_C:1")
    raw = json.dumps(env).encode()
    n = len(SPAWNED)
    d, c = post(raw, sign(raw, "msg_c", ts=int(time.time()) - 301))
    case("old_timestamp_rejected: 301 s old = 401", c == 401, (c, d))
    d, c = post(raw, sign(raw, "msg_c", ts=int(time.time()) + 301))
    case("old_timestamp_rejected: 301 s in the future = 401", c == 401, (c, d))
    case("old_timestamp_rejected: nothing accepted", len(SPAWNED) == n, SPAWNED[n:])
    d, c = post(raw, sign(raw, "msg_c", ts=int(time.time()) - 200))
    case("old_timestamp_rejected healthy: 200 s old = 200", c == 200, (c, d))


@guarded("payment_writes_sale_once")
def _():
    SPAWNED.clear(); BUMPS.clear(); FETCHES.clear()
    LISTED[:] = [{"id": "pi_D:1", "at": z(NOW - timedelta(seconds=40)), "type": "membership", "net": 8.79}]
    env = pay_env("pi_D:1")
    d1, c1 = post(env)
    d2, c2 = post(env)                       # Stacked's retry: same body id, new delivery
    case("payment_writes_sale_once: repeat delivery = 200 duplicate, queued once", c1 == c2 == 200 and len(SPAWNED) == 1
         and d2.get("duplicate"), (c1, d1, c2, d2, len(SPAWNED)))
    for ev in list(SPAWNED):
        process(ev)
    process(SPAWNED[0])                      # even a double run of the job writes once (the sale key)
    r = [x for x in rows() if x["id"] == "sale:pi_D:1"]
    case("payment_writes_sale_once: one row sale:<tx>", len(r) == 1, rows())
    case("the row carries Stacked's NET (8.79), not the paid gross (10.99)", r and r[0]["net"] == 8.79, r)
    case("buyer joined to its account through stacked_net (no ledger call)", r and r[0]["account"] == "ig_main", r)
    case("one narrow Stacked read per sale (window <= 31 min)", FETCHES and all((e - s) <= timedelta(minutes=31) for s, e in FETCHES[:1]),
         FETCHES)


@guarded("webhook_then_poll_no_double")
def _():
    LISTED[:] = [{"id": "pi_D:1", "at": z(NOW - timedelta(seconds=40)), "type": "membership", "net": 8.79},
                 {"id": "pi_E:1", "at": z(NOW - timedelta(seconds=30)), "type": "tip", "net": 4.0}]
    out = SF.run(now=NOW, fetch=fetch, ledger=lambda: {"creators": []})
    ids = [x["id"] for x in rows()]
    case("webhook_then_poll_no_double: the poll adds only the sale the webhook did not write",
         ids.count("sale:pi_D:1") == 1 and ids.count("sale:pi_E:1") == 1 and [x["id"] for x in out["new"]] == ["sale:pi_E:1"], ids)
    SPAWNED.clear()
    post(pay_env("pi_E:1", typ="tip", paid=500))
    for ev in SPAWNED:
        process(ev)
    ids = [x["id"] for x in rows()]
    case("poll_then_webhook_no_double: a late webhook for a polled sale writes nothing", ids.count("sale:pi_E:1") == 1, ids)


@guarded("refund_negative")
def _():
    SPAWNED.clear(); BUMPS.clear()
    LISTED[:] = [{"id": "pi_E:1", "at": z(NOW - timedelta(seconds=30)), "type": "tip", "net": 4.0}]   # pi_D:1 no longer succeeded
    post(pay_env("pi_D:1", et="payment.refunded", refunded=1099))
    for ev in SPAWNED:
        process(ev)
    r = [x for x in rows() if x["id"] == "sale:pi_D:1:refund"]
    case("refund_negative: full refund = one sale:<tx>:refund row at minus the counted NET", len(r) == 1 and r[0]["net"] == -8.79
         and r[0]["kind"] == "refund" and r[0]["refund_of"] == "sale:pi_D:1", r)
    case("refund_negative: bump on the refund", "sale" in BUMPS, BUMPS)
    for k in range(3):                       # the poll's miss rule must not add a second refund
        SF.run(now=NOW + timedelta(minutes=5 * (k + 1)), fetch=fetch, ledger=lambda: {"creators": []})
    case("refund_negative: the poll never adds a second refund", [x["id"] for x in rows()].count("sale:pi_D:1:refund") == 1, rows())
    SPAWNED.clear()
    post(pay_env("pi_E:1", et="payment.refunded", paid=500, refunded=200))
    for ev in SPAWNED:
        process(ev)
    case("a partial refund writes no money row (left to the poll, like the poll does today)",
         not [x for x in rows() if x["id"] == "sale:pi_E:1:refund"], rows())
    SPAWNED.clear()
    post(pay_env("pi_ZZ:1", et="payment.refunded", refunded=1099))
    for ev in SPAWNED:
        process(ev)
    case("a refund of a sale we never counted writes nothing (poll parity)", not [x for x in rows() if "pi_ZZ" in x["id"]], rows())
    SPAWNED.clear()
    LISTED.append({"id": "pi_F:1", "at": z(NOW - timedelta(seconds=10)), "type": "chargeback", "net": -12.0})
    post(pay_env("pi_F:1", typ="chargeback", paid=1200))
    for ev in SPAWNED:
        process(ev)
    r = [x for x in rows() if x["id"] == "sale:pi_F:1"]
    case("refund_negative: a chargeback-typed transaction is a negative refund row", len(r) == 1 and r[0]["net"] == -12.0
         and r[0]["kind"] == "refund", r)


@guarded("fan_message_ignored_200")
def _():
    SPAWNED.clear()
    before = len(rows())
    secret_text = "hey babe this is a private fan text 7781"
    env = {"id": "message.created:ch1:991", "type": "message.created", "createdAt": z(NOW),
           "data": {"creatorUserId": "cr_1", "channel": {"channelUrl": "ch1", "name": "x", "customType": ""},
                    "message": {"userId": BUYER, "messageId": 991, "createdAt": 1, "text": secret_text}}}
    d, c = post(env)
    case("fan_message_ignored_200: 200 so Stacked does not retry", c == 200 and d.get("ignored"), (c, d))
    case("fan_message_ignored_200: not queued, no row", not SPAWNED and len(rows()) == before, SPAWNED)
    blob = "".join(p.read_text(errors="ignore") for p in (TMP / "wh").glob("*") if p.is_file())
    blob += "".join(p.read_text(errors="ignore") for p in (TMP / "sale").glob("*") if p.is_file())
    case("fan_message_ignored_200: the fan's text is stored nowhere", secret_text not in blob and "ch1" not in blob, blob[:300])
    for t in ("follower.created", "post.published", "subscription.cancelled", "something.new"):
        d, c = post({"id": f"{t}:1", "type": t, "createdAt": z(NOW), "data": {"creatorUserId": "cr_1", "userId": BUYER}})
        case(f"{t} = 200 and no money row", c == 200 and len(rows()) == before, (c, d))


@guarded("bump_called_on_sale")
def _():
    SPAWNED.clear(); BUMPS.clear()
    LISTED[:] = [{"id": "pi_G:1", "at": z(NOW - timedelta(seconds=5)), "type": "ppv_message", "net": 16.0}]
    post(pay_env("pi_G:1", typ="ppv_message", paid=2000))
    process(SPAWNED[0])
    case("bump_called_on_sale: one bump after the row is written", BUMPS == ["sale"], BUMPS)
    process(SPAWNED[0])
    case("bump_called_on_sale: no bump when nothing new was written", BUMPS == ["sale"], BUMPS)
    import game_wait as GW
    c0 = GW.cursor()
    LISTED.append({"id": "pi_G:2", "at": z(NOW - timedelta(seconds=4)), "type": "tip", "net": 3.0})
    SPAWNED.clear()
    post(pay_env("pi_G:2", typ="tip", paid=300))
    SW.process(SPAWNED[0], fetch=fetch, sleep=lambda s: None)          # the default bump = core/game_wait.bump
    case("bump_called_on_sale: the default bump moves the long-poll cursor (game_wait)", GW.cursor() != c0, (c0, GW.cursor()))


@guarded("sale_not_listed_yet")
def _():
    SPAWNED.clear(); BUMPS.clear(); FETCHES.clear()
    post(pay_env("pi_H:1"))
    process(SPAWNED[0])
    case("a sale Stacked does not list yet: 3 reads max, no row, no bump, left to the poll",
         len(FETCHES) == 3 and not [x for x in rows() if "pi_H" in x["id"]] and not BUMPS, (len(FETCHES), BUMPS))
    h = json.loads((TMP / "wh" / "stacked_webhook_health.json").read_text())
    case("health counts it as left to the poll", h.get("left_to_poll", 0) >= 1, h)


@guarded("fast_ack")
def _():
    SECRET_FILE.write_text(TEST_SECRET)
    t0 = time.monotonic()
    for i in range(20):
        post(pay_env(f"pi_S:{i}"), spawn=False)
    per = (time.monotonic() - t0) / 20
    case("handle() answers well under 1 s (no Stacked call inline)", per < 0.2, per)


@guarded("rate_cap")
def _():
    SW.RATE_PER_S = 5
    time.sleep(1.05 - (time.monotonic() % 1))
    codes = [post(b"{}", {})[1] for _ in range(10)]
    SW.RATE_PER_S = 10 ** 6
    case("rate_cap: over 5/s in the same second = 429", codes.count(429) == 5 and codes[:5] == [401] * 5, codes)


@guarded("health_and_tracker")
def _():
    st = SW.status()
    case("status: set up, last event seconds ago", st.get("set_up") is True and st.get("age_min") is not None and st["age_min"] < 2, st)
    ST = load("st_t", ROOT / "core" / "system_tracker.py")
    ST.STATE = TMP / "st"
    ST.WEBHOOK_SECRET = SECRET_FILE
    ST.WEBHOOK_HEALTH = TMP / "wh" / "stacked_webhook_health.json"
    box = {"yellow_over_min": 20, "red_over_min": 60}
    (TMP / "st" / "sale_feed_health.json").write_text(json.dumps({"read_at": z(datetime.now(timezone.utc))}))
    def run():
        cx = ST.Ctx(); cx.seen = set()
        return ST.CHECKS["sale_feed"](cx, box)
    r = run()
    case("tracker: 'webhook: last event Xm ago' when set up", "webhook: last event" in r["face"] and "m ago" in r["face"]
         and r["status"] == "green", r)
    ST.WEBHOOK_SECRET = TMP / "missing.secret"
    r = run()
    case("tracker: 'webhook: not set up' without the secret, box colour still from the poll", "webhook: not set up" in r["face"]
         and r["status"] == "green", r)


@guarded("setup_script")
def _():
    SU = load("wh_setup", ROOT / "core" / "stacked_webhook_setup.py")
    calls = []
    def http(method, url, key, body=None):
        calls.append((method, url))
        if method == "GET":
            return 200, {"webhooks": LISTED_HOOKS}
        return 201, {"id": "wh_1", "url": body["url"], "events": body["events"], "createdAt": z(NOW), "secret": TEST_SECRET}
    keyf = TMP / "api.key"; keyf.write_text("sk_test_dummy"); os.chmod(keyf, 0o600)
    out = TMP / "out.secret"
    LISTED_HOOKS = []
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = SU.main(["--key-file", str(keyf), "--secret-out", str(out)], http=http)
    case("setup refuses without --yes-vincent-approved (no call made)", rc != 0 and not calls and not out.exists(), (rc, calls))
    LISTED_HOOKS = [{"id": "wh_0", "url": SU.DEFAULT_URL, "events": ["payment.succeeded"], "createdAt": z(NOW)}]
    with redirect_stdout(buf):
        rc = SU.main(["--yes-vincent-approved", "--key-file", str(keyf), "--secret-out", str(out)], http=http)
    case("setup stops when a webhook already points at our URL (list only, no create)", rc != 0 and calls == [("GET", calls[0][1])]
         and not out.exists(), (rc, calls))
    calls.clear(); LISTED_HOOKS = []
    def http_fail(method, url, key, body=None):
        calls.append((method, url))
        if method == "GET":
            return 200, {"webhooks": []}
        raise TimeoutError("timed out")
    with redirect_stdout(buf):
        rc = SU.main(["--yes-vincent-approved", "--key-file", str(keyf), "--secret-out", str(out)], http=http_fail)
    case("setup never retries the create (one POST, uncertain, no secret file)", rc != 0 and [m for m, _ in calls].count("POST") == 1
         and not out.exists() and "UNCERTAIN" in buf.getvalue(), (rc, calls))
    calls.clear(); buf = io.StringIO()
    with redirect_stdout(buf):
        rc = SU.main(["--yes-vincent-approved", "--key-file", str(keyf), "--secret-out", str(out)], http=http)
    case("setup healthy: one create, secret stored 0600, never printed", rc == 0 and out.read_text() == TEST_SECRET
         and oct(out.stat().st_mode & 0o777) == "0o600" and TEST_SECRET not in buf.getvalue() and KEY.decode() not in buf.getvalue()
         and "sk_test_dummy" not in buf.getvalue(), (rc, buf.getvalue()[:300]))
    case("setup events = the payment.* + subscription.* names from WEBHOOK_EVENT_TYPES", set(SU.EVENTS) == {
        "payment.succeeded", "payment.refunded", "payment.failed", "subscription.created", "subscription.renewed",
        "subscription.cancelled", "subscription.expired"}, SU.EVENTS)


print(f"{'ALL GREEN' if not bad else f'{bad} FAILED'}  (temp {TMP})")
sys.exit(1 if bad else 0)
