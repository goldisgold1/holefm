"""
US / Western culture-fit scoring — Feature: "will this reel push to Americans?"

The theory (from knowledge/MARKETING_PLAYBOOK.md §1 + prompts/us-culture-rubric.md):
audience geography is controlled by CONTENT, not proxies. Primitive (wordless) reels go global
(~20% US); non-primitive (needs English + US context) filters FOR Americans. We score every studied
outlier and every reel we're about to recreate on a 0-100 `us_fit`, and — when low — surface the
levers to raise it before we spend a cent generating.

Two scoring paths:
  - score_from_spec(spec): FREE heuristic from the Gemini analysis fields study already produces
    (language/hook/setting signals). Used as a fallback and for reels analyzed before us_fit existed.
  - The richer path is the Gemini analysis itself emitting us_fit directly (study.py adds the fields
    to its schema, so no second upload/spend). culture.finalize() normalizes either source.

Load the verbatim rubric with rubric_text() whenever a model needs the full scoring definition.
"""
from __future__ import annotations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUBRIC = ROOT / "prompts" / "us-culture-rubric.md"

# Compact schema the /study Gemini call appends so it scores us_fit in the SAME pass that already
# watches the reel (no extra upload = no extra spend). Keep field names in sync with the rubric.
US_FIT_SCHEMA_HINT = """Also score US/Western culture fit (our audience is USA men). Judge how hard this reel
filters FOR an American audience per the primitive/non-primitive rule (wordless visual = primitive = global;
needs English + US context = non-primitive = filters for USA). American != patriotic (flags repel; localize via
language + specific US references). Add these fields to your JSON:
 "us_fit": <int 0-100>,
 "us_primitive": true|false,   // true if understandable with NO words/culture (goes global)
 "us_why": "one line: what pulls it toward or away from a US audience",
 "us_levers": ["concrete change(s) to raise us_fit, cheapest first"]"""

BANDS = [(80, "strong"), (55, "leans"), (30, "global_risk"), (0, "primitive")]


def rubric_text() -> str:
    return RUBRIC.read_text(encoding="utf-8")


def band(score: float) -> str:
    for lo, name in BANDS:
        if score >= lo:
            return name
    return "primitive"


# -- signal vocabularies for the free heuristic fallback --
_NON_EN_MUSIC = ("spanish", "latin", "reggaeton", "arabic", "hindi", "bollywood", "kpop", "k-pop",
                 "french", "portuguese", "brazil", "turkish", "russian", "non-english", "foreign")
_US_REFS = ("miami", "brickell", "new york", "nyc", "la ", "los angeles", "texas", "florida",
            "california", "chick-fil-a", "target", "walmart", "starbucks", "dunkin", "taco",
            "college", "sorority", "thanksgiving", "super bowl", "y'all", "downtown", "uber",
            "american", "usa", "u.s.", "dorm", "highway", "diner", "mall")
_FOREIGN_TELLS = ("euro", "european", "uk ", "british", "london", "arabic", "cyrillic",
                  "right-hand drive", "foreign plate", "non-us")
_PATRIOT = ("american flag", "flags everywhere", "stars and stripes", "eagle", "i love america",
            "usa usa", "patriotic")
_TALKING = ("talking", "talking_head", "talking head", "pov", "captions", "voiceover", "yap", "skit")


def score_from_spec(spec: dict) -> dict:
    """FREE heuristic us_fit from an existing Gemini analysis dict (no network).
    Approximates the rubric using fields study already captures. Deliberately conservative:
    a purely visual reel with no language signal lands in 'global_risk' by design."""
    blob = " ".join(str(spec.get(k, "")) for k in
                    ("summary", "hook_type", "hook_style", "scroll_stop_reason", "cta",
                     "format_guess", "seedance_notes", "why_it_works")).lower()
    fmt = str(spec.get("format_guess", "")).lower()
    has_text = bool(spec.get("has_text_overlay"))

    language = 0        # /30
    if any(t in blob or t in fmt for t in _TALKING):
        language += 18
    if has_text:
        language += 8
    if spec.get("cta"):
        language += 4
    if any(m in blob for m in _NON_EN_MUSIC):
        language = min(language, 4)  # non-English audio caps the language gate near zero

    specificity = 25 if any(r in blob for r in _US_REFS) else 0        # /25 (coarse: any US ref)
    primitive = language < 10 and specificity == 0
    hook = 0 if primitive else 14                                     # /20
    aesthetic = 9                                                    # /15 neutral default
    if any(f in blob for f in _FOREIGN_TELLS):
        aesthetic = 2
    congruence = 6                                                  # /10 neutral default

    score = language + specificity + hook + aesthetic + congruence
    pen_patriot = -15 if any(p in blob for p in _PATRIOT) else 0
    pen_foreign = -10 if any(f in blob for f in _FOREIGN_TELLS) else 0
    score = max(0, min(100, score + pen_patriot + pen_foreign))

    levers = []
    if language < 18:
        levers.append("add an English talking/text hook (American accent) — turns primitive into non-primitive")
    if specificity == 0:
        levers.append("name a specific US place/brand/habit in the hook or caption")
    if any(m in blob for m in _NON_EN_MUSIC):
        levers.append("replace non-English music with a trending US audio")
    if pen_patriot:
        levers.append("dial down flags/patriotism to a normal American-girl vibe")
    if pen_foreign:
        levers.append("remove foreign environmental tells (plates, sockets, signage)")

    return {"us_fit": score, "us_band": band(score), "us_primitive": primitive,
            "us_why": ("scored from analysis fields (heuristic)"),
            "us_levers": levers or ["already reads US-targeted"], "us_source": "heuristic"}


def finalize(spec: dict) -> dict:
    """Return the us_fit block for a spec: use the Gemini-emitted us_fit if present, else the
    free heuristic. Always fills us_band. Non-destructive — returns just the culture fields."""
    if isinstance(spec.get("us_fit"), (int, float)):
        s = int(spec["us_fit"])
        return {"us_fit": s, "us_band": band(s), "us_primitive": bool(spec.get("us_primitive")),
                "us_why": spec.get("us_why", ""), "us_levers": spec.get("us_levers", []),
                "us_source": "gemini"}
    return score_from_spec(spec)


def gate(us_fit: float, min_fit: float, mode: str = "soft") -> dict:
    """Decision helper for pre-generation. mode 'soft' = warn+advise, 'hard' = block below min."""
    ok = us_fit >= min_fit
    return {"pass": ok, "block": (mode == "hard" and not ok),
            "band": band(us_fit),
            "message": ("" if ok else
                        f"us_fit {int(us_fit)} < {int(min_fit)} ({band(us_fit)}) — "
                        f"{'BLOCKED, adapt first' if mode == 'hard' else 'will pull the wrong country; apply levers'}")}


def summary_line(cf: dict) -> str:
    """One-liner for reports/tables."""
    return f"US {cf.get('us_fit','?')}/100 ({cf.get('us_band','?')})" + \
           ("" if not cf.get("us_primitive") else " ⚠primitive")


if __name__ == "__main__":
    # offline self-test: a primitive dance clip vs a US talking-head
    prim = {"summary": "girl does an outfit transition to anime, no words", "format_guess": "dancing",
            "has_text_overlay": False}
    talk = {"summary": "girl walking in Brickell Miami talking about tacos", "format_guess": "talking_head",
            "has_text_overlay": True, "cta": "follow for more", "hook_type": "pov"}
    for name, s in (("primitive dance", prim), ("US talking-head", talk)):
        cf = finalize(s)
        print(f"{name:16} -> {summary_line(cf)}  primitive={cf['us_primitive']}")
        print("   levers:", cf["us_levers"])
