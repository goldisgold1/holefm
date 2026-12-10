"""upbank-1125 Phase 6b item 1: the bots' playbooks carry the upstream rules, and every "the server refuses" claim is TRUE
(it names a function that exists in core). doctor_attention.md is a "Moved" stub: its checks live in doctor.md.
 PB1 strategist, chief_of_staff, producer, analyst and doctor carry the "Upstream from Mon Nov 30 (upbank-1125)" section
 PB2 the facts each bot needs: 3 slots (fortress), fails per model, bank automatic with Undo, persona arm USR-held only + cue
     repair, money guard; producer: the repair recipe (never a background swap)
 PB3 every "server refuses ... (module.function)" names a real function (a playbook line that promises a refusal the code does
     not make is a lie the bot will trust)
 PB4 no persona value words restated (the codebook owns them: test_playbook_drift_1122)
Usage: python tests/test_playbooks_upbank_1125.py [playbook_dir] [core_dir]
"""
import importlib
import os
import re
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
PB = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(HERE).parent / "state" / "playbooks"
sys.path.insert(0, os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


HEAD = "## Upstream from Mon Nov 30 (upbank-1125)"
NEED = {
    "strategist.md": ["3 slots", "for that model only", "Undo", "USR-held", "Protected: making money on path"],
    "chief_of_staff.md": ["3 slots", "for that model only", "Undo", "Protected: making money on path", "20 new creators a week"],
    "producer.md": ["3 slots", "USR-held", "cue repair", "never a background swap", "rated outfit"],
    "analyst.md": ["for that model only", "bank", "Undo"],
    "doctor.md": ["3 slots", "for that model only", "Protected: making money on path", "waiting for the cap"],
}
sections = {}
for f in NEED:
    t = (PB / f).read_text(encoding="utf-8", errors="replace") if (PB / f).exists() else ""
    i = t.find(HEAD)
    sec = t[i:] if i >= 0 else ""
    j = sec.find("\n## ", 5)
    sections[f] = sec[:j] if j > 0 else sec
    check(f"PB1 {f} carries the upstream section", i >= 0, i)
for f, need in NEED.items():
    miss = [n for n in need if n.lower() not in sections[f].lower()]
    check(f"PB2 {f} states what its bot needs", not miss, miss)
claims = []
for f, sec in sections.items():
    for m in re.finditer(r"server refuses[^()\n]*\(([a-z_]+)\.([a-z_]+)\)", sec):
        claims.append((f, m.group(1), m.group(2)))
check("PB3 at least one refusal named per playbook", {c[0] for c in claims} == set(NEED), sorted({c[0] for c in claims}))
bad = []
for f, mod, fn in claims:
    try:
        if not callable(getattr(importlib.import_module(mod), fn, None)):
            bad.append(f"{f}: {mod}.{fn}")
    except Exception as e:  # noqa: BLE001
        bad.append(f"{f}: {mod} ({type(e).__name__})")
check("PB3 every named refusal exists in core", not bad, bad)
HINT = re.compile(r"(?i)\b(girl.next.door|baddie|gym girl|goth|cosplay|glamour|e-?girl|college[- ]coded|mature[- ]coded)\b")
check("PB4 no persona values restated", not [f for f, s in sections.items() if HINT.search(s)], [f for f, s in sections.items() if HINT.search(s)])
print("ALL OK" if not fails else f"{len(fails)} FAILED: {fails}")
sys.exit(1 if fails else 0)
