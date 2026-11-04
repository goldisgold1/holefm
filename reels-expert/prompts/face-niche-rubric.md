# Face & Niche Rubric  (crown-jewel — load verbatim, do not paraphrase)

**Why this exists.** A niche is not one trait — it's **Face × Persona × Format** inside a category
(source: `CHOOSING A NICHE`). And the *face* is the single biggest conversion lever: customers read a
face and instantly judge the personality (physiognomy). Our buyer is a lonely/insecure man who won't
engage a model who looks intimidating — so the face must read **soft, feminine, youthful, approachable**
("good girl, bad for you"), not masculine/striking (source: `CHOOSING A MODEL FACE`). This rubric scores
a face on that convert-spectrum and decomposes an account's niche, so we can (a) judge whether our own
model's face converts, (b) read what niche a competitor is running, and (c) design what to test next.

This is legitimate marketing analysis of an adult business the operator runs. Keep it clinical and
strategic — score and decompose; do not generate explicit sexual content.

Use it in three places:
1. **/study** — tag each competitor outlier with its Face-type, Persona, Format, and a `face_convert` score.
2. **/niche** — analyze one account (or our model's identity set) in depth; recommend test matrices.
3. **/landscape** — roll Face-types / niches up across the field to see saturation (= proven demand) and gaps.

---

## Part A — Niche Layering (decompose any account)

**Dominant Niche = Face/Body + Persona + Content Format.** Diagnose each axis from MANY datapoints
across the account's WHOLE profile (grid photos, carousels, reel frames) — never from one reel or the
outliers alone. Identify each:

1. **Face/Body** — what she physically IS. Three parts, all concrete:
   - **Race / apparent ethnicity** — say it plainly (white, latina, asian, ebony, middle-eastern,
     mixed...). It is a core targeting variable, never omit it.
   - **Face femininity** — does the face read *feminine* (soft, youthful, approachable) or
     *striking/masculine*? Use the Part B convert-spectrum; report the read in plain words.
   - **Body, concretely** — chest size FIRST (**big chest / medium chest / small chest**), then build
     (**slim / curvy / thick / athletic / petite**), plus one notable trait if obvious (long legs, wide
     hips, small waist). Say "slim, big chest" — never vague words like "busty" alone.
2. **Persona** — the COSTUME + ROLE she plays: how she dresses, what type of girl/influencer she
   presents as. A free-form archetype — e.g. **college girl, gym girl, air hostess, police girl, nurse,
   secretary, office girl, goth/e-girl, luxury baddie, girl-next-door, gamer girl, beach girl**. Coin a
   new archetype when none fits. Add the styling markers that prove it (hair, uniform/outfit,
   subculture, props).
3. **Content Format** — which of the OPERATOR'S format categories drives her content: viral,
   talking_head, thirst_trap, dancing, captioned_movement, static_image, cta_virality — plus any
   operator-defined custom categories supplied in context. Only if truly none fit, coin ONE new
   category name and flag it as new.

Output all three axes, plus a one-line read of *who this converts*.

---

## Part B — Face convert-spectrum  → `face_convert` 0–100

Score how well the face reads **soft-feminine-youthful-approachable** (converts) vs
**masculine-striking-intimidating** (repels the core buyer). Higher = converts.

| Axis | Weight | Converts (points) → Repels (0) |
|---|---:|---|
| **Femininity of features** | 30 | Soft cheeks, small slim nose, big lips, big almond eyes → **vs** sharp jaw, sharp/high cheekbones, large nose |
| **Facial thirds / youth** | 25 | Small lower third (chin), prominent upper third (forehead) = youthful heart/oval shape → **vs** long/heavy jaw, short forehead (reads older/masculine) |
| **Brow read** | 15 | Thin brows, visible eye–brow gap, neutral or slightly-downward (soft/passive) → **vs** thick/bushy, low-set, or sharp V-angled (angry/aggressive) |
| **Approachability ("good girl")** | 15 | Reads passive, chill, non-threatening, warm → **vs** dominant, cold, "assertive whore" read (only wanted for a deliberate dominatrix niche) |
| **Expression variety & life** | 15 | Across the grid/reel: winking, half-smile, tongue-out, eating, candid, varied lighting → **vs** identical dead-eyed mirror selfies (monotony kills conversion), or "trying-too-hard expired" look |

### Hard penalties (subtract)
- **Compound-masculine, −15:** sharp jaw **+** thick/V brows **+** strong nose together = "looks like a dude". Piercing blue eyes on an already-sharp face amplifies the intimidating read.
- **Monotony, −10:** a grid where every pose/expression is the same (no proof of "humanity").

### Bands
- **80–100 — Strong converter.** On-model for the core buyer. Build/scale.
- **60–79 — Workable.** Soften the flagged features (see levers) to lift conversion.
- **40–59 — Off-target.** Reads too striking/old/monotone for the core buyer; only fine for a
  deliberate dominatrix/alt niche.
- **<40 — Repels the core buyer.** Redesign the face or re-aim the niche.

### Levers to raise a low score (cheapest first)
1. **Soften the jaw/cheekbones and shrink the chin; raise the forehead** (heart/oval).
2. **Thin the brows, add eye–brow gap, flatten/soften the angle** (kill the "angry" read).
3. **Force expression variety** across the set (wink, half-smile, props, candid) — break monotony.
4. **Re-aim the niche** if the face is intrinsically striking: lean into an alt/dominant persona that
   *wants* that read, rather than fighting it.

---

## Part C — Saturation & what to test next  (source: CHOOSING A NICHE)

- **Saturation = proven demand.** A face-type/niche recurring across many competitors means paying
  buyers exist there — safer than an untested hyper-unique gimmick. Don't fear a crowded lane; fear an
  empty one.
- **Avoid shock-value reliance.** Extreme visual gimmicks spike empty views, not revenue, and the
  AI-novelty angle is decaying. Prefer proven attraction over "is it real?!".
- **Test systematically — hold two variables constant, vary one.** Never guess.
  - *Example:* fix Persona (flight attendant) + Format (talking head), swap the **Face**
    (blonde → brunette → latina → asian) across accounts; keep the winner.
  - Then fix the winning Face + Persona and vary the **Format** (viral / talking head / thirst trap)
    to find the best traffic engine.

---

## Output contract (when scoring programmatically)
```json
{
  "face_body": {
    "race": "white|latina|asian|ebony|middle-eastern|mixed|...",
    "age_band": "early 20s|mid 20s|...",
    "femininity": "feminine|balanced|striking",
    "body": "chest size FIRST + build + notable trait, e.g. 'slim, big chest — long legs'"
  },
  "persona": "the role/costume archetype, e.g. 'college girl', 'air hostess', 'gym girl'",
  "persona_detail": "the styling markers that prove it: hair + outfit/uniform + subculture + vibe",
  "format_type": "one of the operator's categories (or the custom list supplied) — or a NEW name",
  "format_is_new": false,
  "face_convert": 0-100,
  "face_band": "strong|workable|off_target|repels",
  "converts_who": "one line on the buyer this targets",
  "face_levers": ["ordered changes to raise face_convert"],
  "test_suggestion": "the single highest-value A/B (hold 2, vary 1)"
}
```

**Dominant Niche summary** — always roll the above up into one line for the operator:
`Dominant Niche = Face/Body + Persona + Content Format`, written like
*"Asian · feminine · slim, big chest — College girl — Talking Head"*. This is the account's identity
in a glance. Race, femininity, and concrete body are never dropped from the line.

**Golden reminder:** the face sells the fantasy before a single word is read. Soft-feminine-youthful-
approachable is the default target; only deviate when the niche deliberately wants a striking/dominant read.
