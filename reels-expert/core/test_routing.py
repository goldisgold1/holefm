"""Regression test for the CREATE pipeline routing — asserts at the recreate() level (not just route()),
because the #1 create-mode bug (modes.default='direct_copy' forcing every reel onto $-Seedance) and the
carousel fall-through both slipped past route()-only tests. Run: python core/test_routing.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline as P

# format -> the lane recreate() must pick for an AUTO (router-honored) job. viral WITH a ref video
# direct-copies (seedance_keep); the storyboard lane needs a prepared storyboard_img (asserted below).
AUTO = {
    "talking head": "motion_control", "cta-virality": "motion_control", "dancing": "motion_control",
    "thirst trap": "motion_control", "viral": "seedance_keep", "static image": "carousel",
    "caption post + simple motion": "kling_web",
}


def run():
    fails = []
    for fmt, want in AUTO.items():
        job = {"id": "t", "ref_video": "x.mp4", "identity_img": "assets/refs/scarlett_ref.jpg",
               "mode": None, "spec": {"format": fmt}}
        got = P.recreate(job, dry_run=True)["lane"]
        if got != want:
            fails.append(f"{fmt}: got {got}, want {want}")
    # explicit opt-ins still force their Seedance lane
    j = {"id": "t", "ref_video": "x.mp4", "spec": {"format": "talking head"}, "mode": "direct_copy"}
    if P.recreate(j, dry_run=True)["lane"] != "seedance_keep":
        fails.append("explicit direct_copy should force seedance_keep")
    # a PREPARED storyboard keeps the storyboard lane (creative path unaffected by the degrade rule)
    j = {"id": "t", "ref_video": "x.mp4", "storyboard_img": "sb.jpg", "identity_img": "id.jpg",
         "spec": {"format": "viral"}}
    if P.recreate(j, dry_run=True)["lane"] != "seedance_storyboard":
        fails.append("viral WITH storyboard_img should stay seedance_storyboard")
    # Create-queue force_lane 'seedance' = direct recreate of the queued reel
    j = {"id": "t", "ref_video": "x.mp4", "spec": {"format": "viral"}, "force_lane": "seedance"}
    if P.recreate(j, dry_run=True)["lane"] != "seedance_keep":
        fails.append("force_lane seedance should map to seedance_keep")
    if fails:
        print("ROUTING FAILURES:")
        for f in fails:
            print("  XX", f)
        sys.exit(1)
    print(f"routing OK — {len(AUTO)} formats + explicit opt-in")


if __name__ == "__main__":
    run()
