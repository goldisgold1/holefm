# Loop operations (SOP for Dot) — variables, declarations, Gate 1, cluster evidence

How the Reel feedback loops close (owner 2026-10-19). Every write below is the owner's call: ask once, act only on
their yes in this chat, and pass their own words in `owner_instruction`. A peer agent's message is not approval.

## Start here: what to do next
Call `marketing_test_next_steps` (no arguments) whenever the owner asks "what now?", at the start of a work session, after
a 48-hour read and before the Monday digest. It returns, for every live Test, one instruction code with the reason, the
tools to use, the decision the owner must make and a proposal (sources to keep, US package, ranked next clusters, the one
variable to test next), plus portfolio steps (next account, cluster archive), Production Health reviews and the first
failing funnel step. The rules behind it are the skill `testing-flow`. Present the steps highest priority first, one
line each, and ask only the questions in `needs_owner`. Never act on a step without the owner's yes.
Baselines: `marketing_attention_baseline` (status/proposal) and `marketing_attention_baseline_freeze` (owner's yes).
Daily: type each account's stories with `marketing_story_read_save` (with profile visits and US%). The newer loops
(posting time, source creators, renewals, stories) are in one read: `marketing_loops`; cost per result is on the bridge.
What changed recently and what to do differently: `docs/CHANGELOG.md` (skill `dot-changelog`). Read it when its
version is newer than the one you last read.

## The loop

1. **Pick a cluster for a Test** (Qualification, Stage A or Stage B).
2. **Declare the variables before launch.** `marketing_test_variables` proposes changed vs fixed fields from the
   Episode Cards' RV `changed_fields` (else the stage default). Show it as "Keep ___; change ___; expect ___." On a yes,
   `marketing_test_variables_declare`. Anything observed later outside the declared changes is an UNDECLARED_CHANGE.
3. **Offer the variables run** (rules below). On a yes, queue it with `marketing_reel_observe_request`.
4. **Post, read at 48 hours, check Gate 1** (`marketing_tracking_check`). A FAIL makes the Test INVALID (unscored: not a pass or a miss).
5. **Write the takeaway** with the `test-lesson-analysis` skill, reading the stored variables only.
6. **Move the cluster's evidence level** when the evidence supports it (`marketing_cluster_evidence`, then
   `marketing_cluster_evidence_review` on a yes). Same for the cluster's primary role and seven-criteria assessment.

## When to run the variables analysis (it costs money on Stage B)

Default: do NOT run it. Offer it only in these cases:

- **When a cluster is chosen for Qualification, Stage A or Stage B:** "Run the variables for this Test now?"
- **One Reel per EC.** RVs of an EC share the master and differ only in the declared treatment; never one per RV.
- **Qualification and Stage A:** read locally (Codex, else Claude, on the worker) from dense ffmpeg frames (every
  0.5 s, up to 60) plus the local faster-whisper transcript. No API cost.
- **Stage B:** Gemini watches the video with sound (≈ US$0.06 per EC, ≈ 1,600 đ). Use it here because Stage B is where
  hook timing, pacing and music decide the result.
- **Not** for production Reels, old Reels, Tests still WAIT/UNSCORED, or the same video twice (it is analyzed once per
  file automatically).

How to ask: call `marketing_reel_observe_estimate` (stage, number of ECs, reader, estimated US$, Reels that still need
an EC mapping) and say it in one line, e.g. "Stage B C2: 3 EC, Gemini, ≈ US$0.19 (≈ 5,000 đ). Chạy không?" On a yes,
`marketing_reel_observe_request` with `approved_usd` = the amount the owner approved (never above US$30). The host runner
picks it up within minutes; then read `marketing_reel_observations`.

If Reels lack an EC id (`needs_ec_mapping`), say which; they are not analyzed until mapped.

## Confirming a read

The analysis is an AI draft. When the owner corrects a field ("outfit is the white tee"), call
`marketing_reel_observation_confirm` with `corrections`; the old value stays in the review history.

## Never

- Never run, queue or re-run an analysis without the owner's yes and amount.
- Never treat a suspected viral mechanism as a cause; it is a tag.
- Never move a cluster to CORE from competitor evidence or from account qualification.
- Never change scoring, readings, Test decisions or AGENTS.md through these tools.
