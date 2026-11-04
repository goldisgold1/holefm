"""Copy only pinned native source references into this new candidate."""
import hashlib
import json
from pathlib import Path
import shutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PINS = {"server/generate.ts": "ab985dc6a66c969c2d48e53c1045dcf5f8acb5cf6dafc240ea9d866f7cd5ac31",
    "server/wavespeed.ts": "3cf010d5ce78559d70c3157561d5a3a08c779933a7ad83f91c33663890c6e039"}
SHA = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()


def prepare():
    native = HERE / "native_source";native.mkdir(exist_ok=True)
    pins = {}
    for name in (*PINS, "shared/generate-prompts.json"):
        source = ROOT / "_inspect/holeai" / name
        if name in PINS and SHA(source) != PINS[name]:raise ValueError("Inspected native source drift")
        target = native / Path(name).name;shutil.copyfile(source, target);pins[target.name] = SHA(target)
    core = {name: SHA(ROOT / "generation_candidate/batch_mcp" / name) for name in ("validation.py", "engine.py", "contracts.py", "providers.py")}
    (HERE / "source-manifest.json").write_text(json.dumps({"schema": "native-studio-source.v1", "active": False,
        "live_source_freshness_claimed": False, "native_source": pins, "compiler_source": {name: SHA(HERE/name) for name in ("planner.mjs", "worker.mjs")}, "frozen_core_reference": core,
        "native_constructor_called": False, "native_source_edited": False}, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":prepare()
