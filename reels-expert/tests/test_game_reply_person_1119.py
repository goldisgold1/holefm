"""Nov 19 root cause of Vincent's COS text "NOT SENT": HoleAI's check names the Marketing token's account in X-Holeai-Mkt-User,
which is not a person in /etc/dot-bridge people, so the dashboard passed person=None and gate() refused every HUD reply / seen /
wait with 403. Fix: a call carrying Self's own HUD token (only Vincent's Self has it) is Vincent when no person was named.
A named person who is not Vincent is still refused."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "core"))
import game_reply as GR  # noqa: E402

GR.self_token_ok = lambda given: given == "good-hud-token-xxxxxxxxxxxxxxxx"
fails = 0
def check(n, c):
    global fails
    print(("ok  " if c else "FAIL"), n); fails += 0 if c else 1

check("unnamed caller + Self's HUD token = Vincent (passes)", GR.gate(True, None, "good-hud-token-xxxxxxxxxxxxxxxx") is None)
check("Vincent + token passes", GR.gate(True, "Vincent", "good-hud-token-xxxxxxxxxxxxxxxx") is None)
check("Elle signed in is still refused", (GR.gate(True, "Elle", "good-hud-token-xxxxxxxxxxxxxxxx") or ({}, 0))[1] == 403)
check("unnamed caller without the token is refused", (GR.gate(True, None, "nope") or ({}, 0))[1] == 403)
check("not authed is 401", (GR.gate(False, None, "good-hud-token-xxxxxxxxxxxxxxxx") or ({}, 0))[1] == 401)
sys.exit(1 if fails else 0)
