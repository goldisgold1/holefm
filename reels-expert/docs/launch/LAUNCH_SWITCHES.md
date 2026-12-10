# Launch switch sheet (what launch day turns back on)

Under R-LAUNCH-HOLD, everything that could spend money was held on Dec 1-2 while the upgrades finish. Launch happens only after Vincent's word and his top-ups. The steps below are in order. Every hold kept its old value (a `held_before` field or a backup), so each switch goes back to exactly what it was.

## 0. Before anything (Vincent)
1. Pay Zernio: done (Dec 2; read checked 08:17 CET).
2. WaveSpeed: done (balance $9.21, checked Dec 2 09:40 CET).
3. OpenRouter: done ($10.75 left, checked Dec 2 10:05 CET).
4. Bring the Insights phone online (wireless debugging + PC push), with Elle.
5. Higgsfield: done (Vincent Dec 2: 3000 credits).
6. His word: "launch" (lifts R-LAUNCH-HOLD; the rule says lifting is his word only).

## 1. Switches, in order (PC Claude runs these and checks each one)
| # | What | File / switch | Held value now | Launch value | Held since |
|---|---|---|---|---|---|
| 0 | Bridge paid pause (backstop: the bridge refuses every new paid job) | `/var/lib/dot-bridge/paid_pause.json` | present (R-LAUNCH-HOLD) | delete the file | Dec 2 02:20 CET |
| 1 | Production batches (Mon/Thu) + auto-release | `state/production_autorelease.json` on, batch_mode | false, false | the `held_before` values: on true, batch_mode true | Dec 1 23:20 CET |
| 2 | Job starter (caps 150 credits/day, 4,000/month; Production credit floor 30%; per-account cap by posted Reels) | `state/job_starter.json` on | false | true | Dec 1 22:28 CET |
| 2b | Server starts Stage A test Reels inside the day's test room (SIM-10; 3 h after the Producer was handed them with no job; once per Test, card and version) | `state/job_starter.json` key `stage_a` | absent (off) | true, only after Production's first batch is proven; then check `python -m core.job_starter stagea` starts no more than the room | - |
| 3 | Carousel autopilot | `state/content_autopilot.json` on, carousels | false, false | `held_before` | Dec 2 ~01:30 CET |
| 4 | Story making | `state/stories_hold.json` on | true | false | Dec 2 ~01:30 CET |
| 5 | Carousel Maker wakes | `state/carousels_hold.json` | held | off | Dec 2 ~01:30 CET |
| 6 | Carousel desire backfill (Gemini) | `state/upstream.json` settings carousel_desire_backfill | false | true | Dec 2 ~01:30 CET |
| 7 | Release F02 + C-VD03 (Stage A several tests per account; 48 h deadline) | `/root/ap1129/AUDIT_ENG/launch1202/releases/F02.md`, `C-VD03.md` | staged | install by release | - |
| 7b | Bot Review editing (a bot edit is a render; its AI ask is a paid Gemini read) | `state/reel_edit_bots.json` on | false | true (tell Elle first) | Dec 2 02:14 CET |
| 8 | PC posters (Stories + carousels) | `schedule_posters_1202.ps1 -Register`; `story_poster.json` enabled + carousel_enabled | off | his first live switch-on after a dry run | - |

## 2. Stays as it is at launch
- **machine_qa "person approves":** Elle approves every Reel until a Review check is proven (R-MACHINE-QA).
- **Market bot memo and bets hold:** until the persona map passes its exam.
- **Gemini production cap:** $5 per UTC day.
- **The disk cleaner's final purge:** off until his yes (B30).

## 3. First real batch: the proofs to watch
- **D01 / D21 / H09-fix:** a render with the smart prompter's direction, then the render hold, Review, 1080p, post and 48 h read, end to end.
- **F01:** captions with hosted true in `state/asr_hosted_log.jsonl`.
- **F03:** a released job filed under its task id.
- **C-PO09, C-PO10, C-PO11:** the daily cap, the payment hold, the status guard on real sends.
- **SIM-1 / SIM-2:** the Stage A clock starts at the 6th approved Reel, and a weak batch closes after 7 days.
- Everything listed "ready" on the tracker, each with its own proof step.
