"""upbank-1125 (owner extra, Nov 25): a daily READ-ONLY snapshot of each of OUR live Instagram accounts' profile (grid pinned first,
highlight covers + titles, bio, link, avatar) through the burner path; never Scarlett's own browser profile, never a login.
 O1 each live model's IG account is read once per ICT day; a second run the same day reads nothing
 O2 images land under <state>/own_profiles/<handle>/<day>/ and the index lists grid (pinned first) + highlights + bio + link + avatar
 O3 login_required stops the whole run at once (recorded), no other account is read, nothing logs in
 O4 draft models' accounts and non-Instagram accounts are never read
 O5 another burner user cooling down / blocked -> the run waits (no profile load)
 O6 at most 12 grid + 20 highlight + 1 avatar images per account
 O7 image folders older than 14 days are pruned; the index keeps 30 snapshots per account
 O8 the store is registered (store_register domain) and a failed download keeps the snapshot (picture marked missing)
 O9 latest(handle) gives the newest snapshot; the sheet image path is confined to the store
Usage: python tests/test_own_profile_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="op-"))
os.environ["OWN_PROFILE_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import own_profile as OP  # noqa: E402
import story_inspo as SI  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)
ACCTS = [{"profile_id": "ig_a", "handle": "scarlett.rose.i", "platform": "instagram", "model": "M1"},
         {"profile_id": "ig_b", "handle": "@scarlett_2_rosie", "platform": "instagram", "model": "M1"},
         {"profile_id": "fb_1", "handle": "Scarlett FB", "platform": "facebook", "model": "M1"},
         {"profile_id": "ig_v", "handle": "vivian.x", "platform": "instagram", "model": "M2"}]
MODELS = {"M1": {"name": "Scarlett", "status": "live"}, "M2": {"name": "Vivian", "status": "draft"}}
OP.accounts_live = lambda: OP.live_ig(ACCTS, MODELS)


def page(h, n_grid=4, n_hl=2):
    ts = int(NOW.timestamp())
    items = [{"code": f"{h[:3]}G{i}", "media_type": 1 if i % 2 else 2, "taken_at": ts - i * 3600, "user": {"username": h},
              "image_versions2": {"candidates": [{"url": f"https://cdn/{h}/g{i}.jpg", "width": 540, "height": 960}]},
              **({"timeline_pinned_user_ids": [1]} if i == n_grid - 1 else {})} for i in range(n_grid)]
    hl = [{"node": {"id": f"highlight:{i}", "title": f"H{i}", "user": {"username": h},
                    "cover_media": {"cropped_image_version": {"url": f"https://cdn/{h}/h{i}.jpg"}}}} for i in range(n_hl)]
    return {"objs": [{"user": {"username": h, "biography": f"bio of {h}", "external_url": f"https://bridge.example/{h}",
                               "full_name": "Scarlett", "profile_pic_url_hd": f"https://cdn/{h}/avatar.jpg"}},
                     {"edges": hl}, {"items": items}], "html": "<html>ok</html>"}


seen, dl = [], []
OP.FETCH_HOOK = lambda h: (seen.append(h), page(h))[1]


def fake_dl(url, dest):
    dl.append(url)
    if "fail" in url:
        raise RuntimeError("media HTTP 403")
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    Path(dest).write_bytes(b"\xff\xd8jpg")
    return 5


OP.DOWNLOAD_HOOK = fake_dl
r1 = OP.run(now=NOW, log=lambda *a: None)
check("O1 both live IG accounts read", sorted(seen) == ["scarlett.rose.i", "scarlett_2_rosie"], seen)
check("O4 draft model + facebook never read", "vivian.x" not in seen and not any("FB" in s for s in seen), seen)
idx = json.loads((TMP / "own_profiles.json").read_text())
snap = idx["accounts"]["scarlett.rose.i"]["snaps"][-1]
check("O2 snapshot holds bio + link", snap["bio"] == "bio of scarlett.rose.i" and snap["link"].endswith("/scarlett.rose.i"), snap)
check("O2b grid pinned first", snap["grid"][0]["pinned"] and snap["grid"][0]["code"] == "scaG3", snap["grid"][:2])
check("O2c highlight titles + cover files", [h["title"] for h in snap["highlights"]] == ["H0", "H1"] and all(h.get("file") for h in snap["highlights"]),
      snap["highlights"])
day = "2026-11-25"
files = sorted(p.name for p in (TMP / "own_profiles" / "scarlett.rose.i" / day).iterdir())
check("O2d images stored under own_profiles/<handle>/<day>/", "avatar.jpg" in files and len(files) == 4 + 2 + 1, files)
check("O2e avatar kept", snap.get("avatar", {}).get("file", "").endswith("avatar.jpg"), snap.get("avatar"))
seen.clear()
r2 = OP.run(now=NOW + timedelta(hours=5), log=lambda *a: None)
check("O1b second run the same ICT day reads nothing", seen == [] and r2.get("idle"), r2)
seen.clear()
OP.run(now=NOW + timedelta(days=1), log=lambda *a: None)
check("O1c next day reads again", sorted(seen) == ["scarlett.rose.i", "scarlett_2_rosie"], seen)

# O3 login_required stops at once
seen.clear()


def stop_hook(h):
    seen.append(h)
    raise SI.Stop("login_required")


OP.FETCH_HOOK = stop_hook
r3 = OP.run(now=NOW + timedelta(days=2), log=lambda *a: None)
check("O3 login_required stops the run after the first account", len(seen) == 1 and r3.get("stopped") == "login_required", (seen, r3))
idx = json.loads((TMP / "own_profiles.json").read_text())
check("O3b the stop is recorded", (idx.get("scraper") or {}).get("stopped", {}).get("reason") == "login_required", idx.get("scraper"))
check("O3c no login is attempted (the module has no login code path)", "accounts/login" not in Path(OP.__file__).read_text().replace(
    '"/accounts/login"', ""), "login url in module")

# O5 another burner user paused -> wait
OP.FETCH_HOOK = lambda h: (seen.append(h), page(h))[1]
seen.clear()
OP.burner_wait = lambda now: "Story scrape is cooling down until later"
r5 = OP.run(now=NOW + timedelta(days=3), log=lambda *a: None)
check("O5 burner paused elsewhere -> no profile load", seen == [] and "cooling" in str(r5.get("waiting")), r5)
OP.burner_wait = lambda now: None

# O6 caps
dl.clear()
OP.FETCH_HOOK = lambda h: page(h, n_grid=30, n_hl=40)
OP.run(now=NOW + timedelta(days=4), log=lambda *a: None, only="scarlett.rose.i")
check("O6 at most 12 + 20 + 1 images", len(dl) == 33, len(dl))

# O8 failed download keeps the snapshot
dl.clear()
OP.FETCH_HOOK = lambda h: {"objs": [{"user": {"username": h, "biography": "b", "profile_pic_url_hd": "https://cdn/fail/avatar.jpg"}}],
                           "html": "<html>ok</html>"}
OP.run(now=NOW + timedelta(days=5), log=lambda *a: None, only="scarlett.rose.i")
s = OP.latest("scarlett.rose.i")
check("O8 failed download keeps the snapshot, picture marked missing", s and s["bio"] == "b" and s["avatar"].get("missing"), s)
import store_register as SR  # noqa: E402
dom = SR.owner("own_profiles.json")
check("O8b store registered", bool(dom), dom)

# O7 prune
old = TMP / "own_profiles" / "scarlett.rose.i" / "2026-11-01"
old.mkdir(parents=True)
(old / "x.jpg").write_bytes(b"x")
idx = json.loads((TMP / "own_profiles.json").read_text())
idx["accounts"]["scarlett.rose.i"]["snaps"] = [{"day": f"2026-10-{i:02d}"} for i in range(1, 32)] + idx["accounts"]["scarlett.rose.i"]["snaps"]
(TMP / "own_profiles.json").write_text(json.dumps(idx))
OP.FETCH_HOOK = lambda h: page(h)
OP.run(now=NOW + timedelta(days=6), log=lambda *a: None, only="scarlett.rose.i")
idx = json.loads((TMP / "own_profiles.json").read_text())
check("O7 folders older than 14 days pruned", not old.exists())
check("O7b index keeps 30 snapshots", len(idx["accounts"]["scarlett.rose.i"]["snaps"]) == 30, len(idx["accounts"]["scarlett.rose.i"]["snaps"]))

# O9 file path confinement
check("O9 a path inside the store resolves", OP.file_path("scarlett.rose.i/2026-12-01/avatar.jpg") is not None)
check("O9b ../ is refused", OP.file_path("../own_profiles.json") is None and OP.file_path("/etc/passwd") is None)
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
