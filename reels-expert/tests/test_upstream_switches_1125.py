"""upbank-1125: the switches that hold the rule-changing parts of Phase 0/1 until their rule of record goes live (plan: "0.4, 0.5, 0.8 and
everything after ... ship behind the state/upstream.json switches until their rule is live").
 U1 no switch and the rule not live -> off
 U2 the rule live (new rule present; an amended rule carrying its marker value) -> on, with no switch set
 U3 an explicit switch wins either way (true turns it on early; false holds it after go-live)
 U4 elle_suggests has no rule: only its switch turns it on
 U5 a broken rules file or switches file reads as off (never on by accident)
Usage: python tests/test_upstream_switches_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="us-"))
os.environ["UPBANK_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import upstream_switches as US  # noqa: E402
except ImportError as exc:
    print("FAIL U0 core/upstream_switches.py exists", repr(exc))
    sys.exit(1)

RULES = TMP / "rules_of_record.json"
US.RULES = RULES


def rules(rows):
    RULES.write_text(json.dumps({"rules": rows}))
    US.forget()


def sw(d):
    (TMP / "upstream.json").write_text(json.dumps({"switches": d}))
    US.forget()


base = [{"id": "R-SOURCE-RESULTS", "text": "old", "value": None}, {"id": "R-ADD-SOURCES", "value": None},
        {"id": "R-HANDLE-HEALTH", "value": None}, {"id": "R-NEW-CLUSTERS-ONLY", "value": {"auto_create": True}}]
rules(base)
sw({})
check("U1 nothing live, no switch -> every gate off", not any(US.on(n) for n in US.GATES), {n: US.on(n) for n in US.GATES})
rules(base + [{"id": "R-CLUSTER-PER-MODEL", "value": {"per_model": True}}])
check("U2 a new rule present -> its gate on", US.on("per_model") and not US.on("auto_read_budget"))
live = [dict(r) for r in base]
live[0]["value"] = {"auto_reads_per_day": 36}
live[1]["value"] = {"week_target": 20}
live[2]["value"] = {"quiet_days": 30}
rules(live)
check("U2 amended rules with their marker values -> gates on", US.on("auto_read_budget") and US.on("weekly_creators") and US.on("creator_life"),
      {n: US.on(n) for n in US.GATES})
sw({"weekly_creators": False})
check("U3 an explicit false holds a live rule's gate", not US.on("weekly_creators"))
rules(base)
sw({"per_model": True})
check("U3 an explicit true turns a gate on before its rule", US.on("per_model"))
sw({})
check("U4 elle_suggests is off without its switch", not US.on("elle_suggests"))
sw({"elle_suggests": True})
check("U4 elle_suggests on with its switch", US.on("elle_suggests"))
RULES.write_text("{broken")
(TMP / "upstream.json").write_text("{broken")
US.forget()
check("U5 broken files read as off", not any(US.on(n) for n in US.GATES))
d2 = TMP / "other"
d2.mkdir()
(d2 / "upstream.json").write_text(json.dumps({"switches": {"auto_read_budget": True}}))
US.forget()
check("U6 a module's own state dir can carry the switches (tests)", US.on("auto_read_budget", state_dir=d2))
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
