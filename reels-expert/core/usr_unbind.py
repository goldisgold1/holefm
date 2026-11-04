"""Owner USR clean-up (task_v212): unbind a Test version from its USR package and clear one package version's EC
mappings, keeping package versions, assets and frozen produced outputs intact.

Vincent reverted camp_0015 to direct copy (22:06 ICT Oct 27); the camp_0015 v2 -> USR-747ab1453b8abd62 v2 binding and
the 36 C2-PROD EC mappings on that version were inert leftovers. usr_workflow.py (pinned) has no unbind, so this module
uses its own transaction; usr_library mapping clears go through usr_library._change (revision + history event).
Every unbind is also logged in state/usr_unbind_log.jsonl.
"""
from __future__ import annotations

import json
import time

try:
    from . import state as S
    from . import usr_workflow as W
    from . import usr_library as L
    from . import reel_workspace as RW
except ImportError:
    import state as S
    import usr_workflow as W
    import usr_library as L
    import reel_workspace as RW

def _log_path():
    from pathlib import Path
    return Path(W.STORE).parent / "usr_unbind_log.jsonl"


def _words(text) -> str:
    words = str(text or "").strip()
    if len(words) < 3:
        raise ValueError("owner_instruction must be the owner's own words")
    return words[:1000]


def _log(row: dict) -> None:
    with _log_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def unbind_test(test_id: str, package_id: str, version: int, *, owner_instruction: str, reason: str, actor: str) -> dict:
    """Remove the bindings row test_id -> package_id/version. Refuses while the Test still points at the package or the
    USR workflow holds produced outputs / jobs / snapshots for that Test."""
    words = _words(owner_instruction)
    ref = {"id": str(package_id), "version": int(version)}
    with S.campaigns_lock():
        camp = S.get_campaign(test_id)
        if not camp:
            raise ValueError("Test not found")
        if (camp.get("usr_package") or {}) == ref:
            raise ValueError("The Test itself still uses this package (usr_package); clear it on the Test first")
        with W.transaction() as data:
            row = next((b for b in data.get("bindings") or [] if b.get("test_id") == test_id), None)
            if row is None:
                return {"test_id": test_id, "unbound": False, "already_unbound": True, "bindings_left": len(data.get("bindings") or [])}
            if dict(row.get("package") or {}) != ref:
                raise ValueError(f"{test_id} is bound to {row.get('package')}, not {ref}")
            busy = [k for k in ("produced", "jobs", "snapshots")
                    if any(str(x.get("test_id") or "") == test_id for x in data.get(k) or [])]
            if busy:
                raise ValueError("USR workflow holds " + ", ".join(busy) + " for this Test; frozen outputs keep the binding")
            data["bindings"] = [b for b in data["bindings"] if b is not row]
            left = len(data["bindings"])
    entry = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "event": "test_unbound", "actor": str(actor)[:80],
             "binding": row, "owner_instruction": words, "reason": str(reason or "")[:500]}
    _log(entry)
    return {"test_id": test_id, "unbound": True, "binding_removed": row, "bindings_left": left}


def clear_mappings(package_id: str, version: int, *, expected_revision: int, owner_instruction: str, reason: str,
                   actor: str, clear_ec_ids: list | None = None) -> dict:
    """mappings[version] -> {} with one history event (cleared EC ids + their outfit/background picks). Optionally clears
    usr_package on the given EC cards when it still points at this package version (stage / cluster / Test kept)."""
    words = _words(owner_instruction)
    key = str(int(version))
    ref = {"id": str(package_id), "version": int(version)}

    def work(lib):
        versions = {str(v["version"]): v for v in L._versions(package_id)}
        if key not in versions:
            raise ValueError("USR thesis version not found")
        if versions[key].get("frozen_at"):
            raise ValueError("This version is produced and frozen; its EC mappings are never rewritten")
        old = (lib.get("mappings") or {}).get(key) or {}
        lib.setdefault("mappings", {})[key] = {}
        return {"version": int(key), "action": "ec_mappings_cleared", "cleared": len(old), "ec_ids": sorted(old),
                "picks": {ec: {f: (s or {}).get("item_id") for f, s in (m.get("selections") or {}).items()} for ec, m in old.items()},
                "owner_instruction": words[:500], "reason": str(reason or "")[:300]}

    lib = L._change(package_id, expected_revision, actor, "ec_mappings_cleared", work)
    cards = []
    for ec in clear_ec_ids or []:
        card = RW.get_card(ec)
        if not card:
            cards.append({"ec_id": ec, "cleared": False, "why": "EC not found"}); continue
        if (card.get("usr_package") or {}) != ref:
            cards.append({"ec_id": ec, "cleared": False, "why": f"usr_package is {card.get('usr_package')}"}); continue
        rev = int((card.get("workspace") or {}).get("revision") or 0)
        RW.save_card({"id": ec, "usr_package": None}, expected_revision=rev, actor=str(actor)[:80])
        cards.append({"ec_id": ec, "cleared": True})
    return {"package_id": package_id, "version": int(key), "revision": lib.get("revision"),
            "mapped_ecs": len(((lib.get("mappings") or {}).get(key)) or {}), "ec_cards": cards}
