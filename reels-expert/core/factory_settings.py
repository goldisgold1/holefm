"""fixes2-1130: the named settings of three factory checks, in one place (state/factory_settings.json; no file or key = the default).

  render_handoff_h            1.0   a finished render whose video is not on its card this many hours after the job finished = red with
                                    the job id (core/doctor.render_causes, cause handoff_24h). Vincent's default 1 h.
  repeat_fail_n               3     the same card failing the same check with the same cause this many times in a row = stop retrying,
                                    hold with the reason (core/source_pack compares; cause repeat_fail). Vincent's default 3.
  prerender_unverified_holds  False ON = an "unverified" pre-render check holds the row like a fail (no links, no paid render) until a
                                    person's prerender_override. OFF = the row goes on as before and is marked prerender_would_hold, counted.
  wake_done_needs_yes         False ON = a wake item becomes done only on the bot's positive answer to its latest wake; a negative or no
                                    answer leaves it open (failed + blocked_at, the existing "blocked, stays open" state) with the reason.
                                    OFF = done as before, and the doctor counts these (cause wake_done_no_yes).
  prerender_framing_counts    True  framing-counts-1202 (Vincent Dec 2 2026: yes to "a first frame much wider than the source is redone
                                    before the paid render"). ON = a first frame whose camera is much wider than the source frame
                                    (core/prerender_check.FRAMING_MIN) fails the free check, so the Producer makes a new, closer one.
                                    OFF = the distance is recorded only (framing-1130).
The two OFF switches change what gets made (renders held, bot items reopened): Vincent switches them on, nobody else.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

FILE = Path(os.environ.get("FACTORY_SETTINGS") or Path(__file__).resolve().parent.parent / "state" / "factory_settings.json")
DEFAULTS = {"render_handoff_h": 1.0, "repeat_fail_n": 3, "prerender_unverified_holds": False, "wake_done_needs_yes": False,
            "prerender_framing_counts": True}


def get(name: str):
    """The setting's value; the default when the file, the key or its type is missing or wrong. Never raises."""
    default = DEFAULTS[name]
    try:
        v = json.loads(Path(os.environ.get("FACTORY_SETTINGS") or FILE).read_text(encoding="utf-8")).get(name, default)
    except (OSError, ValueError, AttributeError):
        return default
    if isinstance(default, bool):
        return v if isinstance(v, bool) else default
    try:
        v = type(default)(v)
    except (TypeError, ValueError):
        return default
    return v if v > 0 else default
