"""lights3-1202 C-LH33 (decision A41; B30 is Vincent's): bridge files move into the holding folder 14 days after their job and are kept
while an unposted Reel needs them; the holding folder's final purge has its own switch per class, default OFF.
  D1 purge switch absent: a held file past its hold is NOT deleted; it is counted as waiting_purge and can still be restored
  D2 purge on for the class: deleted after the hold (the switch is the only difference)
  D3 an intermediate video of a job that ended 40 days ago is kept while an open card (an unposted Reel) names the job; once every
     Reel of that card is posted and read (72 h), it moves
  D4 bridge_files on, purge off: a run moves the eligible bridge files into the holding folder and deletes nothing
Every cleaner path is under one temp prefix (DC.configure). Run: .venv/bin/python -m unittest tests.test_l3_disk_1202"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import disk_clean as DC  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="l3disk-"))
NOW = time.time()
DAY = 86400
OLD = NOW - 40 * DAY


def _json(p, d):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(d))


def _file(p, n=1000, mtime=OLD):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(os.urandom(n))
    os.utime(p, (mtime, mtime))
    return p


def world(name, jobs):
    pre = TMP / name
    if pre.exists():
        shutil.rmtree(pre)
    pre.mkdir(parents=True)
    DC.configure(prefix=str(pre))
    DC.DISK_PCT_HOOK = lambda: 50.0
    assert all(str(Path(v).resolve()).startswith(str(pre.resolve())) for v in DC.PATHS.values()), "a cleaner path escaped the temp dir"
    P = DC.PATHS
    for k in ("state", "dc_state", "competitors", "collected", "sources", "workspace", "bridge", "proc"):
        Path(P[k]).mkdir(parents=True, exist_ok=True)
    for sub in ("hosted", "artifacts", "incoming"):
        (Path(P["bridge"]) / sub).mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(P["bridge_db"])
    db.execute("CREATE TABLE jobs(job_id TEXT PRIMARY KEY, state TEXT, payload TEXT, updated_at REAL, lease_until REAL, checkpoint TEXT)")
    db.execute("CREATE TABLE artifacts(job_id TEXT, name TEXT, path TEXT, sha256 TEXT, size INTEGER)")
    for j in jobs:
        db.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?)", (j, "completed", "{}", OLD, None, None))
    db.commit()
    db.close()
    for k, v in (("cards", {"cards": []}), ("fingerprints", {"reels": {}}), ("manifest", {"items": {}}), ("source_supply", {"clusters": {}}),
                 ("filter_queue", {"items": []}), ("drive_state", {"files": {}, "log": []})):
        _json(P[k], v)
    return pre


def cfg(**purge):
    _json(DC.PATHS["config"], {"classes": {c: c == "bridge_files" for c in DC.CLASSES}, "hold_days": 7,
                               **({"purge": purge} if purge else {})})


def art(job, name="mid.mp4"):
    return _file(Path(DC.PATHS["bridge"]) / "artifacts" / job / name)


def held(c="bridge_files"):
    return [r for r in DC._ledger().values() if r.get("ev") == "move_done" and r.get("cls") == c]


class Disk(unittest.TestCase):
    def test_d1_purge_off_by_default(self):
        world("d1", ["job-aaa1"])
        cfg()
        v = art("job-aaa1")
        DC.run(now=NOW)
        self.assertFalse(v.exists())
        self.assertEqual(len(held()), 1)
        r = DC.run(now=NOW + 9 * DAY)
        c = r["classes"]["bridge_files"]
        self.assertEqual(c["deleted"]["count"], 0)
        self.assertEqual(c["waiting_purge"]["count"], 1)
        self.assertTrue(Path(held()[0]["hold"]).exists())
        self.assertTrue(DC.restore(str(v), now=NOW + 9 * DAY).get("ok"))
        self.assertTrue(v.exists())

    def test_d2_purge_on_deletes_after_hold(self):
        world("d2", ["job-aaa1"])
        cfg(bridge_files=True)
        art("job-aaa1")
        DC.run(now=NOW)
        r = DC.run(now=NOW + 9 * DAY)
        self.assertEqual(r["classes"]["bridge_files"]["deleted"]["count"], 1)
        self.assertEqual(DC.config()["purge"], {c: c == "bridge_files" for c in DC.CLASSES})

    def test_d3_unposted_reel_keeps_its_job_files(self):
        world("d3", ["job-xyz1"])
        cfg()
        v = art("job-xyz1")
        card = {"id": "EC1", "job": "job-xyz1", "variants": [{"id": "RV1"}]}          # finished, not posted
        _json(DC.PATHS["cards"], {"cards": [card]})
        r = DC.run(now=NOW)
        self.assertTrue(v.exists(), r["classes"]["bridge_files"]["kept"])
        self.assertIn("named by open work", " | ".join(r["classes"]["bridge_files"]["kept"]))
        posted = NOW - 5 * DAY
        card["variants"] = [{"id": "RV1", "published_url": "https://www.instagram.com/reel/x/", "published_at": DC._iso(posted)}]
        _json(DC.PATHS["cards"], {"cards": [card]})
        DC.run(now=NOW + 60)
        self.assertFalse(v.exists())

    def test_d4_moves_into_hold_deletes_nothing(self):
        world("d4", ["job-aaa1", "job-bbb1"])
        cfg()
        a, b = art("job-aaa1"), art("job-bbb1", "other.mp4")
        r = DC.run(now=NOW)
        self.assertEqual(r["classes"]["bridge_files"]["moved"]["count"], 2)
        self.assertEqual(r["classes"]["bridge_files"]["deleted"]["count"], 0)
        self.assertTrue(all(Path(x["hold"]).exists() for x in held()))


if __name__ == "__main__":
    unittest.main()
