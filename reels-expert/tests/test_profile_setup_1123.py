"""profsetup-1123 (Vincent Nov 23 "Build it", mockup elle-profile-v1): Elle's "Set up her profile" card.
Rules proven here (each fails on a stub that breaks it):
 R1 the rows are exactly the persona profile fields Vincent wrote (bio, bio CTA, avatar, highlights, grid, pinned, stories); empty ones are left out
 R2 the columns are the model's Instagram accounts only (no Facebook, no other model)
 R3 a tick holds only while the text it was put up for is unchanged: Vincent edits the bio -> that bio tick turns "changed", the others stay
 R4 only Vincent or Elle can tick; unknown item / account is refused; untick removes it
 R5 nothing written yet -> empty view with the plain line, never an error
"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "core"))
import profile_setup as PS  # noqa: E402

MODELS = {"models": {
    "M1": {"name": "Scarlett", "workshop": {"persona": {"job": "nurse", "bio": "Night-shift nurse. Texas sweet tea.", "bio_cta": "Come say hi",
                                                         "highlights": "Scrubs, Gym, Home", "wardrobe": "LK-1"}}},
    "M2": {"name": "Vivian", "workshop": {}}}}
ACCTS = [{"profile_id": "ig_a", "handle": "scarlett.a", "platform": "instagram", "model": "M1"},
         {"profile_id": "fb_1", "handle": "Scarlett FB", "platform": "facebook", "model": "M1"},
         {"profile_id": "ig_b", "handle": "scarlett.b", "platform": "instagram", "model": "M1"},
         {"profile_id": "ig_v", "handle": "vivian.a", "platform": "instagram", "model": "M2"}]
NOW = "2026-11-23T10:00:00Z"
fails = []


def check(name, ok, got=None):
    print(("OK  " if ok else "FAIL") + " " + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


tmp = tempfile.mkdtemp()
PS.STORE = os.path.join(tmp, "profile_setup.json")

v = PS.view("M1", MODELS, ACCTS)
check("R1 rows are the written profile fields in order", [r["key"] for r in v["rows"]] == ["bio", "bio_cta", "highlights"], [r["key"] for r in v["rows"]])
check("R1 row carries Vincent's text", v["rows"][0]["text"] == "Night-shift nurse. Texas sweet tea.", v["rows"][0])
check("R2 columns = her Instagram accounts", [a["id"] for a in v["accounts"]] == ["ig_a", "ig_b"], v["accounts"])
check("counts start at 0 of 6", (v["done"], v["total"]) == (0, 6), (v["done"], v["total"]))

d, c = PS.act("Elle", {"model": "M1", "key": "bio", "account": "ig_a", "on": True}, MODELS, ACCTS, NOW)
check("R4 Elle can tick", c == 200 and d.get("ok"), (c, d))
PS.act("Vincent", {"model": "M1", "key": "highlights", "account": "ig_b", "on": True}, MODELS, ACCTS, NOW)
v = PS.view("M1", MODELS, ACCTS)
cell = v["rows"][0]["cells"]["ig_a"]
check("tick shows done with who", cell["state"] == "done" and cell["by"] == "Elle", cell)
check("counts 2 of 6", v["done"] == 2, v["done"])

edited = json.loads(json.dumps(MODELS))
edited["models"]["M1"]["workshop"]["persona"]["bio"] = "ER nurse. Sweet tea."
v2 = PS.view("M1", edited, ACCTS)
check("R3 edited bio -> its tick is 'changed'", v2["rows"][0]["cells"]["ig_a"]["state"] == "changed", v2["rows"][0]["cells"]["ig_a"])
check("R3 the row says it changed", v2["rows"][0]["changed"] is True, v2["rows"][0])
check("R3 other ticks stay done", v2["rows"][2]["cells"]["ig_b"]["state"] == "done", v2["rows"][2]["cells"]["ig_b"])
check("R3 changed tick not counted", v2["done"] == 1, v2["done"])
check("new version flag set", v2["changed"] is True, v2.get("changed"))

d, c = PS.act("Bot", {"model": "M1", "key": "bio", "account": "ig_a", "on": True}, MODELS, ACCTS, NOW)
check("R4 a bot is refused", c == 403, (c, d))
d, c = PS.act("Elle", {"model": "M1", "key": "wardrobe", "account": "ig_a", "on": True}, MODELS, ACCTS, NOW)
check("R4 a non-profile item is refused", c == 400, (c, d))
d, c = PS.act("Elle", {"model": "M1", "key": "bio", "account": "fb_1", "on": True}, MODELS, ACCTS, NOW)
check("R4 a Facebook account is refused", c == 400, (c, d))
d, c = PS.act("Elle", {"model": "M1", "key": "bio", "account": "ig_v", "on": True}, MODELS, ACCTS, NOW)
check("R4 another model's account is refused", c == 400, (c, d))
d, c = PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_a", "on": True}, MODELS, ACCTS, NOW)
check("R4 an empty-in-store row can be ticked", c == 200, (c, d))
d, c = PS.act("Elle", {"model": "M1", "key": "bio_cta", "account": "ig_a", "on": False}, MODELS, ACCTS, NOW)
v = PS.view("M1", MODELS, ACCTS)
check("R4 untick removes it", v["rows"][1]["cells"]["ig_a"]["state"] == "todo", v["rows"][1]["cells"]["ig_a"])

v = PS.view("M2", MODELS, ACCTS)
check("R5 nothing written -> empty rows + line", v["rows"] == [] and "Vincent writes" in v["empty"], v)
v = PS.view("M9", MODELS, ACCTS)
check("R5 unknown model -> empty, no crash", v["rows"] == [], v)

print("ALL OK" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
