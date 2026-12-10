"""ap1128 Q: is this Reel output the video file? One check for every attach path.

Builder O (ap1128) put this check on POST /api/factory/attach (dashboard/app.py): a bridge job PAGE (/bridge/jobs/<id>) or any
link that is not a video was attached as output on 5 Reels (Nov 28) and they waited for ever. The shared attach
(reel_workspace.attach_output) is pinned, so the rule lives here and each attach path calls it: core/handoff_rescue now; the
/api/factory/attach route still carries O's inline copy of the same rules (same words) until its owner switches it to problem().
Read only, no state.
"""
import re

_JOB_PAGE = re.compile(r"^https?://[^/]+/bridge/jobs/[^/]+/?$")
_LOCAL = re.compile(r"/api/reel-workspace/media/[a-f0-9]{24,64}\.(mp4|mov|webm|m4v)")
_REMOTE = re.compile(r"^https://[^/\s]+/\S*[^/\s]\.(mp4|mov|webm|m4v)$", re.I)


def problem(out) -> str | None:
    """None when `out` is a video file (a stored media path or an https link to a video); else the plain reason."""
    path = re.split(r"[?#]", str(out or ""), 1)[0]
    if _JOB_PAGE.match(path):
        return ("this is the bridge job page, not the Reel: attach the video file (the finished .mp4 from the job's files), "
                "not the job link")
    if not (_LOCAL.fullmatch(path) or _REMOTE.match(path)):
        return "this output is not a video file: attach the video file (the finished .mp4), not a page or other link"
    return None
