"""ap1128 P Task 3: the screen says "unclear" less, honestly. (a) the bio link from a profile read (externalUrl) is stored for every
creator the reader returns and used; (b) a link-hub or own-site bio link is opened ONE hop with a plain GET (10 s, 1 MB, no cookies, no
JavaScript) and only outbound links naming a paid platform count; results are cached; a failed fetch = unclear, never a guess.
Under-18 hints still reject. Stubs only (FETCH_HOOK, temp state dir).
Usage: python tests/test_creator_screen_links_ap1128.py"""
import json, os, sys, tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="csl-"))
os.environ["CREATOR_SCREEN_STATE_DIR"] = str(TMP)
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "core"))
import creator_screen as CS  # noqa: E402
fails = []


def check(name, ok, got=None):
    print(("OK   " if ok else "FAIL ") + name + ("" if ok else f"  got={got!r}"))
    if not ok:
        fails.append(name)


HUB = b"""<html><a href="https://onlyfans.com/anna">my page</a><a href="https://www.tiktok.com/@anna">tt</a>
<script id="__NEXT_DATA__">{"links":[{"url":"https:\\/\\/fansly.com\\/anna"}]}</script></html>"""
CLEAN = b"""<html><a href="https://www.youtube.com/@bea">yt</a><a href="https://amazon.com/shop/bea">shop</a></html>"""
AIHUB = b"""<a href='https://www.fanvue.com/cat'>x</a>"""
EMPTY = b"""<html><body><div id="root"></div></body></html>"""
calls = []


def fetch(url):
    calls.append(url)
    if "anna" in url:
        return 200, url, HUB
    if "bea" in url:
        return 200, url, CLEAN
    if "cat" in url:
        return 200, url, AIHUB
    if "redir" in url:
        return 200, "https://onlyfans.com/dee", b""
    if "js" in url:
        return 200, url, EMPTY
    raise TimeoutError("read timed out")


CS.FETCH_HOOK = fetch
GRID = [{"code": "a", "type": "reel"}]
base = {"bio": "hi, gym and coffee", "highlights": [{"title": "gym"}], "grid": GRID, "reels": 5}

# (a) bio links from profile reads
CS.remember_profiles([{"handle": "anna", "external_url": "https://linktr.ee/anna", "bio": "hi", "followers": 1000},
                      {"handle": "bea", "external_url": "", "bio": "x"}])
st = json.loads((TMP / "creator_screen_profiles.json").read_text())
check("L1 every creator the reader returns is stored, with her bio link (an empty link is stored as none, not skipped)",
      st["profiles"]["anna"]["external_url"] == "https://linktr.ee/anna" and "bea" in st["profiles"]
      and st["profiles"]["bea"]["external_url"] is None, st)
row = CS.with_stored_link({"handle": "anna", "external_url": None})
check("L2 a creator with no link on her row gets the stored bio link", row["external_url"] == "https://linktr.ee/anna", row)
row = CS.with_stored_link({"handle": "anna", "external_url": "https://own.site"})
check("L3 a link already on her row is kept", row["external_url"] == "https://own.site", row)

# (b) one hop
s = CS.screen(CS.enrich({**base, "handle": "anna", "external_url": "https://linktr.ee/anna"}))
check("L4 a link hub whose page links OnlyFans (or Fansly, in its JSON) = onlyfans, and says it was opened",
      s["kind"] == "onlyfans" and any("opened" in r for r in s["reasons"]), s)
s = CS.screen(CS.enrich({**base, "handle": "cat", "external_url": "https://hoo.be/cat"}))
check("L5 a hub linking Fanvue = ai", s["kind"] == "ai", s)
s = CS.screen(CS.enrich({**base, "handle": "bea", "external_url": "https://bea-official.com"}))
check("L6 an own site opened with no paid platform on it, highlights read, nothing else = real, and says the page was opened",
      s["kind"] == "real" and any("opened" in r and "no paid platform" in r for r in s["reasons"]), s)
s = CS.screen(CS.enrich({**base, "handle": "bea", "external_url": "https://bea-official.com", "highlights": None}))
check("L7 ... but with her highlights not read she stays unclear", s["kind"] == "unclear", s)
s = CS.screen(CS.enrich({**base, "handle": "eve", "external_url": "https://linktr.ee/eve-timeout"}))
check("L8 a fetch that fails = unclear with the reason, never a guess", s["kind"] == "unclear" and any("could not be opened" in r for r in s["reasons"]), s)
s = CS.screen(CS.enrich({**base, "handle": "dee", "external_url": "https://bit.ly/redir"}))
check("L9 a link that redirects straight to a paid platform counts", s["kind"] == "onlyfans", s)
s = CS.screen(CS.enrich({**base, "handle": "jo", "external_url": "https://linktr.ee/js"}))
check("L10 a hub page with no readable outbound links (needs JavaScript) = unclear, not real", s["kind"] == "unclear", s)
n = len(calls)
CS.enrich({**base, "handle": "anna", "external_url": "https://linktr.ee/anna"})
check("L11 a second look at the same link reads the cache (no second GET)", len(calls) == n, calls[n:])
cache = json.loads((TMP / "creator_screen_links.json").read_text())
check("L12 the cache is a state file of its own with each link's result", cache["links"]["https://linktr.ee/anna"]["status"] == "ok"
      and cache["links"]["https://linktr.ee/eve-timeout"]["status"] == "fail", cache)
n = len(calls)
for u in ("https://instagram.com/x", "https://onlyfans.com/x", "https://www.tiktok.com/@x", "https://t.me/x"):
    CS.enrich({**base, "handle": "z", "external_url": u})
check("L13 only hubs and own sites are opened (social, chat and paid links are never fetched)", len(calls) == n, calls[n:])
for u in ("http://127.0.0.1/x", "http://localhost:8798/net_ledger", "http://10.0.0.5/", "ftp://x.com/y", "http://169.254.169.254/latest"):
    check(f"L14 a link to the server itself or a private address is refused before any request ({u})", CS._safe_url(u) is not None, u)
s = CS.screen(CS.enrich({**base, "handle": "kid", "bio": "16 | high school", "external_url": "https://linktr.ee/anna"}))
check("L15 under-18 hints still reject, whatever the link page says", s.get("rejected") is True and s["kind"] is None, s)
check("L16 the paid platform list is one place (PAID_PLATFORMS) and the screen's domain lists come from it",
      set(CS.AI_DOMAINS) | set(CS.PAID_DOMAINS) == {d for ds in CS.PAID_PLATFORMS.values() for d in ds}, CS.PAID_PLATFORMS)
s = CS.screen({**base, "handle": "q", "external_url": "https://linktr.ee/q"})
check("L17 screen without enrich (no fetch attempted) still says the hub is not followed: unclear", s["kind"] == "unclear", s)
print("ALL PASS" if not fails else f"{len(fails)} FAILED")
sys.exit(1 if fails else 0)
