"""ap1128 N (owner Nov 28): every creator candidate is screened from her profile itself (bio + bio link, highlight titles, grid, Reels):
kind = ai (paid AI page: Fanvue / Stacked or similar) | onlyfans (a real girl with a paid page) | real (no paid page anywhere we can read)
| unclear. A paid link often sits in a HIGHLIGHT, so "no bio link" is never "real" unless her highlights were read. Anything that could
suggest under 18 = rejected, no kind. Evidence missing = unclear, never a guess. Pure function + stubs only.
Usage: python tests/test_creator_screen_ap1128.py"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


try:
    import creator_screen as CS  # noqa: E402
except ImportError as exc:
    print("FAIL S0 core/creator_screen.py exists", repr(exc))
    sys.exit(1)

GRID = [{"code": "a", "type": "reel"}, {"code": "b", "type": "photo"}]
base = {"handle": "x", "bio": "hi, gym and coffee", "external_url": "", "highlights": [{"title": "gym"}, {"title": "travel"}],
        "grid": GRID, "reels": 12}
s = CS.screen({**base, "external_url": "https://www.fanvue.com/x"})
check("S1 a Fanvue bio link = ai, and the evidence names the link", s["kind"] == "ai" and "fanvue.com" in (s["evidence"]["bio_link"] or ""), s)
check("S2 a Stacked bio link = ai", CS.screen({**base, "external_url": "https://stacked.com/x"})["kind"] == "ai")
check("S3 an OnlyFans bio link = onlyfans", CS.screen({**base, "external_url": "https://onlyfans.com/x"})["kind"] == "onlyfans")
check("S4 bio wording counts, not only the link (\"AI model\" in the bio)", CS.screen({**base, "bio": "AI model | virtual girl"})["kind"] == "ai")
check("S5 bio wording for a paid real page (\"my OF\")", CS.screen({**base, "bio": "new OF page, come say hi"})["kind"] == "onlyfans")
s = CS.screen({**base, "highlights": [{"title": "VIP telegram"}, {"title": "me"}]})
check("S6 a paid hint in a HIGHLIGHT is never real; platform unknown = unclear, with a highlight reason",
      s["kind"] == "unclear" and any("highlight" in r and "VIP telegram" in r for r in s["reasons"]) and s["evidence"]["highlights"]["read"] is True, s)
s = CS.screen({**base, "highlights": [{"title": "my onlyfans 🔗"}]})
check("S7 a highlight naming the platform gives the kind, and says the kind rests on a highlight",
      s["kind"] == "onlyfans" and any("rests on a highlight" in r for r in s["reasons"]), s)
s = CS.screen({**base, "highlights": None})
check("S8 no bio link and highlights NOT read = unclear (never real), and it says highlights could not be read",
      s["kind"] == "unclear" and any("highlights could not be read" in r for r in s["reasons"]), s)
s = CS.screen(base)
check("S9 no hint in bio, bio link or read highlights, with a grid and Reels = real, and says what was not checked",
      s["kind"] == "real" and any("not checked" in r for r in s["reasons"]), s)
s = CS.screen({**base, "external_url": "https://linktr.ee/x"})
check("S10 a link hub is not followed (no module does it): unclear, and it says so", s["kind"] == "unclear" and any("link hub" in r for r in s["reasons"]), s)
check("S11 \"check my highlights\" in the bio is a paid-page hint, not real", CS.screen({**base, "bio": "19 • miami\n↓ check my highlights ;)"})["kind"] == "unclear")
check("S12 missing bio = unclear", CS.screen({**base, "bio": None})["kind"] == "unclear")
check("S13 missing grid and Reels = unclear", CS.screen({**base, "grid": None, "reels": None})["kind"] == "unclear")
s = CS.screen({**base, "external_url": "https://fanvue.com/x", "highlights": [{"title": "my onlyfans"}]})
check("S14 conflicting hints (AI link and OF highlight) = unclear", s["kind"] == "unclear", s)
for bio in ("17 | texas", "16 y/o", "high school senior", "class of 2028"):
    s = CS.screen({**base, "bio": bio})
    check(f"S15 under-18 hint '{bio}' = rejected, no kind, not relevant", s.get("rejected") is True and s["kind"] is None and s["relevant"] == "no", s)
check("S16 an adult age or a birth year is not a minor hint (\"19 • miami\", \"07🙈 Minnesota\")",
      not CS.screen({**base, "bio": "19 • miami"}).get("rejected") and not CS.screen({**base, "bio": "07🙈 Minnesota"}).get("rejected"))
s = CS.screen({**base, "highlights": [{"title": "16 🎂"}]})
check("S17 under-18 hint in a highlight title = rejected too", s.get("rejected") is True, s)
check("S18 relevance from the map closeness: at/above the R-AUTO-ADD bar yes, below no, none unclear",
      CS.screen({**base, "closeness": 0.85})["relevant"] == "yes" and CS.screen({**base, "closeness": 0.5})["relevant"] == "no"
      and CS.screen(base)["relevant"] == "unclear")
check("S19 relevance for a watched creator already on the map = yes with the Reel count", CS.screen({**base, "on_map_reels": 9})["relevant"] == "yes")
s = CS.screen(base)
check("S20 the result shape", set(s) >= {"kind", "relevant", "reasons", "evidence"} and set(s["evidence"]) >= {"bio_link", "grid_sample", "reel_sample", "highlights"}, s)
for bio in ("look at my highlights 🫶🏻", "Check out my highlight 👇", "don’t check my storyy 👀", "yes i have one.. 😜",
            "come peek at my story", "✨ @penthouse pet • march ‘26", "“me” on everything🫶🏻"):
    check(f"S21 dry-pass misses: bio {bio!r} is a paid-page hint, not real", CS.screen({**base, "bio": bio})["kind"] == "unclear", CS.screen({**base, "bio": bio}))
for t in ("here 👈🏻", "Its here 💙", "here ;))", "clicky here"):
    check(f"S22 dry-pass misses: highlight {t!r} is a paid-page hint", CS.screen({**base, "highlights": [{"title": t}]})["kind"] == "unclear")
check("S23 plain highlight titles stay plain (me, farm life, Cosplay)", CS.screen({**base, "highlights": [{"title": "Me🖤"}, {"title": "farm life🌾"}, {"title": "Cosplay"}]})["kind"] == "real")
s = CS.screen({**base, "link_stickers": [{"url": "https://onlyfans.com/x", "where": "highlight"}]})
check("S24 a link sticker read from a highlight (story_inspo already reads them) gives the kind, resting on a highlight",
      s["kind"] == "onlyfans" and s["evidence"]["highlights"]["link_stickers_read"] is True and any("rests on a highlight" in r for r in s["reasons"]), s)
s = CS.screen({**base, "link_stickers": [{"url": "https://oopsie.bio/x", "where": "story"}]})
check("S25 a sticker to a link hub (oopsie.bio) is a hub: unclear, not real", s["kind"] == "unclear" and any("link hub" in r for r in s["reasons"]), s)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
