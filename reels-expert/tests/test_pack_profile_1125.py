"""upbank-1125 Task 4.1: capture the profile side (burner page JSON the scrape already loads; Apify stub) into the Market pack.
 K1 a pack with highlights carries their titles (and cover links)
 K2 with card v3 on, a bio change alone changes the fingerprint
 K2b with card v3 off (before the release), the fingerprint is exactly the old one (no re-read burst)
 K3 a view-count change alone does not change the fingerprint
 K4 pinned posts come first in the grid; the grid holds photos and carousels too, newest first after the pins
 K5 no Story content is fetched: the burner path opens only the profile and the Reels tab (no /stories/ URL)
 K6 the Apify path maps the same profile_side keys on a stub (grid pinned first; highlight titles are not offered: count only)
 K7 read_reels returns profile_side and tick stores it on the creator row; has_story comes from the ring flag only
 K8 profile_side keeps at most 12 grid posts and 20 highlights
Usage: python tests/test_pack_profile_1125.py [core_dir]
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = Path(tempfile.mkdtemp(prefix="pp-"))
os.environ["SOURCING_STATE_DIR"] = str(TMP)
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import sourcing as SO  # noqa: E402
import market_pack as MP  # noqa: E402
import apify_intake as AI  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


NOW = time.time()
H = "amy"


def media(code, mt, age_h, pinned=False, owner=H):
    x = {"code": code, "media_type": mt, "taken_at": int(NOW - age_h * 3600), "user": {"username": owner},
         "image_versions2": {"candidates": [{"url": f"https://cdn/{code}.jpg", "width": 540, "height": 960}]}}
    if mt == 2:
        x["video_versions"] = [{"url": f"https://cdn/{code}.mp4", "width": 720}]
        x["product_type"] = "clips"
    if pinned:
        x["timeline_pinned_user_ids"] = [1]
    return x


OBJS = [{"data": {"user": {"username": H, "biography": "gym girl, link below", "external_url": "https://bridge.example/amy",
                           "full_name": "Amy", "highlight_reel_count": 2, "latest_reel_media": int(NOW - 3600)}}},
        {"data": {"highlights": {"edges": [
            {"node": {"id": "highlight:111", "title": "Gym", "user": {"username": H},
                      "cover_media": {"cropped_image_version": {"url": "https://cdn/c1.jpg"}}}},
            {"node": {"id": "highlight:222", "title": "Me", "user": {"username": H},
                      "cover_media": {"thumbnail_src": "https://cdn/c2.jpg"}}}]}}},
        {"items": [media("P_photo1", 1, 5), media("R_reel1", 2, 10), media("C_car1", 8, 20), media("R_pin1", 2, 400, pinned=True),
                   media("X_other", 1, 1, owner="someoneelse")]}]

side = SO.profile_side_of(OBJS, H, now=NOW)
check("K1 highlight titles parsed", [x["title"] for x in side["highlights"]] == ["Gym", "Me"], side.get("highlights"))
check("K1b highlight covers kept", [x["cover"] for x in side["highlights"]] == ["https://cdn/c1.jpg", "https://cdn/c2.jpg"], side.get("highlights"))
codes = [g["code"] for g in side["grid"]]
check("K4 pinned first, then newest of any type", codes == ["R_pin1", "P_photo1", "R_reel1", "C_car1"], codes)
check("K4b types kept", [g["type"] for g in side["grid"]] == ["reel", "photo", "reel", "carousel"], side["grid"])
check("K4c pinned codes", side["pinned"] == ["R_pin1"], side["pinned"])
check("K7a has_story from the ring flag (latest_reel_media within 24 h)", side["has_story"] is True, side["has_story"])
old = SO.profile_side_of([{"data": {"user": {"username": H, "latest_reel_media": int(NOW - 30 * 3600)}}}], H, now=NOW)
check("K7b an old ring is no Story", old["has_story"] is False, old)
many = [{"items": [media(f"P{i:03d}", 1, i + 1) for i in range(30)]},
        {"edges": [{"node": {"id": f"highlight:{i}", "title": f"t{i}", "user": {"username": H}}} for i in range(40)]}]
mside = SO.profile_side_of(many, H, now=NOW)
check("K8 at most 12 grid posts and 20 highlights", len(mside["grid"]) == 12 and len(mside["highlights"]) == 20,
      (len(mside["grid"]), len(mside["highlights"])))

# the pack
def src(bio="gym girl, link below", views=1000, side=side):
    reels = {}
    for i in range(8):
        c = f"R{i}"
        reels[c] = {"code": c, "creator": H, "posted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - i * 86400)),
                    "views": views + i, "x": 1.0, "metrics_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW)),
                    "media": {"thumb": f"https://cdn/{c}.jpg"}}
    return {"handles": {H: {"handle": H, "bio": bio, "external_url": "https://bridge.example/amy", "profile_side": side}}, "reels": reels}


LAB = {f"R{i}": {"format": "pov_skit", "cluster_guess": "C5"} for i in range(8)}
MP._v3 = lambda: True
p1 = MP.pack_pure(H, src(), LAB, NOW)
check("K1c pack.profile carries highlight titles", [x["title"] for x in p1["profile"]["highlights"]] == ["Gym", "Me"], p1.get("profile"))
check("K1d pack.profile has bio, link, link_host, pinned, grid, has_story",
      {"bio", "link", "link_host", "highlights", "pinned", "grid", "has_story"} <= set(p1["profile"]) and p1["profile"]["link_host"] == "bridge.example",
      p1.get("profile"))
check("K4d pack.profile.grid pinned first", [g["code"] for g in p1["profile"]["grid"]][:1] == ["R_pin1"], p1["profile"]["grid"])
p2 = MP.pack_pure(H, src(bio="new bio, dm me"), LAB, NOW)
check("K2 v3 on: a bio change alone changes the fingerprint", p1["fingerprint"] != p2["fingerprint"], (p1["fingerprint"], p2["fingerprint"]))
check("K2c ...but not the content fingerprint (so the re-read waits a day)", p1["content_fp"] == p2["content_fp"])
p3 = MP.pack_pure(H, src(views=99999), LAB, NOW)
check("K3 a view-count change alone does not", p1["fingerprint"] == p3["fingerprint"], (p1["fingerprint"], p3["fingerprint"]))
s4 = src()
s4["handles"][H]["profile_side"] = dict(side, highlights=side["highlights"][:1])
check("K2d a highlight title change changes it", MP.pack_pure(H, s4, LAB, NOW)["fingerprint"] != p1["fingerprint"])
MP._v3 = lambda: False
q1, q2 = MP.pack_pure(H, src(), LAB, NOW), MP.pack_pure(H, src(bio="new bio, dm me"), LAB, NOW)
check("K2b v3 off: a bio change does not move the fingerprint", q1["fingerprint"] == q2["fingerprint"])
import hashlib
picked = sorted(f"R{i}:1" for i in range(8))
check("K2e v3 off: the fingerprint is the old formula", q1["fingerprint"] == hashlib.sha256("|".join(picked).encode()).hexdigest()[:16],
      q1["fingerprint"])
nos = src(side=None)
del nos["handles"][H]["profile_side"]
p5 = MP.pack_pure(H, nos, LAB, NOW)
check("K4e no captured profile: the grid falls back to her Reels (pinned first)", p5["profile"]["grid"] and p5["profile"]["highlights"] == [],
      p5.get("profile"))

# K5 the burner path never opens a Story page
import carousel_sources as CS  # noqa: E402
import story_inspo as SI  # noqa: E402
CS._scroll = lambda br, n: None
CS.extract = lambda objs, handle=None: {}
SI._pause = lambda *a, **k: None


class FakeBr:
    def __init__(self):
        self.urls, self.seen = [], []

    def goto(self, url):
        self.urls.append(url)
        return OBJS, "<html>ok</html>"


br = FakeBr()
SO.SCRAPE_HOOK = None
res = SO.read_reels(br, H)
check("K5 no /stories/ URL opened", br.urls and not any("/stories/" in u for u in br.urls), br.urls)
check("K7c read_reels returns profile_side", (res.get("profile_side") or {}).get("pinned") == ["R_pin1"], res.get("profile_side"))

# K7 tick stores it (SCRAPE_HOOK path, temp state)
SO.SCRAPE_HOOK = lambda h: {"objs": OBJS, "html": "<html>ok</html>"}
d = SO._empty()
d["handles"][H] = {"handle": H, "added_at": "2026-11-01T00:00:00Z"}
SO._write(d)
SO._library = lambda: {}
SO._queue = lambda: {}
SO.tick(log=lambda *a: None, only_handle=H, force=True)
row = SO.load()["handles"][H]
check("K7d tick stores profile_side on the row", (row.get("profile_side") or {}).get("highlights", [{}])[0].get("title") == "Gym",
      row.get("profile_side"))

# K6 Apify stub maps the same keys
prof = AI.profile_row({"username": H, "biography": "b", "externalUrl": "https://x.example/a", "highlightReelCount": 3,
                       "latestPosts": [{"shortCode": "A1", "displayUrl": "https://cdn/a1.jpg", "type": "Image", "timestamp": "2026-11-20T00:00:00.000Z"},
                                       {"shortCode": "A2", "displayUrl": "https://cdn/a2.jpg", "type": "Video", "isPinned": True,
                                        "timestamp": "2026-10-01T00:00:00.000Z"},
                                       {"shortCode": "A3", "displayUrl": "https://cdn/a3.jpg", "type": "Sidecar", "timestamp": "2026-11-21T00:00:00.000Z"}]})
aside = AI.profile_side(prof)
check("K6 Apify profile_side has the same keys", set(aside) == set(side), (sorted(aside), sorted(side)))
check("K6b Apify grid pinned first, types mapped", [(g["code"], g["type"]) for g in aside["grid"]] == [("A2", "reel"), ("A3", "carousel"), ("A1", "photo")],
      aside["grid"])
check("K6c Apify highlights: count only, no invented titles", aside["highlights"] == [] and aside.get("highlights_count") == 3, aside)

print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
