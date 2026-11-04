import sys, os, subprocess, shutil
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
import finish, config_loader as C
from wavespeed_client import WaveSpeedClient

md = open("prompts/seedance-faceswap-keep-scene.md", encoding="utf-8").read()
body = md.split("## PROMPT (verbatim)", 1)[1]
prompt = body[body.find("@image1"):].strip()

ws = WaveSpeedClient()   # HTTP client — sends reference_images/videos as proper JSON arrays
print("1) upload ref pic + source video", flush=True)
img_url = ws.upload_file("assets/work/ref_pic.png")
vid_url = ws.upload_file("assets/work/source_reel.mp4")
print("   img:", img_url[:70], flush=True)
print("   vid:", vid_url[:70], flush=True)

model = C.get("wavespeed.models.seedance_t2v_refs", "bytedance/seedance-2.0/text-to-video")
print("2) Seedance keep-scene faceswap (720p, 15s)...", flush=True)
res = ws.run(model, {"prompt": prompt, "reference_images": [img_url], "reference_videos": [vid_url],
                     "aspect_ratio": "9:16", "resolution": "720p", "duration": 15, "generate_audio": False})
outs = res.get("outputs") or []
print("   seedance outputs:", outs, flush=True)
if not outs:
    print("FAILED:", (res.get("raw") or "")[:400]); sys.exit(1)

print("3) upscale 720p -> 1080p", flush=True)
try:
    up = finish.upscale(outs[0], "1080p")
    final_raw = finish.download(up, "assets/work/recreated_1080.mp4")
except Exception as e:
    print("   upscale skipped:", str(e)[:140]); final_raw = finish.download(outs[0], "assets/work/recreated_1080.mp4")

print("4) mux ORIGINAL hook audio onto the recreated video", flush=True)
ff = shutil.which("ffmpeg") or "ffmpeg"
out = "assets/work/recreated_final.mp4"
r = subprocess.run([ff, "-y", "-i", final_raw, "-i", "assets/work/source_reel.mp4",
                    "-c:v", "copy", "-map", "0:v:0", "-map", "1:a:0", "-shortest", out],
                   capture_output=True, text=True)
if r.returncode != 0 or not os.path.exists(out):
    print("   audio mux failed, using silent:", (r.stderr or "")[-200:]); out = final_raw
print("DONE:", out, os.path.getsize(out) // 1024, "KB", flush=True)
