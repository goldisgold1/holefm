"""Nightly look map + US signal check (reels-looks.service). Coder Nov 27 2026: moved out of an inline
ExecStart whose nested quotes broke (SyntaxError). Same steps and output as the us-1126 drop-in.
fix1201 (owner Dec 1 2026, AUDIT_ENG pA fix 4): the US check's output (state/us_check.json) has no reader; it runs only while
state/upstream.json switches.market_unread_steps is true (absent = off). The code stays; the result says "off"."""
import json, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import looks as LK, market_space as MS

r = {"looks": LK.run(600)}
r["map"] = len(MS.build("look")["groups"])
r["named"] = MS.draft_names("look", refresh=True)
try:
    import upstream_switches as US
    unread_on = US.on("market_unread_steps")
except Exception:   # unreadable switches = off (the default)
    unread_on = False
if unread_on:
    try:
        import us_check as UC
        r["us_check"] = UC.run(600)
    except Exception as e:
        r["us_check_error"] = repr(e)[:160]
else:
    r["off"] = ["us_check"]
print(json.dumps(r))
