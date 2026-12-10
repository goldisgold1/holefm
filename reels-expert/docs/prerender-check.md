# Free pre-render check (core/prerender_check.py), Coder 2026-11-10, card PB-87AE8AB4F8
Face (dlib distance to BC-01 refs <= 0.40, one face) + setting (masked background vs source first frame; fail only if layout ncc < 0.20 AND colour dE > 24; keep/story_background only, never for a package swap). 0 credits, local CPU.
Calibration (MEASURED): bad EC03 rv3 a1-a3 vs elevator: ncc -0.20..0.02, dE 32.6-42.7. Kept scenes: ncc >= 0.30, dE <= 16.2. Faces: Scarlett 0.198-0.37, other women 0.796-0.878; hair colour not detectable.
Override: state/prerender_override.json {"<EC id>": {"by": "...", "words": "..."}} or row field prerender_override. Rollback: see coder-changes.log line job-20261110-prerender.
