"""
core/watch.py — "watch" a reel like a human, via Gemini (the eyes).

Uploads the WHOLE video to Gemini (gemini-3.1-pro-preview) and returns a precise second-by-second
breakdown for recreation: format, shot list, transcribed hook, look, and recreation notes (incl. how
many distinct face angles appear — which tells us how many reference angles the ref-pic sheet needs).

Usage:  python core/watch.py <video>   ·   from watch import watch; print(watch("reel.mp4"))
"""
from __future__ import annotations
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "clients"))
import config_loader as C

WATCH_PROMPT = """You are a viral short-form (IG Reels / TikTok) director. WATCH this reel and give me a
precise, human-level read so I can recreate it 1:1 with a DIFFERENT model.

## FORMAT
- One line: the format (POV follow-me bait / GRWM / car talking-head / dance / etc.).
- Why it works: the hook mechanic, the bait, the payoff.

## SHOT LIST (second-by-second) — for EVERY beat:
[start-end s] | location | her action + body | camera move | facial expression | spoken words | on-screen caption text

## HOOK
Transcribe the spoken audio EXACTLY, word for word.

## LOOK
outfit · hair · setting · lighting · overall vibe

## RECREATION NOTES
- What MUST be preserved for it to still hit.
- Risky beats (extreme close-ups, fast motion, hands) a video model may morph — and how to handle each.
- Count the distinct camera angles of her FACE (front / left profile / right profile / back), so we know
  how many reference angles the ref-pic sheet needs.

Be concrete and specific — as if you watched every single second."""


def watch(video_path: str, prompt: str | None = None) -> str:
    from gemini_client import GeminiClient
    g = GeminiClient(model=C.get("gemini.model", "gemini-3.1-pro-preview"))
    up = g.upload_video(video_path)
    parts = [{"fileData": {"fileUri": up["uri"], "mimeType": up["mimeType"]}},
             {"text": prompt or WATCH_PROMPT}]
    return g.generate(parts)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("usage: python core/watch.py <video>")
        sys.exit(1)
    print(watch(sys.argv[1]))
