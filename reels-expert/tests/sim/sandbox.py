"""The throwaway copy the simulator runs in.

Layout: <tmp>/holesim-XXXX/repo/{core, state, outputs, ...}. The machine's modules compute ROOT from their own file, so a byte-for-byte
copy of core/*.py under repo/core makes every ROOT / "state" path land in repo/state. The copy is taken fresh each run from the live
repo (md5s recorded), never edited. State: the top-level state files the admin user may read (no backups, no secrets, small ones by
default), then the scenario's synthetic world is written over it. Nothing from the live state folder is read after the copy.
"""
from __future__ import annotations

import hashlib
import importlib.abc
import importlib.machinery
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

LIVE = Path("/home/admin/reels-expert")
SKIP_NAME = re.compile(r"\.(bak|before|orig|tmp|lock)|bak-|before-|\.pyc$|~$", re.I)
SECRET_NAME = re.compile(r"(\.env|wake-hooks|wake_config|push_config|telegram|adspower|expense_books_config|stacked_link|token|secret|cookie|credential|password|apikey|api_key|slack|oauth|session|webhook|\.png$|\.jpg$)", re.I)
STATE_MAX_BYTES = 2_500_000      # bigger live files are left out (the world writes its own when a scenario needs one)
TOP_FILES = ("config.json", "production_monitoring.policy.json")


def _md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def build_base(base_dir: Path, state_max: int = STATE_MAX_BYTES) -> dict:
    """Once per run (as admin): code copy + filtered state copy into base_dir. Returns the manifest."""
    base_dir.mkdir(parents=True, exist_ok=True)
    code = base_dir / "core"
    code.mkdir(exist_ok=True)
    man = {"code": {}, "state": [], "state_left_out": {"unreadable": 0, "too_big": [], "secret_like": [], "backup": 0}}
    for f in sorted((LIVE / "core").glob("*.py")):
        if SKIP_NAME.search(f.name):
            continue
        if not os.access(f, os.R_OK):
            man.setdefault("code_unreadable", []).append(f.name)
            continue
        shutil.copy2(f, code / f.name)
        man["code"][f.name] = _md5(code / f.name)
    for extra in ("stacked_api.mjs",):
        if (LIVE / "core" / extra).exists():
            shutil.copy2(LIVE / "core" / extra, code / extra)
    st = base_dir / "state"
    st.mkdir(exist_ok=True)
    for f in sorted((LIVE / "state").iterdir()):
        if not f.is_file():
            continue
        if SKIP_NAME.search(f.name):
            man["state_left_out"]["backup"] += 1
            continue
        if SECRET_NAME.search(f.name):
            man["state_left_out"]["secret_like"].append(f.name)
            continue
        if not os.access(f, os.R_OK):
            man["state_left_out"]["unreadable"] += 1
            continue
        if f.stat().st_size > state_max:
            man["state_left_out"]["too_big"].append(f.name)
            continue
        shutil.copy2(f, st / f.name)
        man["state"].append(f.name)
    for d in ("playbooks",):
        src = LIVE / "state" / d
        if src.is_dir() and os.access(src, os.R_OK):
            try:
                shutil.copytree(src, st / d, ignore=shutil.ignore_patterns("*.bak*"))
            except OSError:
                pass
    for f in TOP_FILES:
        if (LIVE / f).exists() and os.access(LIVE / f, os.R_OK):
            shutil.copy2(LIVE / f, base_dir / f)
    (base_dir / "manifest.json").write_text(json.dumps(man, indent=1))
    return man


def fresh(base_dir: Path, parent: Path, name: str) -> Path:
    """A fresh repo copy for one scenario (cheap: code ~12 MB + the filtered state)."""
    root = Path(tempfile.mkdtemp(prefix=f"{name[:20]}-", dir=str(parent))) / "repo"
    shutil.copytree(base_dir, root, ignore=shutil.ignore_patterns("manifest.json"))
    for d in ("outputs", "outputs/captioned", "logs", "tmp", "cache", "state/daily_log", "state/locks", "state/insights"):
        (root / d).mkdir(parents=True, exist_ok=True)
    return root


class _ClockedLoader(importlib.abc.Loader):
    def __init__(self, inner, patch):
        self.inner, self.patch = inner, patch

    def create_module(self, spec):
        return self.inner.create_module(spec)

    def exec_module(self, module):
        self.inner.exec_module(module)
        self.patch(module)


class _ClockedFinder(importlib.abc.MetaPathFinder):
    def __init__(self, core: str, patch):
        self.core, self.patch = core, patch

    def find_spec(self, name, path, target=None):
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec and spec.origin and spec.origin.startswith(self.core) and spec.loader:
            spec.loader = _ClockedLoader(spec.loader, self.patch)
            return spec
        return None


def enter(root: Path, patch_module) -> None:
    """Make this process use the sandbox: imports from root/core only, temp files inside root/tmp, clocked datetime names."""
    core = str(root / "core")
    sys.path[:] = [core] + [p for p in sys.path if not p.startswith(str(LIVE)) and "tests/sim" not in p]
    sys.meta_path.insert(0, _ClockedFinder(core, patch_module))
    os.environ["TMPDIR"] = str(root / "tmp")
    tempfile.tempdir = str(root / "tmp")
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    sys.dont_write_bytecode = True
    for k in list(os.environ):
        if k.endswith("_STATE_DIR") or k.endswith("_STATE") or k in ("BP_STATE",):
            os.environ.pop(k)
    os.chdir(str(root))


def promote_rules(root: Path, now_iso: str = "2026-11-29T23:00:00Z", only=None, drop=None) -> list:
    """Write the pending rules into the COPY's in-force list exactly as rules_of_record.promote does (its own function, at the bind
    time). only = promote just these ids; drop = after promoting, take these ids out again (a rule NOT in force)."""
    import rules_of_record as RR
    from datetime import datetime
    t = RR.load()
    if t is None:
        raise RuntimeError("the copy's rule table cannot be read")
    if only is not None:
        t["pending"] = [p for p in t.get("pending") or [] if p.get("rule") in set(only)] + \
                       [p for p in t.get("pending") or [] if p.get("rule") not in set(only) and False]
    lines = RR.promote(t, datetime.fromisoformat(now_iso.replace("Z", "+00:00")))
    if drop:
        t["rules"] = [r for r in t["rules"] if r.get("id") not in set(drop)]
    RR._save(RR.TABLE, t)
    return lines


def write_paths(modules: dict) -> list:
    """Every module-level Path constant of the loaded machine modules (the files they will write)."""
    out = []
    for name, m in modules.items():
        for k, v in vars(m).items():
            if k.isupper() and isinstance(v, Path):
                out.append(v)
    return out
