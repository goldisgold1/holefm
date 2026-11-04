# Reels Expert

Codex-operated system to scan competitor reels, group viral outliers into canonical formats,
and recreate selected formats with the configured AI model. Python provides the research and
generation engines; Codex supplies orchestration, vision QC, analysis, and the chat interface.

## Quickstart

```powershell
cd "C:\Users\Administrator\Documents\reels-expert"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r clients\requirements.txt
Copy-Item .env.example .env
python test_all.py
```

Open this folder in Codex. `AGENTS.md` loads automatically, and the global `$reels-expert`
skill supplies the detailed workflow references. Example requests:

```text
Scan @competitor_handle and rank the outliers.
Study the latest scan and cluster it into formats.
Dry-run recreating reels 3 and 7, then show cost before spending.
```

## Map

- `AGENTS.md` — canonical Codex operating manual and routing rubric.
- `SOP.md` — full captured SOP and source of truth.
- `prompts/` — verbatim crown-jewel prompts; never paraphrase them.
- `C:\Users\Administrator\.codex\skills\reels-expert` — native skill, commands, and operations memory.
- `methods/` — per-lane rubrics for Motion Control, Kling 3, and Seedance.
- `core/gen_cli.py` — WaveSpeed and Kling CLI generation path.
- `clients/codex_client.py` — read-only Codex CLI bridge for analysis and vision QC.
- `clients/` — Gemini analysis, browser helpers, and WaveSpeed HTTP fallback.
- `state/` — live synchronized market, funnel, format, and job state.
- `config.json` — machine-independent routing, thresholds, and gates.

## Kie Seedance 2 and WAN 3.0 lanes

The VPS-mounted Kie integration lives in `clients/kie_client.py` and
`core/kie_cli.py`. Configure `KIE_API_KEY` only in the machine/VPS `.env` (never
in `config.json`), then use:

```powershell
python -m core.kie_cli dry-run --prompt-file prompts\seedance-codex-volunteers-motion.md `
  --reference-image https://example.invalid/identity.jpg `
  --reference-video https://example.invalid/reel.mp4
python -m core.kie_cli dry-run --model wan3 --prompt-file prompts\wan-single-shot.txt `
  --reference-image https://example.invalid/face.jpg `
  --reference-image https://example.invalid/body.jpg `
  --reference-image https://example.invalid/opening-frame.jpg `
  --duration 8
python -m core.kie_cli status TASK_ID
```

The dry-run never contacts Kie. Seedance uses `bytedance/seedance-2`; WAN uses
Kie's standard `wan/3-0-video`. Both default to 9:16, 720p, generated audio,
and `nsfw_checker=false`. Pass `--nsfw-checker` when you want to turn that API
flag on for a specific request.

## Safety

Free scans, analysis, planning, dry-runs, and offline tests may run autonomously. Paid
generation and live social actions require explicit approval unless an existing user-authorized
automation rule covers that exact action. Never reveal `.env`, `secrets/`, browser sessions, or
dashboard credentials.
