"""plain-1124 (Vincent: "I hate IDS an jargon"): the Board says names and plain words; codes only live inside clicks.
 P1 a cluster code turns into its recorded label, short (before the 'x' of its formula), sentence case
 P2 a found cluster's snake_case name reads as words
 P3 numbers keep their meaning in plain words (US viewers, profile visits); no PVR / Stage A / USR / S2 jargon
 P4 a Reel reads as 'Reel 14 · <cluster name>'
 P5 Vincent's built Today carries plain names next to every code it shows
"""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import plain_names as PN  # noqa: E402
import today_view as TV  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


names = PN.names_from([{"camp_0011": {"cluster_id": "C2", "label": "Familiar Stranger or Neighbor \u00d7 Recognition-to-Pursuit"}},
                       {"x": [{"cluster": "C5", "label": "Direct Everyday Address \u00d7 Chosen-Viewer Invitation"}, {"cluster": "NC9", "label": "bed_goodnight_pov"}]}],
                      {"NC9": {"name": "bed_goodnight_pov"}})
check("P1 C2 short label", names.get("C2") == "Familiar stranger or neighbor", names)
check("P1 C5 short label", names.get("C5") == "Direct everyday address", names)
check("P2 found cluster reads as words", names.get("NC9") == "Bed goodnight POV", names)
t = PN.plain("Waiting to mature: so far under target: US 26.6% (target 30%), PVR 1.2% (target 2.5%).")
check("P3 US viewers + profile visits", "US viewers 26.6%" in t and "profile visits 1.2%" in t and "PVR" not in t, t)
t2 = PN.plain("S2 Sources has not moved since the loop's order (full ladder ran)")
check("P3 no step codes or ladder jargon", not re.search(r"\bS\d\b|full ladder", t2), t2)
check("P3 Stage A / USR", PN.plain("Stage A pick for the USR repair") == "first test pick for the look repair", PN.plain("Stage A pick for the USR repair"))
check("P4 Reel name", PN.reel_name("C2-PROD-20261027-EC14", names) == "Reel 14 · Familiar stranger or neighbor", PN.reel_name("C2-PROD-20261027-EC14", names))
check("P4 unknown cluster keeps a plain Reel number", PN.reel_name("C9-PROD-20261027-EC03", {}) == "Reel 3", PN.reel_name("C9-PROD-20261027-EC03", {}))
LAD = [{"id": "M1", "name": "Scarlett", "status": "live", "pos": {"id": "POS-01", "name": "Attentive first-move everyday crush"}, "next": "",
        "steps": [{"key": "craft", "state": "done"}], "fit": {"gates": [{"key": "pos", "state": "here", "value": "0 of 2 reads"}]}}]
s = TV.model_strip(LAD, coo=False)[0]
cells = [c["name"] for c in s["cells"]]
check("P5 strip cells are plain", "2 POS" not in cells and "Profile visits" in cells and "Build her" in cells, cells)
check("P5 the position is named, not coded", s["note"] == "Attentive first-move everyday crush · 0 of 2 reads", s["note"])
check("P6 codes inside free text become names", PN.plain("C2 Production on @a stays held", names) == "Familiar stranger or neighbor Production on @a stays held", PN.plain("C2 Production on @a stays held", names))
import json as _j
_need = [k for k, v in ((_j.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "supply_need.json"))) or {}).get("clusters") or {}).items() if isinstance(v, dict) and v.get("kind") in ("production", "in_test")]
_nm = PN.names()
if os.access(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "cluster_choices.json"), os.R_OK):
    check("P7 every cluster being made has a name (records)", all(k in _nm for k in _need), [k for k in _need if k not in _nm])
else:
    print("SKIP P7 (this user cannot read state/cluster_choices.json; run as the server user)")
acc = PN.account_names([{"profile_id": "ig_19", "handle": "scarlett_2_rosie"}, {"profile_id": "fb_2", "handle": "Scarlett Rose — Facebook 2"}])
check("P8 account codes map to the handle", acc == {"IG19": "@scarlett_2_rosie"}, acc)
check("P8 an account code in text becomes the handle", PN.plain("IG19 setup: 3 steps left", dict(names, **acc)) == "@scarlett_2_rosie setup: 3 steps left", PN.plain("IG19 setup: 3 steps left", dict(names, **acc)))
check("P8 an unknown account code still reads as words", PN.plain("IG7 setup", {}) == "account 7 setup", PN.plain("IG7 setup", {}))
tree = {"accounts": [{"label": "IG19 scarlett_2_rosie", "next": "Stage A on C2: read when the Reels are in", "profile_id": "ig_19"}],
        "folds": [{"rows": ["Reels clusters short: C2 1/14"]}], "cards": [{"key": "setup:IG19", "reels": [{"ec": "C2-PROD-20261027-EC14", "label": "C2 · 20261027-EC14"}]}],
        "posts": [{"why": "R-POST-GATE hold: transcript match 0.605"}]}
out = PN.plain_tree(tree, dict(names, IG19="@scarlett_2_rosie"))
check("P9 account label reads once, as the handle", out["accounts"][0]["label"] == "@scarlett_2_rosie", out["accounts"][0]["label"])
check("P9 next step is plain", out["accounts"][0]["next"] == "first test on Familiar stranger or neighbor: read when the Reels are in", out["accounts"][0]["next"])
check("P9 lists of lines are plain", out["folds"][0]["rows"] == ["Reels verticals short: Familiar stranger or neighbor 1/14"], out["folds"][0]["rows"])
check("P9 a Reel is named", out["cards"][0]["reels"][0]["label"] == "Reel 14 · Familiar stranger or neighbor", out["cards"][0]["reels"][0])
check("P9 rule codes read as words", out["posts"][0]["why"] == "posting check hold: transcript match 0.605", out["posts"][0]["why"])
check("P9 keys and ids untouched", out["cards"][0]["key"] == "setup:IG19" and out["accounts"][0]["profile_id"] == "ig_19" and tree["accounts"][0]["label"] == "IG19 scarlett_2_rosie")
cc = PN.carousel_names({"clusters": {"CC4": {"name": "Multi-photo dumps (4-7 slides)"}, "CC9": {}}})
check("P10 carousel clusters get their recorded name", cc == {"CC4": "Multi-photo dumps (4-7 slides)"}, cc)
check("P10 a carousel code in text becomes its name", PN.plain("Carousels: CC4 2", cc) == "Carousels: Multi-photo dumps (4-7 slides) 2", PN.plain("Carousels: CC4 2", cc))
check("P10 step names are plain too", PN.plain_tree({"flow": [{"name": "Stage A"}]}, {})["flow"][0]["name"] == "first test")
print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
