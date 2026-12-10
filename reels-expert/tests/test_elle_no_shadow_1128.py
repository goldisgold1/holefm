"""ap1128 Q (Task 4b): builder K's shadow evidence (autopilot_shadow lines: would_do / did / agree / evidence with rates and
lines) and "Autopilot today" never reach Elle. today_view is the one module that reads the shadow record and also serves Elle,
so its answer for anyone but Vincent goes through coo_hud.elle_strip (server side): the "autopilot" step, the switch with the
shadow agreement and every shadow key are removed, at any depth. Vincent's answer is unchanged. A plain-string "evidence"
(the heist board's "unproven") is not shadow evidence and stays. Stubs only.
Run: .venv/bin/python -m unittest tests.test_elle_no_shadow_1128
"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "core")]

import coo_hud as CH  # noqa: E402
import today_view as TV  # noqa: E402

LINE = {"at": "2026-11-28T05:00:00Z", "model": "M1", "stage": "look", "would_do": "look_swap:None", "did": "asked Vincent (Q4)",
        "agree": False, "key": "autoloop|x|ask:4",
        "evidence": {"rule": "R-PERSONA-TEST", "line": 2.5, "need": 6, "read": {"rate": 0.012, "profile_visits": 41, "reach": 3400},
                     "by_look": {"v1": {"pvr": 1.2}}}}


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v)


def payload():
    return {"ok": True, "person": "?", "strip": [{"id": "M1", "cells": [{"key": "pos", "who": "Shadow", "stage": "look"}],
                                                  "switch": {"look": {"mode": "shadow", "n": 12, "agree": 7}}}],
            "steps": [{"key": "autopilot", "title": "Autopilot today", "ap": [{"title": "Scarlett · Profile visits: look swap"}]},
                      {"key": "review", "title": "Review", "rows": [{"shadow": [copy.deepcopy(LINE)]}]},
                      {"key": "heist", "approaches": [{"evidence": "unproven"}]}]}


class ElleStrip(unittest.TestCase):
    def test_strip_removes_every_shadow_key(self):
        out = CH.elle_strip(payload())
        keys = set(walk(out))
        self.assertFalse(keys & CH.SHADOW_FORBIDDEN, keys & CH.SHADOW_FORBIDDEN)
        self.assertNotIn("autopilot", [s.get("key") for s in out["steps"]])
        self.assertNotIn("R-PERSONA-TEST", json.dumps(out))
        self.assertEqual([{"evidence": "unproven"}], out["steps"][-1]["approaches"], "a word, not shadow evidence")
        self.assertEqual("Shadow", out["strip"][0]["cells"][0]["who"], "her side of the words stays")

    def test_strip_never_changes_its_input(self):
        p = payload()
        before = json.dumps(p, sort_keys=True)
        CH.elle_strip(p)
        self.assertEqual(before, json.dumps(p, sort_keys=True))

    def api(self, person):
        with mock.patch.object(TV, "build", lambda who: dict(payload(), person=who)), mock.patch.dict(TV._MEMO, clear=True):
            return TV.api_get(person)

    def test_elles_today_answer_carries_none(self):
        out, code = self.api("Elle")
        self.assertEqual(200, code)
        keys = set(walk(out))
        self.assertFalse(keys & (CH.SHADOW_FORBIDDEN | CH.FORBIDDEN), keys & (CH.SHADOW_FORBIDDEN | CH.FORBIDDEN))
        self.assertNotIn("autopilot", [s.get("key") for s in out["steps"]])

    def test_vincents_today_answer_is_unchanged(self):
        out, code = self.api("Vincent")
        self.assertEqual(json.dumps(dict(payload(), person="Vincent"), sort_keys=True), json.dumps(out, sort_keys=True))


if __name__ == "__main__":
    unittest.main()
