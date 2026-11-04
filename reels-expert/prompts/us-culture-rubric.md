# US / Western Culture-Fit Rubric  (crown-jewel — load verbatim, do not paraphrase)

**Why this exists.** Our audience is USA + Western men. A reel can rack up millions of views and
still be worthless if 80% of that reach is the wrong country. The lever that controls audience
geography is **not** proxies or US SIMs — it is the *content itself* (source: `TARGETING USA AS A
FOREIGNER`). This rubric scores how hard a reel filters **for** an American audience, and — more
importantly — tells us which levers to pull to raise that score before we generate.

Use it in two places:
1. **/study** — tag every competitor outlier with a `us_fit` score so we can prefer formats that
   already skew American, and see which viral formats are actually global-slop traps.
2. **Pre-generation (Stage 0 / plan)** — score the reel we're about to recreate; if it's low, adapt
   it (add an English talking hook, name a US city, swap the audio) rather than shipping a
   primitive clip that will pull the wrong country.

---

## The core idea: Primitive vs Non-Primitive

- **Primitive content** = understandable with **no words and no cultural context** (a silent
  outfit-transition, a wordless dance, a pure thirst-trap). It travels globally → typically only
  ~20% US. Most AI-model accounts default here and wonder why their audience is the wrong geography.
- **Non-primitive content** = requires **English comprehension + US cultural context** to "get it"
  (e.g. *"I'm in Brickell and everyone here is always eating tacos"*). It **filters out** non-US
  viewers at the point of the hook, concentrating a US audience.

Non-primitive is the goal. The score below is essentially "how non-primitive + how American is this,
without tipping into cringe over-patriotism."

---

## Scoring — `us_fit` 0–100

Score each axis, sum the weights. Return the number, the per-axis reasons, and the **levers** to
raise a low score.

| Axis | Weight | What earns points |
|---|---:|---|
| **1. Language gate** | 30 | Spoken English and/or on-screen English text that the viewer must read/understand. American-accent voice or TTS. **Hard penalty:** non-English speech, non-English on-screen text, or non-English/Latin music — each caps this axis near 0 and signals "foreign account" to the algorithm. |
| **2. Cultural specificity** | 25 | Names a recognizable US place, brand, habit, or observation (city/neighborhood, Chick-fil-A, Target run, college, "y'all", tipping, US sports). The more locally specific, the harder the filter. |
| **3. Non-primitive hook** | 20 | The first 3 seconds require language/context to understand — a spoken/text hook, a POV setup, a claim, a joke — rather than a purely visual gimmick. Pure visual transition/dance = 0 here even if gorgeous. |
| **4. Western amateur aesthetic** | 15 | Reads as an authentic US-influencer iPhone snapshot: believable American setting (US bedroom, car interior, suburb, apartment), natural amateur look. **Penalty:** foreign tells — non-US plug sockets, foreign license plates, right-hand-drive cars, foreign street signage, non-US architecture, foreign-brand packaging. |
| **5. Persona congruence** | 10 | The vibe/accent/references fit a believable American girl of that age. **Penalty:** mismatched accent, translated-sounding phrasing, idioms no American says. |

### Source Reels (v201, Vincent 2026-10-26 18:19 / 18:28 CDT)
For a competitor **source Reel** (the source filter queue) score ONLY axes 1-3 (language 30, cultural specificity 25,
non-primitive hook 20) and rescale: `us_fit = (language + cultural_specificity + non_primitive_hook) / 75 x 100`. Look
(axis 4) and persona (axis 5) are not scored (we swap the outfit anyway) and no penalty applies. The bar stays 75.

### Penalties (subtract after summing; not for source Reels)
- ~~Over-patriotism, −15~~: removed (Vincent 2026-10-26 18:28 CDT: "Drop the over-patriotism penalty").
- **Foreign-tell leakage, −10:** any clearly non-US environmental detail that breaks the illusion
  (see axis 4), even one obvious one.

### Bands
- **80–100 — Strong US filter.** Ship / prioritize. Actively concentrates a US audience.
- **55–79 — Leans US, fixable.** Recreate but apply the levers below first.
- **30–54 — Global-slop risk.** Big reach, wrong country. Only recreate if we add language + a US
  reference. Flag to the operator.
- **<30 — Primitive/foreign.** Do not recreate as-is for a US goal; either heavily adapt or skip.

---

## Levers to raise a low score (what to change, cheapest first)
1. **Add an English talking or text hook** naming a US place or habit (turns primitive → non-primitive; biggest single jump).
2. **Force English captions / American-accent TTS**; strip or replace non-English music with a trending US audio.
3. **Localize the setting/props** — believable US room/car; remove foreign tells (sockets, plates, signage).
4. **Swap in a US-specific reference** in caption or spoken line (city, brand, seasonal moment).
5. **Dial down any flag/patriotic overkill** to a normal American-girl vibe.

---

## Output contract (when scoring programmatically)
```json
{
  "us_fit": 0-100,
  "band": "strong|leans|global_risk|primitive",
  "primitive": true|false,
  "axes": {"language":0-30,"specificity":0-25,"hook":0-20,"aesthetic":0-15,"congruence":0-10},
  "penalties": {"over_patriotism":0|-15, "foreign_tells":0|-10},
  "why": "one line",
  "levers": ["ordered, concrete changes to raise the score"]
}
```

**Golden reminder:** we are not trying to make the model *look patriotic* — we are trying to make the
content *require being American to enjoy*. Language + local specificity, not flags.
