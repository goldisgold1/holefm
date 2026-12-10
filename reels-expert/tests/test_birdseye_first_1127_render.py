"""befirst-1127 (Vincent: "the new bird eye is nowhere to be seen, it displays the old birdseye"): inside the HUD (?view=sheet / framed)
the page shows ONLY the new Bird's-eye (sourcing machine + decisions) with a loading line, never the old 12-step chain first;
the full chain stays one button away; outside the HUD nothing changes. Usage: python3 be_test.py [file:///path or default]"""
import sys, time; sys.path.insert(0,"/root/hudv2/upbank1125/p6")
import render6_lib as r6
from playwright.sync_api import sync_playwright
fails=[]
def check(n, ok, got=None):
    print(("OK   " if ok else "FAIL ")+n+("" if ok else f"  got={got!r}"))
    if not ok: fails.append(n)
vis = "id=>{const e=document.getElementById(id);return !!e && getComputedStyle(e).display!=='none' && e.getBoundingClientRect().height>0}"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path=r6.CH)
    errs=[]
    pg=b.new_page(viewport={"width":1400,"height":900}); pg.on("pageerror", lambda e: errs.append(str(e)[:150])); pg.route("**/*", r6.handler("Vincent"))
    pg.goto(r6.BASE+"/assets/hole/birdseye.html?view=sheet", wait_until="domcontentloaded")
    b2 = pg.inner_text("#sheets") or ""
    pg.wait_for_timeout(1500)
    check("B1 sheet view: the old chain is not shown while the new Bird's-eye loads", not pg.evaluate(vis, "app"))
    check("B2 sheet view: a loading line shows right away", "Opening" in b2, b2[:80])
    t0=time.time(); pg.wait_for_function("document.getElementById('sheets').innerText.includes('Sourcing machine')", timeout=60000)
    print("   new Bird's-eye shown after", round(1.5+time.time()-t0,1), "s")
    check("B3 sheet view: the new Bird's-eye is on screen and the chain still hidden", pg.evaluate(vis,"sheets") and not pg.evaluate(vis,"app"))
    check("B4 the full chain is one button away", pg.locator("#swap").is_visible())
    pg.click("#swap"); pg.wait_for_timeout(500)
    check("B5 pressing it shows every step and number", pg.evaluate(vis,"app") and "12" not in pg.inner_text("#swap"))
    pg2=b.new_page(viewport={"width":1400,"height":900}); pg2.route("**/*", r6.handler("Vincent"))
    pg2.goto(r6.BASE+"/assets/hole/birdseye.html", wait_until="domcontentloaded"); pg2.wait_for_timeout(4000)
    check("B6 outside the HUD (no ?view=sheet, not framed) the page is unchanged: the chain shows", pg2.evaluate(vis,"app"))
    check("B7 no page errors", not errs, errs)
    b.close()
print("ALL PASS" if not fails else f"{len(fails)} FAILED"); sys.exit(1 if fails else 0)
