"""Review-time extraction only. Never executed by a deployed worker/startup."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(r"C:\Users\Administrator\Documents\reels-expert")
SELECTION = {
    "scripts/c5_video_master_dispatcher.py": ["_kie_payload"],
    "clients/kie_client.py": ["SEEDANCE_MODEL", "WAN3_MODEL", "GPT_IMAGE_EDIT_MODEL", "GPT_IMAGE_TEXT_MODEL", "MODEL",
        "STATES", "SEEDANCE_ASPECT_RATIOS", "SEEDANCE_RESOLUTIONS", "SEEDANCE_INPUT_FIELDS", "WAN_ASPECT_RATIOS",
        "WAN_RESOLUTIONS", "WAN_INPUT_FIELDS", "GPT_IMAGE_MODELS", "GPT_IMAGE_INPUT_FIELDS", "GPT_IMAGE_ASPECT_RATIOS",
        "GPT_IMAGE_RESOLUTIONS", "GPT_IMAGE_BACKGROUNDS", "SUPPORTED_MODELS", "_bool", "_urls", "_url", "KieClient"],
    "scripts/c5_kling_cli_adapter.py": ["MODEL", "RESOLUTION", "MOTION_DIRECTION", "_sha256", "build_request", "_cli_json", "_body", "preflight"],
    "scripts/c5_wan_segment_plan.py": ["KIE_MAX_REFERENCE_VIDEO", "KIE_MAX_INPUT_PLUS_OUTPUT", "decimal", "validate_reference_request"],
    "core/production_qa.py": ["SCHEMA_VERSION", "BASE_CHECKS", "_text", "_norm", "required_checks", "_check_map", "evaluate", "acceptance_record"],
    "core/finish.py": ["_ass_time", "build_ass", "validate_seedance_output"],
    "core/compliance.py": ["BAN_PATTERNS", "SUPPRESS_PATTERNS", "IMPLICIT_CTAS", "lint_caption"],
    "core/business_state.py": ["creative_permission"],
}


def main():
    (HERE / "native_reference").mkdir(exist_ok=True)
    manifest = {"schema": "reels-video-source-pins.v1", "source_root_at_review": str(ROOT), "files": {}}
    for rel, names in SELECTION.items():
        p = ROOT / rel
        raw = p.read_bytes()
        tree = ast.parse(raw.decode("utf-8-sig"))
        chosen, found = [], []
        for n in tree.body:
            name = n.name if isinstance(n, (ast.FunctionDef, ast.ClassDef)) else n.targets[0].id if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) else None
            if name not in names:
                continue
            if name == "KieClient":
                n.body = [m for m in n.body if isinstance(m, ast.FunctionDef) and m.name in {"validate_input", "_validate_gpt_image", "_validate_seedance", "_validate_wan3", "create_task", "get_task"}]
            chosen.append(n); found.append(name)
        if set(found) != set(names):
            raise RuntimeError(f"missing reviewed nodes {rel}: {set(names)-set(found)}")
        fragment = "from __future__ import annotations\n\n" + ast.unparse(ast.Module(body=chosen, type_ignores=[])) + "\n"
        name = rel.replace("/", "__")
        (HERE / "native_reference" / name).write_text(fragment, encoding="utf-8", newline="\n")
        manifest["files"][rel] = {"sha256": hashlib.sha256(raw).hexdigest(), "fragment": name,
                                     "fragment_sha256": hashlib.sha256(fragment.encode()).hexdigest(), "nodes": names}
    # The RV filter/command is a reviewed derivative of render(), with the
    # unsolicited -map_metadata -1 omission called out in contract/runbook.
    for rel in ["scripts/c5_variant_prep.py", "core/production_router.py", "core/genqueue.py", "core/pipeline.py",
                "core/business_view.py", "core/goals.py", "core/operating_state.py", "core/work_planning.py", "core/state.py", "AGENTS.md", "SOP.md"]:
        raw = (ROOT / rel).read_bytes()
        manifest.setdefault("evidence_only", {})[rel] = {"sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
    (HERE / "native-source-manifest.json").write_text(json.dumps(manifest, indent=2)+"\n", encoding="utf-8", newline="\n")


if __name__ == "__main__": main()
