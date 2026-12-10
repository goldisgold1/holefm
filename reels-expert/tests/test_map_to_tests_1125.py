"""upbank-1125 Task 5.4: close the loop from the market map to persona tests.
 F1 profile visits under the line on 2 confirmed clusters (POS gate HERE, position asks) -> the ask names the Reel half only
 F2 visits pass, link taps under the line with the sample met (profile gate HERE) -> the ask names the profile half
 F2b taps under the line but the sample NOT met -> no ask yet
 F3 only the gate that is HERE asks (a later gate failing while an earlier one is HERE -> no persona ask)
 F4 market_trends.rule_weight() returns the rule's value from a temp rules file (1 -> 1.0, 0.5 -> 0.5) and None without the rule;
    annotate_heat gives 0 points when the data is thin
 F5 Elle sees no ask
 F6 the ask opens the Persona step with the half preselected and says "candidates" (never winners)
Usage: python tests/test_map_to_tests_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import pmf_ladder as PL  # noqa: E402
import market_trends as MT  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


a = PL.persona_ask("M1", {"here": "pos"}, "ask", {"profile_visits": 60, "reach": 5000}, coo=False)
check("F1 POS gate here, position failed -> Reel half ask", a and a["half"] == "reel" and a["label"] == "Change her Reel look: see candidates", a)
a = PL.persona_ask("M1", {"here": "profile"}, "done", {"profile_visits": 240, "link_taps": 30}, coo=False)
check("F2 profile gate here, taps 12.5% on 240 visits -> profile half ask", a and a["half"] == "profile"
      and a["label"] == "Change her profile: see candidates", a)
a = PL.persona_ask("M1", {"here": "profile"}, "done", {"profile_visits": 120, "link_taps": 10}, coo=False)
check("F2b sample not met (120 of 200) -> no ask yet", a is None, a)
a = PL.persona_ask("M1", {"here": "pos"}, "active", {"profile_visits": 240, "link_taps": 10}, coo=False)
check("F3 a later gate failing while POS is here and still reading -> no ask", a is None, a)
a = PL.persona_ask("M1", {"here": "desire"}, "done", {"profile_visits": 240, "link_taps": 10}, coo=False)
check("F3b profile gate already passed -> no profile ask", a is None, a)
check("F5 Elle sees no ask", PL.persona_ask("M1", {"here": "pos"}, "ask", {}, coo=True) is None)
a = PL.persona_ask("M1", {"here": "pos"}, "ask", {}, coo=False)
check("F6 the ask opens the Persona step with the half", a["open"] == {"page": "positioning", "model": "M1", "step": "persona", "half": "reel"}, a)
check("F6b candidates wording", "candidates" in a["label"] and "win" not in json.dumps(a).lower())

T = Path(tempfile.mkdtemp(prefix="ft-"))
MT.LIVE = T
(T / "rules_of_record.json").write_text(json.dumps({"rules": [{"id": "R-TREND-HEAT", "value": 1}]}))
check("F4 rule value 1 -> 1.0", MT.rule_weight() == 1.0, MT.rule_weight())
(T / "rules_of_record.json").write_text(json.dumps({"rules": [{"id": "R-TREND-HEAT", "value": 0.5}]}))
check("F4b rule value 0.5 -> 0.5", MT.rule_weight() == 0.5, MT.rule_weight())
(T / "rules_of_record.json").write_text(json.dumps({"rules": []}))
check("F4c no rule -> None (settings decide)", MT.rule_weight() is None, MT.rule_weight())
rows = MT.annotate_heat([{"cluster_id": "C5", "score": 10}], weight=1.0, heat={"C5": {"points": 0, "enough": False}})
check("F4d thin data -> 0 heat points, score unchanged", rows[0]["heat"]["points"] == 0 and rows[0]["score"] == 10, rows)
rows = MT.annotate_heat([{"cluster_id": "C5", "score": 10}], weight=1.0, heat={"C5": {"points": 4, "enough": True, "lift": 1.8}})
check("F4e live weight 1 x 4 points -> +4", rows[0]["score"] == 14, rows)
# F7 money guard: a low PVR alone never forces an iteration while money is on path (the ask turns optional)
import tempfile as _tf  # noqa: E402
_T = Path(_tf.mkdtemp(prefix="ftg-"))
os.environ["UPBANK_STATE_DIR"] = str(_T)
import upstream_switches as US  # noqa: E402
US.STATE = _T
(_T / "upstream.json").write_text(json.dumps({"switches": {}}))
US.forget()
a = PL.persona_ask("M1", {"here": "pos"}, "ask", {}, coo=False, guard={"protected": True, "why": "Protected: making money on path"})
check("F7-0 rule not live: the ask is not softened yet", a and not a.get("optional"), a)
(_T / "upstream.json").write_text(json.dumps({"switches": {"money_guard": True}}))
US.forget()
a = PL.persona_ask("M1", {"here": "pos"}, "ask", {}, coo=False, guard={"protected": True, "why": "Protected: making money on path"})
check("F7 protected: the ask is optional and says so", a and a.get("optional") is True and a["state"] == "Protected: making money on path", a)
a = PL.persona_ask("M1", {"here": "pos"}, "ask", {}, coo=False, guard={"protected": False})
check("F7b not protected: the ask stands", a and not a.get("optional"), a)
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
