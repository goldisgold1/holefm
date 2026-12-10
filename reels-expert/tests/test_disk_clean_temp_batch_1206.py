"""Coder 2026-12-06: disk_clean batches tiny temp entries over MAX_FILES while preserving non-temp and MAX_BYTES guards."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_CORE = os.environ.get("TEST_CORE_DIR")
sys.path[:0] = ([_CORE] if _CORE else []) + [str(ROOT / "core")]
import disk_clean as DC  # noqa: E402


class TestDiskCleanTempBatch1206(unittest.TestCase):
    def setUp(self):
        self.pre = Path(tempfile.mkdtemp(prefix="dcbatch-"))
        DC.configure(prefix=str(self.pre))
        DC.DISK_PCT_HOOK = lambda: 50.0
        P = DC.PATHS
        for k in ("state", "dc_state", "competitors", "collected", "sources", "workspace", "bridge", "proc"):
            Path(P[k]).mkdir(parents=True, exist_ok=True)
        for sub in ("hosted", "artifacts", "incoming"):
            (Path(P["bridge"]) / sub).mkdir(parents=True, exist_ok=True)
        Path(P["tmp"]).mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(P["bridge_db"])
        db.execute("CREATE TABLE IF NOT EXISTS jobs (job_id TEXT PRIMARY KEY, state TEXT, updated_at REAL, lease_until REAL)")
        db.commit()
        db.close()
        for k, d in (("cards", {"cards": []}), ("fingerprints", {"reels": {}}), ("manifest", {"items": {}}),
                     ("source_supply", {"clusters": {}}), ("filter_queue", {"items": []}), ("drive_state", {"files": {}, "log": []})):
            Path(P[k]).parent.mkdir(parents=True, exist_ok=True)
            Path(P[k]).write_text(json.dumps(d))
        (Path(P["state"]) / "disk_clean.json").write_text(json.dumps({
            "classes": {"temp": True, "bridge_files": False, "market_videos": True, "sources": False, "our_reels": False},
            "hold_days": 7,
            "temp_roots": ["tmp"],
        }))
        self._orig_caps = (DC.MAX_FILES, DC.MAX_BYTES)

    def tearDown(self):
        DC.MAX_FILES, DC.MAX_BYTES = self._orig_caps
        DC.DISK_PCT_HOOK = None
        DC.configure()
        shutil.rmtree(self.pre, ignore_errors=True)

    def _add_market_reels(self, count: int, old: float) -> None:
        comp = Path(DC.PATHS["competitors"])
        vd = comp / "h1" / "videos"
        fd = comp / "h1" / "frames"
        vd.mkdir(parents=True, exist_ok=True)
        fd.mkdir(parents=True, exist_ok=True)
        fp = json.loads(Path(DC.PATHS["fingerprints"]).read_text())
        for i in range(count):
            code = f"D{i:09d}Z"
            fp["reels"][code] = {"hash": "x", "frames": 1, "text_chars": 40}
            vp = vd / f"{code}.mp4"
            vp.write_bytes(b"video")
            os.utime(vp, (old, old))
            fr = fd / f"{code}_0.jpg"
            fr.write_bytes(b"jpg")
            os.utime(fr, (old, old))
        Path(DC.PATHS["fingerprints"]).write_text(json.dumps(fp))

    def _add_temp_dirs(self, count: int, old: float) -> None:
        tmp_root = Path(DC.PATHS["tmp"])
        for i in range(count):
            d = tmp_root / f"stale-{i}"
            d.mkdir()
            f = d / "x.txt"
            f.write_text("ok")
            os.utime(f, (old, old))
            os.utime(d, (old, old))

    def test_temp_over_max_files_batches_instead_of_deadlocking(self):
        now = time.time()
        self._add_temp_dirs(8, now - 5 * 86400)
        DC.MAX_FILES, DC.MAX_BYTES = 5, 10 ** 9
        r1 = DC.run(now=now)
        self.assertEqual(r1["classes"]["temp"]["moved"]["count"], 5, r1)
        self.assertFalse(any(a.startswith("run cap:") for a in r1.get("alarm", [])), r1)
        r2 = DC.run(now=now + 1)
        self.assertEqual(r2["classes"]["temp"]["moved"]["count"], 3, r2)

    def test_mixed_non_temp_and_temp_batches_temp_first_moves_non_temp(self):
        now = time.time()
        self._add_market_reels(3, now - 40 * 86400)
        self._add_temp_dirs(4, now - 5 * 86400)
        DC.MAX_FILES, DC.MAX_BYTES = 5, 10 ** 9
        r1 = DC.run(now=now)
        self.assertEqual(r1["classes"]["market_videos"]["moved"]["count"], 3, r1)
        self.assertEqual(r1["classes"]["temp"]["moved"]["count"], 2, r1)
        self.assertFalse(any(a.startswith("run cap:") for a in r1.get("alarm", [])), r1)
        r2 = DC.run(now=now + 1)
        self.assertEqual(r2["classes"]["temp"]["moved"]["count"], 2, r2)

    def test_non_temp_over_max_files_still_trips_cap_alarm(self):
        now = time.time()
        self._add_market_reels(7, now - 40 * 86400)
        DC.MAX_FILES, DC.MAX_BYTES = 5, 10 ** 9
        r = DC.run(now=now)
        self.assertEqual(r["classes"]["market_videos"]["moved"]["count"], 0, r)
        self.assertTrue(any(a.startswith("run cap:") for a in r.get("alarm", [])), r)


if __name__ == "__main__":
    unittest.main()
