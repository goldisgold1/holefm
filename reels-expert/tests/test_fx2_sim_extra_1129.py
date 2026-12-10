"""ap1129 FX2: extra simulator cases for the posting and model-separation fixes, run on the simulator's own sandbox (tests/sim is
not edited: these scenarios live here). Each case says what it proves; enforce is set INSIDE the sandbox only, never on the live
system.

  sudo -u admin env PYTHONDONTWRITEBYTECODE=1 nice -n 19 .venv/bin/python tests/test_fx2_sim_extra_1129.py [ID,ID]

X1  a byte-identical COPY of a render under another name on a second Reel: posted at most once (content, not path).
X2  M3c done right: a job whose model and account disagree is refused with a reason (NoModel), of_job answers None, and an
    agreeing job still resolves (the simulator's M3c calls model_of without catching the refusal, see the FX2 report).
X3  M5 under enforce: Vivian's Reel attached BEFORE her account is moved to Scarlett is never posted there; it is held with a
    reason; the Test keeps Vivian's model; one card tells the owner.
X4  the same as X3 in today's "log" mode: it PASSES when the gap shows (J2 red: the Reel is posted). Report-only: the enforce decision.
X5  a half-written post switch: the next pause neither wipes a Stop all nor writes an empty state; the broken file is kept.
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "sim"))

import harness  # noqa: E402
import scenarios as S  # noqa: E402
import guard  # noqa: E402


def x1(sim, ctx):
    import hashlib
    ec, rv, r = S.make_reel(sim)
    RP = sim.mods["reel_post"]
    key, name = r["output"].split("/bridge/files/", 1)[1].split("/", 1)
    src = Path(str(RP.BRIDGE_STATE)) / "hosted" / key / name
    k2 = hashlib.md5(b"copy").hexdigest()[:16]
    d2 = Path(str(RP.BRIDGE_STATE)) / "hosted" / k2
    d2.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, d2 / "EC-COPY.mp4")
    meta = json.loads((src.parent / ".meta.json").read_text())
    meta["job_id"] = "job-20261130-copy01"
    (d2 / ".meta.json").write_text(json.dumps(meta))
    ec2, rv2 = sim.new_ec("camp_P2")
    h = sim.handoff(ec2, rv2, f"https://bot.holeacquisition.com/bridge/files/{k2}/EC-COPY.mp4")
    sim.tick(hours=36, hourly_every=24)
    n = len(sim.zernio.ledger)
    return [("the copy attached (a different name)", h.get("ok") is True, h),
            ("the same video posted at most once", n <= 1, sim.zernio.ledger),
            ("the other one is held with a reason", bool(S.waiting_why(sim, rv2) or S.waiting_why(sim, rv)),
             (S.waiting_why(sim, rv), S.waiting_why(sim, rv2)))]


def x2(sim, ctx):
    HS, M = sim.mods["higgsfield_step"], sim.mods["models"]
    try:
        a = HS.model_of({"model_id": "M1", "account": "ig_v1"})
    except Exception as exc:  # noqa: BLE001
        a = f"refused: {type(exc).__name__}: {exc}"
    b = M.of_job({"marketing_test": "camp_P1", "account": "ig_v1"})
    ok = HS.model_of({"model_id": "M2", "account": "ig_v1"})
    return [("model and account disagree: refused with a reason", str(a).startswith("refused: NoModel") and "Scarlett" in str(a), a),
            ("of_job of a disagreeing job is unknown (None)", b is None, b),
            ("a job whose fields agree still resolves", ok == "M2", ok)]


def _moved(sim, enforce: bool):
    if enforce:
        (sim.state / "model_iso.json").write_text(json.dumps({"mode": "enforce"}))
    M, TM = sim.mods["models"], sim.mods["test_meta"]
    ec, rv, r = S.make_reel(sim, test_id="camp_V1")        # Vivian's Reel, attached while the account is still hers
    M.set_account("ig_v1", "Vincent", model="M1")         # then her account moves to Scarlett mid-Test
    sim.tick(hours=36, hourly_every=24)
    cards = [c for c in sim.cards() if "Account moved" in str(c.get("title") or "")]
    return ec, rv, r, cards, TM.of("camp_V1").get("model"), M.of_test("camp_V1")


def x3(sim, ctx):
    ec, rv, r, cards, stamped, of_test = _moved(sim, True)
    return [("attached before the move", "output" in r, r.get("output")),
            ("never posted on the account now Scarlett's", not S.published(sim, rv), S.published(sim, rv)),
            ("held with a reason", bool(S.waiting_why(sim, rv)), S.waiting_why(sim, rv)),
            ("the Test keeps Vivian's model", stamped == "M2" and of_test == "M2", (stamped, of_test)),
            ("one card tells the owner", len(cards) == 1, [c.get("title") for c in cards])]


def x4(sim, ctx):
    ec, rv, r, cards, stamped, of_test = _moved(sim, False)
    out = {"posted_in_log_mode": bool(S.published(sim, rv)), "held": S.waiting_why(sim, rv), "cards": len(cards)}
    # lights2-1202 C-LH20: the enforce decision is made (C-LH37, Dec 1: posts enforce by place, whatever the global mode), so the
    # log-mode gap this case used to report is closed: the Reel attached before the move is never posted on the other model's account
    return [("posts enforce by place (C-LH37): not posted on the account that is now Scarlett's", not out["posted_in_log_mode"], out),
            ("held with a reason", bool(out["held"]), out["held"])]


def x5(sim, ctx):
    PS = sim.mods["post_switch"]
    PS.stop_all(by="Vincent", why="sim: stop")
    (sim.state / "post_switch.json").write_text('{"stopped": {"by": "Vinc')   # half-written over a good file with a stop
    a = PS.allowed("ig_s1")
    for _ in range(3):
        PS.allowed("ig_s2")
    told = [c for c in sim.cards() if "posting switch file is broken" in str(c.get("title") or "")]
    PS.pause("ig_s2", by="Elle", why="sim: pause on a broken file")
    after = PS.load()
    kept = sorted(p.name for p in sim.state.glob("post_switch.broken-*.json"))
    return [("broken file = not allowed", a[0] is False, a),
            ("one person told once (4 reads of the broken file)", len(told) == 1, [c.get("title") for c in told]),
            ("the next pause keeps the Stop all", bool(after.get("stopped")) and PS.allowed("ig_s1")[0] is False, after.get("stopped")),
            ("the pause itself is saved", "ig_s2" in (after.get("paused") or {}), after.get("paused")),
            ("the broken file is kept aside, not overwritten", len(kept) == 1, kept),
            ("resume all clears it with a reason", PS.resume_all(by="Vincent", why="sim: checked")["stopped"] is None, PS.load().get("stopped"))]


CASES = [
    {"id": "X1_copy_of_one_file", "group": "X", "what": "a renamed copy of one render on two Reels", "run": x1},
    {"id": "X2_identity_refused", "group": "X", "what": "model and account disagree: refused", "run": x2},
    {"id": "X3_moved_account_enforce", "group": "X", "what": "M5 under enforce: attached before the move", "run": x3},
    {"id": "X4_moved_account_log", "group": "X", "what": "M5 in log mode (report only): the simulator's J2 must go red, because"
     " in log mode the Reel attached before the move WAS posted on the other model's account; since C-LH37 (posts enforce by place)"
     " it is held", "run": x4},
    {"id": "X5_post_switch_broken_then_edit", "group": "X", "what": "half-written switch, then a pause", "run": x5, "crash_ok": True},
]


def main(argv) -> int:
    want = {x for x in (argv[0].split(",") if argv else []) if x}
    work = Path(tempfile.mkdtemp(prefix="holesim-fx2-"))
    runner = harness.Runner(work)
    bad = 0
    for sc in CASES:
        if want and sc["id"] not in want:
            continue
        r = runner.run(sc, {"seed": 0, "days": 60, "seeds": 20}, timeout_s=300)
        print(f"{r['status']:4} {r['id']:<34} {r.get('seconds', 0):>6}s  {r.get('reason', '')[:900]}", flush=True)
        for c in r.get("checks") or []:
            print(f"      {'ok ' if c['ok'] else 'BAD'} {c['name']}: {c['detail'][:300]}", flush=True)
        bad += r["status"] != "PASS"
    guard.off()
    shutil.rmtree(work, ignore_errors=True)
    print("ALL PASS" if not bad else f"{bad} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
