import sys, traceback
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
import autopilot as AP, gen_cli
ref = AP._identity_ref()
print("ref:", ref, "exists:", __import__("os").path.exists(str(ref)), flush=True)
prompt = AP._format_prompt("talking_head")
print("prompt:", prompt[:90], flush=True)
try:
    r = gen_cli.kling_run("image_to_video", prompt, image=ref, poll=240)
    print("outputs:", r.get("outputs"), flush=True)
    print("gen_id:", r.get("generation_id"), flush=True)
    print("cmd:", r.get("cmd"), flush=True)
    print("raw tail:", (r.get("raw") or "")[-500:], flush=True)
except Exception as e:
    traceback.print_exc()
# also directly test _make_reel
try:
    res = AP._make_reel({"spec": {"format": "talking_head"}}, 99)
    print("_make_reel ->", res, flush=True)
except Exception as e:
    print("_make_reel EXC:", flush=True); traceback.print_exc()
