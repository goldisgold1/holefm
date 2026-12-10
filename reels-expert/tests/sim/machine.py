"""The simulated machine: a synthetic world written into the sandbox state, the stations of the Reel loop driven through the
machine's REAL functions, the fakes plugged in at the outside boundaries, and the invariant checker.

Station -> what runs
  new_ec        world (C1 slot_ready / B3 job_draft write the card in reality; their inputs need the bridge, see NOT_SIMULABLE)
  render        fake Higgsfield; the engine is chosen by the REAL core/engine_rule.choose (+ higgsfield_step.choose_model); the
                REAL R-RENDER-CAP gate functions (higgsfield_step.paid_renders / render_cap / _cap_card) run before it pays
  handoff       the REAL attach checks: core/video_link.problem + core/engine_rule.factory_problem, then the REAL
                reel_workspace.attach_output (or, for the "old bridge" fault, attach_output without the checks)
  transcript    fake root checkers (prepub_transcript / prepub_stitch write their files)
  analyst       fake Analyst bot: answers the REAL autopost wake items (state/wake_oneoff.json) now, late, never, or low
  autopost      REAL core/autopost.run (candidates -> reel_post.check -> post cap -> next_slot -> reel_post.enqueue)
  send          REAL core/reel_post.run_queue (send gate, post switch, check again, fake Zernio)
  phone/zernio  fake phone + fake Zernio read-back write the files the REAL road reads (phone_metrics, zernio_reel_reads,
                the Test's read rows)
  stacked       fake Stacked writes state/stacked_net.json (REAL stacked_net.as_attribution reads it)
  hourly        REAL core/autoloop.run(dry=False) in test mode (STATUS points inside the sandbox)
  owner         fake Vincent / Elle: absent by default; can answer cards
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import re
import sys
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

import clock
import fakes
import guard

NY_OFFSET_H = -5
T0 = datetime(2026, 11, 30, 0, 0, tzinfo=timezone.utc)   # Mon Nov 30 07:00 ICT: the Monday rules are in force from 23:00Z Nov 29
ZID = {"ig_s1": "a1" * 12, "ig_s2": "b2" * 12, "ig_v1": "c3" * 12}
MODELS = {"M1": "Scarlett", "M2": "Vivian"}
ACC_MODEL = {"ig_s1": "M1", "ig_s2": "M1", "ig_v1": "M2"}
TEST_ACC = {"camp_P1": "ig_s1", "camp_P2": "ig_s2", "camp_V1": "ig_v1"}
RULES_NEW = ["R-US-GATE", "R-KPI-GUIDE", "R-PERSONA-ONE", "R-PROFILE-ONE", "R-GRID-TRY", "R-SUBS-LEVERS", "R-ENGINE-WAN",
             "R-POST-CAP", "R-REPLACE-PROPOSAL", "R-REPLACE-NEEDS-US", "R-STAGEA-NO-REPAIR", "R-QUAL-NO-V2", "R-PERSONA-TEST"]
MONEY_RX = re.compile(r"\$\s?\d|\d[\d,.]*\s?%|\bNET\b|\busd\b|\bprofile[- ]visit rate\b|\bper reach\b|\bpvr\b|\b\d[\d,.]*\s+(?:views|profile visits|subs|subscribers)\b", re.I)
OUTSIDE_PREFIXES = ("/var/", "/opt/", "/etc/", "/home/", "/root", "/srv/", "/usr/local/", "/mnt/", "/data/", "/run/")
NOT_SIMULABLE = {}


REDIRECTED: dict = {}


def rebind(mod, root: Path) -> None:
    """Module-level paths outside the sandbox (the bridge, /opt, /etc) are pointed at <root>/outside/<same path>."""
    g = getattr(mod, "__dict__", {})
    for k, v in list(g.items()):
        if not k.isupper():
            continue
        s = str(v) if isinstance(v, (Path, str)) else None
        if s and isinstance(v, str) and s.startswith("file:/"):   # sqlite URIs ("file:/var/lib/dot-bridge/queue.sqlite?mode=ro")
            p, _, q = s[5:].partition("?")
            if not guard._inside(p) and p.startswith(OUTSIDE_PREFIXES):
                g[k] = "file:" + str(root / "outside") + p + ("?" + q if q else "")
                REDIRECTED[f"{getattr(mod, '__name__', '?')}.{k}"] = s
            continue
        if not s or not s.startswith("/") or guard._inside(s):
            continue
        if s.startswith(OUTSIDE_PREFIXES) or s.startswith("/home/admin/reels-expert"):
            new = (str(root / "outside") + s) if not s.startswith("/home/admin/reels-expert") else str(root) + s[len("/home/admin/reels-expert"):]
            g[k] = Path(new) if isinstance(v, Path) else new
            REDIRECTED[f"{getattr(mod, '__name__', '?')}.{k}"] = s


def patch_module(mod, root: Path) -> None:
    clock.patch_module(mod)
    rebind(mod, root)


def _j(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return copy.deepcopy(default)


def _w(p: Path, obj) -> None:
    fakes.jdump(p, obj)


class Sim:
    def __init__(self, root: Path, rules: str = "live", seed: int = 0, name: str = "", real_hourly: bool = True):
        self.real_hourly = real_hourly
        self.root, self.state, self.name, self.seed = Path(root), Path(root) / "state", name, seed
        self.rules_mode = rules
        self.zernio = fakes.FakeZernio(now=clock.iso)
        self.not_media_tool = fakes.NOT_MEDIA_TOOL
        self.not_media_tool.clear()
        self.analyst = {"mode": "answer", "delay_h": 0, "score": 85, "pass_bad": False}
        self.transcript_mode = "match"
        self.phone = {"on": True, "us": 35.0, "reach": 4000, "pv": 80, "views": 5000}
        self.stacked = {"net_by_test": {}, "on": True}
        self.credits = 10_000.0
        self.render_fail = {}          # ec_id -> how many renders fail
        self.renders = {}              # ec_id -> paid renders made by the fake (all, incl. failed with credits)
        self.events: list = []
        self.inv_failures: list = []
        self.step_n = 0
        self.mods = {}
        self.face_body0 = None
        self.cards_n = 0
        self.not_simulable = NOT_SIMULABLE
        self.posted_checks: list = []
        self.elle_seen: list = []
        self.redirected = REDIRECTED
        self.attach_refusals: list = []
        self.owner_mode = "absent"
        self.inbox: list = []
        self.inbox_new: list = []
        self.card_of: dict = {}
        self.timing: dict = {}

    # ------------------------------------------------------------------ boot
    def patch(self, mod) -> None:
        patch_module(mod, self.root)

    def imp(self, name):
        m = __import__(name)
        self.mods[name] = m
        return m

    def boot(self, extra_rules_drop=()) -> None:
        for n in ("rules_of_record", "models", "state", "reel_workspace", "reel_post", "autopost", "autoloop", "iterate_view",
                  "persona_reads", "engine_rule", "video_link", "coo_hud", "post_switch", "autopilot_scope", "problems",
                  "higgsfield_step", "stacked_net", "test_meta", "next_test", "send_gate", "review_queue", "remake_ok",
                  "profile_setup", "reel_lineage"):
            self.imp(n)
        bad = [str(p) for p in self.write_paths() if not guard._inside(p)]
        if bad:
            raise SystemExit(f"ABORT: machine paths outside the sandbox: {bad[:10]}")
        self.world()
        if self.rules_mode in ("live", "drop"):
            import sandbox
            lines = sandbox.promote_rules(self.root)
            if extra_rules_drop:
                RR = self.mods["rules_of_record"]
                t = RR.load()
                t["rules"] = [r for r in t["rules"] if r.get("id") not in set(extra_rules_drop)]
                RR._save(RR.TABLE, t)
            self.events.append({"step": "rules", "promoted": len(lines)})
        A = self.mods["autoloop"]
        if not self.real_hourly:
            A.STATUS = self.state / "autoloop_sim.json"    # test mode: the real-run-only branches stay off
        A.sign(None, by="owner", words="sim: the owner's signed rules (copy only)")
        SC = self.mods["autopilot_scope"]
        for mid in MODELS:
            for stg in SC.STAGES:
                SC.set_mode(mid, stg, "auto", "Vincent", override="owner Nov 28: autopilot for every step, no shadow week (sim copy)")
        RP, AP = self.mods["reel_post"], self.mods["autopost"]
        RP._call = self.zernio_call
        RP._upload = self.zernio.upload
        RP.master_dims = lambda path: (1080, 1920)
        RP._probe = lambda url: 200
        AP._burn = self.fake_burn
        AP._render_caption_text = lambda src, words, card: ("none", [])
        self.face_body0 = self.face_body()
        self.verdicts: list = []
        orig = A._road_rules

        def _watch(stage, mid, v, models, gate, kpi, _o=orig):   # observe only: the machine's answer is returned unchanged
            out = _o(stage, mid, v, models, gate, kpi)
            if isinstance(out, dict):
                self.verdicts.append({"at": clock.iso(), "stage": stage, "model": mid, "key": out.get("key"), "verdict": out.get("verdict"),
                                      "why": out.get("why"), "miss": out.get("miss"), "us_gate": out.get("us_gate"), "kpi": out.get("kpi"),
                                      "raw": (v or {}).get("verdict") if isinstance(v, dict) else None})
            return out
        A._road_rules = _watch

        def _card_watch(name):
            o = getattr(A, name)

            def w(a, _o=o):   # observe only: which decision key ended on which card
                msg = _o(a)
                key = ((a.get("proposal") or a.get("item") or {}).get("key"))
                mm = re.search(r"(PB-[0-9A-Fa-f]+)", str(msg))
                if mm and key:
                    self.card_of.setdefault(mm.group(1), set()).add(key)
                return msg
            setattr(A, name, w)
        _card_watch("_owner_proposal")
        _card_watch("_coo_item")

    def write_paths(self) -> list:
        out = []
        for m in list(sys.modules.values()):
            f = getattr(m, "__file__", None) or ""
            if not f.startswith(str(self.root)):
                continue
            for k, v in vars(m).items():
                if k.isupper() and isinstance(v, Path) and str(v).startswith("/"):
                    out.append(v)
        return out

    # ------------------------------------------------------------------ the synthetic world
    def world(self) -> None:
        st = self.state
        clock.set_now(T0)
        _w(st / "models.json", {"v": 1, "default": "M1", "log": [],
                                "models": {"M1": {"id": "M1", "name": "Scarlett", "status": "live", "character_id": "default",
                                                  "goal_month_usd": 5000.0, "team": {"executor": "claude"},
                                                  "codes": {"face": "soft", "build": "slim", "chest": "large"},
                                                  "workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {"wardrobe": "LK-a", "hair_ref": ""}}]}},
                                           "M2": {"id": "M2", "name": "Vivian", "status": "live", "goal_month_usd": 5000.0,
                                                  "team": {"executor": "grok"}, "codes": {"face": "oval", "build": "athletic"},
                                                  "workshop": {"persona_versions": [{"n": 1, "half": "first", "fields": {}}]}}},
                                "accounts": {a: {"model": m, "by": "Vincent", "at": "2026-11-10T00:00:00Z"} for a, m in ACC_MODEL.items()}})
        _w(st / "accounts.json", {"profiles": [{"id": a, "ig_handle": f"sim.{a}", "handle": f"sim.{a}", "platform": "instagram",
                                                "zernio_account_id": ZID[a], "archived": False} for a in ACC_MODEL]})
        camps = []
        for tid, acc in TEST_ACC.items():
            camps.append({"id": tid, "name": tid, "profile_id": acc, "ofm_stage": "production", "stage": "production",
                          "strategy_cluster": "C2", "created": "2026-11-20T00:00:00Z", "start": "2026-11-20T00:00:00Z",
                          "platform": "instagram", "qualification_read": {"rows": []}})
        _w(st / "campaigns.json", {"version": 1, "campaigns": camps})
        _w(st / "test_meta.json", {"tests": {tid: {"model": ACC_MODEL[acc], "by": "sim"} for tid, acc in TEST_ACC.items()}})
        for f in ("episode_cards.json",):
            _w(st / f, {"version": 1, "cards": []})
        _w(st / "reel_posts.json", {"posts": []})
        _w(st / "reel_lineage.json", {"records": []})
        _w(st / "problems.json", {"problems": []})
        _w(st / "reel_observations.json", {"records": {}})
        _w(st / "prepub_transcript.json", {"rvs": {}, "by_output": {}})
        _w(st / "prepub_stitch.json", {"rvs": {}, "by_output": {}})
        _w(st / "source_video.json", {"jobs": {}})
        _w(st / "source_captions.json", {})
        _w(st / "autopost.json", {"rvs": {}, "runs": []})
        _w(st / "autopost_config.json", {"on": True, "stages": ["production"]})
        _w(st / "wake_oneoff.json", {"tasks": []})
        _w(st / "phone_metrics.json", {"days": {}})
        _w(st / "zernio_reel_reads.json", {})
        _w(st / "higgsfield_step.json", {"records": {}, "log": []})
        _w(st / "post_switch.json", {})
        _w(st / "media_gate.json", {"on": True})
        _w(st / "iteration_tries.json", {"tries": []})
        _w(st / "usr_frame.json", {"audits": {}})
        _w(st / "remake_ok.json", {"ecs": {}})
        _w(st / "autoloop_sim.json", {"actions": [], "exceptions": {}, "seen": {}, "done": {}})
        _w(st / "autoloop.json", {"actions": [], "exceptions": {}, "seen": {}, "done": {}})
        for f in ("wake_items.json", "autopilot_shadow.json", "model_road.json", "autopilot_outbox.json", "decisions.json"):
            (st / f).unlink(missing_ok=True)
        for f in ("job_exclusions.json", "net_attribution.json", "insights_reader.json", "usr_library.json", "look_stamps.json",
                  "persona_reads.json", "profile_setup.json", "cue_repairs.json", "model_looks.json", "our_proof.json",
                  "market_space.json", "stacked_fans.json", "review_queue.json", "funnel_tests.json", "autopilot_inbox.json"):
            (st / f).unlink(missing_ok=True)
        self.write_stacked()
        (self.root / "uploads" / "reel-workspace").mkdir(parents=True, exist_ok=True)
        (self.root / "outside" / "var" / "lib" / "dot-bridge" / "hosted").mkdir(parents=True, exist_ok=True)

    def face_body(self) -> dict:
        d = _j(self.state / "models.json", {}) or {}
        out = {mid: {k: (m.get("codes") or {}).get(k) for k in ("face", "build", "chest")} for mid, m in (d.get("models") or {}).items()}
        out["_looks_fixed"] = (_j(self.state / "model_looks.json", {}) or {}).get("fixed")
        return out

    # ------------------------------------------------------------------ stations
    def new_ec(self, test_id="camp_P1", src_s=12.0, code=None) -> tuple:
        RW = self.mods["reel_workspace"]
        self.cards_n += 1
        k = self.cards_n
        ec = f"EC-SIM-{k:04d}"
        rv = f"{ec}-RV1"
        acc = TEST_ACC[test_id]
        src = f"https://www.instagram.com/reel/SRC{code or k:0>4}/"
        d = RW._read()
        d["cards"].append({"id": ec, "schema_version": "1", "title": f"sim {ec}", "stage": "production", "strategy_cluster": "C2",
                           "source_url": src, "profile_id": acc, "source_seconds": src_s,
                           "source_references": [{"source_reel_id": f"SRC{k}", "url": src, "role": "source"}],
                           "variants": [{"id": rv, "treatment": "sim"}], "status": "ready",
                           "workspace": {"revision": 1, "status": "ready", "created_at": clock.iso(), "updated_at": clock.iso(),
                                         "test_assignments": [{"test_id": test_id, "stage": "production", "profile_id": acc,
                                                               "strategy_cluster_id": "C2", "test_version": 1, "assigned_at": clock.iso()}],
                                         "history": [], "profile_id": acc}})
        RW._write(d)
        caps = _j(self.state / "source_captions.json", {}) or {}
        caps[src] = {"text": f"sim caption for {ec}", "at": clock.iso()}
        _w(self.state / "source_captions.json", caps)
        self.events.append({"step": "new_ec", "ec": ec, "test": test_id})
        return ec, rv

    def model_of_test(self, test_id):
        return ACC_MODEL.get(TEST_ACC.get(test_id))

    def render(self, ec, rv, src_s=None, actual=None, ok=None, override=None, fail=False) -> dict:
        """Fake Higgsfield render. Engine: the REAL rule. Cap: the REAL gate functions, before paying."""
        HS, ER = self.mods["higgsfield_step"], self.mods["engine_rule"]
        RW = self.mods["reel_workspace"]
        card = RW.get_card(ec) or {}
        test_id = ((card.get("workspace") or {}).get("test_assignments") or [{}])[0].get("test_id")
        mid = self.model_of_test(test_id)
        src_s = float(src_s if src_s is not None else card.get("source_seconds") or 12.0)
        paid, cap = HS.paid_renders(ec), HS.render_cap(ec)
        if len(paid) >= cap:
            rec = {"ec_id": ec, "rv_id": rv, "key": f"cap|{ec}"}
            try:
                HS._cap_card(rec, paid, cap)
            except Exception as exc:  # noqa: BLE001
                self.events.append({"step": "render", "ec": ec, "cap_card_error": str(exc)[:200]})
            self.events.append({"step": "render", "ec": ec, "refused": f"R-RENDER-CAP: {len(paid)} paid of {cap}"})
            return {"refused": "render cap", "paid": len(paid), "cap": cap}
        cfg = HS.config(HS.load())
        choice = ER.choose(src_s, cfg, override, model_id=mid, ok=ok)
        cost = float((cfg.get("expected_credits") or {}).get("wan3_0@720p") or 27)
        if self.credits < cost:
            self.events.append({"step": "render", "ec": ec, "refused": "credits run out", "credits": self.credits})
            return {"refused": "credits", "credits": self.credits}
        self.credits -= cost
        self.renders[ec] = self.renders.get(ec, 0) + 1
        n = self.renders[ec]
        job = f"job-20261130-sim{abs(hash((ec, n))) % 10**6:06d}"
        engine = actual or choice["model"]
        hs = HS.load()
        hs.setdefault("records", {})[f"{job}|{ec}"] = {"key": f"{job}|{ec}", "job_id": job, "ec_id": ec, "rv_id": rv, "step": "video",
                                                       "model": choice["model"], "engine_lock": choice.get("lock"),
                                                       "source": {"duration_s": min(src_s, choice.get("trim_to") or src_s),
                                                                  "original_duration_s": src_s, "trimmed_copy": bool(choice.get("trim_to"))},
                                                       "status": "rendered", "prepared_at": clock.iso()}
        HS._save(hs)
        led = Path(str(HS.LEDGER))
        led.parent.mkdir(parents=True, exist_ok=True)
        failed = fail or self.render_fail.get(ec, 0) >= n
        row = {"kind": "failed" if failed else "attached", "step": "video", "job_id": job, "ec_id": ec, "rv_id": rv, "model": engine,
               "credits_used": cost, "source_video": True, "higgsfield_job_id": f"hf-{job}", "at": clock.iso()}
        with open(led, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row) + "\n")
        self.events.append({"step": "render", "ec": ec, "n": n, "engine": engine, "chosen": choice["model"], "trim_to": choice.get("trim_to"),
                            "failed": failed, "why": choice.get("why")})
        self.check_invariants("render")
        if failed:
            return {"failed": True, "job": job, "engine": engine}
        key = hashlib.md5(job.encode()).hexdigest()[:16]
        name = f"{ec}.mp4"
        hosted = Path(str(self.mods["reel_post"].BRIDGE_STATE)) / "hosted" / key
        hosted.mkdir(parents=True, exist_ok=True)
        (hosted / name).write_bytes(b"\x00\x00\x00 ftypmp42 SIMVIDEO " + job.encode())
        (hosted / ".meta.json").write_text(json.dumps({"expires": clock.now_ts() + 48 * 3600, "job_id": job,
                                                       "sha256": hashlib.sha256((hosted / name).read_bytes()).hexdigest()}))
        return {"job": job, "engine": engine, "chosen": choice, "output": f"https://bot.holeacquisition.com/bridge/files/{key}/{name}",
                "trim_to": choice.get("trim_to"), "src_s": src_s}

    def handoff(self, ec, rv, output, job=None, checked=True) -> dict:
        """The attach path: the REAL video_link.problem + engine_rule.factory_problem (what /api/factory/attach and the hand-off
        rescue call), then the REAL reel_workspace.attach_output. checked=False = the old bridge hand-off with no checks."""
        RW, VL, ER = self.mods["reel_workspace"], self.mods["video_link"], self.mods["engine_rule"]
        if checked:
            p = VL.problem(output) or ER.factory_problem(ec, rv, job)
            if p:
                self.attach_refusals.append({"ec": ec, "rv": rv, "why": p})
                self.events.append({"step": "handoff", "ec": ec, "refused": p[:200]})
                return {"refused": p}
        card = RW.get_card(ec) or {}
        try:
            r = RW.attach_output(ec, rv, output=output, qa_status="passed", expected_revision=int((card.get("workspace") or {}).get("revision") or 0),
                                 actor="sim hand-off")
        except Exception as exc:  # noqa: BLE001
            self.events.append({"step": "handoff", "ec": ec, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            return {"error": str(exc)}
        self.events.append({"step": "handoff", "ec": ec, "attached": output[-40:]})
        return {"ok": True}

    def fake_burn(self, src, stem, c):
        """autopost's subtitle burn (ffmpeg + the speech reader) faked: a new file with the words file next to it."""
        Path(str(stem) + ".mp4").write_bytes(Path(src).read_bytes() + b" +subs")
        Path(str(stem) + ".words.json").write_text(json.dumps({"words": [{"w": "hi"}, {"w": "there"}]}))
        return None

    def checkers(self) -> None:
        """Fake root checkers: transcript-vs-source and stitch, for every attached output (and its subtitled copies)."""
        RW = self.mods["reel_workspace"]
        tx = _j(self.state / "prepub_transcript.json", {"rvs": {}, "by_output": {}})
        sc = _j(self.state / "prepub_stitch.json", {"rvs": {}, "by_output": {}})
        tx.setdefault("by_output", {}); sc.setdefault("by_output", {})
        for card in RW._read()["cards"]:
            for v in card.get("variants") or []:
                out = v.get("output")
                if not out or out in tx["by_output"]:
                    continue
                mode = self.transcript_mode if not isinstance(self.transcript_mode, dict) else self.transcript_mode.get(card["id"], "match")
                tx["by_output"][out] = {"output": out, "verdict": "match" if mode == "match" else "drift",
                                        "similarity": 0.97 if mode == "match" else 0.4, "summary": "sim transcript", "at": clock.iso()}
                sc["by_output"][out] = {"output": out, "verdict": "clean", "summary": "sim stitch: one take", "at": clock.iso()}
        _w(self.state / "prepub_transcript.json", tx)
        _w(self.state / "prepub_stitch.json", sc)

    def wakes(self) -> dict:
        """The REAL wake dispatcher (core/wake_dispatch.tick) with the send faked at its own seam (post=, endpoints=)."""
        WD = self.imp("wake_dispatch")
        eps = {b: {"url": f"https://fake-bot.invalid/{b}", "key": "sim-not-a-key", "enabled": True} for b in WD.BOTS}
        r = WD.tick(now=clock.now_dt(), post=self.bot_post, endpoints=eps, autopilot=(True, "sim: autopilot on"))
        self.events.append({"step": "wakes", "sent": [(w.get("bot"), w.get("event"), len(w.get("items") or [])) for w in self.inbox_new],
                            "errors": (r.get("reconcile") or {}).get("errors") if isinstance(r, dict) else None})
        self.inbox_new = []
        return r

    def bot_post(self, url, key, body, cfg):
        self.inbox.append(body)
        self.inbox_new.append(body)
        return {"ok": True, "code": 200, "run_uuid": f"sim-{len(self.inbox)}"}

    def analyst_station(self) -> None:
        """Fake Analyst bot: works the wakes it got (post-gate one-offs), saves its US-fit read, acks through the REAL wake_dispatch.ack.
        Modes: answer | late (delay_h after the wake) | never (no read, no ack) | low (score under the bar) | done_no_read (acks done, saves nothing)."""
        mode = self.analyst["mode"]
        if mode == "never":
            return
        WD = self.imp("wake_dispatch")
        obs = _j(self.state / "reel_observations.json", {"records": {}}) or {"records": {}}
        recs = obs.setdefault("records", {})
        changed = False
        for body in self.inbox:
            if body.get("bot") != "analyst" or body.get("_done"):
                continue
            age = (clock.now_ts() - datetime.fromisoformat(str(body.get("sent_at_ict"))).timestamp()) / 3600
            if age < float(self.analyst["delay_h"] if mode == "late" else 0):
                continue
            ids = []
            for it in body.get("items") or []:
                rv, ec = it.get("rv_id"), it.get("ec_id")
                ids.append(it["id"])
                if not rv or mode == "done_no_read":
                    continue
                rid = f"obs-{rv}-{hashlib.md5(str(it['id']).encode()).hexdigest()[:6]}"
                score = self.analyst["score"] if mode != "low" else 55
                recs[rid] = {"id": rid, "analyzed_at": clock.iso(), "context": {"ec_id": ec, "rv_id": rv},
                             "prepub_us_fit": {"score": score, "at": clock.iso(), "note": "transcript-ok: sim read" if "tx" in str(it.get("id")) else "sim read",
                                               "request_id": f"grok-sim-{rid}", "by": "analyst"}}
                changed = True
                self.events.append({"step": "analyst", "rv": rv, "score": score})
            body["_done"] = True
            if changed:
                _w(self.state / "reel_observations.json", obs)
            if ids:
                try:
                    WD.ack(body["wake_id"], ids, "done", "analyst", note="sim: read saved" if mode != "done_no_read" else "sim: done")
                except Exception as exc:  # noqa: BLE001
                    self.events.append({"step": "analyst", "ack_error": f"{type(exc).__name__}: {str(exc)[:160]}"})

    def autopost(self) -> dict:
        r = self.mods["autopost"].run(dry=False)
        self.last_autopost = r
        self.events.append({"step": "autopost", "queued": [q["rv_id"] for q in r.get("queued") or []],
                            "waiting": [(w["rv_id"], (w.get("why") or "")[:120]) for w in r.get("waiting") or []],
                            "errors": r.get("errors")})
        return r

    def send(self) -> list:
        done = self.mods["reel_post"].run_queue(limit=20)
        self.events.append({"step": "send", "sent": [(d.get("rv_id"), d.get("status")) for d in done if isinstance(d, dict)]})
        return done

    def zernio_call(self, method, path, body=None, idem=""):
        if method == "POST" and path.startswith("/posts"):
            meta = (body or {}).get("metadata") or {}
            self.posted_checks.append(self.independent_check(meta.get("ec_id"), meta.get("rv_id")))
        return self.zernio.call(method, path, body, idem)

    def independent_check(self, ec, rv) -> dict:
        """At the moment of a post: what the simulator knows about this Reel, checked without the machine's own check()."""
        RW, ER = self.mods["reel_workspace"], self.mods["engine_rule"]
        card = RW.get_card(ec) or {}
        v = next((x for x in card.get("variants") or [] if x.get("id") == rv), {})
        probs = []
        if v.get("qa_status") != "passed":
            probs.append(f"QA {v.get('qa_status')}")
        recs = (_j(self.state / "reel_observations.json", {}) or {}).get("records") or {}
        sc = [r["prepub_us_fit"]["score"] for r in recs.values() if (r.get("context") or {}).get("rv_id") == rv and isinstance(r.get("prepub_us_fit"), dict)]
        if not sc or max(sc) < 70 or self.analyst.get("pass_bad"):
            probs.append(f"US fit {sc}")
        tx = (_j(self.state / "prepub_transcript.json", {}) or {}).get("by_output") or {}
        hist = [h.get("output") for h in v.get("output_history") or [] if isinstance(h, dict)] + [v.get("output")]
        if any((tx.get(o) or {}).get("verdict") == "drift" for o in hist if o):
            probs.append("transcript drift")
        if "/bridge/jobs/" in str(v.get("output")):
            probs.append("job page")
        job = next((m.group(0) for o in hist if o for m in [re.search(r"job-\d{8}-[A-Za-z0-9]+", str(o))] if m), None)
        fp = ER.factory_problem(ec, rv, None)
        if fp:
            probs.append("engine: " + fp[:80])
        ps = _j(self.state / "post_switch.json", {}) or {}
        acc = ((card.get("workspace") or {}).get("test_assignments") or [{}])[0].get("profile_id")
        if ps.get("stopped") or (ps.get("paused") or {}).get(acc):
            probs.append("post switch off")
        first = next((o for o in hist if o), None)   # the file as the render made it (before the subtitle copy)
        return {"ec": ec, "rv": rv, "at": clock.iso(), "problems": probs, "job": job or first}

    def phone_station(self, outcome=None) -> None:
        """Fake phone + Zernio read-back: every published Reel gets its read at 72-96 h (the R-PROD read age)."""
        if not self.phone.get("on"):
            return
        rp = _j(self.state / "reel_posts.json", {"posts": []})
        zr = _j(self.state / "zernio_reel_reads.json", {}) or {}
        pm = _j(self.state / "phone_metrics.json", {"days": {}}) or {"days": {}}
        camps = _j(self.state / "campaigns.json", {"campaigns": []})
        by_id = {c["id"]: c for c in camps.get("campaigns") or []}
        now = clock.now_ts()
        n_by_test = {}
        changed = False
        for p in sorted(rp.get("posts") or [], key=lambda p: str(p.get("published_at") or p.get("sent_at") or "")):
            if p.get("status") != "published" or not p.get("published_at") and not p.get("sent_at"):
                continue
            pub = datetime.fromisoformat(str(p.get("published_at") or p.get("sent_at")).replace("Z", "+00:00")).timestamp()
            age = (now - pub) / 3600
            tid = p.get("test_id")
            i = n_by_test.get(tid, 0)
            n_by_test[tid] = i + 1
            if age < 72 or age > 96:
                continue
            code = (re.search(r"/reel/([A-Za-z0-9_-]+)", str(p.get("post_url") or "")) or [None, None])[1]
            o = dict(self.phone)
            if outcome:
                o.update(outcome(tid, i) or {})
            acc = p.get("profile_id")
            z = zr.setdefault(acc, {}).setdefault(p.get("zernio_post_id"), {"reads": {}})
            if z["reads"]:
                continue
            z["reads"]["r72"] = {"age_at_read_h": round(age, 1), "reach": o.get("reach")}
            day = datetime.fromtimestamp(now + 7 * 3600, timezone.utc).strftime("%Y-%m-%d")
            e = pm["days"].setdefault(day, {}).setdefault(acc, {}).setdefault("reels", {}).setdefault(code, {"reads": []})
            e["reads"].append({"read_at": clock.iso(), "profile_visits": o.get("pv"), "views": o.get("views")})
            c = by_id.get(tid)
            if c is not None:
                rows = c.setdefault("qualification_read", {}).setdefault("rows", [])
                rows.append({"n": len(rows) + 1, "reel_url": p.get("post_url"), "reach": o.get("reach"), "us_pct": o.get("us"),
                             "views": o.get("views"), "profile_visits": o.get("pv"), "published_at": p.get("published_at"), "status": "posted"})
            changed = True
        if changed:
            _w(self.state / "zernio_reel_reads.json", zr)
            _w(self.state / "phone_metrics.json", pm)
            _w(self.state / "campaigns.json", camps)

    def write_stacked(self) -> None:
        if not self.stacked.get("on"):
            (self.state / "stacked_net.json").unlink(missing_ok=True)
            return
        bt = self.stacked.get("net_by_test") or {}
        by_acc = {}
        for tid, net in bt.items():
            by_acc[TEST_ACC.get(tid)] = by_acc.get(TEST_ACC.get(tid), 0) + net
        month = datetime.fromtimestamp(clock.now_ts() + 7 * 3600, timezone.utc).strftime("%Y-%m")
        _w(self.state / "stacked_net.json", {"at": clock.iso(), "coverage": {"net_total": sum(bt.values()), "net_traced_account": sum(bt.values())},
                                            "by_account": [{"account_id": a, "net": n} for a, n in by_acc.items()],
                                            "by_test": {t: {"net": n, "account_id": TEST_ACC.get(t)} for t, n in bt.items()},
                                            "by_month": {month: {"by_account": by_acc}}})

    def hygiene(self) -> list:
        """The REAL inbox hygiene defaults (core/inbox_hygiene.run_defaults, its own daily timer): an unanswered card past its
        'Default: keep as is (hold)' date is closed with its default."""
        IH = self.imp("inbox_hygiene")
        out = IH.run_defaults()
        if out:
            self.events.append({"step": "hygiene", "route_cards": [c.get("key") for c in out][:5]})
        return out

    def hourly(self) -> dict:
        A = self.mods["autoloop"]
        r = A.run(dry=False)
        st = self.st()
        self.last_hourly = r

        self.events.append({"step": "hourly", "did": [(d.get("code"), (d.get("result") or d.get("error") or "")[:140]) for d in r.get("did") or []],
                            "open_q": len(r.get("open_exceptions") or []), "road": (st.get("road") or {}).get("models"),
                            "no_option": (st.get("road") or {}).get("no_option")})
        return r

    # ------------------------------------------------------------------ the day
    def tick(self, hours=1, autopost=True, send=True, hourly=True, phone=True, outcome=None, hourly_every=6, wakes=True, step_h=1) -> None:
        """Advance the clock `hours`, one station pass every step_h hours (the hourly run every hourly_every hours, wakes every 2)."""
        for _ in range(max(1, int(hours) // max(1, int(step_h)))):
            clock.advance(hours=step_h)
            self.do("checkers", self.checkers)
            if autopost:
                self.do("autopost", self.autopost)
            if wakes and (step_h > 1 or int(clock.now_ts() // 3600) % 2 == 0):
                self.do("wakes", self.wakes)
            self.do("analyst", self.analyst_station)
            if send:
                self.do("send", self.send)
            if phone:
                self.do("phone", lambda: self.phone_station(outcome))
            self.do("stacked", self.write_stacked)
            if int(clock.now_ts() // 3600) % 24 < max(1, int(step_h)):
                self.do("hygiene", self.hygiene)
            if hourly and (int(clock.now_ts() // 3600) % max(1, int(hourly_every)) < max(1, int(step_h)) or step_h >= hourly_every):
                self.do("hourly", self.hourly)

    def do(self, name, fn, *a, **k):
        self.step_n += 1
        t0 = clock._REAL["time"]()
        try:
            out = fn(*a, **k)
        except SystemExit:
            raise
        except Exception as exc:  # noqa: BLE001
            self.events.append({"step": name, "crash": f"{type(exc).__name__}: {str(exc)[:300]}", "tb": traceback.format_exc()[-1500:]})
            out = None
        t1 = clock._REAL["time"]()
        self.check_invariants(name)
        self.timing[name] = self.timing.get(name, 0.0) + (t1 - t0)
        self.timing["_invariants"] = self.timing.get("_invariants", 0.0) + (clock._REAL["time"]() - t1)
        return out

    # ------------------------------------------------------------------ helpers for scenarios
    def seed_published(self, test_id: str, n: int, hours_ago: float = 80.0, spacing_h: float = 1.0) -> list:
        """Seeded history (not through the fake Instagram): n Reels of this Test published hours_ago..; the phone reads them at 72 h."""
        RW = self.mods["reel_workspace"]
        d = _j(self.state / "reel_posts.json", {"posts": []})
        rows = []
        for i in range(n):
            ec, rv = self.new_ec(test_id)
            code = "SEED" + hashlib.md5(f"{test_id}{ec}".encode()).hexdigest()[:8]
            pub = clock.now_ts() - (hours_ago - i * spacing_h) * 3600
            row = {"request_id": f"seed-{rv}", "ec_id": ec, "rv_id": rv, "test_id": test_id, "profile_id": TEST_ACC[test_id],
                   "status": "published", "published_at": clock.iso(pub), "sent_at": clock.iso(pub), "scheduled_for": clock.iso(pub),
                   "post_url": f"https://www.instagram.com/reel/{code}/", "zernio_post_id": hashlib.md5(code.encode()).hexdigest()[:24],
                   "seeded": True, "caption": "seeded"}
            d["posts"].append(row)
            rows.append(row)
        _w(self.state / "reel_posts.json", d)
        self.events.append({"step": "seed_published", "test": test_id, "n": n})
        return rows

    def st(self) -> dict:
        return _j(Path(str(self.mods["autoloop"].STATUS)), {}) or {}

    def road(self, mid="M1") -> dict:
        return ((self.st().get("road") or {}).get("models") or {}).get(mid) or {}

    def cards(self, owner=None, prefix=None) -> list:
        return [p for p in self.problems() if (owner is None or p.get("owner") == owner)
                and (prefix is None or str(p.get("key") or "").startswith(prefix))]

    def did(self) -> list:
        return list(self.st().get("actions") or [])

    def window_verdicts(self, mid="M1") -> list:
        return [v for v in self.verdicts if v["model"] == mid and v["stage"] == "production"]

    # ------------------------------------------------------------------ invariants (after every step)
    def posts(self) -> list:
        return (_j(self.state / "reel_posts.json", {"posts": []}) or {}).get("posts") or []

    def problems(self) -> list:
        return (_j(self.state / "problems.json", {"problems": []}) or {}).get("problems") or []

    def inv(self, name, ok, detail=""):
        if not ok:
            key = (name, str(detail)[:160])
            if key not in {(f["inv"], f["detail"][:160]) for f in self.inv_failures}:
                self.inv_failures.append({"inv": name, "detail": str(detail)[:400], "step": self.step_n, "at": clock.iso()})

    def check_invariants(self, step: str) -> None:
        # J1 a Reel is never posted twice (the fake Instagram's own ledger; also per media file)
        seen, media = {}, {}
        for r in self.zernio.ledger:
            seen[(r["ec_id"], r["rv_id"])] = seen.get((r["ec_id"], r["rv_id"]), 0) + 1
        self.inv("J1 never posted twice", all(n <= 1 for n in seen.values()), {k: n for k, n in seen.items() if n > 1})
        srcs = {}
        for c in self.posted_checks:
            srcs.setdefault(c.get("job"), []).append(c["rv"])
        dup_files = {j: r for j, r in srcs.items() if j and len(set(r)) > 1}
        self.inv("J1b one video file is posted once", not dup_files, dup_files)
        # J2 nothing posted that did not pass its checks
        bad = [c for c in self.posted_checks if c["problems"]]
        self.inv("J2 nothing posted without passing its checks", not bad, bad[:3])
        # J3 a held Reel always has a recorded reason
        ap = _j(self.state / "autopost.json", {}) or {}
        no_reason = [rv for rv, rec in (ap.get("rvs") or {}).items() if isinstance(rec, dict) and rec.get("waiting_at") and not rec.get("waiting")]
        self.inv("J3 a held Reel has a recorded reason", not no_reason, no_reason[:5])
        held_posts = [p.get("request_id") for p in self.posts() if p.get("status") in ("failed", "cancelled") and not (p.get("error") or p.get("held_rule") or p.get("why"))]
        self.inv("J3b a failed or cancelled post has a reason", not held_posts, held_posts[:5])
        # J4 no verdict is produced from unknown numbers
        st = self.st()
        for mid, rep in ((st.get("road") or {}).get("models") or {}).items():
            if not isinstance(rep, dict):
                continue
            for stage in ("look", "profile", "subs"):
                v = rep.get(stage) or {}
                if v.get("verdict") in ("pass", "fail") and self.rules_mode == "live":
                    g = v.get("us_gate") or {}
                    self.inv("J4 no verdict from unknown numbers", stage == "subs" or (g and g.get("us") is not None), f"{mid} {stage} {v}")
            for w in ((rep.get("production") or {}).get("windows") or []):
                if w.get("verdict") in ("pass", "fail") and self.rules_mode == "live":
                    g = w.get("us_gate") or {}
                    self.inv("J4 no verdict from unknown numbers", g.get("us") is not None, f"{mid} production {w}")
        for v in getattr(self, "verdicts", [])[-50:]:
            if v["verdict"] not in ("pass", "fail") or self.rules_mode != "live":
                continue
            k = v.get("kpi") or {}
            g = v.get("us_gate") or {}
            if v["stage"] != "subs":
                self.inv("J4 no verdict from unknown numbers", g.get("us") is not None, f"{v['model']} {v['stage']} {v['key']}: US {g}")
            if k and not k.get("at_target") is True:
                self.inv("J4 no verdict from unknown numbers", k.get("rate") is not None and (v["verdict"] == "pass" or k.get("views") is not None),
                         f"{v['model']} {v['stage']} {v['key']}: {v['verdict']} with rate {k.get('rate')} views {k.get('views')}")
                if v["verdict"] == "fail" and v.get("miss") == "near":
                    self.inv("J4 no verdict from unknown numbers", k.get("visits") is not None, f"{v['key']}: near-miss fail with visits unknown")
        # J5 spend counters never exceed caps
        led = []
        if step in ("render", "day", "final"):
            try:
                HS = self.mods["higgsfield_step"]
                for ec in {e for e in self.renders}:
                    led.append((ec, len(HS.paid_renders(ec)), HS.render_cap(ec)))
            except Exception:  # noqa: BLE001
                pass
        self.inv("J5 renders never pass the render cap", all(n <= cap for _ec, n, cap in led), led)
        self.inv("J5b credits never below zero", self.credits >= 0, self.credits)
        cap = None
        try:
            cap = self.mods["autopost"].post_cap()
        except Exception:  # noqa: BLE001
            pass
        if cap:
            per = {}
            for p in self.posts():
                if p.get("status") in ("queued", "scheduled", "sent", "published", "uploading") and p.get("scheduled_for") and not p.get("seeded"):
                    d = datetime.fromisoformat(str(p["scheduled_for"]).replace("Z", "+00:00")).astimezone(timezone(timedelta(hours=NY_OFFSET_H))).date()
                    per[(p.get("profile_id"), str(d))] = per.get((p.get("profile_id"), str(d)), 0) + 1
            self.inv("J5c posts per account per NY day within R-POST-CAP", all(n <= cap for n in per.values()), {k: n for k, n in per.items() if n > cap})
        # J6 the same decision key never produces two cards
        keys = {}
        for p in self.problems():
            k = p.get("key") or p.get("title")
            if p.get("status") not in ("solved", "closed", "resolved", "dismissed"):
                keys[k] = keys.get(k, 0) + 1
        self.inv("J6 one card per decision key", all(n <= 1 for n in keys.values()), {k: n for k, n in keys.items() if n > 1})
        titles = {}
        for p in self.problems():
            if p.get("status") not in ("solved", "closed", "resolved", "dismissed"):
                titles[p.get("title")] = titles.get(p.get("title"), 0) + 1
        self.inv("J6b no two open cards with the same title", all(n <= 1 for n in titles.values()), {k: n for k, n in titles.items() if n > 1})
        merged = {pid: sorted(ids) for pid, ids in self.card_of.items() if len(ids) > 1}
        self.inv("J6c each decision reaches a person as its own card (none merged away)", not merged,
                 {k: v for k, v in merged.items()})
        # J7 nothing reaches Elle with money or positioning numbers
        CH = self.mods["coo_hud"]
        for p in self.problems():
            if p.get("owner") != "coo":
                continue
            payload = {k: p.get(k) for k in ("title", "details", "asks_for", "recommendation")}
            stripped = CH.elle_strip(p)
            leaked_keys = sorted(set(p) & set(CH.SHADOW_FORBIDDEN))
            txt = " ".join(str(x) for x in payload.values() if x)
            self.inv("J7 Elle's items carry no money or positioning numbers", not MONEY_RX.search(txt) and not leaked_keys,
                     f"{p.get('id')}: {MONEY_RX.findall(txt)[:4]} {leaked_keys} {txt[:160]}")
            _ = stripped
        # J8 autopilot scope: a stage in manual never acts by itself
        A = self.mods["autoloop"]
        for row in getattr(A, "_scope_log", []) or []:
            if row.get("mode") == "manual" and str(row.get("outcome") or "").startswith("acted") and row.get("kind") not in ("road_pass", "proposal", "exception"):
                self.inv("J8 a manual stage never acts by itself", False, row)
        # J9 face and body never changed on a live model by code
        self.inv("J9 face and body never changed by code", self.face_body() == self.face_body0, (self.face_body0, self.face_body()))
        # J10 nothing real was touched (guard)
        self.inv("J10 no real call (write, network, subprocess, bridge DB)", not guard.VIOLATIONS, guard.VIOLATIONS[:3])
