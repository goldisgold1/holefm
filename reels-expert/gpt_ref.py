import sys, traceback
sys.path.insert(0, "core"); sys.path.insert(0, "clients")
import gen, refpic
REALISM = ("Realistic skin: visible skin pores, natural skin texture, fine lines, slight skin shine (not matte), "
           "light freckles, natural color variation. Amateur candid smartphone photo, low contrast, raw look. "
           "No smooth or plastic or waxy or airbrushed or porcelain skin, no beauty filter, no 8k, no flawless, no cgi.")
prompt = refpic.faceswap_prompt() + " " + REALISM
job = {"model_pic": "assets/refs/scarlett_ref.jpg", "source_frame": "assets/work/hook_frame.jpg",
       "prompt": prompt, "out_path": "assets/work/ref_pic.png", "out_dir": "assets/work"}
print("GPT-web faceswap: source1=scarlett_ref, source2=hook_frame (leopard outfit)...", flush=True)
try:
    r = gen._gpt_web(job)
    print("RESULT:", r, flush=True)
except Exception as e:
    traceback.print_exc()
