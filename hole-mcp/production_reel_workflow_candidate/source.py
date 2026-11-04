"""Extract only reviewed native functions, without importing native side effects.

The manifest is committed review evidence, never generated from a live tree at
activation. Live mode compares whole source files before every compile. Fixture
mode is explicit and cannot be used by the provider adapter.
"""
from __future__ import annotations

import ast
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
from typing import Any

from .contracts import require

HERE = Path(__file__).resolve().parent


class NativeSources:
    def __init__(self, root=None, *, fixture_only=False):
        self.root = Path(root).resolve() if root is not None else None
        self.fixture_only = fixture_only
        self.manifest = json.loads((HERE / "native-source-manifest.json").read_text(encoding="utf-8"))
        self._loaded = {}
        self.check()

    def check(self):
        require(type(self.fixture_only) is bool, "explicit_source_mode_required")
        for relative, record in self.manifest["files"].items():
            p = HERE / "native_reference" / record["fragment"]
            require(p.is_file() and not p.is_symlink(), "native_fixture_missing")
            raw = p.read_bytes()
            require(hashlib.sha256(raw).hexdigest() == record["fragment_sha256"], "native_fragment_changed")
            if not self.fixture_only:
                require(self.root is not None, "reviewed_native_root_required")
                original = self.root / relative
                require(original.is_file() and not original.is_symlink(), "native_source_unavailable")
                require(hashlib.sha256(original.read_bytes()).hexdigest() == record["sha256"], "native_source_changed")
            if relative not in self._loaded:
                namespace = {"Path": Path, "Any": Any, "Decimal": Decimal, "InvalidOperation": InvalidOperation,
                             "hashlib": hashlib, "json": json, "deepcopy": deepcopy,
                             "datetime": datetime, "timezone": timezone, "re": re}
                # Native validators receive explicit values; no config/env read.
                def no_config(path, default=None):
                    # Kie dict.get evaluates the default eagerly. Preserve the
                    # pinned C5 literal, without reading runtime config or keys.
                    if path == "kie.nsfw_checker_default" and default is False:
                        return False
                    raise RuntimeError("implicit_native_config_read_forbidden")
                namespace["_cfg"] = no_config
                def no_process(*_args, **_kwargs):
                    raise RuntimeError("implicit_native_process_forbidden")
                namespace["_default_run"] = no_process
                exec(compile(raw, str(p), "exec"), namespace)
                self._loaded[relative] = namespace
        if not self.fixture_only:
            for relative, record in self.manifest.get("evidence_only", {}).items():
                original = self.root / relative
                require(original.is_file() and not original.is_symlink() and
                        hashlib.sha256(original.read_bytes()).hexdigest() == record["sha256"], "native_route_or_policy_source_changed")
        return True

    def get(self, relative, name):
        self.check()
        require(relative in self._loaded and name in self._loaded[relative], "unreviewed_native_function")
        return self._loaded[relative][name]

    @property
    def digest(self):
        return hashlib.sha256(json.dumps(self.manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
