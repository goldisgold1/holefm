# Imperium Acquisition Physics & Open Latent-Condition Desire Engine (hole.fm — Dec 9 2026)

> **Authority:** Distilled from Charlie Morgan's *Imperium Acquisition* (*Acquisition Field Theory*, *Acquisition Catalysts / Offer Creation*) and adapted to hole.fm's B2C attention-to-PPV funnel (Vincent, Dec 9 2026). Applies to Labeller, Market Bot, Analyst, Strategist, and COS.

---

## 1. IA's 6 Pillars of Conversion
Converting a stranger into a buyer requires all 6 pillars in sequence:

```
Drive -> Goal (Desired Situation) -> Problem -> Pain -> Action (+ Confidence)
```

- **Drive:** Pre-built, unconscious biological/psychological force (desire for connection, sexual validation, status, being chosen, escaping loneliness).
- **Goal (Desired Situation):** Future emotional state he wants to feel right now.
- **Problem:** Obstacle blocking that desired state (ghosted on dating apps, invisible to attractive women, guarded/transactional interactions).
- **Pain:** Suffering created by the gap between current situation and desired situation.
- **Action:** The micro-step he takes to relieve pain (stop scrolling -> watch -> tap profile -> join Telegram -> buy PPV).
- **Confidence:** Belief that *this* creator/offer will actually deliver the feeling.

**Two Non-Negotiable Inversion Rules:**
1. **Never invent pain** — expose and amplify pre-existing **latent conditions** (like tuning a radio to a frequency already broadcasting in his head). Pain = lack of comfort.
2. **Remove doubt** — `Confidence = lack of doubt`. Action fires when `(Pain + Confidence) / 2` crosses his action threshold.

---

## 2. The 5 Pools of Pain & Latent Conditions
Latent conditions are shared psychological/situational forces already present in our US male audience before they ever see a Reel:

| Pool | Conscious / Unconscious | Definition | hole.fm US Male Examples |
|---|---|---|---|
| **Pool 1: Problems** | Conscious | Obstacles blocking his desired state | Zero dating-app matches, dry conversations, awkward cold approaches |
| **Pool 2: Unmet Needs** | Unconscious | Core drives left unfulfilled | Being wanted without begging, sexual candour, warmth, status/validation |
| **Pool 3: HWIW** *(Having What Isn't Wanted)* | Unconscious | Current situation he wants to escape | **11 PM loneliness, dating-app invisibility/ghosting, feeling ignored or settled-for** |
| **Pool 4: WWIH** *(Wanting What Isn't Had)* | Unconscious | Desired situation he lacks | A hot girl chasing him first, zero-judgment intimacy, devoted girlfriend warmth |
| **Pool 5: Consequences** | Conscious | Downstream emotional cost of staying stuck | Feeling invisible, starved for affection, settling for cold transactional porn |

*Rule:* Every winning Reel resonates with a specific **latent condition** (especially Pool 2 Unmet Needs + Pool 3 `HWIW` escape). If a Reel does not tune into a real male latent condition, views are empty noise.

---

## 3. Hard Separation: Stimulus vs. Latent Condition
**Never confuse what happens on screen with what happens in his chest.**

- **Stimulus** = Format / Hook / Joke Mechanic = **what she does on screen** (*double-meaning joke, outfit rating, bedroom whisper, street approach, car talking, mirror tease*). Stimuli are interchangeable wrappers that decay.
- **Desire (Latent Condition)** = **what a US guy feels in his chest + which `HWIW` pain it relieves**.

**BANNED as Desires:**
- Surface `"She ..."` plot descriptions (*"She flirts with the viewer"*, *"She talks openly about sex"*, *"She slowly shows more of her body"*, *"She's a funny relatable girl"*).
- Format/gimmick labels (*"playful double-meaning tease"*, *"car confession"*, *"outfit reveal"*).
- Academic AI-slop (*"uninhibited sexual candour"* as a display name, *"parasocial intimacy scaffolding"*).

*Rule:* Name every Desire in **3–10 plain guy-perspective words** describing **his feeling / HWIW relief** — never starting with `"She ..."`.

---

## 4. Open Darwinian Desire Lifecycle (NOT a Fixed 6-Item List)
The Desire Registry is **not** a frozen 6-item list. It is an **open, self-evolving Darwinian registry** that starts from 6 seeds, births new Latent Conditions directly from real Reels, merges duplicates, and verifies which ones are real using **both Market data and Our Own data**.

### A. The 6 Starting Seeds (Live Registry Starts Here)
| Seed ID | Plain Guy-Perspective Feeling (Display Name) | Core `HWIW` Pain Relieved |
|---|---|---|
| `singled_out_a_personal_invitation_to_him` | **Feeling personally wanted by her** | Feeling invisible / one of thousands of ignored guys |
| `chosen_by_a_woman_who_makes_the_first_move` | **A hot girl chases him first** | Always having to chase, initiate, and get rejected |
| `uninhibited_sexual_candour` | **Dirty talk with zero judgment** | Guarded, shameful, or sanitized dating interactions |
| `adored_and_praised_girlfriend_warmth` | **Girlfriend warmth when he's lonely** | 11 PM loneliness, emotional coldness, no one caring about his day |
| `asks_viewer_to_choose_her` | **Being the prize she tries to impress** | Feeling powerless or low-status in dating |
| `makes_viewer_jealous` | **Winning her over other guys** | Fear of losing out / craving competitive validation |

### B. Birth (Labeller SOP)
1. Watch the full Reel with sound.
2. Write **`what_happens`** FIRST (objective camera action — what she does).
3. Write **`viewer_feeling`** SECOND (1 plain sentence: what a US guy feels in his chest + which `HWIW` frustration it relieves).
4. Match against the **live open registry** returned by `marketing_label_queue` (which includes the 6 seeds **plus all previously born Latent Conditions** — the tool's live list is always authoritative).
5. If none truly matches `viewer_feeling`, emit `desire: "new"` with:
   - `name`: `3–10` plain guy-perspective words naming HIS feeling (never `"She ..."`, never a format/gimmick).
   - `hwiw`: the pain/situation he escapes.
   - `differs`: why it is distinct from existing live Latent Conditions.
6. Pure filler / memes / dances / lip-syncs with zero male latent condition -> `desire: "unsure"` (never force a Desire).

### C. Merge & Auto-Birth
- **Auto-merge (`desire_map.py`) + Semantic Merge (Market Bot -> `desire_merges.json` / `marketing_market_desire_merge`):** Market Bot merges semantically identical emerging feelings into one canonical `3–6` word guy-perspective label (zero `"She ..."` actions, zero academic slop).
- **Auto-Birth Threshold:** Once an emerging Latent Condition is observed across **`3+` distinct creators**, it auto-borns into the live registry and immediately feeds back into `marketing_label_queue` for future Labeller batches.

### D. Two-Sided Verification (`truth_tier`)
Market signals alone can be empty reach; our own funnel data proves real buyer intent. Every Latent Condition climbs (or fails) this ladder:

| `truth_tier` | Gate Criteria | Meaning |
|---|---|---|
| `emerging` | `< 3` creators | Raw candidate from Labeller; watch & merge duplicates |
| `market_signal` | `>= 3` creators | Auto-born into live registry; real recurring market pattern |
| `market_proven` | `>= 15` Reels AND `outlier_rate >= 0.22` | Proven attention pull across the market |
| `validated_attention_or_pvr` | Passes our Stage A OR `PVR >= 2.5%` | Proven on our own US accounts (not just competitor reach) |
| `verified_real_buyer_desire` | Confirmed Telegram / PPV buyers | Gold-standard buyer latent condition — prioritize for scale |
| `empty_reach_or_weak` | High views with zero buyers / low PVR | Vanity reach trap — deprioritize or kill |

---

## 5. hole.fm Micro-Action-Chain
Every piece of content is one link in a chain of `Human + Stimulus = Action`:

```
Scroll Stop (0-2s visual/audio interrupt)
 -> Watch Through (Latent Condition resonance + curiosity/tension)
 -> Rewatch / Read Caption (amplifies HWIW gap)
 -> Profile Tap (PVR >= 2.5% proves desire-to-persona fit)
 -> Bio / Link Tap (Confidence: she feels real, US-native, accessible)
 -> Telegram / Funnel Entry (low-friction continuation of the same feeling)
 -> Chat / PPV Purchase (Pain + Confidence > Action Threshold)
```

*Diagnosis Rule:* If views are high but PVR is low, the **Stimulus** worked (scroll stop) but the **Latent Condition** was weak or mismatched (`empty_reach_or_weak`). If PVR is high but link/buyer conversion is low, **Confidence** broke downstream (doubt, bot-like feel, or persona mismatch).

---

## 6. Stimulus Hypoesthesia, Classical Conditioning & Contrarian Attraction
- **Stimulus Hypoesthesia (Ad/Format Fatigue):** Repeated exposure to the exact same format/hook makes viewers numb. Stimuli decay; underlying Latent Conditions endure.
- **Classical Conditioning:** When viewers get burned by spammy/fake OF-bot templates, they recoil from any Reel carrying the same visual/verbal cues.
- **Contrarian Attraction:** 95% of creators are *Stimulus Hunters* copying the most crowded format. *Fundamental Seekers* target a proven Latent Condition (`market_proven` / `verified_real_buyer_desire`) through an **uncrowded Stimulus** (`contrarian_score = (outlier_rate * 100) / ln(max(creators, 2))`), refreshing the wrapper before hypoesthesia kills conversion.

---

## 7. 2-Round B2C Model Birth -> Stage A `Desire -> Format` SOP
1. **Round 1 — Pick the Latent Condition First (Never Format First):** Choose a `market_proven`, `validated_attention_or_pvr`, or `verified_real_buyer_desire` Latent Condition (or a high-`contrarian_score` `market_signal`) that fits the model's look and natural energy.
2. **Round 2 — Pair with Market-Proven Bank Formats (`Desire -> Format`):** Round 1 runs Format #1 for each of the model's `2–3` compatible Starting Desires (`R-STARTING-DESIRES`) and stacks all passing compatible desires. **Round 2 expands ONLY to a strictly different market-proven format already doing that desire (`>= 14` usable Reels, `>= 5` distinct creators, `R-CLUSTER-BIRTH`) — never invent unproven formats.**
3. **Iterate on One Axis (Darwinian 3-Tier Modification):**
   - `>= 100%` target: Lock winning genotype and scale.
   - `80–99%`: Slight tweak (1 micro-variable: hook phrasing, pacing, lighting).
   - `50–79%`: Moderate pivot (framing, US scene anchor, positioning angle — keep the Desire).
   - `< 50%`: Complete swap (new vertical/format or positioning).
   - Always check regression (`V(x) < V(x-1)` -> revert before retiring and record `forbid_axis`).

---

## 8. Creator Co-Occurrence Desire Compatibility Stacks (1 Desire per Reel; 2–3 Stacked per Model)
A single Reel must never dilute its emotional punch by cramming multiple desires into one 10-second clip — **every Reel sells exactly 1 Latent Condition**. Across a model's account and funnel, however, real top-earning creators rarely rely on a single one-note desire: they stack **2–3 naturally compatible Desires** that reinforce the same persona without triggering viewer cognitive dissonance.

- **How Compatibility Is Measured (`core/desire_compatibility.py`):** Instead of guessing which desires go together, hole.fm computes a live **Creator Co-Occurrence Matrix** across all labelled market creators (`desire_map.json` + `desire_compatibility.json`), automatically discovering **Market Desire Stacks (`STK-*`)** — clusters of desires that real winning creators successfully run side by side on the same account (e.g., `STK-1 · Warm Approachable Lover/GF` combining `Feeling personally wanted by her` + `Girlfriend warmth when he's lonely` + `A hot girl chases him first`).
- **Live Compatibility Tiers (enforced in `Model Birth` & `Stage A`):**
  - **`✓ Stacks well` (Green):** High real-creator co-occurrence — proven compatible on the same persona.
  - **`⚠ Thin` (Amber):** Low co-occurrence sample — proceed cautiously, verify on PVR.
  - **`✕ Clash / Unproven` (Red):** Creators almost never mix these desires on one face (triggers persona whiplash / doubt) — triggers a Stack Coherence Warning in Model Birth.
- **How the 2-Round Router Uses Stacks (`R-STAGEA-ORDER`):**
  1. **Model Birth (`R-STARTING-DESIRES`):** Pick `2–3` compatible Starting Desires (or 1-click load a proven `STK-*` Market Stack).
  2. **Stage A Round 1:** Test Format #1 for each compatible Starting Desire (`1` Desire per Reel); **stack all passing compatible desires** into Production rather than stopping at one.
  3. **Stage A Round 2:** Expand each passing Desire into a strictly different market-proven format (`>= 14` usable, `>= 5` creators), plus `compatible_next_desires` fallback hints if a Starting Desire fails.
  4. **2-Sided Truth & CEO Money Lock (`R-DESIRE-TRUTH`):** Stack and Desire rankings merge market attention proof with our own Stage A/PVR and verified buyer revenue (`desire_money.json` / `buyer_triggers.json` strictly `0600` CEO-only).
