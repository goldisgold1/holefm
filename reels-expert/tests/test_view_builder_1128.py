"""vb1128 (Vincent Nov 28: "ok do it"). The slow HUD reads are built by core/view_builder.py in its own process (reels-viewbuild.timer)
and written to state/viewcache/<view>.<person>.json; reels-dash serves a fresh file first. Measured before: after a restart
/api/today/v1 > 45 s, /api/calendar/v1 16-46 s, /api/bank/v1 up to 90 s; warm 0.1-0.3 s. Rules (each one is broken on purpose once):
 B1 a fresh file (< 5 min) is served by the real route without building, with data_age_s
 B2 a stale file falls back to the live build
 B3 a save by that person after the file's build started bypasses it (also after a restart); a newer file is served again
 B4 a person's file is only ever served to that same person (Elle never gets Vincent's; not signed in gets none)
 B5 the builder lock: a second run while one is going does nothing
 B6 one view failing or hanging never stops the others
 B7 an atomic write never leaves a half-written file (a reader never sees broken JSON)
 B8 the file answer is the route's own answer, byte for byte apart from data_age_s
All paths are temp; the real state/viewcache is never touched."""
import datetime as _dt
import fcntl
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]
from dashboard import app  # noqa: E402
import view_builder as VB  # noqa: E402

TODAY = VB.ict_today()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vc = Path(self.tmp.name) / "viewcache"
        self.vc.mkdir()
        self.calls = []

        def stub(name, person, q):
            self.calls.append((name, person))
            return {"ok": True, "live": True, "who": person, "view": name}, 200
        self.patches = [mock.patch.object(app, "VC_DIR", self.vc), mock.patch.object(app, "_VC_SAVES_FILE", self.vc / "_saves.json"),
                        mock.patch.object(app, "_VC_SAVED", {}), mock.patch.object(app, "_DASH_PASS", ""),
                        mock.patch.object(app, "_view_build", stub),
                        mock.patch.object(app.Handler, "_ops_person", lambda h: h.headers.get("X-Test-Person") or None)]
        for p in self.patches:
            p.start()
        app._SWR.clear()
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        for p in reversed(self.patches):
            p.stop()
        app._SWR.clear()
        self.tmp.cleanup()

    def get(self, path, person):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}{path}", headers={"X-Test-Person": person or ""})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def put(self, name, person, data, q=None, age=0.0, started_age=None):
        now = time.time()
        VB.write_view(self.vc, name, person, q, data, 200, started_at=now - (age if started_age is None else started_age),
                      built_at=now - age, build_s=1.0, saved_seen=0.0)


class Serve(Base):
    def test_b1_fresh_file_served_without_building(self):
        self.put("today", "Vincent", {"ok": True, "from": "file", "who": "Vincent"})
        code, body = self.get("/api/today/v1", "Vincent")
        d = json.loads(body)
        self.assertEqual((code, d.get("from")), (200, "file"), d)
        self.assertEqual(self.calls, [], "a fresh file must be served without a build")
        self.assertIn("data_age_s", d)
        self.assertLess(d["data_age_s"], 5)
        for path, name in (("/api/decide/v1", "decide"), ("/api/bank/v1", "bank"), ("/api/chain/v1", "chain"), ("/api/model-sheet/v1", "sheet")):
            self.put(name, "Elle", {"ok": True, "from": "file", "view": name})
            self.assertEqual(json.loads(self.get(path, "Elle")[1]).get("from"), "file", path)
        self.put("calendar", "Elle", {"from": "file", "lanes": []}, q={"start": [TODAY], "end": [TODAY]})
        self.assertEqual(json.loads(self.get(f"/api/calendar/v1?start={TODAY}&end={TODAY}", "Elle")[1]).get("from"), "file")
        self.assertEqual(self.calls, [])

    def test_b2_stale_file_falls_back_to_live(self):
        self.put("today", "Vincent", {"ok": True, "from": "file"}, age=VB.FRESH_S + 30)
        d = json.loads(self.get("/api/today/v1", "Vincent")[1])
        self.assertTrue(d.get("live"), d)
        self.assertEqual(self.calls, [("today", "Vincent")])
        # another day's calendar (or another range) never gets today's file
        self.put("calendar", "Vincent", {"from": "file"}, q={"start": [TODAY], "end": [TODAY]})
        with mock.patch("calendar_board.http", lambda m, p, q, b, who: ("json", {"live": True}, 200)):
            self.assertTrue(json.loads(self.get("/api/calendar/v1?start=2020-01-01&end=2020-01-01", "Vincent")[1]).get("live"))
            self.assertEqual(json.loads(self.get(f"/api/calendar/v1?start={TODAY}&end={TODAY}", "Vincent")[1]).get("from"), "file")

    def test_b3_save_after_build_bypasses_the_file(self):
        self.put("today", "Vincent", {"ok": True, "from": "file"}, age=2)
        self.put("today", "Elle", {"ok": True, "from": "file"}, age=2)
        app._swr_after_post("Vincent")   # what every page save (POST) by Vincent runs
        d = json.loads(self.get("/api/today/v1", "Vincent")[1])
        self.assertTrue(d.get("live"), "a file built before Vincent's save was served to him")
        self.assertEqual(json.loads(self.get("/api/today/v1", "Elle")[1]).get("from"), "file", "Elle did not save; her file stays good")
        # after a restart the save is still known (the in-memory copy is gone, the file is read back)
        app._SWR.clear()
        app._VC_SAVED.clear()
        app._vc_load_saves()
        self.assertTrue(json.loads(self.get("/api/today/v1", "Vincent")[1]).get("live"), "a restart forgot the save")
        time.sleep(0.02)
        self.put("today", "Vincent", {"ok": True, "from": "newer-file"}, age=0, started_age=0)   # the builder ran after the save
        self.assertEqual(json.loads(self.get("/api/today/v1", "Vincent")[1]).get("from"), "newer-file")

    def test_b3b_a_real_post_marks_the_save(self):
        if app._OC is None:
            self.skipTest("POST hook not installed")
        self.put("decide", "Vincent", {"ok": True, "from": "file"}, age=2)
        real_after = app._swr_after_post

        def late_after(person):   # the after-save hook runs once the answer is already sent: here it is late on purpose
            time.sleep(1.5)
            real_after(person)
        self.patches.append(mock.patch.object(app, "_swr_after_post", late_after))
        self.patches[-1].start()
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_address[1]}/api/vb1128-no-such-route", data=b"{}", method="POST",
                                     headers={"X-Test-Person": "Vincent", "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=20).read()
        except urllib.error.HTTPError:
            pass
        self.assertTrue(json.loads(self.get("/api/decide/v1", "Vincent")[1]).get("live"), "a POST did not mark Vincent's save")

    def test_b4_elle_never_gets_vincents_file(self):
        self.put("today", "Vincent", {"ok": True, "from": "file", "secret": "vincent-only"})
        self.assertEqual(json.loads(self.get("/api/today/v1", "Vincent")[1]).get("secret"), "vincent-only", "healthy case: the owner gets it")
        body = self.get("/api/today/v1", "Elle")[1]
        self.assertNotIn(b"vincent-only", body)
        self.assertEqual(self.calls, [("today", "Elle")])
        # a file under Elle's name that holds Vincent's answer is refused too
        (self.vc / "today.Elle.json").write_bytes((self.vc / "today.Vincent.json").read_bytes())
        app._SWR.clear()
        self.assertNotIn(b"vincent-only", self.get("/api/today/v1", "Elle")[1])
        # not signed in: never a file
        self.assertNotIn(b"vincent-only", self.get("/api/today/v1", None)[1])
        self.assertIsNone(app._vc_read("today", "../today.Vincent", None))

    def test_b8_file_answer_matches_the_route_byte_for_byte(self):
        val = {"ok": True, "when": _dt.datetime(2026, 11, 28, 9, 30), "name": "Ellé · 🌙", "n": 0.1 + 0.2, "rows": [{"a": None}, [1, 2]]}
        with mock.patch.object(app, "_view_build", lambda n, p, q: (dict(val), 200)):
            live = json.loads(self.get("/api/bank/v1", "Vincent")[1])
            app._SWR.clear()
            res = {}
            VB.run(out_dir=self.vc, lock_path=self.vc / ".lock", build=lambda n, p, q: (dict(val), 200), people=("Vincent",),
                   views=[("bank", {})], log=lambda m: None, result=res)
            fromfile = json.loads(self.get("/api/bank/v1", "Vincent")[1])
        live.pop("data_age_s")
        fromfile.pop("data_age_s")
        self.assertEqual(json.dumps(live, ensure_ascii=False), json.dumps(fromfile, ensure_ascii=False))


class Builder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.vc = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_b5_lock_prevents_overlap(self):
        calls = []
        lock = self.vc / ".lock"
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)   # a run is going
        try:
            out = VB.run(out_dir=self.vc, lock_path=lock, build=lambda n, p, q: (calls.append(n), ({"ok": True}, 200))[1], log=lambda m: None)
        finally:
            os.close(fd)
        self.assertTrue(out.get("skipped"), out)
        self.assertEqual(calls, [], "a second run built while the first was going")
        out = VB.run(out_dir=self.vc, lock_path=lock, build=lambda n, p, q: (calls.append(n), ({"ok": True}, 200))[1], log=lambda m: None)
        self.assertFalse(out.get("skipped"), "healthy case: with no run going it builds")
        self.assertTrue(calls)

    def test_b6_one_view_failing_does_not_block_others(self):
        def build(name, person, q):
            if name == "decide":
                raise RuntimeError("boom")
            if name == "bank":
                time.sleep(3)   # hangs past the cap
            return {"ok": True, "v": name, "who": person}, 200
        lines = []
        t0 = time.time()
        out = VB.run(out_dir=self.vc, lock_path=self.vc / ".lock", build=build, cap_s=0.5, log=lines.append)
        self.assertLess(time.time() - t0, 2.9 * 2, "the hung view was waited out")
        for p in VB.PEOPLE:
            for name in ("today", "chain", "sheet", "calendar"):
                self.assertTrue((self.vc / f"{name}.{p}.json").exists(), f"{name}.{p} was not built after a failure")
            self.assertFalse((self.vc / f"decide.{p}.json").exists())
            self.assertFalse((self.vc / f"bank.{p}.json").exists())
        self.assertTrue(any("decide" in x and "failed" in x for x in lines), lines)
        self.assertTrue(any("bank" in x and "timeout" in x for x in lines), lines)
        self.assertTrue(any("today" in x and " s" in x for x in lines), "build seconds are logged per view")
        self.assertEqual(out["failed"], 4)

    def test_b7_atomic_write_never_half_written(self):
        VB.write_view(self.vc, "today", "Vincent", None, {"ok": True, "v": "old"}, 200, started_at=1, built_at=1, build_s=0, saved_seen=0)
        real_write = os.write

        def half(fd, b):
            real_write(fd, bytes(b)[: max(1, len(b) // 2)])
            raise OSError("disk full")
        with mock.patch.object(VB.os, "write", half):
            with self.assertRaises(OSError):
                VB.write_view(self.vc, "today", "Vincent", None, {"ok": True, "v": "new" * 5000}, 200, started_at=2, built_at=2, build_s=0, saved_seen=0)
        d = json.loads((self.vc / "today.Vincent.json").read_text(encoding="utf-8"))
        self.assertEqual(d["data"]["v"], "old", "a failed write damaged the last good file")
        self.assertEqual([x.name for x in self.vc.iterdir() if x.name.startswith(".tmp")], [], "a temp file was left behind")
        # a reader running beside many writes never sees broken JSON
        bad, stop = [], threading.Event()

        def reader():
            while not stop.is_set():
                try:
                    json.loads((self.vc / "today.Vincent.json").read_bytes())
                except ValueError as e:
                    bad.append(str(e))
                except OSError:
                    pass
        t = threading.Thread(target=reader)
        t.start()
        for i in range(60):
            VB.write_view(self.vc, "today", "Vincent", None, {"ok": True, "blob": "x" * 200000, "i": i}, 200, started_at=i, built_at=i,
                          build_s=0, saved_seen=0)
        stop.set()
        t.join(5)
        self.assertEqual(bad, [], "a reader saw a half-written file")


if __name__ == "__main__":
    unittest.main()
