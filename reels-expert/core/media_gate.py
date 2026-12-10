"""Media-tool posting gate (Vincent 2026-11-07 15:42 ICT: "every reels, image need to get parse through those folder otherwise we
dont post it"). A file is posted only if its sha256 is in state/media_tool_outputs.json (the hash of every file under the OpenBot
host's media-folders/output/**, pushed every 5 min by media-registry-push.timer on agent-vps), or it is the autopost caption of
such a file (state/autopost.json captioned_from -> captioned_output).
Switch: state/media_gate.json {"on": true}. on=false = gate OFF (nothing is blocked). A missing or unreadable file fails CLOSED in
check_file (ap1128 M) and in core/reel_post.check (ap1128 Task 0.3); check_output itself still reads it as off.

R-MEDIA-BOTH (PC Claude 2026-11-08; Vincent ~11:30 ICT: "all content need to be an ouput of the BOTH folder on the vps ( media
tool)"): a file passes only when it is a media tool output under output/both/ (a metadata_only output is refused), or a copy made
FROM such a file and recorded in state/media_both_lineage.json (a per-account Story copy, record_copy), or an autopost caption of a
passing file. Story masters and carousel slides reach the media tool through core/media_autoclean.py (images); their BOTH versions
are in state/media_both_images.json (source sha -> both file), read with both_image()."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SW = ROOT / "state" / "media_gate.json"
REG = ROOT / "state" / "media_tool_outputs.json"
AP = ROOT / "state" / "autopost.json"
CACHE = ROOT / "state" / "media_gate_cache.json"
MSG = "not from the media tool (sha not in media-folders/output)"
MSG_BOTH = "not the media tool's BOTH version (only media-folders/output/both files post, R-MEDIA-BOTH)"
BOTH_MAP = ROOT / "state" / "media_both_images.json"
LINEAGE = ROOT / "state" / "media_both_lineage.json"
LINEAGE_LOCK = ROOT / "state" / ".media_both_lineage.lock"
LINEAGE_KEEP = 5000


def _j(p: Path, d):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return d


def on() -> bool:
    if os.environ.get("MEDIA_GATE_OFF") == "1":   # unit tests only
        return False
    return bool(_j(SW, {}).get("on") is True)


def registry() -> dict:
    return _j(REG, {}).get("files") or {}


def sha_of(p: Path) -> str | None:
    """sha256 of a file, cached by (path, size, mtime); None when unreadable."""
    try:
        st = p.stat()
        key = f"{p}|{st.st_size}|{int(st.st_mtime)}"
        cache = _j(CACHE, {})
        if cache.get(key):
            return cache[key]
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            while chunk := fh.read(1 << 20):
                h.update(chunk)
        cache = {k: v for k, v in cache.items() if k.split("|")[0] != str(p)}
        cache[key] = h.hexdigest()
        try:
            CACHE.write_text(json.dumps(cache), encoding="utf-8")
        except OSError:
            pass
        return h.hexdigest()
    except OSError:
        return None


_OWN_SITE = "https://ai.holeacquisition.com"


def _own_path(out) -> str:
    """qualurl-1110: our own media link written with the site name in front is the same file as the bare path.
    Only this exact site and only the workspace media folder; any other link is left as it is."""
    out = str(out or "")
    for site in (_OWN_SITE, "https://dashboard.holeacquisition.com", "https://bot.holeacquisition.com"):   # coder-rr3: same workspace media names
        if out.startswith(site + "/api/reel-workspace/media/"):
            return out[len(site):]
    return out


def _output_sha(out: str, rw, rp) -> str | None:
    out = _own_path(out)
    if out.startswith("/api/reel-workspace/media/"):
        p = rw.media_path(out.split("/api/reel-workspace/media/", 1)[1])
        return sha_of(p) if p else None
    link = rp.bridge_link(out)
    if link:
        if link.get("sha256"):
            return str(link["sha256"])
        return sha_of(Path(link["local"])) if link.get("local") else None
    return None


def is_both(sha: str | None, reg: dict | None = None) -> bool:
    """R-MEDIA-BOTH: this sha is a media tool output under output/both/."""
    reg = registry() if reg is None else reg
    return bool(sha) and str((reg.get(sha) or {}).get("name") or "").startswith("both/")


def lineage(sha: str | None) -> dict | None:
    """A copy made FROM a BOTH file (record_copy): {from_both_sha, kind, master, account, ref, file, at}."""
    return ((_j(LINEAGE, {}).get("copies") or {}).get(sha)) if sha else None


def _verdict(sha: str | None, reg: dict) -> str | None:
    if not sha:
        return MSG + " (file could not be read to verify)"
    if is_both(sha, reg):
        return None
    lin = lineage(sha)
    if lin and is_both(lin.get("from_both_sha"), reg):
        return None
    if sha in reg:
        return MSG_BOTH + ": " + str(reg[sha].get("name") or "?")
    return MSG


def check_output(out: str, rw, rp, _seen: tuple = ()) -> str | None:
    """None = passes (gate off; a BOTH output; a recorded copy of one; or an autopost caption of a passing file); else the
    blocker text. R-MEDIA-BOTH (2026-11-08): a metadata_only output no longer passes."""
    if not on() or not out:
        return None
    reg = registry()
    if not reg:
        return MSG + ": the registry is empty or missing (media-registry-push not running)"
    sha = _output_sha(out, rw, rp)
    why = _verdict(sha, reg)
    if why is None:
        return None
    rec = next((r for r in (_j(AP, {}).get("rvs") or {}).values() if r.get("captioned_output") == out), None)
    if rec and rec.get("captioned_from") and rec["captioned_from"] not in _seen:
        return check_output(rec["captioned_from"], rw, rp, _seen + (out,))
    return why


MSG_SWITCH = ("media gate: state/media_gate.json is missing or unreadable, so the media tool check cannot run: nothing posts until"
              " the switch file is back (fails closed, like the Reel path; {\"on\": false} is the owner's off switch)")


def switch_unset() -> bool:
    """ap1128 M: True when the switch file is missing or half-written (MEDIA_GATE_OFF=1 is for unit tests only)."""
    if os.environ.get("MEDIA_GATE_OFF") == "1":
        return False
    return not isinstance(_j(SW, None), dict)


def check_file(p: Path) -> str | None:
    """For images (carousel slides, Story images): None = passes (a BOTH output or a recorded copy of one). ap1128 M: a missing
    or unreadable switch file fails CLOSED (as core/reel_post does for Reels); an explicit {"on": false} stays open."""
    if switch_unset():
        return MSG_SWITCH
    if not on():
        return None
    reg = registry()
    if not reg:
        return MSG + ": the registry is empty or missing"
    return _verdict(sha_of(Path(p)), reg)


def _resolve_both_file(raw: str | None) -> Path | None:
    """Resolve a stored media_both_images path across bind-mounted sandboxes (e.g. ProtectHome=tmpfs -> ROOT)."""
    s = str(raw or "").strip()
    if not s:
        return None
    p = Path(s)
    if p.is_file():
        return p
    for prefix in ("/home/admin/reels-expert/", "/opt/hole-mcp/marketing-native/"):
        if s.startswith(prefix):
            alt = ROOT / s[len(prefix):]
            if alt.is_file():
                return alt
    return None


def both_image(src_sha: str | None, reg: dict | None = None) -> dict | None:
    """The media tool BOTH version of a source image (Story master, carousel slide), carried by core/media_autoclean:
    {both_file, both_sha, both_name, ...} when it is back, on disk and a both/ output in the registry; else None."""
    rec = ((_j(BOTH_MAP, {}).get("images") or {}).get(src_sha)) if src_sha else None
    if not rec or rec.get("status") != "ready":
        return None
    bf = _resolve_both_file(rec.get("both_file"))
    if not bf:
        return None
    if not is_both(rec.get("both_sha"), registry() if reg is None else reg):
        return None
    if str(bf) != str(rec.get("both_file")):
        return {**rec, "both_file": str(bf)}
    return rec


def both_state(src_sha: str | None) -> dict:
    """{"state": ready | in_media_tool | failed | not_sent, ...} for the review page and messages."""
    rec = ((_j(BOTH_MAP, {}).get("images") or {}).get(src_sha)) if src_sha else None
    if not rec:
        return {"state": "not_sent"}
    if rec.get("status") == "ready":
        return {"state": "ready" if both_image(src_sha) else "in_media_tool", **rec}
    return {"state": rec.get("status") or "not_sent", **rec}


def record_copy(copy_path, from_both_sha: str, **meta) -> str | None:
    """Record that copy_path was made FROM the BOTH file from_both_sha (e.g. a per-account Story copy, repurpose + meta clean),
    so the gate accepts it like the BOTH file itself. Returns the copy's sha."""
    sha = sha_of(Path(copy_path))
    if not sha or not from_both_sha:
        return None
    with open(LINEAGE_LOCK, "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        d = _j(LINEAGE, {})
        cp = d.setdefault("copies", {})
        cp[sha] = {"from_both_sha": str(from_both_sha), "file": str(copy_path),
                   "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                   **{k: v for k, v in meta.items() if v is not None}}
        if len(cp) > LINEAGE_KEEP:
            for k in sorted(cp, key=lambda k: str(cp[k].get("at") or ""))[: len(cp) - LINEAGE_KEEP]:
                cp.pop(k, None)
        fd, tmp = tempfile.mkstemp(dir=LINEAGE.parent, prefix=".media_both_lineage.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, LINEAGE)
    return sha
