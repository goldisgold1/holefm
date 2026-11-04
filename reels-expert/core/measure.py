"""
Feedback loop (measurement half). Posting stays MANUAL (never auto-post — it's your accounts).
This closes the loop: re-scan OUR posted reels' performance and fold it back into formats.json,
so next /study biases toward what actually converted for US, not just what's viral for them.
"""
from __future__ import annotations
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import state as S


def record_post(job_id: str, platform: str, post_url: str, format_id: str, when_iso: str):
    """Log that a generated reel was posted (operator does the posting)."""
    S.append_history({"job_id": job_id, "type": "post", "platform": platform,
                      "post_url": post_url, "format_id": format_id, "posted_at": when_iso,
                      "performance": None})


def attach_performance(post_url: str, plays: int, likes: int, comments: int = 0):
    """Update a logged post with its measured numbers and roll it up into the format."""
    hist = S.get_history()
    fmt_id = None
    for e in hist:
        if e.get("type") == "post" and e.get("post_url") == post_url:
            e["performance"] = {"plays": plays, "likes": likes, "comments": comments}
            fmt_id = e.get("format_id")
    S._save(S.HISTORY, hist)
    if fmt_id:
        _rollup_format(fmt_id)
    return fmt_id


def _rollup_format(format_id: str):
    """Aggregate our posts' performance for a format into formats.json."""
    hist = S.get_history()
    perfs = [e["performance"]["plays"] for e in hist
             if e.get("type") == "post" and e.get("format_id") == format_id and e.get("performance")]
    if not perfs:
        return
    avg = round(sum(perfs) / len(perfs), 1)
    S.upsert_format({"id": format_id, "our_avg_plays": avg, "our_post_count": len(perfs)})


def best_formats(top: int = 5) -> list[dict]:
    """What has converted best FOR US — drives the next /study ranking bias."""
    formats = S.get_formats().get("formats", [])
    ranked = sorted([f for f in formats if f.get("our_avg_plays")],
                    key=lambda f: f["our_avg_plays"], reverse=True)
    return ranked[:top]


if __name__ == "__main__":
    print("best-performing formats for us:", best_formats())
