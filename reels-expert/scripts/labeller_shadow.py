"""labeller-1202 shadow run (BUILT, NOT RUN): the Labeller agent labels the same 100 Reels the old video reader (core/reel_labels,
lv 4) labelled, into the shadow store (switch labeller_live off), and this writes a side-by-side report.

    python scripts/labeller_shadow.py send [--dry]    # opens ONE label batch tagged "shadow" with those 100 Reels
    python scripts/labeller_shadow.py report          # side by side -> /root/ap1129/AUDIT_ENG/labeller-1202/shadow_report.{json,md}

send only writes state/label_queue.json; a wake goes out only when the wiring is applied and switch labeller_agent is on.
The old reader's desire is a free sentence, the new one a closed pick: they are shown side by side for a person, never scored
against each other. The score that counts is core.labeller score against Vincent's 30-Reel answer key."""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "core"), str(ROOT)]
import labeller as LB  # noqa: E402

OUT = Path("/root/ap1129/AUDIT_ENG/labeller-1202")
N = 100


def old_labels() -> dict:
    return (LB._read(LB.STATE / "reel_labels.json", {}) or {}).get("labels") or {}


def pick(labels: dict, n: int = N) -> list:
    """The n newest Reels the old reader read by video (lv 4, no error), newest label first."""
    rows = [(str(x.get("at") or ""), c) for c, x in labels.items()
            if isinstance(x, dict) and x.get("lv") == 4 and x.get("read") == "video" and not x.get("error")]
    return [c for _, c in sorted(rows, reverse=True)[:n]]


def compare(codes: list, old: dict, new: dict) -> dict:
    """Pure. Per Reel the two labels side by side + counts. Format and place are on the same closed lists, so they agree or not;
    the desire is shown, not scored (the old one is a sentence)."""
    rows, c = [], Counter()
    for code in codes:
        o, n = old.get(code) or {}, new.get(code) or {}
        if not n:
            c["not_labelled_yet"] += 1
            continue
        c["both"] += 1
        f_same = o.get("format_closed") == n.get("format_closed")
        p_same = o.get("place") == n.get("place")
        c["format_same"] += f_same
        c["place_same"] += p_same
        c["new_unsure_desire"] += n.get("desire") == "unsure"
        c["new_desire_new"] += str(n.get("desire") or "").startswith("other:")
        c["new_has_words"] += bool((n.get("words") or "").strip())
        c["old_had_transcript"] += bool((o.get("transcript") or "").strip())
        rows.append({"code": code, "format": [o.get("format_closed"), n.get("format_closed")], "format_same": f_same,
                     "place": [o.get("place"), n.get("place")], "place_same": p_same,
                     "desire_old_sentence": o.get("desire_read"), "desire_new": n.get("desire_name"),
                     "desire_new_evidence": n.get("desire_evidence"), "vertical": [o.get("cluster_guess"), n.get("vertical")],
                     "language": n.get("language"), "us_cues": [len(o.get("us_cues") or []), len(n.get("us_cues") or [])]})
    return {"counts": dict(c), "new_desire_spread": dict(Counter((new.get(x) or {}).get("desire") for x in codes if new.get(x))),
            "new_vertical_spread": dict(Counter((new.get(x) or {}).get("vertical") for x in codes if new.get(x))), "rows": rows}


def md(rep: dict) -> str:
    c = rep["counts"]
    b = max(1, c.get("both", 0))
    lines = ["# Labeller shadow vs the old reader", "",
             f"Labelled by both: {c.get('both', 0)} of {N}. Format same: {c.get('format_same', 0)} of {c.get('both', 0)} "
             f"({100 * c.get('format_same', 0) // b}%). Place same: {c.get('place_same', 0)} of {c.get('both', 0)}.",
             f"New desire unsure: {c.get('new_unsure_desire', 0)}; new (not on the 8): {c.get('new_desire_new', 0)}.",
             f"Words: new {c.get('new_has_words', 0)}, old transcript {c.get('old_had_transcript', 0)}.", "",
             "| Reel | format old / new | place old / new | old desire sentence | new desire | vertical old / new |",
             "|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        lines.append(f"| {r['code']} | {r['format'][0]} / {r['format'][1]} | {r['place'][0]} / {r['place'][1]} | "
                     f"{str(r['desire_old_sentence'] or '')[:80]} | {r['desire_new']} | {r['vertical'][0]} / {r['vertical'][1]} |")
    return "\n".join(lines) + "\n"


def main(argv) -> int:
    cmd = argv[1] if len(argv) > 1 else ""
    old = old_labels()
    if cmd == "send":
        codes = pick(old)
        if "--dry" in argv:
            print(json.dumps({"would_send": len(codes), "first": codes[:5]}))
            return 0
        (OUT / "shadow_codes.json").write_text(json.dumps(codes))
        print(LB.open_batch(codes, tag="shadow"))
        return 0
    if cmd == "report":
        codes = json.loads((OUT / "shadow_codes.json").read_text())
        new = (LB._read(LB.STATE / "label_shadow.json", {}) or {}).get("labels") or {}
        rep = compare(codes, old, new)
        (OUT / "shadow_report.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False))
        (OUT / "shadow_report.md").write_text(md(rep))
        print(json.dumps(rep["counts"]))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
