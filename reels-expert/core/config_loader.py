"""
Central config loader. Merges (in priority order):
  1. config.json         — shared defaults (committed)
  2. local.config.json   — machine-specific overrides (gitignored: paths, sessions)
  3. .env                — secrets (gitignored)

Everything in the codebase reads config through here so nothing hardcodes paths/keys.
"""
from __future__ import annotations
import json, os
from pathlib import Path
from functools import lru_cache

ROOT = Path(__file__).resolve().parent.parent


def _read_json(p: Path) -> dict:
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            raise RuntimeError(f"Bad JSON in {p.name}: {e}")
    return {}


def _deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_env() -> dict:
    env = {}
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
                os.environ.setdefault(k.strip(), v.strip())
    return env


@lru_cache(maxsize=1)
def cfg() -> dict:
    base = _read_json(ROOT / "config.json")
    local = _read_json(ROOT / "local.config.json")
    merged = _deep_merge(base, local)
    # The account registry lives in state/accounts.json (owner 2026-10-14): deploys push config.json but never state/,
    # so accounts added, edited or discarded on the live dashboard survive a deploy. config.json's list is the fallback.
    registry = _read_json(ROOT / "state" / "accounts.json")
    if isinstance(registry.get("profiles"), list):
        merged.setdefault("funnels", {})["profiles"] = registry["profiles"]
    merged["_env"] = load_env()
    return merged


def get(path: str, default=None):
    """Dotted lookup: get('wavespeed.models.seedance_t2v_refs')."""
    node = cfg()
    for part in path.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return default
    return node


def key(name: str) -> str:
    return os.environ.get(name, "") or cfg().get("_env", {}).get(name, "")


def asset(name: str) -> str:
    """Resolve an assets.* path; raises if it's still a TODO placeholder."""
    val = get(f"assets.{name}", "")
    if not val or str(val).startswith("TODO"):
        raise RuntimeError(f"assets.{name} not configured — set it in local.config.json (run /onboard).")
    return val


def model(name: str) -> str:
    # Current GPT image work is routed through the WaveSpeed CLI. Keep Kie
    # lookups for legacy/non-GPT lanes without letting a local override reroute GPT.
    if name in {"gpt_image_edit", "gpt_image_text_to_image"}:
        val = get(f"wavespeed.models.{name}", "")
    else:
        val = get(f"kie.models.{name}", "") or get(f"wavespeed.models.{name}", "")
    if not val or str(val).startswith("TODO"):
        raise RuntimeError(f"model {name} not configured in kie.models or wavespeed.models.")
    return val


if __name__ == "__main__":
    c = cfg()
    print("config loaded. top-level keys:", [k for k in c if not k.startswith("_")])
    print("seedance faceswap model:", get("wavespeed.models.seedance_t2v_refs"))
    print("identity_qc.enabled:", get("identity_qc.enabled"))
    print("keys present -> WAVESPEED:", bool(key("WAVESPEED_API_KEY")), "GEMINI:", bool(key("GEMINI_API_KEY")))
