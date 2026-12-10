#!/usr/bin/env python3
"""
Hard Deterministic Anti-Slop Gate for Translated Reel Scripts ($0, zero paid APIs).

Validates translated drafts across ALL 5 Format Blueprints:
  1. talking:          spoken <= 24 words
  2. meta_glasses_pov: off-camera guy trigger <= 8 words + Scarlett reply <= 14 words
  3. skit_2p_3p:       3-beat physical blocking (situation, turn, payoff) + spoken twist <= 20 words
  4. mic_interview:    Q <= 10 words + A <= 18 words
  5. snapchat_toc:     <= 14 words, strictly lowercase, zero spoken dialogue

Hard-blocks:
  - AI-slop / fake-slang phrases (auto-loads ig_slop_lexicon.json if present + built-in core blocklist)
  - Em-dashes (—, --, –)
  - Prop-stuffing (starbucks, lanyard, stanley cup, matcha latte, ring light, tripod, etc.)
  - >1 idea per script (multi-sentence sprawl, semicolons, multi-idea pivot markers, numbered lists)
  - 4-gram clones of existing source transcripts (from premise_bank.json or passed list)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union

PROVEN_ANGLES: Tuple[str, ...] = (
    "personal_invite",
    "sweet_gf_warmth",
    "spicy_candour",
    "double_meaning_tease",
)

FORMAT_BLUEPRINTS: Tuple[str, ...] = (
    "talking",
    "meta_glasses_pov",
    "skit_2p_3p",
    "mic_interview",
    "snapchat_toc",
)

# Legacy heuristic pin-counting is permanently retired; kept empty for backwards-compatible imports.
VALID_REEL_HEURISTICS: Tuple[str, ...] = ()

# Robotic AI sign-off check: tension-killing AI outros forbidden in Reels.
ROBOTIC_SIGNOFF_PHRASES: Tuple[str, ...] = (
    "anyway bye",
    "anyway, bye",
    "hope that helps",
    "have a good night",
    "thanks for listening",
    "thanks for watching",
    "that's all for today",
    "thats all for today",
    "goodnight guys",
    "see you tomorrow",
)

# Built-in core AI-slop & fake-slang blocklist (always enforced even if ig_slop_lexicon.json is absent).
CORE_SLOP_PHRASES: Tuple[str, ...] = (
    "my guy",
    "plot twist",
    "fried as hell",
    "let's be real",
    "lets be real",
    "unpopular opinion",
    "hot take",
    "game changer",
    "hear me out",
    "no cap",
    "lowkey",
    "highkey",
    "main character energy",
    "it's giving",
    "its giving",
    "rent free",
    "say it louder",
    "red flag",
    "green flag",
    "delulu",
    "rizz",
    "bussin",
    "slay",
    "bestie",
    "bro really",
    "stop scrolling",
    "don't scroll past this",
    "watch till the end",
    "buckle up",
    "spoiler alert",
    "read that again",
    "follow for more",
    "double tap",
    "the algorithm",
    "delve",
    "leverage",
    "utilize",
    "unlock",
    "elevate",
    "streamline",
    "in today's video",
    "in this video",
    "this is your sign to",
    "the harsh truth is",
    "without further ado",
    "as an ai",
    "as a language model",
)

# Prop-stuffing clichés to hard-block.
PROP_STUFFING_TERMS: Tuple[str, ...] = (
    "starbucks",
    "lanyard",
    "stanley cup",
    "matcha latte",
    "ring light",
    "tripod",
    "airpods max",
    "dunkin",
    "green screen",
    "iced coffee prop",
)

# Em-dash and dash-abuse patterns.
EM_DASH_RE = re.compile(r"(\u2014|\u2013|—|–|--)")

# Multi-idea pivot / list markers (>1 idea).
MULTI_IDEA_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("semicolon_join", re.compile(r";")),
    (
        "multi_idea_pivot",
        re.compile(
            r"\b(also,|and another thing|on top of that|secondly|first of all|"
            r"number two|plus,|not only|and besides|speaking of|furthermore|moreover)\b",
            re.I,
        ),
    ),
    ("numbered_list", re.compile(r"(?:^|\s)1[\.\)]\s.+\s2[\.\)]\s")),
)

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:'[A-Za-z0-9]+)?")


def count_words(text: str) -> int:
    if not text or not isinstance(text, str):
        return 0
    return len(WORD_RE.findall(text))


def normalize_words(text: str) -> List[str]:
    if not text or not isinstance(text, str):
        return []
    return [w.lower() for w in WORD_RE.findall(text)]


def extract_ngrams(text: str, n: int = 4) -> Set[Tuple[str, ...]]:
    words = normalize_words(text)
    if len(words) < n:
        return set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def _discover_lexicon_path(explicit: Optional[Path] = None) -> Optional[Path]:
    if explicit is not None:
        return explicit if explicit.exists() else None
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "references" / "ig_slop_lexicon.json",
        here.parent.parent / "state" / "ig_slop_lexicon.json",
        Path("/home/admin/reels-expert/state/ig_slop_lexicon.json"),
        Path("/home/admin/reels-expert/references/ig_slop_lexicon.json"),
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def load_slop_lexicon(lexicon_path: Optional[Path] = None) -> Tuple[List[str], List[Tuple[str, re.Pattern[str]]]]:
    """
    Load slop phrases and structural regexes from ig_slop_lexicon.json (if present)
    merged with CORE_SLOP_PHRASES.
    """
    phrases: Set[str] = {p.lower() for p in CORE_SLOP_PHRASES}
    struct_patterns: List[Tuple[str, re.Pattern[str]]] = []

    path = _discover_lexicon_path(lexicon_path)
    if path is not None:
        try:
            with open(path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            for item in doc.get("words") or []:
                find = str(item.get("find") or "").strip().lower()
                if find and len(find) >= 3:
                    phrases.add(find)
            for st in doc.get("structures") or []:
                rx = st.get("regex")
                sid = str(st.get("id") or "lexicon_structure")
                if rx:
                    try:
                        struct_patterns.append((sid, re.compile(rx)))
                    except re.error:
                        pass
        except (OSError, ValueError):
            pass

    return sorted(phrases), struct_patterns


def load_source_transcripts_from_bank(premise_bank_path: Path) -> List[str]:
    if not premise_bank_path.exists():
        return []
    try:
        with open(premise_bank_path, "r", encoding="utf-8") as fh:
            bank = json.load(fh)
    except (OSError, ValueError):
        return []
    out: List[str] = []
    s2 = bank.get("stream2_viral_anchors") or {}
    txs = s2.get("source_transcripts_for_4gram_gate") or []
    for t in txs:
        if isinstance(t, str) and t.strip():
            out.append(t.strip())
    return out


def build_4gram_index(source_transcripts: Iterable[str]) -> Set[Tuple[str, ...]]:
    idx: Set[Tuple[str, ...]] = set()
    for tx in source_transcripts:
        if isinstance(tx, str) and tx.strip():
            idx.update(extract_ngrams(tx, n=4))
    return idx


def validate_lollapalooza_stack(
    heuristics: Optional[Union[Sequence[str], str]],
    require: bool = False,
) -> Dict[str, Any]:
    """
    Retired no-op (kept for backwards-compatible CLI/API callers).
    Heuristic pin-counting is permanently disabled; always passes cleanly.
    """
    _ = (heuristics, require)
    return {"ok": True, "normalized": [], "violations": []}


def _check_text_hygiene(
    field_name: str,
    text: str,
    slop_phrases: Sequence[str],
    struct_patterns: Sequence[Tuple[str, re.Pattern[str]]],
    four_gram_index: Set[Tuple[str, ...]],
    check_one_idea: bool = True,
) -> List[Dict[str, Any]]:
    violations: List[Dict[str, Any]] = []
    if not text:
        return violations

    # 1. Em-dash check
    m_dash = EM_DASH_RE.search(text)
    if m_dash:
        violations.append(
            {
                "code": "em_dash_forbidden",
                "field": field_name,
                "detail": f"Em-dash/double-dash '{m_dash.group(0)}' is forbidden.",
            }
        )

    # 2. AI-slop / fake-slang phrase check (word-boundary regex)
    lowered = text.lower()
    for phrase in slop_phrases:
        # Use word boundaries on alphanumeric edges
        pat = r"(?<!\w)" + re.escape(phrase) + r"(?!\w)"
        if re.search(pat, lowered):
            violations.append(
                {
                    "code": "ai_slop_phrase",
                    "field": field_name,
                    "phrase": phrase,
                    "detail": f"Blocked AI-slop/fake-slang phrase: '{phrase}'.",
                }
            )

    # 3. Structural AI-slop regexes from ig_slop_lexicon.json
    for sid, rx in struct_patterns:
        if rx.search(text):
            violations.append(
                {
                    "code": "ai_slop_structure",
                    "field": field_name,
                    "structure_id": sid,
                    "detail": f"Blocked AI-slop structure: '{sid}'.",
                }
            )

    # 4. Prop-stuffing check
    for prop in PROP_STUFFING_TERMS:
        pat = r"(?<!\w)" + re.escape(prop) + r"(?!\w)"
        if re.search(pat, lowered):
            violations.append(
                {
                    "code": "prop_stuffing",
                    "field": field_name,
                    "term": prop,
                    "detail": f"Blocked prop-stuffing term: '{prop}'.",
                }
            )

    # 5. >1 idea check
    if check_one_idea:
        for reason, rx in MULTI_IDEA_PATTERNS:
            if rx.search(text):
                violations.append(
                    {
                        "code": "multiple_ideas",
                        "field": field_name,
                        "reason": reason,
                        "detail": f"Draft packs >1 idea ({reason}). Keep to one sharp idea.",
                    }
                )
        # Sentence count check: more than 2 sentences signals >1 idea
        sentences = [s.strip() for s in re.split(r"[.!?]+", text) if s.strip()]
        if len(sentences) > 2:
            violations.append(
                {
                    "code": "multiple_ideas",
                    "field": field_name,
                    "reason": "too_many_sentences",
                    "detail": f"Found {len(sentences)} sentences (max 2 for single-idea reel).",
                }
            )

    # 6. Robotic AI sign-off check — block tension-killing AI outros
    for signoff in ROBOTIC_SIGNOFF_PHRASES:
        pat = r"(?<!\w)" + re.escape(signoff) + r"(?!\w)"
        if re.search(pat, lowered):
            violations.append(
                {
                    "code": "robotic_signoff_forbidden",
                    "field": field_name,
                    "phrase": signoff,
                    "detail": f"Robotic AI sign-off '{signoff}' is forbidden — end cleanly right after the payoff lands.",
                }
            )
            break

    # 7. 4-gram clone check against existing source transcripts
    if four_gram_index:
        draft_4grams = extract_ngrams(text, n=4)
        clones = sorted(" ".join(g) for g in (draft_4grams & four_gram_index))
        if clones:
            violations.append(
                {
                    "code": "four_gram_clone",
                    "field": field_name,
                    "matched_4grams": clones[:5],
                    "detail": f"Draft clones existing source transcript 4-gram(s): {clones[:3]}",
                }
            )

    return violations


def validate_draft(
    draft: Dict[str, Any],
    source_transcripts: Optional[Iterable[str]] = None,
    premise_bank_path: Optional[Path] = None,
    lexicon_path: Optional[Path] = None,
    heuristics: Optional[Union[Sequence[str], str]] = None,
    require_heuristics: bool = False,
) -> Dict[str, Any]:
    """
    Validate a translated Reel draft against its Format Blueprint and all Hard Anti-Slop rules.
    """
    violations: List[Dict[str, Any]] = []
    word_counts: Dict[str, int] = {}

    if not isinstance(draft, dict):
        return {
            "ok": False,
            "format": None,
            "angle": None,
            "violations": [{"code": "invalid_payload", "detail": "Draft must be a JSON object."}],
            "word_counts": {},
        }

    fmt = str(draft.get("format") or "").strip().lower()
    angle = draft.get("angle")
    if fmt not in FORMAT_BLUEPRINTS:
        return {
            "ok": False,
            "format": fmt or None,
            "angle": angle,
            "violations": [
                {
                    "code": "invalid_format",
                    "detail": f"Format '{fmt}' not in {list(FORMAT_BLUEPRINTS)}.",
                }
            ],
            "word_counts": {},
        }

    if angle is not None:
        ang_str = str(angle).strip()
        if ang_str not in PROVEN_ANGLES:
            violations.append(
                {
                    "code": "invalid_angle",
                    "detail": f"Angle '{ang_str}' not in 4 Proven Angles {list(PROVEN_ANGLES)}.",
                }
            )

    slop_phrases, struct_patterns = load_slop_lexicon(lexicon_path)

    tx_list: List[str] = []
    if source_transcripts is not None:
        tx_list.extend(t for t in source_transcripts if isinstance(t, str))
    if premise_bank_path is not None:
        tx_list.extend(load_source_transcripts_from_bank(premise_bank_path))
    four_gram_index = build_4gram_index(tx_list)

    # Fields to run text hygiene on: list of (field_name, text, check_one_idea)
    hygiene_targets: List[Tuple[str, str, bool]] = []

    if fmt == "talking":
        spoken = str(draft.get("spoken") or draft.get("script") or draft.get("text") or "").strip()
        wc = count_words(spoken)
        word_counts["spoken"] = wc
        if wc == 0:
            violations.append({"code": "missing_field", "field": "spoken", "detail": "talking requires spoken text."})
        elif wc > 24:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "spoken",
                    "words": wc,
                    "limit": 24,
                    "detail": f"talking spoken line has {wc} words (max 24).",
                }
            )
        hygiene_targets.append(("spoken", spoken, True))

    elif fmt == "meta_glasses_pov":
        trigger = str(
            draft.get("guy_trigger") or draft.get("trigger") or draft.get("off_camera_trigger") or ""
        ).strip()
        reply = str(draft.get("scarlett_reply") or draft.get("reply") or "").strip()
        w_trig = count_words(trigger)
        w_rep = count_words(reply)
        word_counts["guy_trigger"] = w_trig
        word_counts["scarlett_reply"] = w_rep
        if w_trig == 0:
            violations.append(
                {"code": "missing_field", "field": "guy_trigger", "detail": "meta_glasses_pov requires off-camera guy trigger."}
            )
        elif w_trig > 8:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "guy_trigger",
                    "words": w_trig,
                    "limit": 8,
                    "detail": f"meta_glasses_pov guy_trigger has {w_trig} words (max 8).",
                }
            )
        if w_rep == 0:
            violations.append(
                {"code": "missing_field", "field": "scarlett_reply", "detail": "meta_glasses_pov requires Scarlett reply."}
            )
        elif w_rep > 14:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "scarlett_reply",
                    "words": w_rep,
                    "limit": 14,
                    "detail": f"meta_glasses_pov scarlett_reply has {w_rep} words (max 14).",
                }
            )
        hygiene_targets.append(("guy_trigger", trigger, True))
        hygiene_targets.append(("scarlett_reply", reply, True))

    elif fmt == "skit_2p_3p":
        beats = draft.get("beats") if isinstance(draft.get("beats"), dict) else {}
        situation = str(beats.get("situation") or beats.get("0s_setup") or draft.get("situation") or "").strip()
        turn = str(beats.get("turn") or beats.get("3s_turn") or draft.get("turn") or "").strip()
        payoff = str(beats.get("payoff") or beats.get("6s_payoff") or draft.get("payoff") or "").strip()
        twist = str(draft.get("spoken_twist") or draft.get("twist") or draft.get("spoken") or "").strip()

        for bname, bval in (("situation", situation), ("turn", turn), ("payoff", payoff)):
            if not bval:
                violations.append(
                    {
                        "code": "missing_beat",
                        "field": bname,
                        "detail": f"skit_2p_3p requires 3-beat physical blocking; missing '{bname}'.",
                    }
                )
            else:
                hygiene_targets.append((bname, bval, False))

        w_twist = count_words(twist)
        word_counts["spoken_twist"] = w_twist
        if w_twist == 0:
            violations.append(
                {"code": "missing_field", "field": "spoken_twist", "detail": "skit_2p_3p requires spoken_twist."}
            )
        elif w_twist > 20:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "spoken_twist",
                    "words": w_twist,
                    "limit": 20,
                    "detail": f"skit_2p_3p spoken_twist has {w_twist} words (max 20).",
                }
            )
        hygiene_targets.append(("spoken_twist", twist, True))

    elif fmt == "mic_interview":
        question = str(draft.get("question") or draft.get("q") or "").strip()
        answer = str(draft.get("answer") or draft.get("a") or "").strip()
        w_q = count_words(question)
        w_a = count_words(answer)
        word_counts["question"] = w_q
        word_counts["answer"] = w_a
        if w_q == 0:
            violations.append({"code": "missing_field", "field": "question", "detail": "mic_interview requires question."})
        elif w_q > 10:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "question",
                    "words": w_q,
                    "limit": 10,
                    "detail": f"mic_interview question has {w_q} words (max 10).",
                }
            )
        if w_a == 0:
            violations.append({"code": "missing_field", "field": "answer", "detail": "mic_interview requires answer."})
        elif w_a > 18:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "answer",
                    "words": w_a,
                    "limit": 18,
                    "detail": f"mic_interview answer has {w_a} words (max 18).",
                }
            )
        hygiene_targets.append(("question", question, True))
        hygiene_targets.append(("answer", answer, True))

    elif fmt == "snapchat_toc":
        toc = str(draft.get("text") or draft.get("toc_text") or draft.get("overlay") or "").strip()
        spoken = str(draft.get("spoken") or draft.get("dialogue") or draft.get("voiceover") or "").strip()
        w_toc = count_words(toc)
        word_counts["text"] = w_toc
        word_counts["spoken"] = count_words(spoken)
        if w_toc == 0:
            violations.append({"code": "missing_field", "field": "text", "detail": "snapchat_toc requires on-screen text."})
        elif w_toc > 14:
            violations.append(
                {
                    "code": "word_limit_exceeded",
                    "field": "text",
                    "words": w_toc,
                    "limit": 14,
                    "detail": f"snapchat_toc text has {w_toc} words (max 14).",
                }
            )
        if toc and toc != toc.lower():
            violations.append(
                {
                    "code": "uppercase_forbidden",
                    "field": "text",
                    "detail": "snapchat_toc text must be strictly lowercase.",
                }
            )
        if spoken:
            violations.append(
                {
                    "code": "spoken_dialogue_forbidden",
                    "field": "spoken",
                    "detail": "snapchat_toc must have zero spoken dialogue.",
                }
            )
        hygiene_targets.append(("text", toc, True))

    for fname, ftext, check_idea in hygiene_targets:
        violations.extend(
            _check_text_hygiene(
                field_name=fname,
                text=ftext,
                slop_phrases=slop_phrases,
                struct_patterns=struct_patterns,
                four_gram_index=four_gram_index,
                check_one_idea=check_idea,
            )
        )

    effective_heuristics = heuristics if heuristics is not None else draft.get("heuristics")
    stack_result = validate_lollapalooza_stack(effective_heuristics, require=require_heuristics)
    violations.extend(stack_result["violations"])

    return {
        "ok": len(violations) == 0,
        "format": fmt,
        "angle": angle,
        "heuristics": stack_result["normalized"],
        "violations": violations,
        "word_counts": word_counts,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Hard Deterministic Anti-Slop Gate for 5 Format Blueprints")
    parser.add_argument("--draft-json", required=True, help="Path to a draft JSON file or raw JSON string")
    parser.add_argument("--premise-bank", type=Path, default=None, help="Optional premise_bank.json for 4-gram check")
    parser.add_argument("--lexicon", type=Path, default=None, help="Optional ig_slop_lexicon.json path")
    parser.add_argument(
        "--heuristics",
        type=str,
        default=None,
        help="Deprecated no-op (legacy pin-counting retired; accepted for CLI compatibility)",
    )
    parser.add_argument(
        "--require-heuristics",
        action="store_true",
        help="Deprecated no-op (legacy pin-counting retired; accepted for CLI compatibility)",
    )
    args = parser.parse_args(argv)

    raw = args.draft_json
    p = Path(raw)
    if p.exists() and p.is_file():
        draft = json.loads(p.read_text(encoding="utf-8"))
    else:
        draft = json.loads(raw)

    result = validate_draft(
        draft,
        premise_bank_path=args.premise_bank,
        lexicon_path=args.lexicon,
        heuristics=args.heuristics,
        require_heuristics=args.require_heuristics,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
