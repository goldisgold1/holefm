"""Market Machine Plan 1, Task 7 (ruling: draft names now, Analyst naming with the connector change in Plan 4).
Every LIVE group without a name gets a plain draft name from its own members (the most common words in their scene descriptions);
forming groups get none. Vincent can rename any group; his name always wins (a draft or bot name never overwrites it) and names
follow the group's stable id through nightly rebuilds.
Usage: .venv-embed/bin/python tests/test_market_group_naming_mm1.py"""
import json, os, sys, tempfile
from pathlib import Path
import numpy as np

TMP = Path(tempfile.mkdtemp(prefix="mn-"))
os.environ["MARKET_SPACE_STATE_DIR"] = str(TMP)
os.environ["UPBANK_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import market_space as MS  # noqa: E402
import upstream_switches as US  # noqa: E402
US.RULES = TMP / "rules_of_record.json"
(TMP / "rules_of_record.json").write_text(json.dumps({"rules": []}))
US.forget()
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


if not hasattr(MS, "draft_names") or not hasattr(MS, "save_name"):
    print("FAIL N0 market_space.draft_names / save_name exist")
    sys.exit(1)


def axis(k, d=8):
    v = np.zeros(d, dtype=np.float32); v[k] = 1.0
    return v


ids = [f"A{i}" for i in range(6)] + [f"B{i}" for i in range(2)]
vecs = [axis(0)] * 6 + [axis(5)] * 2
cr = {c: ["x1", "x2", "x3"][i % 3] for i, c in enumerate(ids)}
MS.VECTORS_HOOK = lambda kind: (ids, np.stack(vecs), cr)
TEXT = {c: "she sits in her car and talks about her day, car selfie talking" for c in ids[:6]}
TEXT.update({c: "gym mirror flex" for c in ids[6:]})
MS.TEXT_HOOK = lambda code: TEXT.get(code, "")
m = MS.build("reel")
gA = next(g for g, r in m["groups"].items() if r["level"] == "fine" and "A0" in r["members"])
gB = next(g for g, r in m["groups"].items() if r["level"] == "fine" and "B0" in r["members"])
n = MS.draft_names("reel")
m = MS.load("reel")
check("N1 a live group gets a plain draft name from its members' words", "car" in (m["groups"][gA].get("name") or "").lower()
      and m["groups"][gA].get("name_by") == "draft", m["groups"][gA])
check("N2 a forming group gets no name", not m["groups"][gB].get("name"), m["groups"][gB])
MS.save_name("reel", gA, "Car talks", by="Vincent")
check("N3 Vincent renames a group", MS.load("reel")["groups"][gA]["name"] == "Car talks")
refused = False
try:
    MS.save_name("reel", gA, "Bot name", by="analyst")
except PermissionError:
    refused = True
check("N4 a bot can never overwrite Vincent's name", refused and MS.load("reel")["groups"][gA]["name"] == "Car talks")
MS.draft_names("reel")
check("N5 a new draft pass leaves Vincent's name alone", MS.load("reel")["groups"][gA]["name"] == "Car talks")
MS.build("reel")
check("N6 the name follows the group through a rebuild", MS.load("reel")["groups"][gA]["name"] == "Car talks")
_doc = json.loads((TMP / "market_space.json").read_text(encoding="utf-8"))   # set up an older draft directly (no person named it)
_doc["reel"]["groups"][gA].update(name="car · talks · day", name_by="draft")
(TMP / "market_space.json").write_text(json.dumps(_doc), encoding="utf-8")
TEXT.update({c: "she films a mirror outfit reveal in her bedroom" for c in ids[:6]})
MS.draft_names("reel", refresh=True)
check("N8 a refresh redoes a draft name but never a name a person set",
      "mirror" in MS.load("reel")["groups"][gA]["name"], MS.load("reel")["groups"][gA])
bad = False
try:
    MS.save_name("reel", "MR999", "x", by="Vincent")
except KeyError:
    bad = True
check("N7 naming an unknown group is refused", bad)

print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
