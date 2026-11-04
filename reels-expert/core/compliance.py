"""
Indirect-stimulus compliance linter (Safe Funnel top-of-funnel survival).

Discovery platforms (IG/TikTok) ML-moderate captions and hashtags: direct CTAs to paid adult pages,
adult hashtags, or explicit language get reels suppressed, accounts shadowbanned or deleted. The top
of the funnel must stay 100%% SFW and INDIRECT — the curiosity gap does the selling, never the caption.

lint_caption(text) -> {ok, violations[], suggestions[]}: run it on every caption/hook BEFORE posting.
Violations carry a severity: 'ban' (account-threatening — never post) or 'suppress' (reach-killing).
implicit_ctas() serves the swap-in library of compliant curiosity-gap lines.

CLI:  python core/compliance.py "caption text here"
"""
from __future__ import annotations
import re
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))

ROOT = Path(__file__).resolve().parent.parent

# ---- direct-CTA / platform-name patterns (ban-tier: the exact things moderation models key on) ----
BAN_PATTERNS = [
    (r"\bonly\s*fans?\b|\bof\s+page\b|\bo\W?f\W?m?\b(?=.*(link|bio|page|sub))", "names OnlyFans / OF"),
    (r"\bfanvue\b", "names Fanvue (the paid page) in public copy"),
    (r"link\s+in\s+(my\s+)?bio\s+for", "direct 'link in bio for …' CTA"),
    (r"\b(sub(scribe)?|join)\b.{0,24}\b(page|content|site)\b.{0,24}\b(hot|spicy|exclusive|adult|nsfw|18)", "direct subscribe-for-adult CTA"),
    (r"\bnsfw\b|\bxxx\b|\bp[o0]rn\w*", "explicit adult language"),
    (r"\bnude?s?\b|\bnaked\b|\btopless\b", "nudity language"),
    (r"\bsex\s*(tape|cam|chat)\b|\bsext\w*", "explicit service language"),
]
# ---- suppress-tier: won't ban alone, but reads as adult-funnel spam and kills distribution ----
SUPPRESS_PATTERNS = [
    (r"#\w*(nsfw|onlyfans|fansly|fanvue|adult|xxx|porn|nude|lewd)\w*", "adult hashtag"),
    (r"\b(dm|message)\s+me\s+for\b", "'DM me for …' solicitation"),
    (r"\bcheck\s+(my|the)\s+(bio|link)\b", "direct bio-link push (make it implicit instead)"),
    (r"\b(full|uncensored|unlocked)\s+(video|version|content)\b.{0,20}\b(bio|link|page)\b", "explicit where-to-find pointer"),
    (r"(?:\bfree\b.{0,12}){2,}", "spammy 'free free' phrasing"),
    (r"\$\d+|\bcash\s*app\b|\bvenmo\b|\bpaypal\b", "payment language in public copy"),
]

# ---- implicit-CTA library: curiosity-gap lines that sell WITHOUT tripping moderation ----
IMPLICIT_CTAS = [
    "the uncut version is somewhere else…",
    "VIPs know where the rest of this went",
    "my exclusive content hits different",
    "you're only seeing 10% of this",
    "the quiet ones always find the rest",
    "some things don't make it to the feed",
    "if you know, you know 🤍",
    "the good angles live elsewhere",
    "this was the tame take",
    "posted the rest where the algorithm can't see",
]


def lint_caption(text: str) -> dict:
    """Lint a public caption/hook/bio line for direct-CTA & adult-language violations.
    Returns {ok, violations:[{severity, match, why}], suggestions:[implicit CTA lines]}."""
    t = (text or "").lower()
    viol = []
    for pat, why in BAN_PATTERNS:
        m = re.search(pat, t, re.I)
        if m:
            viol.append({"severity": "ban", "match": m.group(0).strip(), "why": why})
    for pat, why in SUPPRESS_PATTERNS:
        m = re.search(pat, t, re.I)
        if m:
            viol.append({"severity": "suppress", "match": m.group(0).strip(), "why": why})
    return {"ok": not viol, "violations": viol,
            "suggestions": IMPLICIT_CTAS[:4] if viol else []}


def implicit_ctas() -> list[str]:
    return list(IMPLICIT_CTAS)


if __name__ == "__main__":
    import json
    text = " ".join(sys.argv[1:]) or "POV: you finally asked out the quiet girl"
    print(json.dumps(lint_caption(text), indent=2, ensure_ascii=False))
