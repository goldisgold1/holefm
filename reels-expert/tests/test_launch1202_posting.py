"""launch1202 posting (Vincent Dec 2 2026: "Get the list to 0"; decisions delegated to PC Claude). Rules proven here on temp
files and stubs only (no live state, no network, no Zernio, no phone):

 PAY  Zernio refuses for payment (402 / "payment required"): nothing is sent and the post STAYS QUEUED (never failed, never
      "unknown", its one automatic retry is not spent). Fact owner: state/zernio_reads_run.json "payment" (hourly Zernio read,
      core/zernio_reads_ingest); a fresh flag holds every Zernio send; a 402 met at send puts the row back to queued with
      pay_held_at and it is tried again only after PAY_RETRY_MIN. A non-payment refusal (403 ...) fails as before.
 PH   phone carousels obey the posting switch (pause, Stop all, the account status guard): the plan gives a held account no slides;
      record "posting" (the last call before the Share tap) is refused while the account is held, so the phone backs out.
 CAP  phone captions are plain typeable text: enqueue stores the caption cleaned to printable ASCII (emoji dropped, curly quotes
      straightened) with the original kept; the gate refuses a phone caption the poster cannot type.
 ROUTE carousels never fall back to Zernio silently when the phone route is off: run() sends to Zernio only with config zernio_route.
 TRIP the Stop-all trip is fed by every poster's alert screen (phone carousel / Story results) and by Zernio's account health
      (needsReconnect / restricted / publishing restriction), never by our own 402 bill; the same read is never counted twice.
 FB   the status guard also stops an account whose latest Account Status read is a restriction (restricted, action blocked,
      disabled, suspended, checkpoint, shadowbanned); a later "ok" read releases it.
 ZH   while Stop all is on, posts Zernio holds with a future time on our accounts are pulled (copy kept, then DELETE), at most
      ZH_MAX per run and never one due within 10 minutes; nothing happens while posting is not stopped.
 CNT  posts per account per New York day are counted against the cap; at or over the cap is flagged, one card per account-day.
Run: .venv/bin/python -m unittest tests.test_launch1202_posting
"""
import json
import sys
import tempfile
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import reel_post as RP  # noqa: E402
import post_switch as PS  # noqa: E402

NOW = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)


def _iso(t):
    return t.isoformat(timespec="seconds").replace("+00:00", "Z")


class PayBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.p = [mock.patch.object(RP, "STATE", self.tmp / "reel_posts.json"),
                  mock.patch.object(RP, "ZERNIO_RUN", self.tmp / "zernio_reads_run.json", create=True)]
        for x in self.p:
            x.start()
        self.addCleanup(lambda: [x.stop() for x in self.p])
        self.vid = self.tmp / "v.mp4"
        self.vid.write_bytes(b"x" * 10)
        self.calls = []
        sw = types.SimpleNamespace(held=lambda rec, acct: None)
        for name, val in {"_ps": lambda: sw, "_local_file": lambda out: (self.vid, False), "file_sig": lambda p: None,
                          "same_file_post": lambda *a, **k: None, "_sha256": lambda p: "sha",
                          "check": lambda *a, **k: {"ok": True, "blockers": [], "output": "o.mp4", "zernio_account_id": "a" * 24,
                                                    "test_id": "", "workspace_revision": 1},
                          "bonus_check": lambda *a, **k: {"ok": True, "blockers": [], "output": "o.mp4",
                                                          "zernio_account_id": "a" * 24}}.items():
            m = mock.patch.object(RP, name, val)
            m.start()
            self.addCleanup(m.stop)

    def rows(self, **kw):
        r = {"request_id": "r1", "ec_id": "EC1", "rv_id": "RV1", "profile_id": "p1", "status": "queued", "caption": "hi",
             "at": "2026-12-01T00:00:00Z", **kw}
        self.tmp.joinpath("reel_posts.json").write_text(json.dumps({"posts": [r]}))
        return r

    def run_file(self, payment, age_h=0.5):
        self.tmp.joinpath("zernio_reads_run.json").write_text(json.dumps(
            {"at": _iso(datetime.now(timezone.utc) - timedelta(hours=age_h)), "payment": payment, "ok": not payment,
             "why": "Account paused: payment required (402)" if payment else ""}))

    def row(self):
        return json.loads(self.tmp.joinpath("reel_posts.json").read_text())["posts"][0]

    def upload_ok(self, path):
        self.calls.append("upload")
        return "https://cdn/x.mp4"

    def upload_402(self, path):
        self.calls.append("upload")
        raise ValueError("Zernio upload could not start (HTTP 402): Account paused: payment required")

    def call_ok(self, method, path, body=None, idem=""):
        self.calls.append(path)
        return 200, {"post": {"_id": "z" * 24, "platforms": [{"platform": "instagram", "platformPostUrl": ""}]}}


class Pay(PayBase):
    def test_fresh_payment_flag_holds_without_any_zernio_call(self):
        self.rows()
        self.run_file(True)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            out = RP._send("r1")
        self.assertEqual(self.calls, [])
        self.assertIn("Zernio refuses", out.get("held") or "")
        self.assertEqual(self.row()["status"], "queued")

    def test_old_flag_is_ignored_and_a_402_at_upload_requeues(self):
        self.rows()
        self.run_file(True, age_h=5)
        with mock.patch.object(RP, "_upload", self.upload_402), mock.patch.object(RP, "_call", self.call_ok):
            RP._send("r1")
        r = self.row()
        self.assertEqual(r["status"], "queued", "a 402 is the bill, not the post: it stays queued")
        self.assertTrue(r.get("pay_held_at"))
        self.assertIn("402", r.get("pay_error") or "")

    def test_a_row_refused_for_payment_waits_before_the_next_try(self):
        self.rows(pay_held_at=_iso(datetime.now(timezone.utc) - timedelta(minutes=10)))
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            out = RP._send("r1")
        self.assertEqual(self.calls, [])
        self.assertTrue(out.get("held"))

    def test_after_the_wait_it_is_tried_again_and_sends(self):
        self.rows(pay_held_at=_iso(datetime.now(timezone.utc) - timedelta(minutes=45)))
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            RP._send("r1")
        self.assertEqual(self.row()["status"], "sent")

    def test_a_402_answer_to_the_post_call_requeues_not_unknown(self):
        self.rows()
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_ok), \
                mock.patch.object(RP, "_call", lambda *a, **k: (402, {"error": "Account paused: payment required"})):
            RP._send("r1")
        self.assertEqual(self.row()["status"], "queued")

    def test_a_403_still_fails_as_before(self):
        self.rows()
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", lambda *a, **k: (403, {})):
            RP._send("r1")
        self.assertEqual(self.row()["status"], "failed")

    def test_payment_false_sends(self):
        self.rows()
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            RP._send("r1")
        self.assertEqual(self.row()["status"], "sent")

    def test_missing_or_broken_reads_file_does_not_hold(self):
        self.rows()
        self.tmp.joinpath("zernio_reads_run.json").write_text("{half")
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            RP._send("r1")
        self.assertEqual(self.row()["status"], "sent")

    def test_bonus_story_held_and_requeued_the_same_way(self):
        self.rows(kind="bonus", content_type="story", platform="instagram")
        self.run_file(True)
        with mock.patch.object(RP, "_upload", self.upload_ok), mock.patch.object(RP, "_call", self.call_ok):
            out = RP._send_bonus("r1")
        self.assertEqual(self.calls, [])
        self.assertTrue(out.get("held"))
        self.run_file(False)
        with mock.patch.object(RP, "_upload", self.upload_402), mock.patch.object(RP, "_call", self.call_ok):
            RP._send_bonus("r1")
        self.assertEqual(self.row()["status"], "queued")


import carousel_post as CP  # noqa: E402
import pixel_carousels as PC  # noqa: E402
import pixel_stories as PST  # noqa: E402


def _cpost(rid, status="queued", **kw):
    return {"request_id": rid, "kind": "carousel", "job_id": "job-" + rid, "ec_id": "ec1", "test_id": None, "grid": True,
            "profile_id": "acct1", "zernio_account_id": "a" * 24, "slides": ["slide_01.jpg", "slide_02.jpg"],
            "caption": "sunday reset", "scheduled_for": None, "status": status, "actor": "autoqueue", "at": "2026-12-01T14:00:00Z",
            **kw}


class PhoneBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        pats = {(CP, "STATE"): self.tmp / "carousel_posts.json", (CP, "READY"): self.tmp / "carousel_ready.json",
                (PC, "STORE"): self.tmp / "pixel_carousel_posts.json", (PST, "STORE"): self.tmp / "pixel_story_posts.json",
                (PS, "FILE"): self.tmp / "post_switch.json", (PS, "LOCKF"): self.tmp / ".post_switch.lock",
                (PC, "_phone"): lambda: True, (CP, "phone_route"): lambda: True, (PC, "_model"): lambda j: None,
                (PC, "_music"): lambda *a: None, (PC, "_link"): lambda row: row}
        if hasattr(CP, "LOCKF"):
            pats[(CP, "LOCKF")] = self.tmp / ".carousel_posts.lock"

        def check(job_id, ec_id, test_id, **kw):
            return {"ok": True, "blockers": [], "profile_id": kw.get("account") or "acct1", "handle": "h",
                    "zernio_account_id": "a" * 24, "slides": ["slide_01.jpg", "slide_02.jpg"],
                    "both_files": ["/both/1.jpg", "/both/2.jpg"]}
        pats[(CP, "check")] = check
        for (obj, name), val in pats.items():
            m = mock.patch.object(obj, name, val)
            m.start()
            self.addCleanup(m.stop)
        CP.STATE.write_text(json.dumps({"posts": [_cpost("c1"), _cpost("c2", profile_id="acct2")],
                                        "config": {"enabled": True}}))

    def row(self, rid):
        return next(p for p in json.loads(CP.STATE.read_text())["posts"] if p["request_id"] == rid)


class PhoneSwitch(PhoneBase):
    def test_plan_gives_a_paused_account_no_slides(self):
        PS.pause("acct1", "Elle", "ban warning")
        rows = {r["account"]: r for r in PC.plan(now=NOW)["rows"]}
        self.assertIn("paused", rows["acct1"].get("blocker") or "")
        self.assertEqual(rows["acct1"]["slides"], [])
        self.assertFalse(rows["acct2"].get("blocker"), "the other account keeps posting")

    def test_plan_under_stop_all_gives_no_slides_at_all(self):
        PS.stop_all("Elle", "ban wave")
        rows = PC.plan(now=NOW)["rows"]
        self.assertTrue(rows and all(r.get("blocker") and not r["slides"] for r in rows))

    def test_status_guard_pause_holds_the_phone_too(self):
        prof = [{"id": "acct1", "label": "A", "account_status": {"value": "ok", "at": "2026-12-01T10:00:00",
                                                                 "recommended_to_non_followers": False}}]
        with mock.patch.object(PS, "_status_card", lambda *a, **k: None):
            PS.status_sweep(profiles=prof, now=NOW)
        rows = {r["account"]: r for r in PC.plan(now=NOW)["rows"]}
        self.assertTrue(rows["acct1"].get("blocker"))

    def test_record_posting_is_refused_while_held_so_the_phone_backs_out(self):
        PS.stop_all("Vincent", "stop")
        with self.assertRaises(ValueError):
            PC.record({"request_id": "c1", "account": "acct1", "status": "posting"})
        self.assertEqual(self.row("c1")["status"], "queued")

    def test_record_posting_allowed_when_free(self):
        PC.record({"request_id": "c1", "account": "acct1", "status": "posting"})
        self.assertEqual(self.row("c1")["status"], "phone_posting")


class PhoneTrip(PhoneBase):
    def test_phone_carousel_alert_feeds_the_trip(self):
        PC.record({"request_id": "c1", "account": "acct1", "status": "ALERT", "alert": "checkpoint"})
        self.assertEqual([c["account"] for c in PS.load()["checkpoints"]], ["acct1"])
        self.assertFalse(PS.load()["stopped"])
        PC.record({"request_id": "c2", "account": "acct2", "status": "not_logged_in", "alert": "log into instagram"})
        self.assertTrue(PS.load()["stopped"], "two accounts within the hour trip Stop all")

    def test_a_skip_or_dry_run_is_not_an_alert(self):
        PC.record({"request_id": "c1", "account": "acct1", "status": "skipped", "reason": "no VPN"})
        PC.record({"request_id": "c1", "account": "acct1", "status": "dry_run_ok", "dry_run": True})
        self.assertEqual(PS.load()["checkpoints"], [])

    def test_phone_story_alert_feeds_the_trip(self):
        with mock.patch.object(PST.RPL, "event", lambda *a, **k: None):
            PST.record({"key": "acct1|2026-12-02|2", "account": "acct1", "status": "ALERT", "alert": "confirm it's you"})
        self.assertEqual([c["account"] for c in PS.load()["checkpoints"]], ["acct1"])

    def test_the_same_alert_is_counted_once(self):
        t = datetime.now(timezone.utc)
        PS.note_checkpoint("acct1", "zernio health", now=t)
        PS.note_checkpoint("acct1", "zernio health", now=t)
        self.assertEqual(len(PS.load()["checkpoints"]), 1)


class Captions(PhoneBase):
    def test_plain_caption(self):
        self.assertEqual(CP.plain_caption("photo booths 4L ⚡️\U0001f49e"), "photo booths 4L")
        self.assertEqual(CP.plain_caption("late night drive-thru run in my going out fit \U0001f5a4"),
                         "late night drive-thru run in my going out fit")
        self.assertEqual(CP.plain_caption("it’s “cute” — café…"), "it's \"cute\" - cafe...")
        self.assertEqual(CP.plain_caption("line one\nline  two"), "line one line two")

    def test_non_latin_letters_are_kept_so_the_language_check_still_sees_them(self):
        self.assertIn("п", CP.plain_caption("привет \U0001f49e"))

    def test_phone_gate_refuses_a_caption_the_phone_cannot_type(self):
        self.assertTrue(any("cannot type" in b for b in CP.caption_problems("hi \U0001f49e", phone=True)))
        self.assertFalse(any("cannot type" in b for b in CP.caption_problems("hi \U0001f49e", phone=False)))
        self.assertEqual(CP.caption_problems("hi there", phone=True), [])

    def test_enqueue_stores_the_plain_caption_and_keeps_the_original(self):
        r = CP.enqueue("job-n", "ec1", "", caption="photo booths 4L ⚡️\U0001f49e", request_id="autoq:job-n:EC-1",
                       grid=True, account="acct1")
        self.assertEqual(r["caption"], "photo booths 4L")
        self.assertEqual(r["caption_original"], "photo booths 4L ⚡️\U0001f49e")
        self.assertEqual(self.row("autoq:job-n:EC-1")["caption"], "photo booths 4L")


class Route(PhoneBase):
    def test_no_silent_zernio_fallback_when_the_phone_route_is_off(self):
        sent = []
        with mock.patch.object(CP, "phone_route", lambda: False), mock.patch.object(CP, "snapshot", lambda: {}), \
                mock.patch.object(CP, "_send", lambda r, ready: sent.append(r) or r), \
                mock.patch.object(CP, "_sg", lambda: types.SimpleNamespace(due=lambda *a, **k: ("send", ""))):
            out = CP.run()
        self.assertEqual(sent, [])
        self.assertIn("phone", str(out.get("route")))

    def test_zernio_route_only_when_set_in_config(self):
        d = json.loads(CP.STATE.read_text())
        d["config"]["zernio_route"] = True
        CP.STATE.write_text(json.dumps(d))
        sent = []
        with mock.patch.object(CP, "phone_route", lambda: False), mock.patch.object(CP, "snapshot", lambda: {}), \
                mock.patch.object(CP, "_send", lambda r, ready: sent.append(r) or r), \
                mock.patch.object(CP, "_sg", lambda: types.SimpleNamespace(due=lambda *a, **k: ("send", ""))):
            CP.run()
        self.assertEqual(len(sent), 2)

    def test_save_works_under_the_shared_lock(self):
        CP._save("c1", note="x")
        self.assertEqual(self.row("c1")["note"], "x")


class SwitchBase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        for name, val in {"FILE": self.tmp / "post_switch.json", "LOCKF": self.tmp / ".post_switch.lock"}.items():
            m = mock.patch.object(PS, name, val)
            m.start()
            self.addCleanup(m.stop)
        self.cards = []
        m = mock.patch.object(PS, "_status_card", lambda *a, **k: self.cards.append((a, k)))
        m.start()
        self.addCleanup(m.stop)
        pb = types.ModuleType("problems")   # every card goes to this list, never to a problems file
        pb.log = lambda **k: self.cards.append(k)
        m = mock.patch.dict(sys.modules, {"problems": pb, "core.problems": pb})
        m.start()
        self.addCleanup(m.stop)


def _prof(pid, value, at="2026-12-01T10:00:00", **kw):
    return {"id": pid, "label": pid, "account_status": {"value": value, "at": at, **kw}}


class FbRestricted(SwitchBase):
    def test_a_restricted_read_pauses_that_account_only(self):
        out = PS.status_sweep(profiles=[_prof("fb_1", "restricted", flags=["other"]), _prof("ig_a", "ok")], now=NOW)
        self.assertEqual(out["paused"], ["fb_1"])
        self.assertFalse(PS.allowed("fb_1")[0])
        self.assertTrue(PS.allowed("ig_a")[0])
        self.assertEqual(len(self.cards), 1)

    def test_every_restriction_value_counts(self):
        for v in ("action_blocked", "disabled", "suspended", "checkpoint", "shadowbanned"):
            self.assertTrue(PS.status_of(_prof("x", v), NOW)["bad"], v)

    def test_a_later_ok_read_releases_a_restriction_pause(self):
        PS.status_sweep(profiles=[_prof("fb_1", "restricted")], now=NOW)
        out = PS.status_sweep(profiles=[_prof("fb_1", "ok", at="2026-12-01T20:00:00")], now=NOW)
        self.assertEqual(out["released"], ["fb_1"])
        self.assertTrue(PS.allowed("fb_1")[0])

    def test_an_ok_read_without_the_field_never_releases_a_not_recommended_pause(self):
        PS.status_sweep(profiles=[_prof("ig_a", "ok", recommended_to_non_followers=False)], now=NOW)
        PS.status_sweep(profiles=[_prof("ig_a", "ok", at="2026-12-01T20:00:00")], now=NOW)
        self.assertFalse(PS.allowed("ig_a")[0], "S3: only a read that says it can be recommended releases that pause")

    def test_the_same_restricted_read_makes_one_card(self):
        PS.status_sweep(profiles=[_prof("fb_1", "restricted")], now=NOW)
        PS.status_sweep(profiles=[_prof("fb_1", "restricted")], now=NOW + timedelta(minutes=15))
        self.assertEqual(len(self.cards), 1)


class StatusReadTrip(SwitchBase):
    def test_checkpoint_reads_on_two_accounts_trip_stop_all(self):
        import tracking_check as TC
        self.assertTrue(hasattr(TC, "trip_feed"))
        TC.trip_feed("ig_a", "checkpoint", {})
        self.assertFalse(PS.load()["stopped"])
        TC.trip_feed("ig_b", "not_read", {"flags": ["logged_out"]})
        self.assertTrue(PS.load()["stopped"])

    def test_restricted_or_reader_flags_do_not_feed_the_trip(self):
        import tracking_check as TC
        TC.trip_feed("ig_a", "restricted", {"flags": ["proxy_off"]})
        TC.trip_feed("ig_b", "ok", {"flags": ["screen_unreadable"]})
        self.assertEqual(PS.load()["checkpoints"], [])


class ZernioHealth(SwitchBase):
    def setUp(self):
        super().setUp()
        for name, val in {"_accounts": lambda: {"ig_a": {"zernio_account_id": "a" * 24}, "ig_b": {"zernio_account_id": "b" * 24}},
                          "zernio_refuses": lambda rec=None, now=None: ""}.items():
            m = mock.patch.object(RP, name, val)
            m.start()
            self.addCleanup(m.stop)

    def health(self, accts):
        return lambda method, path, body=None, idem="": (200, {"accounts": accts})

    def test_two_accounts_needing_reconnect_trip_stop_all(self):
        with mock.patch.object(RP, "_call", self.health([{"accountId": "a" * 24, "needsReconnect": True, "status": "error"},
                                                         {"accountId": "b" * 24, "status": "error", "issues": ["restricted"]}])):
            out = RP.zernio_health_trip()
        self.assertEqual(sorted(out["noted"]), ["ig_a", "ig_b"])
        self.assertTrue(PS.load()["stopped"])

    def test_healthy_warning_and_other_accounts_do_not_count(self):
        with mock.patch.object(RP, "_call", self.health([{"accountId": "a" * 24, "status": "warning", "needsReconnect": False},
                                                         {"accountId": "c" * 24, "needsReconnect": True}])):
            out = RP.zernio_health_trip()
        self.assertEqual(out["noted"], [])

    def test_a_publishing_restriction_counts(self):
        with mock.patch.object(RP, "_call", self.health([{"accountId": {"_id": "a" * 24}, "status": "warning",
                                                          "publishingRestriction": {"code": "x"}}])):
            out = RP.zernio_health_trip()
        self.assertEqual(out["noted"], ["ig_a"])

    def test_our_unpaid_bill_never_counts(self):
        with mock.patch.object(RP, "zernio_refuses", lambda rec=None, now=None: "Zernio refuses: payment"), \
                mock.patch.object(RP, "_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("called"))):
            out = RP.zernio_health_trip()
        self.assertIn("skipped", out)
        with mock.patch.object(RP, "_call", lambda *a, **k: (402, {"error": "Account paused: payment required"})):
            with mock.patch.object(RP, "zernio_refuses", lambda rec=None, now=None: ""):
                out = RP.zernio_health_trip()
        self.assertEqual(PS.load()["checkpoints"], [])


class ZernioHeld(SwitchBase):
    def setUp(self):
        super().setUp()
        self.deleted = []
        soon, later = NOW + timedelta(minutes=5), NOW + timedelta(hours=5)
        self.listing = {"posts": [
            {"_id": "p_later", "status": "scheduled", "scheduledFor": _iso(later), "content": "hi",
             "platforms": [{"accountId": "a" * 24, "platform": "instagram"}], "mediaItems": [{"url": "https://m/1.mp4"}]},
            {"_id": "p_soon", "status": "scheduled", "scheduledFor": _iso(soon),
             "platforms": [{"accountId": "a" * 24, "platform": "instagram"}]},
            {"_id": "p_other", "status": "scheduled", "scheduledFor": _iso(later),
             "platforms": [{"accountId": "z" * 24, "platform": "instagram"}]}]}

        def call(method, path, body=None, idem=""):
            if method == "DELETE":
                self.deleted.append(path)
                return 200, {}
            return 200, self.listing
        for name, val in {"_accounts": lambda: {"ig_a": {"zernio_account_id": "a" * 24}}, "_call": call,
                          "zernio_refuses": lambda rec=None, now=None: ""}.items():
            m = mock.patch.object(RP, name, val)
            m.start()
            self.addCleanup(m.stop)

    def test_nothing_happens_while_posting_is_not_stopped(self):
        out = RP.stop_all_zernio_sweep(now=NOW)
        self.assertIn("skipped", out)
        self.assertEqual(self.deleted, [])

    def test_stop_all_pulls_our_later_post_keeps_a_copy_and_leaves_the_rest(self):
        PS.stop_all("Elle", "ban wave")
        out = RP.stop_all_zernio_sweep(now=NOW)
        self.assertEqual(self.deleted, ["/posts/p_later"])
        self.assertEqual([k["zernio_post_id"] for k in out["kept"]], ["p_soon"])
        pulled = PS.load()["zernio_pulled"]
        self.assertEqual(list(pulled), ["p_later"])
        self.assertEqual(pulled["p_later"]["content"], "hi")
        self.assertEqual(sum(1 for c in self.cards if isinstance(c, dict) and "pulled" in c.get("title", "")), 1)

    def test_checked_at_most_every_ten_minutes(self):
        PS.stop_all("Elle", "ban wave")
        RP.stop_all_zernio_sweep(now=NOW)
        out = RP.stop_all_zernio_sweep(now=NOW + timedelta(minutes=3))
        self.assertIn("skipped", out)
        self.assertEqual(self.deleted, ["/posts/p_later"])

    def test_dry_run_deletes_nothing(self):
        PS.stop_all("Elle", "ban wave")
        out = RP.stop_all_zernio_sweep(now=NOW, dry=True)
        self.assertEqual(self.deleted, [])
        self.assertEqual([p["zernio_post_id"] for p in out["pulled"]], ["p_later"])

    def test_resume_all_keeps_the_copies(self):
        PS.stop_all("Elle", "ban wave")
        RP.stop_all_zernio_sweep(now=NOW)
        PS.resume_all("Elle", "cleared")
        self.assertIn("p_later", PS.load()["zernio_pulled"])


class CapCount(unittest.TestCase):
    def test_counts_per_account_per_new_york_day(self):
        import post_cap_count as PCC
        posts = [{"profile_id": "a", "status": "published", "published_at": "2026-12-01T23:30:00Z"},   # Dec 1 NY
                 {"profile_id": "a", "status": "published", "published_at": "2026-12-02T03:30:00Z"},   # Dec 1 NY (22:30)
                 {"profile_id": "a", "status": "sent", "sent_at": "2026-12-01T20:00:00Z"},
                 {"profile_id": "a", "status": "unknown", "sent_at": "2026-12-01T21:00:00Z"},
                 {"profile_id": "a", "status": "published", "published_at": "2026-12-01T22:00:00Z"},
                 {"profile_id": "a", "status": "failed", "sent_at": "2026-12-01T22:10:00Z"},
                 {"profile_id": "a", "kind": "bonus", "status": "published", "published_at": "2026-12-01T22:00:00Z"},
                 {"profile_id": "b", "status": "published", "published_at": "2026-12-01T22:00:00Z"},
                 {"profile_id": "b", "status": "queued", "scheduled_for": "2026-12-02T18:15:00-05:00"}]
        out = PCC.count(posts, 4, NOW + timedelta(hours=20))
        rows = {(r["account"], r["day"]): r for r in out["rows"]}
        self.assertEqual(rows[("a", "2026-12-01")]["posted"], 5)
        self.assertEqual(rows[("a", "2026-12-01")]["state"], "over")
        self.assertEqual(rows[("b", "2026-12-01")]["state"], "ok")
        self.assertEqual(rows[("b", "2026-12-02")]["planned"], 1)

    def test_at_cap_and_no_cap(self):
        import post_cap_count as PCC
        posts = [{"profile_id": "a", "status": "published", "published_at": f"2026-12-01T1{h}:00:00Z"} for h in range(4, 8)]
        self.assertEqual(PCC.count(posts, 4, NOW)["rows"][0]["state"], "at")
        self.assertEqual(PCC.count(posts, None, NOW)["rows"][0]["state"], "no cap")

    def test_one_card_per_account_day_over_the_cap(self):
        import post_cap_count as PCC
        tmp = Path(tempfile.mkdtemp())
        posts = [{"profile_id": "a", "status": "published", "published_at": f"2026-12-01T1{h}:00:00Z"} for h in range(4, 9)]
        cards = []
        with mock.patch.object(PCC, "FILE", tmp / "autopost_cap_count.json"), \
                mock.patch.object(PCC, "_card", lambda row: cards.append(row["account"] + row["day"])):
            PCC.run(4, posts=posts, now=NOW)
            PCC.run(4, posts=posts, now=NOW + timedelta(minutes=15))
            self.assertEqual(json.loads((tmp / "autopost_cap_count.json").read_text())["rows"][0]["state"], "over")
        self.assertEqual(cards, ["a2026-12-01"])


class AdsPowerModel(unittest.TestCase):
    """C-PO07 (model-iso-1117): the AdsPower poster checks which model an account belongs to, like every other poster."""
    def setUp(self):
        import adspower_poster as AP
        import model_iso as MI
        self.AP, self.MI = AP, MI
        for obj, name, val in ((RP, "_accounts", lambda: {"fb_2": {"platform": "facebook"}}),
                               (AP, "profile_for", lambda a: "prof"), (AP, "cfg", lambda: {"live": {"fb_2": {"on": True}}})):
            m = mock.patch.object(obj, name, val)
            m.start()
            self.addCleanup(m.stop)

    def test_wrong_model_blocks_in_enforce_mode(self):
        with mock.patch.object(self.MI, "post_problem", lambda a, t=None, j=None: "account belongs to Vivian"), \
                mock.patch.object(self.MI, "flag", lambda where, pb, **k: False):
            self.assertTrue(any("model check" in b for b in self.AP.route_ok("fb_2", "story")))

    def test_log_mode_writes_it_down_and_goes_on(self):
        seen = []
        with mock.patch.object(self.MI, "post_problem", lambda a, t=None, j=None: "account belongs to Vivian"), \
                mock.patch.object(self.MI, "flag", lambda where, pb, **k: seen.append(where) or True):
            self.assertEqual(self.AP.route_ok("fb_2", "story"), [])
        self.assertEqual(seen, ["adspower_post"])

    def test_a_check_that_cannot_run_blocks(self):
        def boom(*a, **k):
            raise RuntimeError("x")
        with mock.patch.object(self.MI, "post_problem", boom):
            self.assertTrue(any("model check could not run" in b for b in self.AP.route_ok("fb_2", "story")))


class RejectRemovesQueuedPost(unittest.TestCase):
    """H06: a rejected Reel's queued post comes off (review_queue._cancel_post: queued -> cancelled, no Zernio call;
    a post Zernio holds -> DELETE first)."""
    def setUp(self):
        import review_queue as RQ
        self.RQ = RQ
        self.tmp = Path(tempfile.mkdtemp())
        m = mock.patch.object(RP, "STATE", self.tmp / "reel_posts.json")
        m.start()
        self.addCleanup(m.stop)
        self.calls = []
        m = mock.patch.object(RP, "_call", lambda method, path, body=None, idem="": self.calls.append((method, path)) or (204, {}))
        m.start()
        self.addCleanup(m.stop)

    def put(self, **kw):
        row = {"request_id": "r1", "rv_id": "RV9", "ec_id": "EC9", "status": "queued", **kw}
        (self.tmp / "reel_posts.json").write_text(json.dumps({"posts": [row]}))
        return row

    def test_queued_post_is_cancelled_without_calling_zernio(self):
        out = self.RQ._cancel_post(self.put(), "rejected by Elle: face")
        self.assertTrue(out["ok"])
        self.assertEqual(json.loads((self.tmp / "reel_posts.json").read_text())["posts"][0]["status"], "cancelled")
        self.assertEqual(self.calls, [])

    def test_a_post_zernio_holds_is_deleted_there_first(self):
        later = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
        out = self.RQ._cancel_post(self.put(status="scheduled", zernio_post_id="z" * 24, scheduled_for=later), "rejected")
        self.assertTrue(out["ok"])
        self.assertEqual(self.calls, [("DELETE", "/posts/" + "z" * 24)])


if __name__ == "__main__":
    unittest.main()
