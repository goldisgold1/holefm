"""upbank-1125 Task 4.2: card v3, the two halves (reel_side + profile_side) + a server-filled clarity number. Pure stubs.
 C1 a card without profile_side is refused when v3 is required, accepted (as v2) when not
 C2 an outfit with 2 frame cites is refused (3+)
 C3 a highlight title not in her pack is refused; a pin not in her pinned set is refused; a grid cite outside her grid is refused
 C4 clarity is computed by the server ({reel, profile, surfaces}); a bot-sent clarity is refused
 C5 a v2 card on record stays readable and counts as before (counted() unchanged; due_pure does not treat v2/v3 as v1)
 C6 a fingerprint change from a bio edit re-opens her card (due_pure), at most once a day
 C7 stories.seen true is refused (Stories are never viewed); a bio CTA quote must be in her bio; link host must be her link's host
 C8 market_bot.check_card routes a v3 card through check_v3 (v 3, profile_side kept) and refuses unknown keys
Usage: python tests/test_card_v3_1125.py [core_dir]
"""
import os
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(HERE, "..", "core"))
import positioning_codebook as PC  # noqa: E402
import positioning_card as PCARD  # noqa: E402
import market_bot as MB  # noqa: E402

fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


def refused(fn, *a, match=""):
    try:
        fn(*a)
        return "accepted"
    except (PC.Refused, MB.Refused) as e:
        return True if match.lower() in str(e).lower() else f"refused for another reason: {e}"


BOOK = PC.load()
PACK = {"handle": "@amy", "ready": True, "fingerprint": "f" * 16, "content_fp": "c" * 16, "picked": 4,
        "creator": {"bio": "california girl / gym & travel. tap the link for my diary"},
        "recent": [{"code": c} for c in ("R1aaaa", "R2aaaa", "R3aaaa", "R4aaaa")], "outliers": [],
        "profile": {"bio": "california girl / gym & travel. tap the link for my diary", "link": "https://bridge.example/amy",
                    "link_host": "bridge.example", "highlights": [{"title": "Gym", "cover": None}, {"title": "Travel", "cover": None}],
                    "pinned": ["P1aaaa"], "grid": [{"code": "P1aaaa", "type": "photo", "pinned": True}, {"code": "G2aaaa", "type": "photo"}],
                    "has_story": True}}
ok = lambda e: True  # noqa: E731


def card(**kw):
    c = {"persona": {"value": "glamour", "cites": [{"id": "reel:R1aaaa#0", "note": "studio"}, {"id": "reel:R2aaaa#1", "note": "hotel"},
                                                   {"id": "bio", "note": "bio: \"gym & travel\""}]},
         "face_body": {"face": {"value": "soft", "cites": [{"id": f"reel:R{i}aaaa#0", "note": "soft jaw"} for i in (1, 2, 3)]},
                       "build": {"value": "curvy", "cites": [{"id": "reel:R1aaaa#2"}, {"id": "reel:R2aaaa#2"}]},
                       "chest": {"value": "cant_tell", "cites": []},
                       "hair": {"colour": "dark_brown", "length": "long", "cites": [{"id": "reel:R1aaaa#0"}, {"id": "reel:R2aaaa#0"}]}},
         "reel_side": {"outfit": {"value": "white tank top, gym leggings", "cites": [{"id": f"reel:R{i}aaaa#1", "note": "tank"} for i in (1, 2, 3)]}},
         "profile_side": {"bio_cta": {"quote": "tap the link for my diary", "cites": ["bio"]},
                          "link": {"type": "bridge page", "host": "bridge.example"},
                          "pins": [{"code": "P1aaaa", "shows": "her in the gym mirror"}],
                          "highlights": [{"title": "Gym", "shows": "workouts"}],
                          "grid": {"shows": "gym mirror shots and travel", "cites": ["grid:P1aaaa", "grid:G2aaaa"]},
                          "stories": {"seen": False}},
         "core_desire": "to be singled out", "desire_group": "singled_out", "remembered_for": "gym diary", "role": "gym girlfriend",
         "confidence": "medium"}
    c.update(kw)
    return c


CL = [{"id": "C5", "reels": ["R1aaaa", "R2aaaa", "R3aaaa"], "n": 3}]
r = PCARD.check_v3(card(), PACK, BOOK, ok, CL)
check("C0 a good v3 card passes, v 3", r["v"] == 3 and r["profile_side"]["highlights"][0]["title"] == "Gym", r.get("v"))
check("C0b reel_side carries the outfit + server-filled hair + clusters", r["reel_side"]["outfit"]["value"].startswith("white tank")
      and r["reel_side"]["hair"] == {"colour": "dark_brown", "length": "long"} and r["reel_side"]["clusters"] == ["C5"], r.get("reel_side"))
check("C4 clarity computed by the server", r["clarity"] == {"reel": 3 + 2, "profile": 1 + 1 + 1 + 2 + 1, "surfaces": 5}, r.get("clarity"))
check("C4b a bot-sent clarity is refused", refused(PCARD.check_v3, card(clarity={"reel": 99}), PACK, BOOK, ok, CL, match="clarity") is True)
c = card()
c["reel_side"]["outfit"]["cites"] = c["reel_side"]["outfit"]["cites"][:2]
check("C2 outfit with 2 cites refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="3+") is True)
c = card()
c["profile_side"]["highlights"] = [{"title": "Food", "shows": "meals"}]
check("C3 highlight title not in her pack refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="Food") is True)
c = card()
c["profile_side"]["pins"] = [{"code": "G2aaaa", "shows": "x"}]
check("C3b a pin that is not pinned refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="pinned") is True)
c = card()
c["profile_side"]["grid"]["cites"] = ["grid:ZZZZZZ"]
check("C3c a grid cite outside her grid refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="grid") is True)
c = card()
c["profile_side"]["stories"] = {"seen": True}
check("C7 stories.seen true refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="never viewed") is True)
c = card()
c["profile_side"]["bio_cta"]["quote"] = "dm me for more"
check("C7b a bio CTA not in her bio refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="bio") is True)
c = card()
c["profile_side"]["link"]["host"] = "stacked.com"
check("C7c a link host other than hers refused", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="host") is True)
c = card()
del c["profile_side"]
check("C1 check_v3 refuses a card without profile_side", refused(PCARD.check_v3, c, PACK, BOOK, ok, CL, match="profile_side") is True)
c2 = {k: v for k, v in card().items() if k not in ("reel_side", "profile_side")}
v2 = PCARD.check_v2(c2, PACK, BOOK, ok, CL)
check("C5 a v2 card still checks and counts as before", v2["v"] == 2 and v2["checks"]["counted"] is True)

# C1 / C8 through market_bot.check_card with the switch
MB.card_v3_required = lambda: True
MB.card_v2_required = lambda: True
mb = MB.check_card(card(), PACK, "f" * 16, None, book=BOOK, resolves=ok, clusters=CL)
check("C8 check_card routes v3: v 3 + profile_side kept", mb.get("v") == 3 and "profile_side" in mb and "clarity" in mb, mb.get("v"))
check("C1b v3 required: a card without profile_side is refused", refused(MB.check_card, c2, PACK, "f" * 16, None, match="profile_side") is True)
check("C8b unknown key refused", refused(MB.check_card, card(extra_thing="x"), PACK, "f" * 16, None, match="unknown") is True)
MB.card_v3_required = lambda: False
mb2 = MB.check_card(c2, PACK, "f" * 16, None, book=BOOK, resolves=ok, clusters=CL)
check("C1c v3 not required: a v2 card is accepted as before", mb2.get("v") == 2, mb2.get("v"))
mb3 = MB.check_card(card(), PACK, "f" * 16, None, book=BOOK, resolves=ok, clusters=CL)
check("C1d v3 not required: a card that carries the halves is checked as v3", mb3.get("v") == 3, mb3.get("v"))

# C5 / C6 due_pure
NOW = datetime(2026, 11, 25, 12, tzinfo=timezone.utc)
iso = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
pk = dict(PACK, handle="@amy", fingerprint="a" * 16, content_fp="c" * 16, feed_stale=False)
for v in (2, 3):
    cards = {"amy": {"v": v, "fingerprint": "a" * 16, "content_fp": "c" * 16, "at": iso(NOW - timedelta(days=3))}}
    due = [x for x in MB.due_pure([pk], cards, {"2026-W48": {}}, set(), {}, NOW, cap=8) if x["kind"] == "competitor"]
    check(f"C5b a v{v} card on the same pack is not due for a re-read", due == [], due)
pk2 = dict(pk, fingerprint="b" * 16)   # bio edit: the fingerprint moves, the Reels (content_fp) do not
cards = {"amy": {"v": 3, "fingerprint": "a" * 16, "content_fp": "c" * 16, "at": iso(NOW - timedelta(hours=7))}}
due = [x for x in MB.due_pure([pk2], cards, {"2026-W48": {}}, set(), {}, NOW, cap=8) if x["kind"] == "competitor"]
check("C6 a bio edit 7 h after the card is NOT due yet (once a day)", due == [], due)
cards["amy"]["at"] = iso(NOW - timedelta(hours=25))
due = [x for x in MB.due_pure([pk2], cards, {"2026-W48": {}}, set(), {}, NOW, cap=8) if x["kind"] == "competitor"]
check("C6b ...and due after 24 h", len(due) == 1, due)
print("ALL OK" if not fails else f"{len(fails)} FAIL")
sys.exit(1 if fails else 0)
