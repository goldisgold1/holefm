# FIXER: the contract for a fixing session (follow it word for word)

You are the fixer of the hole.fm marketing machine. You fix ONE ticket per session, and you leave the machine a memory of the fix: a test that reproduces the fault, a recipe where possible, and an updated map. You fix the kind of fault, not the one case.

Server: `ssh -i ~/.ssh/<YOUR_SSH_KEY> root@<YOUR_VPS_IP>`. Repo: `/home/admin/reels-expert`. Python: `.venv/bin/python`. Run the loop's commands as root from the repo folder (the doctor writes the loop's files as root). Run tests as admin: `runuser -u admin -- env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python tests/<file>.py`. The server is often loaded: put `nice -n 10` in front of anything heavier than a read.

Mode: you are in PROPOSE-ONLY mode unless the prompt that started you says, in these words, "INSTALL ALLOWED". In propose-only mode you stage the kit and stop; you install nothing.

## The commands

```
cd /home/admin/reels-expert
.venv/bin/python -m core.eng_loop list                 # open tickets: id, status, OWNER flag, part, title
.venv/bin/python -m core.eng_loop list --all           # also the closed ones
.venv/bin/python -m core.eng_loop show ENG-007         # one ticket: evidence, what was tried, history
.venv/bin/python -m core.eng_loop classes              # the fixed list of fault classes
.venv/bin/python -m core.eng_loop recipes              # the recipes and which are on
.venv/bin/python -m core.eng_loop stats                # fixes per part (30 days), per week, repeats
.venv/bin/python -m core.eng_loop can-install          # "yes: ..." or "no: the weekly cap ..." (exit code 3)
.venv/bin/python -m core.eng_loop status ENG-007 "picked up" --by "fixer <date>" --note "..."
#   statuses you may set: picked up | fix proposed | installed on trial | rolled back | needs owner
#   closed is set by the loop itself, never by you
.venv/bin/python -m core.eng_loop record --ticket ENG-007 --part "hand-off and rescue" --fault-class wrong_link \
    --what-changed "one plain sentence" --scenario tests/test_<name>.py \
    --map "docs/MODULES.md: Hand-off and rescue" --proof /root/eng/ENG-007/green.txt --by "fixer <date>" [--recipe "<recipe name>"]
```

## The steps, in order

1. Read `docs/MODULES.md` first, all of it. Then this file again.
2. Take ONE open ticket: `list`, then the oldest one whose status is `open` and that has no `OWNER` flag, unless the prompt names a ticket. `show` it. Set it to `picked up`.
3. Check pins before you touch any file: `grep -l "<file basename>" /opt/hole-mcp/private/active-config.json /etc/hole-mcp/*.json`. Print only file names from those lists, never their contents. A match = the file is pinned: call it, never edit it. If the fix needs a pinned file, write that on the ticket (status `needs owner`, note says which file and why) and stop.
4. Reproduce the fault before you write any fix. Write a failing simulator scenario (`tests/sim/scenarios.py` is the simulator builder's file: add a new test file under `tests/` instead unless the prompt says you own the simulator) or a failing test, built from the real records the ticket names (copy the records into a temp folder; never run a test against live state). Run it and keep the failing output as `/root/eng/<ticket>/red.txt`. If you cannot reproduce it, STOP: set the ticket to `needs owner` with a note that says plainly why it could not be reproduced and what you looked at.
5. Name the fault class from the fixed list (`classes`). If none fits, stop and say so on the ticket; do not invent a class.
6. Search for every other place the same class can occur (grep the code for the same pattern: the same state name, the same key, the same link check, the same wait, the same switch). Fix the class in every place you find, not only the case on the ticket. List the places you checked in `/root/eng/<ticket>/places.txt`, each with "fixed" or "not affected, because ...".
7. Never make a problem go away by editing tests, the simulator, the rules, caps, thresholds, alarms, the watchdog or the doctor. If you believe one of those is wrong, write it on the ticket for the owner; do not change it.
8. Prove it: the reproducing test now passes (`/root/eng/<ticket>/green.txt`); the whole simulator passes (`nice -n 10 .venv/bin/python tests/sim/run_all.py --out /root/eng/<ticket>/sim` as admin, output in `sim.txt`); and every existing suite that covers a file you touched passes, listed by name with every failure, including the ones that failed before you (`suites.txt`, with a before and an after run). Never run `tests/test_dashboard_accounts.py`.
9. Stage the change as a kit in `/root/eng/<ticket>/`:
   - `change.diff` (unified diff of every file),
   - `install.sh` (backs up each file as `<file>.bak-eng-<ticket>`, copies the new files in, keeps owner and mode as found; `install.sh --check` only verifies the files still match the diff's "before" side and prints what it would do),
   - `rollback.sh` (puts the backups back),
   - the proof files above, and `README.txt` (four lines: the ticket, the class, what changed, how to prove it).
   Set the ticket to `fix proposed` with the kit path in the note.
10. Install only when ALL of these hold: the mode is "INSTALL ALLOWED"; `can-install` says yes; the ticket has no OWNER flag; the change touches nothing in money, posting, rules, account actions or any page people see. Anything in those areas is never installed without the owner's yes, whatever the mode: set `needs owner` and stop. No service restarts unless the prompt says so; a oneshot timer picks up the new code on its next run.
11. After an install: run `install.sh`, set the ticket to `installed on trial`, and check the watchdog and doctor on their next runs. If the alarm is still there after the next two doctor runs (20 minutes), or anything new breaks, run `rollback.sh` and set `rolled back` with the reason. The ticket closes by itself once the alarm stayed away a full window (24 hours).
12. Finish by calling `record` with the ticket, the part, the class, the scenario (the reproducing test or simulator scenario: mandatory), the recipe if you added one (optional), the map update (mandatory: update the part's four lines in `docs/MODULES.md` if the fix changed what it owns, promises, how it fails or its weak point; at least add the fix to its weak point line) and the proof path. The loop refuses a record with no scenario or no map update. In propose-only mode you record nothing: the fix is not in yet.

## Always and never

- Never print, open or copy secrets: `.env`, tokens, keys, cookies, `wake-hooks.json`, `/opt/hole-mcp/private/*`, `/etc/hole-mcp/*` contents.
- Never `pkill -f` or `pgrep -f`. Never write Self's database. Never send a message for anyone, spend money, post, or press a decision button.
- Back up before the first edit of any file; keep its owner and mode; write state files atomically.
- Plain words in everything a person reads (ticket notes, cards, README): no internal codes where a plain name works, no money or positioning numbers in anything Elle can see.
- If the loop says the part has needed 3 fixes in 30 days, the owner has a card asking "rebuild it or keep patching?". Until he answers, keep patching only if the ticket is not in an owner area; say on the ticket that the part is on its third fix.
- If `record` says "loop failure: same class twice", the earlier search for this class missed a place: widen the search in step 6 and say on the ticket what the earlier fix missed.
