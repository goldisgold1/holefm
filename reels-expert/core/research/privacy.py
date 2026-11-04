"""Privacy and light NLP helpers for public comments in research toolset."""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
import re

from . import ids

_SALT_FILE = Path(__file__).resolve().parent.parent / "state" / "research" / "privacy_salt.txt"
_KNOWN_INTEREST = (
    "nsfw",
    "futa",
    "asmr",
    "fit",
    "gfe",
    "wife",
    "dom",
    "sub",
    "feet",
    "asian",
    "latina",
    "black",
    "lesbian",
    "bi",
    "single",
    "bf",
    "gf",
    "dating",
    "college",
    "college student",
    "girlfriend",
    "couple",
    "public",
    "private",
)


def _stable_salt() -> bytes:
    """Load or create a machine-local HMAC salt for commenter pseudonymization."""
    try:
        if _SALT_FILE.exists():
            return _SALT_FILE.read_bytes().strip() or b""
        _SALT_FILE.parent.mkdir(parents=True, exist_ok=True)
        seed = ids.random_id("salt")
        _SALT_FILE.write_text(seed, encoding="utf-8")
        return seed.encode("utf-8", errors="ignore")
    except Exception:
        # deterministic fallback for read-only or restricted environments
        return ids.random_id("salt").encode("utf-8", errors="ignore")


def anonymize_commenter(commenter_handle: str) -> str:
    """Return a pseudonymous comment-id for evidence rows.

    Never returns raw usernames. The hash uses a local machine salt to avoid
    stable cross-machine re-identification from raw text.
    """
    seed = (commenter_handle or "").strip().lower()
    if not seed:
        return ids.make_evidence_id("anon:unknown")
    digest = hmac.new(_stable_salt(), seed.encode("utf-8", errors="ignore"), hashlib.sha256).hexdigest()
    return f"anon:{digest[:16]}"


def classify_comment_intent(text: str) -> str:
    """Classify a comment into the constrained label space.

    This is intentionally lightweight and deterministic; analyst interpretation
    still happens in the Position/ICP drafting stage.
    """
    t = (text or "").lower()
    if not t:
        return "unclear"
    if any(k in t for k in ("wish you", "wish i", "do that to me", "want you", "my fantasy", "dream girl")):
        return "fantasy"
    if any(k in t for k in ("?", "how", "where", "when", "why", "pls", "please")):
        return "question"
    if any(k in t for k in ("my", "i'm", "i am", "i'm", "i'm", "single", "married", "wife", "dad", "age")):
        return "identification"
    if any(k in t for k in ("hot", "pretty", "beautiful", "gorgeous", "love", "sexy", "dream")):
        return "admiration"
    if any(k in t for k in ("haha", "funny", "lol", "lmao", "😂", "🤣", "😄")):
        return "humor"
    return "other"


def extract_public_language_clues(text: str) -> list[str]:
    """Extract minimal, explicit language-style clues from visible public text."""
    t = (text or "").lower()
    clues = []
    if "english" in t or "eng" in re.findall(r"\b(en|eng|english)\b", t):
        clues.append("english")
    if any(x in t for x in ("nsfw", "explicit", "nude")):
        clues.append("explicit")
    if "irl" in t or "real life" in t:
        clues.append("irl")
    return clues


def extract_visible_interests(text: str) -> list[str]:
    """Extract hashtags and a few obvious text interests for analyst reference."""
    t = (text or "")
    out: list[str] = []
    out.extend([h.strip("#").lower() for h in re.findall(r"#(\w+)", t)])
    lower = t.lower()
    for item in _KNOWN_INTEREST:
        if item in lower:
            out.append(item)
    # stable dedupe while keeping order
    dedup = []
    for v in out:
        v = v.strip().lower()
        if v and v not in dedup:
            dedup.append(v)
    return dedup


def extract_location_text(text: str) -> str:
    """Capture explicit self-stated location if it looks like a city or region."""
    t = (text or "").strip()
    if not t:
        return ""
    m = re.search(r"\b(?:i'm|i am|based in|from|live in)\s+([A-Za-z][A-Za-z\s,]{3,})\b", t, re.IGNORECASE)
    if m:
        return (m.group(1) or "").strip(" -.,")[:80]
    return ""


def infer_adult_status(text: str) -> str:
    """Return conservative adult-claims from explicit text only."""
    t = (text or "").lower()
    explicit_terms = (
        "18+",
        "18plus",
        "onlyfans",
        "nude",
        "nsfw",
        "explicit",
        "xxx",
        "i am 18",
        "i'm 18",
        "18 y/o",
        "21+",
    )
    if any(term in t for term in explicit_terms):
        return "explicit_adult"
    return "unknown"
