---
name: winner-milking-god
description: >-
  Winner Milking God Skill (v1.0 — Mode 3: R-WINNER-RECYCLE Trial-Reel Variant Ladder). Aligned 1:1 with live VPS
  core/winner_milk.py and core/slot_plan.py. Enforces per-account unlock gates (pos gate + 200+ followers + Trial Reel
  tick), winner trigger (<7d, >=5x 30d median, >=3,000 views, US >=30%), hard stop caps (Trial Reels only, max 3/day,
  72h read, cap 6 variants, stop on 2 under-median or <30% US), and the 6-Variant 1-Variable Ladder (V1-V2 $0 FFmpeg
  via milk_winner_variant.py + V3-V6 prompt_only re-renders via --production-mode winner_milk).
---

# Winner Milking God Skill (`winner-milking-god` v1.0 — Mode 3: `R-WINNER-RECYCLE`)

> **Purpose:** Squeeze maximum Trial-Reel reach and profile visits out of **Scarlett's OWN winning Reel** using a surgical **6-Variant 1-Variable Escalation Ladder** — without rewriting what made it go viral, without triggering IG duplicate-file detection, and without causing `Stimulus Hypoesthesia`.

---

## 1. Live VPS Unlock, Trigger & Stop Rules (`core/winner_milk.py` + `core/slot_plan.py`)

**NEVER** milk an account or Reel unless ALL conditions below pass:

| Gate | Exact Live VPS Rule (`R-WINNER-RECYCLE`) |
|---|---|
| **Per-Account Unlock (ALL 3)** | 1. Profile-visit gate (`pmf_ladder` `pos`) **passed** in Production<br>2. **`200+` followers** on that account<br>3. Vincent or Elle **Trial Reel tick** (`state/trial_reel_ticks.json`) |
| **Winner Trigger (ALL 4)** | 1. Reel age **`< 7` days**<br>2. Views **`>= 5.0x`** that account's own 30-day median (min 3 Reels in 30d)<br>3. Views **`>= 3,000`**<br>4. Organic **`US >= 30%`** *(unknown US = NOT a winner)* |
| **Posting Surface & Pace** | **Trial Reels ONLY** (`posting_surface: "trial_reel"`), max **`3/day`** per account, each variant read at **`72h`** |
| **Hard Stop Rules (ANY 1)** | 1. **`6` variants** reached (`MAX_VARIANTS = 6`)<br>2. **`2` read variants in a row** fall under her 30-day median<br>3. Any variant drops **`< 30%` US** |
| **1-Variable Law** | Change **EXACTLY ONE** controlled variable per variant (`len(changed_variables) == 1`). **NEVER** rewrite the winning desire or core body! |

---

## 2. The 6-Variant 1-Variable Escalation Ladder (`V1`–`V6`)

Always escalate in order from cheapest/fastest (`$0` FFmpeg) to fresh 1-variable `prompt_only` re-renders:

| Variant | Axis (`VALID_MILK_AXES`) | Cost & Tool | Exact Single Variable Changed | Everything Locked Unchanged |
|---|---|---|---|---|
| **`V1`** | `trim_grade_hash` | **`$0` Instant** (`milk_winner_variant.py --variant V1`) | Trim `0.25s` opening dead air (fresh first frame) + subtle neutral exposure/contrast & `1.016x` micro-crop + `-map_metadata -1` + verified new SHA-256 | 100% original winning clip, audio, script, outfit, room |
| **`V2`** | `caption_pacing_trim` | **`$0` Instant** (`milk_winner_variant.py --variant V2`) | Tighter `Remove-Comfort` end cut (`-0.6s`) + `1.03x` pacing tweak (or shifted hook-bar timing via `ugc_realism_and_overlays.py`) + `-map_metadata -1` | 100% original winning performance, script, outfit, room |
| **`V3`** | `outfit_color` | `prompt_only` (`--production-mode winner_milk`) | **Outfit colour swap** within her locked current look (`R-WINNER-RECYCLE` exact spec) | Exact verbatim winning script, room, framing, camera tier, blocking |
| **`V4`** | `first_frame_angle` | `prompt_only` (`--production-mode winner_milk`) | **First-frame pose / framing / camera angle** shift (e.g., `direct_cam` → `third_person_pov` or leaning closer) | Exact verbatim winning script, outfit, room, core desire |
| **`V5`** | `background_swap` | `prompt_only` (`--production-mode winner_milk`) | **Verified high-US background swap** inside same US palette (`BG-03` dim bedroom ↔ `BG-01` night LHD car) | Exact verbatim winning script, outfit, camera tier, core desire |
| **`V6`** | `plasmid_hook_twist` | `prompt_only` (`--production-mode winner_milk`) | **Cross-account plasmid transfer (`plasmid_bank`)** OR **1 fresh opening hook line** keeping `>= 85%` of the winning emotional/visual skeleton | Winning visual blocking, desire core, format, fresh file hash (zero cross-account file reuse) |

---

## 3. Execution Commands

### Tier 1 (`V1` & `V2` — `$0` Deterministic FFmpeg Micro-Variants)
```bash
# V1: Opening dead-air trim + subtle neutral micro-grade/crop + metadata strip + SHA-256 hash break
python scripts/milk_winner_variant.py winner.mp4 --out out/winner_V1.mp4 --variant V1 --winner-id EC-WIN-01 --manifest out/winner_V1.json

# V2: Sharper Remove-Comfort end-trim + 1.03x pacing tweak + metadata strip + SHA-256 hash break
python scripts/milk_winner_variant.py winner.mp4 --out out/winner_V2.mp4 --variant V2 --winner-id EC-WIN-01 --manifest out/winner_V2.json
```
- Verify `hash_changed: true` (`output_sha256 != source_sha256`), `posting_surface: "trial_reel"`, audio preserved, and clean watch via `read_file`.

### Tier 2 (`V3`–`V6` — `prompt_only` 1-Variable Re-Renders)
Include a `winner_milk` block in the ReelSpec JSON:
```json
{
  "production_mode": "winner_milk",
  "winner_milk": {
    "winner_reel_id": "EC-WIN-01",
    "variant_index": 3,
    "axis": "outfit_color",
    "changed_variables": ["swap grey cropped hoodie to navy cropped hoodie within locked current look"],
    "posting_surface": "trial_reel",
    "daily_count": 1
  }
}
```
Then compile & gate:
```bash
python scripts/compile_reel_spec.py milk_batch.json --out out/milk \
  --production-mode winner_milk --camera-preset direct_cam
```
- `reel_spec_gate.py --production-mode winner_milk` allows `1..6` variants sharing the same `winner_reel_id`/`source_id` in one batch, while hard-blocking: `variant_index > 6`, `len(changed_variables) != 1`, `posting_surface != "trial_reel"`, `daily_count > 3`, duplicate `variant_index` or duplicate `axis` for the same winner, missing `repurpose_clean`, or any anti-slop / engine violation.
