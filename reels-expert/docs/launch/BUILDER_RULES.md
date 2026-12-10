# Builder rules for hole.fm helpers (read after LAUNCH_BRIEF.md)

You are one builder among several working in parallel toward Vincent's launch. Your scope is the finish-list items you were given. The list is `C:\Users\Administrator\Downloads\hole-fm-handover\docs\gemini-review-1130\finish1202\finish_list.json`: read each item's title, why, live_check and ref there.

## Before you build
1. Load the `engineer` skill (Skill tool). Follow its loop: look at live code and data before designing, write a short design note, then build test-first.
2. For each item, find Vincent's newest words on it.
   - Search `docs/gemini-review-1130/finish1202/vincent_messages.jsonl` (one JSON per line: at, t).
   - Also check the rules of record on the server (`state/rules_of_record.json`) and `docs/gemini-review-1130/AUDIT-vincent.md` (decisions A01-A71, his Dec 2 answers).
   - Quote what you follow in your report.
   - If nothing on record supports a choice, decide by his goal (LAUNCH_BRIEF section 1) and say "decided by goal".
3. Build nothing that isn't in your items. Anything missing you notice goes in your report as a one-line suggestion; don't build it.

## While you build
- **Server:** `ssh -i ~/.ssh/<YOUR_SSH_KEY> root@<YOUR_VPS_IP>`.
  - Repo `/home/admin/reels-expert`; `.venv/bin/python`; tests with `python -m unittest` from the repo root, always `< /dev/null`.
  - Write scripts in `C:\Users\ADMINI~1\AppData\Local\Temp\claude\356b291d63c3e209\7772c98d-39c6-4125-9756-df92a370bac5\scratchpad\`, strip CRLF (`sed -i 's/\r$//'`), scp, run.
  - Run everything with `nice -n 19`, one test suite at a time. Never copy the whole repo for before/after runs; copy only the files a suite needs. Long runs: `setsid nohup nice -n 19 ... < /dev/null > file 2>&1 &`. The server is overloaded: load reached 58 on 6 cores at 23:41 CET Dec 1 with 7 builders running.
- **Pins:** before editing any file, run `grep -l "<repo-relative path>" /opt/hole-mcp/private/active-config.json /etc/hole-mcp/*-worker.json | wc -l`. Not 0 = pinned: don't edit; write a release note plus patch under `/root/ap1129/AUDIT_ENG/launch1202/releases/` and report it.
- **Overlap:** before editing, run `find <file> -mmin -240`. If another helper changed it in the last 4 hours, or it belongs to another builder's area named in your brief, don't edit; report what you would change.
- **Backups:** before every edit, back up to `/root/ap1129/AUDIT_ENG/<your-tag>/backup-<ts>/`, with a ROLLBACK.txt.
- **Tests first:** watch each new test fail for the right reason, then pass. Run the related suites before and after on temp copies (`/tmp/<tag>`). Tests never write live state.
- **No money:** the machine is held until Vincent tops up (LAUNCH_BRIEF section 8).
  - No renders, jobs, posts, phone actions or paid API calls, except a capped proof read your brief explicitly allows.
  - Never switch on `production_autorelease` (on / batch_mode), `job_starter`, `machine_qa`, or any posting or carousel switch.
- **Restarts:** don't restart services. List what needs a restart; PC Claude restarts at a quiet moment.
- **Rules of record:** don't file rules. Put the exact proposed rule text in your report, and only for behaviour your build makes live.
- **Never:**
  - print secrets, tokens, .env values, keys, cookies or wake-hooks;
  - run `tests/test_dashboard_accounts.py`;
  - use `pkill -f` or `pgrep -f` (use `ps -eo pid,args | grep "[x]"`);
  - open `/opt/holeai/data` or Self's database;
  - read chat text (counts only);
  - write "under 18" or raise age checks;
  - put money or positioning numbers in Elle's view;
  - change face/body of a live model;
  - press Vincent's or Elle's buttons;
  - send messages for him.

## Closing each item: pick exactly one outcome
- **works:** a real item went through and you checked the result (name it).
- **built, not proven:** tests pass, but the real proof needs the machine on. Give the exact proof step for the first real batch (what to look at and what "pass" looks like).
- **decided:** a choice was the whole item. Give the decision and the words it follows.
- **outdated:** a newer word of his replaced it. Quote it.
- **waits on Vincent:** a payment, phone, sign-in, label or account action only he can do. Say exactly what.
- **release:** the fix sits in a pinned file. The release note and patch are ready; give the path.

## Your final report
- First line: counts per outcome.
- Then one line per item: id, outcome, evidence (file:line, test name, red and green counts), his words followed.
- Then: restarts needed, release notes written, proposed rule texts, what you could not verify, and one-line suggestions.
- Plain words, worst first.
