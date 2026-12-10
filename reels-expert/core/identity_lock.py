"""identity_lock (face-lock-1130, audit L4): her face and body as a recorded fingerprint, checked before a paid render.

Owner rule: a live model's face and body NEVER change. Her identity is two things: the reference pictures in her refs
folder (core/models.refs_dir) plus the face/body/teeth files her Brand Core names, and the identity part of her Brand Core
record (identity_key). check() compares both with the fingerprint Vincent recorded and holds the render with a plain reason
on any difference.

Setting: state/identity_lock_check.on (named "identity_lock_check"). File absent = OFF = check() always lets the render
through and nothing is read. It is OFF: switching on is the owner's call, after he records the fingerprint once
(`python core/identity_lock.py record --model M1`, reviewed by him) and the call is wired in front of the paid render.
Reads only; record() writes only state/identity_fingerprint.json. tests/test_identity_lock_1130.py"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
SWITCH_NAME = "identity_lock_check"
IDENTITY_ROLES = ("identity", "body", "teeth")
MEDIA = {".jpg", ".jpeg", ".png", ".webp"}


def switch_path() -> Path:
    return STATE / f"{SWITCH_NAME}.on"


def record_path() -> Path:
    return STATE / "identity_fingerprint.json"


def is_on() -> bool:
    return switch_path().is_file()


def identity_key(core: dict | None) -> str:
    """The identity part of one normalized Brand Core (words, ids, face/body/teeth assets and defaults), comparable.
    The one home of this definition: the dashboard guard (dashboard/app.py _bc_guard) uses it too."""
    if not core:
        return ""
    defaults = core.get("defaults") or {}
    return json.dumps({
        "character_id": core.get("character_id"), "identity_version": core.get("identity_version"),
        "permanent_visual_traits": core.get("permanent_visual_traits") or {},
        "never_change_without_instruction": core.get("never_change_without_instruction") or [],
        "assets": sorted((a for a in core.get("assets") or [] if a.get("role") in IDENTITY_ROLES),
                         key=lambda a: str(a.get("id"))),
        "defaults": {r: defaults.get(r) for r in IDENTITY_ROLES},
    }, sort_keys=True, default=str)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _model(model_id: str | None):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import models as MD
    mid = model_id or MD.default()
    return MD, mid, MD.get(mid)


def _core(core_id: str | None) -> dict | None:
    import brand_assets as BA
    return next((c for c in BA.registry()["cores"] if c["id"] == core_id), None) if core_id else None


def files_for(model_id: str | None = None) -> list[Path]:
    """Her reference pictures: the top level of her refs folder, plus the identity/body/teeth files her core names."""
    MD, mid, m = _model(model_id)
    out = set()
    folder = MD.refs_dir(mid)
    if folder.is_dir():
        out |= {p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in MEDIA}
    for a in (_core(m.get("brand_core")) or {}).get("assets") or []:
        if a.get("role") in IDENTITY_ROLES and a.get("path"):
            p = Path(a["path"]) if os.path.isabs(a["path"]) else ROOT / a["path"]
            if p.is_file():
                out.add(p)
    return sorted(out)


def fingerprint(model_id: str | None = None) -> dict:
    MD, mid, m = _model(model_id)
    core = _core(m.get("brand_core"))
    return {"model": mid, "brand_core": m.get("brand_core"),
            "core": hashlib.sha256(identity_key(core).encode("utf-8")).hexdigest() if core else None,
            "files": {str(p): _sha(p) for p in files_for(mid)}}


def record(model_id: str | None = None, by: str = "") -> dict:
    fp = {**fingerprint(model_id), "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "by": by}
    try:
        data = json.loads(record_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    data[fp["model"]] = fp
    tmp = record_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, record_path())
    return fp


def compare(want: dict | None, now: dict) -> str | None:
    """None = same face and body; else the plain reason to hold."""
    if not want:
        return f"no recorded face/body fingerprint for model {now['model']}: Vincent records it once before paid renders"
    if want.get("core") != now.get("core"):
        return f"her identity record (Brand Core {now.get('brand_core')}) changed since Vincent recorded it"
    gone = sorted(set(want.get("files") or {}) - set(now["files"]))
    if gone:
        return f"her reference picture {Path(gone[0]).name} is missing since it was recorded"
    for path, sha in sorted((want.get("files") or {}).items()):
        if now["files"].get(path) != sha:
            return f"her reference picture {Path(path).name} changed since Vincent recorded it"
    new = sorted(set(now["files"]) - set(want.get("files") or {}))
    if new:
        return f"a new reference picture {Path(new[0]).name} appeared in her identity since it was recorded"
    return None


def check(model_id: str | None = None) -> tuple[bool, str]:
    """Before a paid render: (True, why) = go on; (False, plain reason) = hold. Switch OFF = (True, 'off'), nothing read."""
    if not is_on():
        return True, "off"
    try:
        now = fingerprint(model_id)
        try:
            want = (json.loads(record_path().read_text(encoding="utf-8")) or {}).get(now["model"])
        except (OSError, ValueError):
            want = None
        why = compare(want, now)
    except Exception as exc:  # noqa: BLE001 - a check that cannot read her identity holds, it never waves through
        return False, f"her face/body check could not run ({type(exc).__name__}): render held"
    return (False, why) if why else (True, "same face and body as recorded")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["show", "check", "record"])
    ap.add_argument("--model")
    ap.add_argument("--by", default="")
    a = ap.parse_args(argv)
    if a.cmd == "record":
        out = record(a.model, a.by)
    elif a.cmd == "check":
        ok, why = check(a.model)
        out = {"switch": "on" if is_on() else "off", "ok": ok, "why": why}
    else:
        out = fingerprint(a.model)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
