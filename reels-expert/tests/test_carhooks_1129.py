"""ap1129 CARHOOKS: carousel send hooks H1 (the content autopilot may be the sender) and H7 (the send carries the US package), behind
one send-time condition: Higgsfield usable (a paid render in the last 48 h on a fresh copy of its ledger, no credits failure after it).
Not usable / unknown = every carousel send is held with a time (the hold watcher reads `since`); never a silent fall-through to
WaveSpeed (the hold says when WaveSpeed is under its floor). Every existing gate stays (switch, carousel part, R-CONTENT-AUTO in force,
uncertain ledger, grid US package).
Temp state, stub snapshots, FAKE senders; the real send path is reached only with its internals stubbed so it writes nothing.
Run: sudo -u admin env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/test_carhooks_1129.py
Mutation runs: CONTENT_AUTOPILOT_MODULE / PROVIDER_HEALTH_MODULE / CAROUSEL_SOURCING_MODULE = a broken temp copy."""
import importlib.util
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core"))
TMP = tempfile.mkdtemp(prefix="carhooks-")
PHD = tempfile.mkdtemp(prefix="carhooks-ph-")
os.environ["CONTENT_AUTOPILOT_STATE_DIR"] = TMP
os.environ["PROVIDER_HEALTH_STATE_DIR"] = PHD


def _load(name, env):
    p = Path(os.environ.get(env) or ROOT / "core" / f"{name}.py")
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    sys.modules[name] = m
    spec.loader.exec_module(m)
    return m


PH = _load("provider_health", "PROVIDER_HEALTH_MODULE")
CA = _load("content_autopilot", "CONTENT_AUTOPILOT_MODULE")
CSG = _load("carousel_sourcing", "CAROUSEL_SOURCING_MODULE")
bad = []


def ok(name, cond, extra=""):
    print(("OK   " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))
    if not cond:
        bad.append(name)


def _trip(*a, **k):
    raise AssertionError("a REAL send path was reached from a test")


CA.real_send_carousel = _trip
NOW = datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def ledger(rows, age_s=30):
    p = Path(PHD, "higgsfield_ledger_mirror.jsonl")
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    t = time.time() - age_s
    os.utime(p, (t, t))
    PH._cache.clear()


def paid(h_ago, model="nano_banana_2_1", credits=12.0):
    return {"at": iso(NOW - timedelta(hours=h_ago)), "kind": "attached", "model": model, "credits_used": credits}


def funds(bal, floor=0.25, age_s=60):
    Path(PHD, "grok_recovery.json").write_text(json.dumps({"funds": {"balance_usd": bal, "checked_at": time.time() - age_s},
                                                           "config": {"upscale_min_balance_usd": floor, "funds_stale_s": 2400}}))
    PH._cache.clear()


# ---- P provider_health.higgsfield (the one reading)
ledger([paid(2)])
r = PH.higgsfield(NOW)
ok("P1 fresh copy + paid render 2 h ago = usable", r["state"] == "usable", r)
ok("P1b says there is no stored credit reading", "none stored" in str(r["evidence"].get("credit_reading")), r["evidence"])
ledger([paid(2)], age_s=PH.MIRROR_STALE_S + 60)
ok("P2 ledger copy older than its trust window = unknown", PH.higgsfield(NOW)["state"] == "unknown")
ledger([paid(PH.RECENT_H + 1)])
ok("P3 last paid render older than 48 h = not usable", PH.higgsfield(NOW)["state"] == "not_usable")
ledger([paid(2, credits=0.0), paid(3, credits=0)])
ok("P4 0-credit reuse rows are not proof = not usable", PH.higgsfield(NOW)["state"] == "not_usable")
ledger([paid(3), {"at": iso(NOW - timedelta(hours=1)), "kind": "failed", "failure_kind": "credits", "reason": "balance under floor"}])
ok("P5 a credits failure after the last paid render = not usable", PH.higgsfield(NOW)["state"] == "not_usable")
ledger([paid(3), {"at": iso(NOW - timedelta(hours=1)), "kind": "failed", "failure_kind": "nsfw", "reason": "nsfw flag"}])
ok("P6 an nsfw failure is not a money failure = usable", PH.higgsfield(NOW)["state"] == "usable")
Path(PHD, "higgsfield_ledger_mirror.jsonl").unlink()
PH._cache.clear()
ok("P7 no ledger copy = unknown", PH.higgsfield(NOW)["state"] == "unknown")
try:
    import higgsfield_step as HS
    ok("P8 trust window and 48 h window = higgsfield_step's own", PH.MIRROR_STALE_S == HS.MIRROR_STALE_S
       and PH.RECENT_H == HS.DEFAULTS["recent_h"], (PH.MIRROR_STALE_S, PH.RECENT_H))
except ImportError as exc:
    ok("P8 higgsfield_step importable", False, exc)
funds(0.04)
ok("P9 WaveSpeed under its floor", PH.wavespeed(NOW)["state"] == "under_floor")
funds(5.0)
ok("P9b WaveSpeed above its floor", PH.wavespeed(NOW)["state"] == "above_floor")
funds(5.0, age_s=5000)
ok("P9c a stale WaveSpeed reading = unknown", PH.wavespeed(NOW)["state"] == "unknown")

# ---- G the send-time gate (content_autopilot.higgsfield_gate / sender_refusal)
ON = {"on": True, "carousels": True, "stories": False}
Path(TMP, "content_autopilot.json").write_text(json.dumps(ON))
ledger([paid(2)])
funds(0.04)
ok("G1 Higgsfield usable = no hold", CA.higgsfield_gate(NOW) is None)
ledger([paid(60)])
g = CA.higgsfield_gate(NOW)
ok("G2 Higgsfield not usable = hold words", bool(g) and "Higgsfield" in g, g)
ok("G3 the hold says WaveSpeed is under its floor and is never the fallback", bool(g) and "under" in g and "never" in g, g)
Path(PH._state() / "higgsfield_ledger_mirror.jsonl").unlink()
PH._cache.clear()
ok("G4 Higgsfield unknown = hold (never sends on unknown)", bool(CA.higgsfield_gate(NOW)))
_rl = {"v": True}


class _IV:
    @staticmethod
    def rule_live(r):
        return _rl["v"] and r == CA.RULE


sys.modules["iterate_view"] = _IV
ledger([paid(2)])
ok("S1 all gates open = the autopilot may send", CA.sender_refusal(NOW) is None, CA.sender_refusal(NOW))
_rl["v"] = False
ok("S2 R-CONTENT-AUTO not in force = refused", "R-CONTENT-AUTO" in str(CA.sender_refusal(NOW)))
_rl["v"] = True
Path(TMP, "content_autopilot.json").write_text(json.dumps({"on": True, "carousels": False}))
ok("S3 carousel part off = refused", bool(CA.sender_refusal(NOW)))
Path(TMP, "content_autopilot.json").write_text(json.dumps({"on": "true", "carousels": True}))
ok("S4 switch not exactly true = refused", bool(CA.sender_refusal(NOW)))
Path(TMP, "content_autopilot.json").write_text(json.dumps(ON))
ledger([paid(60)])
ok("S5 Higgsfield not usable = refused", "Higgsfield" in str(CA.sender_refusal(NOW)))
ledger([paid(2)])

# ---- H1 carousel_sourcing.send takes the autopilot as sender only through sender_refusal
ok("H1a the sender name is the autopilot's own", CSG.AUTOPILOT_SENDER == CA.AUTOPILOT)
CODE = "ABCDE12345"
CSG._posts = lambda: {CODE: {"kind": "carousel", "slides": 3, "posted_at": iso(NOW - timedelta(days=3)), "creator": "mo",
                              "url": f"https://www.instagram.com/p/{CODE}/"}}
CSG._auto_label = lambda code: None
CSG.load = lambda: {"items": {}, "media": {}}
CSG.media_state = lambda code, d=None, p=None: {"have": 3, "want": 3, "ready": True}
CSG.ticked_accounts = lambda accounts, now=None: list(accounts or []) or None
CSG.cc_list = lambda: {}                       # no confirmed cluster: a sender that passes the person gate stops here, nothing written
CSG._locked = _trip
for why, expect in ((None, "Refused"), ("Higgsfield not usable", "PermissionError")):
    CA.sender_refusal = (lambda w: (lambda now=None: w))(why)
    try:
        CSG.send(CODE, CA.AUTOPILOT, cluster="CC4", accounts=["ig_a"])
        got = "sent"
    except CSG.Refused as exc:
        got = "Refused" if "confirm a carousel cluster" in str(exc) else f"Refused:{exc}"
    except PermissionError as exc:
        got = "PermissionError" if "Higgsfield" in str(exc) else f"PermissionError:{exc}"
    ok(f"H1b autopilot sender, gate says {why!r}: {expect}", got == expect, got)
CA.sender_refusal = lambda now=None: None
for who in ("Mallory", "hole.fm  autopilot", None):
    try:
        CSG.send(CODE, who, cluster="CC4")
        got = "passed"
    except PermissionError:
        got = "refused"
    except CSG.Refused:
        got = "passed"
    ok(f"H1c anyone else ({who!r}) is still refused", got == "refused")
try:
    CSG.send(CODE, "Elle", cluster="CC4")
except CSG.Refused as exc:
    ok("H1d Elle unchanged (passes the person gate)", "confirm a carousel cluster" in str(exc), str(exc))
try:
    CSG.unsend(CODE, CA.AUTOPILOT)
    ok("H1e the autopilot can never take a carousel out of the queue", False)
except PermissionError:
    ok("H1e the autopilot can never take a carousel out of the queue", True)

# ---- H7 the send carries the US package
CSG.cc_list = lambda: {"CC4": {"status": "confirmed"}}
r = CSG.send(CODE, CA.AUTOPILOT, dry=True, cluster="CC4", copy_mode="usr")
ok("H7a copy_mode usr travels on the item", (r.get("item") or {}).get("copy_mode") == "usr", r)
r = CSG.send(CODE, "Elle", dry=True, cluster="CC4")
ok("H7b no copy_mode = as before (by stage)", "copy_mode" not in (r.get("item") or {}), r)
try:
    CSG.send(CODE, CA.AUTOPILOT, dry=True, cluster="CC4", copy_mode="direct")
    ok("H7c only the US package may be asked for", False)
except CSG.Refused:
    ok("H7c only the US package may be asked for", True)
src = Path(CSG.__file__).read_text(encoding="utf-8")
ok("H7d both copy-job builders take the item's copy_mode first", src.count('it.get("copy_mode") or _mode_for(') == 2)
seen = []
fake = type(sys)("carousel_sourcing")
fake.send = lambda code, person, words="", dry=False, now=None, cluster=None, accounts=None, copy_mode=None: seen.append(
    (code, person, copy_mode)) or {"ok": True}
sys.modules["carousel_sourcing"] = fake
REAL = _load("content_autopilot", "CONTENT_AUTOPILOT_MODULE").real_send_carousel
REAL({"code": CODE, "cluster": "CC4", "accounts": ["ig_a"], "copy_mode": "usr"})
ok("H7e the real sender passes copy_mode usr as the autopilot", seen == [(CODE, CA.AUTOPILOT, "usr")], seen)
sys.modules["carousel_sourcing"] = CSG
sys.modules["content_autopilot"] = CA

# ---- R run(): the gate at send time, before the uncertain record
DEC = [{"action": "send", "part": "grid", "model": "M1", "key": f"carousel:G{i}", "args": {"code": f"G{i}", "cluster": "CC4",
                                                                                          "accounts": ["ig_a"], "copy_mode": "usr"}}
       for i in range(3)]
real_plan = CA.plan
CA.plan = lambda snap, state, now: {"decisions": [dict(d, args=dict(d["args"])) for d in DEC], "holds": [], "grids": {}}
sent = []
r = CA.run(dry=False, gather=lambda now: {}, send_carousel=lambda a: sent.append(a["code"]) or {"ok": True}, send_story=_trip,
           now=NOW, hf=lambda now: "carousel sends held: Higgsfield not usable (test)")
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
ok("R1 Higgsfield down: nothing reaches the sender", not sent and not r["sent"], (sent, r["sent"]))
ok("R2 Higgsfield down: no uncertain record (the once-only key stays free)", not L["items"], L["items"])
hr = [h for h in L["holds"] if "Higgsfield" in h["why"]]
ok("R3 one hold per model and part, with a time", len(hr) == 1 and hr[0].get("since") and hr[0].get("first_at"), L["holds"])
first_since = hr[0]["since"] if hr else None
CA.run(dry=False, gather=lambda now: {}, send_carousel=lambda a: sent.append(a["code"]), send_story=_trip,
       now=NOW + timedelta(hours=1), hf=lambda now: "carousel sends held: Higgsfield not usable (test, later)")
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
hr = [h for h in L["holds"] if "Higgsfield" in h["why"]]
ok("R4 second held run: still one hold, since kept (the watcher ages it)", len(hr) == 1 and hr[0]["since"] == first_since, L["holds"])
r = CA.run(dry=False, gather=lambda now: {}, send_carousel=lambda a: sent.append(a["code"]) or {"ok": True}, send_story=_trip,
           now=NOW, hf=lambda now: None)
L = json.loads(Path(TMP, "content_autopilot_ledger.json").read_text())
ok("R5 Higgsfield usable: the sends go out once each", sent == ["G0", "G1", "G2"] and r["sent"] == [d["key"] for d in DEC], sent)
ok("R6 each sent key recorded sent", all(L["items"][d["key"]]["status"] == "sent" for d in DEC))
called = []
CA.run(dry=False, gather=lambda now: {}, send_carousel=lambda a: sent.append(a["code"]), send_story=_trip, now=NOW,
       hf=lambda now: called.append(1))
ok("R7 the gate is asked once per run, not per send", called == [1], called)
CA.plan = lambda snap, state, now: {"decisions": [], "holds": [], "grids": {}}
called = []
CA.run(dry=False, gather=lambda now: {}, send_carousel=_trip, send_story=_trip, now=NOW, hf=lambda now: called.append(1))
ok("R8 no carousel send planned = Higgsfield not even read", called == [])
CA.plan = real_plan
Path(TMP, "content_autopilot.json").write_text(json.dumps({"on": False, "carousels": True}))
r = CA.run(dry=False, gather=_trip, send_carousel=_trip, send_story=_trip, now=NOW, hf=_trip)
ok("R9 switch off: refused before anything (gate never read)", bool(r.get("refused")))
Path(TMP, "content_autopilot.json").write_text(json.dumps(ON))
ok("R10 default gate is the module's higgsfield_gate (read at call time)", "higgsfield_gate" in Path(CA.__file__).read_text())

print(f"\n{len(bad)} failed" if bad else "\nall passed")
sys.exit(1 if bad else 0)
