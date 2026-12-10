"""Coder 2026-11-12: the first model name (_N1) must be the model record name, both when a file is loaded as core.X (services: python -m core.X) and as a plain module (core on sys.path)."""
import importlib, subprocess, sys
MODS = ["carousel_sourcing","face_check","higgsfield_step","prerender_check","reel_factory","source_pack","story_images","usr_frame"]
bad = []
for m in MODS:
    for form in ("core."+m, m):
        code = ("import sys; sys.path.insert(0,\"core\") if \"%s\"==\"%s\" else None; import importlib; "
                "x=importlib.import_module(\"%s\"); print(x._N1)") % (form, m, form)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd="/home/admin/reels-expert")
        got = (r.stdout.strip().splitlines() or ["<error> "+r.stderr.strip()[-200:]])[-1]
        if got != "Scarlett":
            bad.append((form, got))
print("FAIL" if bad else "ALL PASS", bad)
sys.exit(1 if bad else 0)
