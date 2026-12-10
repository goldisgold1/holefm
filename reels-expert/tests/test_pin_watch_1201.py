"""pinwatch-1201 (audit pG, Dec 1 2026): the connector hash-pins repo files; one change outside a release makes every bot write
fail (503) and nothing alarmed. holefm-health now compares each pinned repo file's sha256 with its pin and raises one alert naming
the file. It reads only the path -> sha256 entries of the pin groups; no other config value is read or shown.
Faults are caused on temp copies: a changed pinned file, a missing one, an unreadable config, a config with no pins.
HH_PATH = the health script under test (default /usr/local/sbin/holefm-health). Temp folders only; nothing is sent.
Usage (repo root): .venv/bin/python -m unittest tests.test_pin_watch_1201 -v"""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from pathlib import Path
from unittest import mock

PATH = os.environ.get("HH_PATH") or "/usr/local/sbin/holefm-health"
spec = importlib.util.spec_from_loader("holefm_health_under_test", SourceFileLoader("holefm_health_under_test", PATH))
HH = importlib.util.module_from_spec(spec)
spec.loader.exec_module(HH)
SECRET = "do-not-show-this-value"


def sha(b):
    return hashlib.sha256(b).hexdigest()


class PinWatch(unittest.TestCase):
    def setUp(self):
        t = Path(tempfile.mkdtemp(prefix="pinwatch-test-"))
        self.repo = t / "repo"
        for rel in ("core/a.py", "core/b.py", "core/c.py", "clients/w.py"):
            (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / rel).write_bytes(f"# {rel}\n".encode())
        h = {rel: sha((self.repo / rel).read_bytes()) for rel in ("core/a.py", "core/b.py", "core/c.py", "clients/w.py")}
        self.active = t / "active-config.json"
        self.active.write_text(json.dumps({"oauth": {"client_secret": SECRET},
                                           "personal_task_runtime": {"marketing_pins": {"core/a.py": h["core/a.py"]},
                                                                     "runtime_pins": {"hole_mcp/x.py": "0" * 64}},
                                           "backend": {"combined_native_pins": {"core/b.py": h["core/b.py"]}}}))
        self.worker = t / "marketing-worker.json"
        self.worker.write_text(json.dumps({"token": SECRET,
                                           "source_pins": {"/opt/hole-mcp/marketing-native/core/c.py": h["core/c.py"],
                                                           "/opt/transcendence/app/out/server/index.js": "1" * 64},
                                           "production_workflow_runtime": {"transport": {"wavespeed_source_pins":
                                                                                         {"clients/w.py": h["clients/w.py"]}}}}))
        self.cfgs = [str(self.active), str(self.worker)]

    def watch(self, cfgs=None):
        alerts, summary = HH.pin_alerts(cfgs or self.cfgs, str(self.repo))
        return alerts, summary

    def test_all_pins_match_no_alert(self):
        alerts, s = self.watch()
        self.assertEqual(alerts, [])
        self.assertEqual(s["files"], 4)          # repo files only: release files and /opt/transcendence are not this watch's
        self.assertEqual(s["mismatch"], [])

    def test_changed_pinned_file_raises_one_alert_naming_it(self):
        (self.repo / "core/b.py").write_text("# edited outside a release\n")
        alerts, s = self.watch()
        self.assertEqual(len(alerts), 1, alerts)
        aid, level, title, detail = alerts[0]
        self.assertEqual(aid, "pin:core/b.py")
        self.assertEqual(level, "critical")
        self.assertIn("core/b.py", title)
        self.assertEqual(s["mismatch"], ["core/b.py"])

    def test_file_behind_the_worker_mount_is_watched(self):   # /opt/hole-mcp/marketing-native = the repo, read-only bind
        (self.repo / "core/c.py").write_text("# edited\n")
        self.assertEqual([a[0] for a in self.watch()[0]], ["pin:core/c.py"])

    def test_missing_pinned_file_raises_an_alert(self):
        (self.repo / "clients/w.py").unlink()
        alerts, s = self.watch()
        self.assertEqual([a[0] for a in alerts], ["pin:clients/w.py"])
        self.assertIn("missing", alerts[0][2])

    def test_unreadable_config_is_an_alert_not_fine(self):
        alerts, s = self.watch(self.cfgs + [str(self.active.parent / "authorize-worker.json")])
        self.assertTrue(any(a[0].startswith("pin:config") and "authorize-worker.json" in a[2] for a in alerts), alerts)

    def test_no_pins_found_is_an_alert(self):
        empty = self.active.parent / "empty.json"
        empty.write_text(json.dumps({"backend": {}}))
        alerts, s = self.watch([str(empty)])
        self.assertTrue(any(a[0] == "pin:none" for a in alerts), alerts)

    def test_no_secret_value_is_shown(self):
        (self.repo / "core/a.py").write_text("# edited\n")
        alerts, s = self.watch()
        self.assertNotIn(SECRET, json.dumps([alerts, s], default=str))

    def test_alarm_after_two_checks_in_a_row(self):   # a release swaps files and pins in the same minute: no alarm for that
        out = Path(tempfile.mkdtemp(prefix="pinwatch-out-")) / "status.json"
        alert = {"id": "pin:core/b.py", "level": "critical", "title": "Connector pin broken: core/b.py", "detail": "d"}
        with mock.patch.object(HH, "OUT", out), mock.patch.object(HH, "cfg", lambda: {}), \
             mock.patch.object(HH, "check", lambda now, c: ([dict(alert)], {})), mock.patch.object(HH, "notify", lambda *a: None):
            HH.main()
            first = json.loads(out.read_text())
            HH.main()
            second = json.loads(out.read_text())
        self.assertEqual(first["alerts"], [])
        self.assertIn("pin:core/b.py", first["pending"])
        self.assertEqual([a["id"] for a in second["alerts"]], ["pin:core/b.py"])


if __name__ == "__main__":
    unittest.main()
