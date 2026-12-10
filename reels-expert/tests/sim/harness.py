"""Runs scenarios. The parent builds one sandbox root, switches the guard and the clock on, imports the machine modules once from the
copy (so the 2-3 s of compiling is paid once), then for each scenario resets the copy's state from the base and forks a child that
runs the scenario on a fresh Sim. The child's world, clock, files and fakes die with it."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import clock  # noqa: E402
import fakes  # noqa: E402
import guard  # noqa: E402
import machine  # noqa: E402
import sandbox  # noqa: E402

WARM = ("rules_of_record", "models", "state", "reel_workspace", "reel_post", "autopost", "autoloop", "iterate_view", "persona_reads",
        "engine_rule", "video_link", "coo_hud", "post_switch", "autopilot_scope", "problems", "higgsfield_step", "stacked_net",
        "test_meta", "next_test", "send_gate", "review_queue", "remake_ok", "profile_setup", "reel_lineage")


class Runner:
    def __init__(self, work: Path):
        self.work = work
        self.base = work / "base"
        self.man = sandbox.build_base(self.base)
        self.root = work / "sandbox" / "repo"
        self.reset()
        sandbox.enter(self.root, lambda m: machine.patch_module(m, self.root))
        guard.install(str(work))
        clock.install()
        fakes.install_subprocess()
        fakes.install_stub_modules(self.root / "state")
        self.warm_list = self.warm()
        for n in self.warm_list:
            try:
                __import__(n)
            except Exception:  # noqa: BLE001
                pass
        self.reset()

    def reset(self) -> None:
        """The sandbox root back to the base copy (code kept, everything else fresh)."""
        guard.off()
        try:
            if self.root.exists():
                for d in self.root.iterdir():
                    if d.name != "core":
                        shutil.rmtree(d) if d.is_dir() else d.unlink()
            else:
                self.root.mkdir(parents=True)
                shutil.copytree(self.base / "core", self.root / "core")
            shutil.copytree(self.base / "state", self.root / "state")
            for f in self.base.iterdir():
                if f.is_file() and f.name != "manifest.json":
                    shutil.copy2(f, self.root / f.name)
            for d in ("outputs/captioned", "logs", "tmp", "cache", "state/daily_log", "state/locks", "state/insights", "uploads/reel-workspace"):
                (self.root / d).mkdir(parents=True, exist_ok=True)
        finally:
            guard.on() if guard._INSTALLED["v"] else None

    def warm(self) -> list:
        """A child runs one short standard cycle; the modules it loaded are imported by the parent before the scenarios fork."""
        out = self.work / "warm.json"
        guard.off()
        pid = os.fork()
        guard.on()
        if pid == 0:
            try:
                sim = machine.Sim(self.root, rules="live", name="warm")
                sim.boot()
                ec, rv = sim.new_ec("camp_P1", 12.0)
                r = sim.render(ec, rv)
                sim.handoff(ec, rv, r["output"], job=r.get("job"))
                for fn in (sim.checkers, sim.analyst_station, sim.autopost, sim.send, sim.hourly):
                    try:
                        fn()
                    except Exception:  # noqa: BLE001
                        pass
                core = str(self.root / "core")
                names = sorted(n for n, m in sys.modules.items() if (getattr(m, "__file__", "") or "").startswith(core))
                out.write_text(json.dumps(names))
            finally:
                os._exit(0)
        os.waitpid(pid, 0)
        try:
            return json.loads(out.read_text())
        except (OSError, ValueError):
            return list(WARM)

    def run(self, scen, opts: dict, timeout_s: int = 150) -> dict:
        self.reset()
        out = self.work / f"{scen['id']}.result.json"
        guard.off()
        pid = os.fork()
        guard.on()
        if pid == 0:
            try:
                child(self.root, scen, opts, out)
            finally:
                os._exit(0)
        t0 = time.monotonic()
        while True:
            done, _status = os.waitpid(pid, os.WNOHANG)
            if done:
                break
            if time.monotonic() - t0 > timeout_s:
                guard.off()
                os.kill(pid, 9)
                guard.on()
                os.waitpid(pid, 0)
                return {"id": scen["id"], "group": scen.get("group"), "what": scen.get("what"), "status": "FAIL",
                        "reason": f"timeout after {timeout_s} s (a stall in the simulated machine or the harness)", "seconds": timeout_s}
            clock._REAL["sleep"](0.05)
        try:
            return json.loads(out.read_text())
        except (OSError, ValueError):
            return {"id": scen["id"], "group": scen.get("group"), "status": "FAIL", "reason": "the scenario child died without a result"}


def child(root: Path, scen, opts: dict, out_path: Path) -> None:
    t0 = time.monotonic()
    guard.VIOLATIONS.clear()
    guard.BLOCKED_READS.clear()
    fakes.FAKE_CALLS.clear()
    res = {"id": scen["id"], "group": scen.get("group"), "what": scen.get("what"), "status": "FAIL", "reason": "", "checks": [],
           "invariants": [], "events_tail": [], "violations": [], "blocked_reads": 0}
    sim = None
    try:
        sim = machine.Sim(root, rules=scen.get("rules", "live"), seed=opts.get("seed") or 0, name=scen["id"])
        sim.boot(extra_rules_drop=scen.get("drop_rules") or ())
        if scen.get("setup"):
            scen["setup"](sim)
        checks = scen["run"](sim, {"opts": opts}) or []
        res["checks"] = [{"name": c[0], "ok": bool(c[1]), "detail": str(c[2])[:1500] if len(c) > 2 else ""} for c in checks]
    except SystemExit as exc:
        res["reason"] = f"aborted: {exc}"
    except Exception as exc:  # noqa: BLE001
        res["reason"] = f"harness error: {type(exc).__name__}: {str(exc)[:300]}"
        res["traceback"] = traceback.format_exc()[-3000:]
    if sim is not None:
        res["invariants"] = sim.inv_failures
        res["crashes"] = [{k: e.get(k) for k in ("step", "crash", "tb")} for e in sim.events if e.get("crash")][:5]
        res["events_tail"] = sim.events[-30:]
        res["steps"] = sim.step_n
        res["timing_s"] = {k: round(v, 2) for k, v in sorted(sim.timing.items(), key=lambda kv: -kv[1])}
        res["sim_end"] = clock.iso()
    res["violations"] = guard.VIOLATIONS[:20]
    res["fake_calls"] = len(fakes.FAKE_CALLS)
    res["blocked_reads"] = len(guard.BLOCKED_READS)
    res["blocked_read_paths"] = sorted({b["what"][:120] for b in guard.BLOCKED_READS})[:20]
    if not res["reason"]:
        expect_inv = set(scen.get("expect_invariant_fail") or [])
        bad_checks = [c for c in res["checks"] if not c["ok"]]
        bad_inv = [i for i in res["invariants"] if i["inv"].split(" ")[0] not in expect_inv]
        if expect_inv:   # self-check scenarios: the named invariant MUST go red
            got = {i["inv"].split(" ")[0] for i in res["invariants"]}
            if expect_inv - got:
                bad_checks.append({"name": f"expected invariant {sorted(expect_inv - got)} to go red", "ok": False, "detail": str(sorted(got))})
        if res.get("crashes") and not scen.get("crash_ok"):
            c = res["crashes"][0]
            bad_checks.append({"name": f"a station crashed ({c['step']})", "ok": False, "detail": c["crash"]})
        if bad_checks or bad_inv:
            parts = [f"check '{c['name']}': {c['detail'][:400]}" for c in bad_checks[:3]] + \
                    [f"invariant {i['inv']}: {i['detail'][:400]}" for i in bad_inv[:3]]
            res["reason"] = " | ".join(parts)
        else:
            res["status"] = "PASS"
            res["reason"] = (f"self-check: {sorted(expect_inv)} went red as it must ("
                             + "; ".join(f"{i['inv']}: {i['detail'][:160]}" for i in res["invariants"] if i["inv"].split(' ')[0] in expect_inv)[:500] + ")"
                             if expect_inv else f"{len(res['checks'])} checks; invariants held after every one of {res.get('steps')} steps")
    res["seconds"] = round(time.monotonic() - t0, 2)
    guard.off()
    out_path.write_text(json.dumps(res, indent=1, default=str))
