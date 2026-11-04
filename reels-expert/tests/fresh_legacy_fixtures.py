"""Real temporary registry rows for tests of legacy, pre-Fresh account behavior."""
import importlib
import json
from pathlib import Path
import sys


def register_legacy_accounts(test, root, ids):
    root = Path(root)
    (root / "state").mkdir(parents=True, exist_ok=True)
    rows = [{"id": pid, "platform": "instagram", "label": pid,
             "account_origin": "existing"} for pid in ids]
    (root / "state/accounts.json").write_text(json.dumps({"profiles": rows}), encoding="utf-8")
    modules = [importlib.import_module("core.fresh_accounts")]
    flat = sys.modules.get("fresh_accounts")
    if flat is not None:
        modules.append(flat)
    for module in modules:
        previous = module.ROOT
        module.ROOT = root
        test.addCleanup(setattr, module, "ROOT", previous)
