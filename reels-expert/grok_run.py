import sys, os
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
from wavespeed_client import WaveSpeedClient
import config_loader as C, finish
ws = WaveSpeedClient()
print("uploading ref pic...", flush=True)
img_url = ws.upload_file("assets/work/ref_pic.png")
model = C.get("wavespeed.models.grok_image_edit", "x-ai/grok-imagine-image-quality/edit")
print("grok breast-enhance (2k)...", flush=True)
res = ws.run(model, {"prompt": "Make her breast bigger", "image": img_url,
                     "aspect_ratio": "auto", "resolution": "2k", "num_images": 1, "output_format": "jpeg"})
outs = res.get("outputs") or []
print("outputs:", outs, flush=True)
if outs:
    finish.download(outs[0], "assets/work/ref_pic_enhanced.jpg")
    print("DONE: assets/work/ref_pic_enhanced.jpg", flush=True)
else:
    print("FAILED:", (res.get("raw") or "")[:300])
