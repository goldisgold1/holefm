"""Freeze own source-only artifact; no upload or deployment."""
import hashlib
import json
from pathlib import Path
import shutil

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
SHA=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()


def freeze():
    receipt=json.loads((HERE/"verification-result.json").read_text())
    if not receipt["success"]:raise ValueError("Genuine successful test receipt required")
    manifest=json.loads((HERE/"source-manifest.json").read_text())
    for prefix,key in (("native_source/","native_source"),("","compiler_source")):
        for name,expected in manifest[key].items():
            if SHA(HERE/(prefix+name))!=expected:raise ValueError("Stable Studio source changed")
    evidence=HERE/"verification";evidence.mkdir(exist_ok=True)
    for name in ("verification-result.json","node-test-output.tap","python-test-output.txt"):shutil.copyfile(HERE/name,evidence/("windows-final-"+name))
    dep="generation_candidate/batch_mcp/engine.py"
    (HERE/"source-only-dependencies.json").write_text(json.dumps({"schema":"studio-source-only-fixture-deps.v1","source_only":True,"no_state_media_env_db_credentials":True,"uploaded":False,"command":"python -B -X utf8 -m production_studio_recipe_candidate.verify","files":{dep:SHA(ROOT/dep)}},indent=2)+"\n",encoding="utf-8")
    files={}
    for p in sorted(HERE.rglob("*")):
        rel=p.relative_to(HERE)
        if p.is_file() and "__pycache__" not in rel.parts and rel.as_posix() not in {"frozen-manifest.json","verification-result.json","node-test-output.tap","python-test-output.txt"}:files[rel.as_posix()]=SHA(p)
    (HERE/"frozen-manifest.json").write_text(json.dumps({"schema":"native-studio-frozen.v1","active":False,"files":files},indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"frozen_files":len(files),"manifest_sha256":SHA(HERE/"frozen-manifest.json"),"source_manifest_sha256":SHA(HERE/"source-manifest.json")}))


if __name__=="__main__":freeze()
