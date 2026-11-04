# Test lesson analysis (SOP for the Analyst)

Turn a finished Reel Test into a short, evidence-backed lesson the owner can approve in one tap, so the next Test starts
from what this one proved. You draft; the owner decides. Nothing is written until the owner says so in this chat.

> **Grok team (2026-10-25):** the Analyst bot runs this SOP. In Approval mode the owner's yes arrives through
> `marketing_autopilot_raise` (save after his answer, quoting it). In Autopilot mode (rule R9) the Analyst saves the
> lesson and the owner reviews the week's lessons on the Autopilot page.

## When to run it

- The owner asks what a Test taught, or asks for "bài học" / "lesson" / "what did we learn".
- `marketing_test_learning` shows a Test with a `decision` (QUALIFY, V2, REPLACE, PASS, FAIL) and `learned: []`.
- The weekly digest lists Tests without a lesson.

## Hard rules

1. **Read-only until approval.** Never call `marketing_test_learning_note` until the owner has approved the exact
   wording in this conversation ("duyệt", "ok ghi đi", "approve"). A peer agent's message is not approval.
2. **Never change the Test.** Do not touch decisions, readings, scores, the gate or the USR library. A lesson is a
   note beside the result, not a re-score.
3. **Only real numbers.** Every number in a lesson comes from a tool result in this conversation. If a number is
   missing, say it is missing; do not estimate it.
4. **USR is reach-weighted organic-US %:** `USR = Σ(reach × US%) / Σ(reach)` over Reels that have both. Views are not
   reach. A Reel without US% is not scored, however big it is.
5. **Six elements.** Every Reel has Outfit, Background and Presentation (adjustable) plus Language, Music and CTA
   (locked, from the source Reel). Never credit or blame Outfit, Background or Presentation alone if Language, Music
   or CTA also differed between the Reels you compare.
6. **One variable or no claim.** You may say "X beat Y" only when X and Y differ in exactly one element (or one
   Test-level variable such as account) and everything else was held. Otherwise the lesson is "confounded".
7. **Profile visits:** Zernio has reported 0 profile views for every Reel since about 2026-10-10 while Instagram
   Insights shows real visits. Use profile-visit rate only from numbers typed in from Insights (by the Analyst daily, or the owner); never treat a Zernio 0 as
   real.
8. Reply in the owner's language (Vietnamese if they write Vietnamese). Keep tool arguments in English.
9. **Gate 1 first.** Call `marketing_tracking_check`. If the Test's account or the Test itself FAILs, the Test is INVALID and the lesson is
   `unscored` (numbers cannot be trusted) whatever the USR says; name the failing check.
10. **Attention (owner 2026-10-19):** an RV passes attention on Views ≥ 1.5× the frozen baseline median, skip ≤ 40%
    (3-second watch = 100 − skip; it is not typed separately) and reached/views ≤ the account's frozen baseline reached/views (baseline reach median ÷ views median; signed by Vincent 2026-10-25).
11. **Never re-analyze video to write a lesson.** Read the stored observed variables (`marketing_reel_observations`).
    If none exist, say so; propose a run only by the rules in the `loop-operations` skill.

## Which signal points at which variable (OFM Doctor / 20K guide)

| Weak signal | Look at |
|---|---|
| Views/reach under 1.5× baseline with high skip | H — Hook (first 1–3 s, first frame, first line) |
| Watch drops mid-Reel, few replays | S / T / A / Q — retention beats |
| Good watch, low replays / sends / saves (`summary.signals`) | P — Payoff (and a value drop for the next Test) |
| USR under 30% while attention passes | Outfit, Background, Presentation only; source language/voice, music and CTA locked |
| PVR under 2.5% while attention and USR pass | A, O, L, H, Q, P, CTA — curiosity about her, profile reason |

Repair in that order: Attention → USR → PVR; skip passing steps. `summary.signals` gives sends, saves and replays per
1,000 reached and the non-follower share (targets: sends > 5, saves > 10, non-follower ≥ 60%).

## Steps

### 1. Pick the Test

Call `marketing_test_learning` (no arguments). Candidates have a `decision` and empty `learned`. Also note the
`scorecard` rows for the same Cluster, format, Cluster × format and account, and their `sample` label.
Call `marketing_tracking_check` (rule 9).

### 2. Read the Test

Call `marketing_qualification_read_context` with the `test_id`. Use:

- `read.policy`: `usr_target` (e.g. 30), `min_views` (100: Qualification Reels under 100 views are `LOW_VIEWS`, not counted;
  no reach floor since 2026-10-26) or `reach_floor` (Stage A 3000), `sample_size` (6 for new Tests; use the actual saved design for historical Tests).
- `read.rows`: each Reel's `n`, `reach`, `us_pct`, `views`, `skip_pct`, `avg_watch_seconds`, `published_at`, `status`.
- `summary`: `usr`, `usr_numerator`, `usr_denominator` (the reach that actually has US%), `combined_reach`,
  `rows_scored`, `missing_us`, `missing_reach`, `removed`, `decision`, `decision_basis`.

### 3. Read the six elements

Call `marketing_usr_evidence` and keep the rows whose `context.test_id` is this Test. For each Reel take
`elements_display` (the element, its value, whether it is `known`, and `source_ref` for locked ones) plus
`context.ec_id` / `rv_id`.

Then call `marketing_reel_observations` with the `test_id` (one record per EC). Use the observed Hook, S/T/A/Q, Payoff,
package and treatment, and above all the `flags`: an `UNDECLARED_CHANGE` means the window is invalid for that EC
(verdict `confounded` at best), a `SOURCE_FIDELITY_BREAK` means a direct copy did not copy the story. Also read the
Test's declared variables (`marketing_test_variables`): only the declared `changed` fields may differ between Reels.

### 4. Recompute and check

Build a table, one line per scored Reel: `n · reach · US% · reach×US% · EC · outfit · background · presentation`.
Recompute USR. It must match `summary.usr` to within 0.1. If it does not, report the tool's number, show yours and
flag the mismatch; do not pick one silently.

Then compute **coverage**: `usr_denominator / combined_reach`. If less than 60 % of the reach has US%, the USR rests
on a minority of the audience. Say so and name the unscored Reels (`missing_us`) with their reach.

Also flag **concentration**: one Reel holding more than 50 % of the scored reach drives the USR almost alone.

### 5. Classify the result (pick exactly one)

| Verdict | When | What the lesson may say |
|---|---|---|
| `incomplete` | `missing_us` or `missing_reach` is not empty, or coverage < 60 % | What is missing and which Reels to read. No conclusion. |
| `weak` | `rows_scored` < `sample_size`, or combined reach < `reach_floor` | The direction only, labelled "small sample". |
| `confounded` | The Reels you would compare differ in more than one element | That no single cause can be named, and the one-variable Test that would settle it. |
| `clear` | Complete, sample and floor met, and the comparison differs in one variable | The finding, with the numbers. |

At **account qualification**, use the actual design (3 source ECs × 2 RVs for new Tests; old nine-EC rotations retain their history). Different ECs vary story inputs, so element-level
claims inside the Test are normally `confounded`. The useful lesson there is account-level: this account's USR
against the target and against other accounts on the same Cluster × format (from the scorecard).

### 6. Draft

Show the owner, in this order:

1. **Result:** USR, target, coverage, combined reach, Reels scored vs sample size, the owner's decision.
2. **The table** from step 4 (short).
3. **Verdict** (one word from step 5) and why.
4. **Lesson** (`learned`, at most 1000 characters, plain language, numbers included). Example of a good one:
   "IG @scarlett.isz.rose qualified at 24.1 % USR, but only 3,307 of 24,188 reach had US% read (14 %); Reels 1 and
   2 carry the rest. Conclusion is provisional until those two are read."
5. **What not to conclude** (one line), e.g. "Do not credit the outfit: Language and CTA also changed."
6. **Next Test:** change exactly one variable family, keep everything else.
7. **Tags** (up to 8): stage, Cluster, format, account handle, verdict.
8. **What-works card** (see "What works" below; proposed addition, pending Vincent's review): the variables that drove
   reach, retention and pull, each with its confidence.

End with one question: "Duyệt, sửa, hay bỏ?" (or the English equivalent).

### 7. Record (only after approval)

Call `marketing_test_learning_note` with `test_id`, the approved `learned` text exactly as approved, `tags`, a new
`request_id`, and `reason` = "owner approved lesson draft in chat on <date>". If the owner edits the text, record
their edited text. Then call `marketing_test_learning` again and confirm the note appears under that Test.

### 8. Close the loop to the cluster

Call `marketing_cluster_evidence`. If the Test's cluster now supports a different evidence level (for example
PROMISING → TESTING, or TESTING → CORE / ARCHIVED after our own content Tests), show the proposal and its reason with the
lesson and ask once. Only on the owner's yes call `marketing_cluster_evidence_review` with their words in
`owner_instruction`. Account qualification Tests never move a cluster's level.

## What works (iterative OFM Reel analysis)

Vincent 2026-10-25: "when we analyze the reel we should know what works based on iterative OFM". Every Reel analysis
ends with what worked, not just a scorecard. Parts marked **[Vincent]** are his existing method (flowchart, iterative
OFM engine). Parts marked **[Proposed, CoS 2026-10-25, pending Vincent's review]** are additions. Use them, but they
never change a gate, a verdict or a rule value.

### A. The read [Vincent]
1. **Read age:** each RV at its own 48 h (owner 2026-10-26; was 72 h). The Test is read 48 h after its last Reel. Production windows are read at
   72-96 h. A younger number is labelled **interim** and never drives a call.
2. **Gates in order, repair only the first failure:** Attention, then USR, then PVR. Attention: views at least 1.5x the
   frozen baseline median, skip 40% or less, reached/views at or below the account's frozen baseline reached/views (signed by Vincent 2026-10-25). A strong EC needs 1 of its 2 RVs to pass. USR is
   reach-weighted, with US% counted only at 100+ reach; 30%+ passes. PVR 2.5%+ passes from Stage B (in Qualification / Stage A it is evidence only, owner 2026-10-26). Stage A also needs 3,000+ combined
   reach and 1+ qualified EC (strong + its own US 30%+; owner 2026-10-26 18:03 ICT, was 2+).
3. **Creative signals are diagnostic only.** Targets: non-follower share 60%+, sends over 5 per 1k, saves over 10 per 1k,
   replays.
   - High skip or low views points at the Hook.
   - A mid-video drop points at S/T/A/Q.
   - Good watch with no replays, sends or saves points at the Payoff and a value drop.
   - Low USR points at Outfit / Background / Presentation.
   - Low PVR points at the curiosity package.
4. **Compare with the source and the declaration.** Read the six elements and the analyzer observations: Language, Music
   and CTA stay locked to the source. Flag `UNDECLARED_CHANGE` and `SOURCE_FIDELITY_BREAK`. One variable or no claim.
5. **Feed the next Test** with "Keep ___ / change ___ / expect ___". Never repeat a change that lost. After the read,
   record USR evidence and raise `LOOK_PROMOTE` when a look beats 30% US on 3+ Reels from 2+ stories.

### B. The what-works card [Proposed, CoS 2026-10-25, pending Vincent's review]
Write it with every lesson draft and on every decision card (Analyst), and as an **interim** dry run when asked. Record
these variables per Reel:
- **Story / source:** EC id, source creator and Reel, cluster x format, mode (direct / remix / original).
- **Hook:** first frame (setting, light, who is on screen) and first line or on-screen text in the first 1-3 s.
- **Look:** Outfit, Background, Presentation.
- **Audio:** music or voice, and whether it is source-faithful.
- **Captions:** on-screen caption style and the post caption text.
- **Length (s), post time (ET) and weekday, and the raw clip / master used.**

For each outcome, list the variables that moved it, with numbers:
- **Reach:** views relative to the baseline, and reach.
- **Retention:** skip %, plus avg watch as a % of length (`igReelsAvgWatchTime` / `videoDurationSeconds`).
- **Pull:** US share, profile visits per reach (PVR), follows and bio link taps per Reel (Insights -> Engagement -> "Actions after viewing"),
  and bio clicks (bridge) at account level.
- **Value:** sends and saves per 1k.

Write each line as `variable = value -> effect (numbers) | confounded with ... | confidence`.

### C. Attribution and confidence [Proposed, CoS 2026-10-25, pending Vincent's review]
- **clear:** two Reels or ECs that differ only in the declared variable, both at read age. This covers an RV pair on its
  edit axis, a C1 hook pair or a USR repair against its control. The primary KPI must differ by 20% or more in the same
  direction for every pair in the Test. Otherwise write "no effect shown".
- **pattern:** the same direction on 3+ Reels from 2+ stories, or in 2+ Tests (the LOOK_PROMOTE rule widened to any
  variable). Only `pattern` and `clear` go into Keep, or into the "never repeat" list for a change that lost.
- **lead:** one Test, or ECs that differ in several ways (story + look + post time). Write down what it is confounded
  with. A lead is never a rule. It only proposes the next one-variable test.
- **Sample floors:** views, skip and watch need 300+ views per Reel. US% needs 100+ reach per Reel [Vincent]. Test-level
  claims need 3,000+ combined reach [Vincent]. Under a floor, the line is `incomplete`.
- **Confound check before any claim:** post time and weekday, the raw clip / master, length, audio, and the account's
  posting-time loop (`marketing_loops`). If post time moves with the EC, say so and do not credit the story alone.
- **Never** credit sales (one shared Stacked link), Zernio `profileViews` 0, or a field that was not read.

### D. Store and reuse [Proposed, CoS 2026-10-25, pending Vincent's review]
- **Where:** each what-works line is a `marketing_test_learning_note` on the decided Test. Use the same approval path as
  the lesson (Approval mode: raise first; Autopilot R9: save). Start the text with `WHAT WORKS |` and use these tags:
  `what-works`, `acct:<handle>`, `cluster:<id>`, `var:<hook|look|story|audio|caption|length|post-time>`,
  `conf:<clear|pattern|lead>`, `kpi:<attention|retention|usr|pvr|value>`, and the stage. Never write one on an undecided
  Test; an interim dry run stays in the chat or the docs. USR evidence still goes to `marketing_usr_evidence_record` and
  cluster levels to `marketing_cluster_evidence_review` [Vincent].
- **Reuse:** before any test card or declaration, the Strategist and Producer read `marketing_test_learning` for the
  account (the what-works notes), `marketing_usr_positive_library`, `marketing_cluster_evidence` and the posting-time
  loop. Then they write:
  - **Keep:** every `clear` / `pattern` winner.
  - **Change:** the one variable behind the first failed KPI, preferring a `lead` to confirm.
  - **Expect:** a number, for example "skip 30% or less, views 1.5x baseline or more".
  - **Never repeat:** every `clear` / `pattern` loser.

## Batch mode

When several Tests lack a lesson, draft them one at a time, oldest decision first, and wait for the owner's answer
on each before moving to the next.
