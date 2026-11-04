import sys, subprocess, shutil, re, os
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
KL = shutil.which("kling") or "kling"
ref = "assets/refs/scarlett_ref.jpg"
prompt = ("She looks at the camera with a soft confident expression, subtle natural head movement, "
          "gentle blinking, a slight smile, hair moves softly, realistic skin texture, "
          "amateur handheld selfie video, natural indoor light")
argv = [KL, "image_to_video", "--image", ref, "--omni",
        "--aspect_ratio", "9:16", "--resolution", "1080p", "--poll", "300", prompt]
print("running kling image_to_video (9:16, 1080p)...", flush=True)
r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
print("rc:", r.returncode, flush=True)
out = r.stdout or ""
os.makedirs("state/logs", exist_ok=True)
open("state/logs/kling_raw.json", "w", encoding="utf-8").write(out)
vids = sorted(set(re.findall(r'https?://[^\s"\\]+\.mp4[^\s"\\]*', out)))
print("video urls found:", len(vids), flush=True)
for u in vids:
    print("  VID:", u[:150], flush=True)
for m in re.finditer(r'"([a-zA-Z_]*(?:watermark|url)[a-zA-Z_]*)"\s*:\s*"(https?://[^"]+\.mp4[^"]*)"', out):
    print("  FIELD:", m.group(1), "->", m.group(2)[:80], flush=True)
if r.stderr:
    print("stderr:", r.stderr[:300], flush=True)
