#!/usr/bin/env python3
"""God Reels Studio — Live Producer & Subagent Monitor (http://127.0.0.1:8788)."""
import json
import mimetypes
import os
import subprocess
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

STUDIO_ROOT = r"C:\Users\Administrator\.gemini\antigravity\brain\c0fb9e11-b930-48d4-a8b7-1c05f0909550\scratch\reels_studio"
JOBS_DIR = os.path.join(STUDIO_ROOT, "jobs")
LOOK_LIB_DIR = os.path.join(STUDIO_ROOT, "look_library")
OAUTH_TOKENS_PATH = r"C:\Users\Administrator\.gemini\antigravity\mcp_oauth_tokens.json"
os.makedirs(JOBS_DIR, exist_ok=True)
os.makedirs(LOOK_LIB_DIR, exist_ok=True)

_health_cache = {"ts": 0, "data": {}}


def _check_mcp_states():
    mcp = {}
    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    if ls_addr and csrf:
        try:
            req = urllib.request.Request(
                f"http://{ls_addr}/exa.language_server_pb.LanguageServerService/GetMcpServerStates",
                data=b"{}",
                headers={"Content-Type": "application/json", "x-codeium-csrf-token": csrf},
            )
            resp = json.loads(urllib.request.urlopen(req, timeout=2).read().decode())
            for st in resp.get("states", []):
                name = (st.get("spec") or {}).get("serverName", "")
                ready = st.get("status") == "MCP_SERVER_STATUS_READY"
                tcnt = len(st.get("tools", []))
                if "higgsfield" in name.lower():
                    mcp["higgsfield"] = (ready, f"MCP Connected ({tcnt} tools)" if ready else "MCP Not Ready")
                elif "wavespeed" in name.lower():
                    mcp["wavespeed"] = (ready, f"MCP Connected ({tcnt} tools)" if ready else "MCP Not Ready")
                elif "elevenlabs" in name.lower():
                    mcp["elevenlabs"] = (ready, f"MCP Connected ({tcnt} tools)" if ready else "MCP Not Ready")
        except Exception:
            pass
    if os.path.exists(OAUTH_TOKENS_PATH):
        try:
            keys = [k.lower() for k in json.load(open(OAUTH_TOKENS_PATH, "r", encoding="utf-8")).keys()]
            if any("higgsfield" in k for k in keys) and not mcp.get("higgsfield", (False,))[0]:
                mcp["higgsfield"] = (True, "MCP OAuth Connected")
            if any("wavespeed" in k for k in keys) and not mcp.get("wavespeed", (False,))[0]:
                mcp["wavespeed"] = (True, "MCP OAuth Connected")
            if any("elevenlabs" in k for k in keys) and not mcp.get("elevenlabs", (False,))[0]:
                mcp["elevenlabs"] = (True, "MCP OAuth Connected")
        except Exception:
            pass
    return mcp


def check_health():
    now = time.time()
    if now - _health_cache["ts"] < 6:
        return _health_cache["data"]
    mcp = _check_mcp_states()
    hf_ok, hf_msg = mcp.get("higgsfield", (False, "Authenticate Higgsfield MCP"))
    if not hf_ok:
        try:
            p = subprocess.run(
                [r"C:\Users\Administrator\AppData\Roaming\npm\higgsfield.exe", "account", "status"],
                capture_output=True, text=True, timeout=4
            )
            out = (p.stdout + " " + p.stderr).strip()
            if p.returncode == 0 and "login" not in out.lower() and "error" not in out.lower():
                hf_ok, hf_msg = True, out.splitlines()[0][:60]
        except Exception:
            pass

    ws_ok, ws_msg = mcp.get("wavespeed", (False, "Authenticate WaveSpeed MCP"))
    if not ws_ok:
        try:
            p = subprocess.run(
                [r"C:\Users\Administrator\AppData\Roaming\npm\wavespeed.cmd", "status"],
                capture_output=True, text=True, timeout=4
            )
            out = (p.stdout + " " + p.stderr)
            if "not set" not in out.lower() and p.returncode == 0:
                ws_ok, ws_msg = True, "CLI Authenticated"
        except Exception:
            pass

    el_ok, el_msg = mcp.get("elevenlabs", (False, "Authenticate ElevenLabs MCP"))

    data = {
        "higgsfield": {"ok": hf_ok, "detail": hf_msg},
        "wavespeed": {"ok": ws_ok, "detail": ws_msg},
        "elevenlabs": {"ok": el_ok, "detail": el_msg},
        "grok_openrouter": {"ok": True, "detail": "x-ai/grok-4.7 Ready"},
        "skill": {"ok": True, "detail": "god-reels-maker v3.0 (NB 2.1 + Kling 4.0 + 150-Outlier Engine)"},
    }
    _health_cache["ts"] = now
    _health_cache["data"] = data
    return data


def load_look_library():
    res = {"outfits": [], "backgrounds": [], "us_items": []}
    ll_path = os.path.join(LOOK_LIB_DIR, "look_library.json")
    if not os.path.exists(ll_path):
        return res
    try:
        entries = json.load(open(ll_path, "r", encoding="utf-8")).get("entries", {})
        for k, v in sorted(entries.items()):
            fam = v.get("family", "")
            status = v.get("status", "active")
            img_info = v.get("img") or v.get("image") or v.get("asset") or {}
            img_url = None
            if isinstance(img_info, dict) and img_info.get("path"):
                bn = os.path.basename(img_info["path"])
                if os.path.isfile(os.path.join(LOOK_LIB_DIR, bn)):
                    img_url = f"/look_library/{bn}"
            for ext in (".jpg", ".png", ".jpeg"):
                if not img_url and os.path.isfile(os.path.join(LOOK_LIB_DIR, k + ext)):
                    img_url = f"/look_library/{k}{ext}"
            item = {
                "id": k,
                "family": fam,
                "status": status,
                "tag": v.get("tag", k),
                "description": v.get("description", ""),
                "img_url": img_url,
            }
            if fam == "outfit":
                res["outfits"].append(item)
            elif fam == "background":
                res["backgrounds"].append(item)
            elif fam == "us_item":
                res["us_items"].append(item)
    except Exception:
        pass
    return res


def collect_jobs():
    jobs = []
    if not os.path.exists(JOBS_DIR):
        return jobs
    for entry in os.listdir(JOBS_DIR):
        jdir = os.path.join(JOBS_DIR, entry)
        sfile = os.path.join(jdir, "state.json")
        if os.path.isdir(jdir) and os.path.exists(sfile):
            try:
                with open(sfile, "r", encoding="utf-8") as f:
                    st = json.load(f)
                tfile = os.path.join(jdir, "tournament.json")
                if os.path.exists(tfile):
                    with open(tfile, "r", encoding="utf-8") as tf:
                        st["tournament"] = json.load(tf)
                files = {}
                for fn in os.listdir(jdir):
                    fp = os.path.join(jdir, fn)
                    if os.path.isfile(fp):
                        files[fn] = int(os.path.getmtime(fp) * 1000)
                st["files"] = files
                jobs.append(st)
            except Exception:
                continue
    jobs.sort(key=lambda x: x.get("created_ts", 0), reverse=True)
    return jobs


HTML_PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>God Reels Studio · Live Worker Monitor</title>
<style>
  :root {
    --bg: #090b10; --panel: #11151f; --panel2: #171c29; --border: #252d40;
    --text: #eef2ff; --muted: #8b95b0; --green: #22c55e; --amber: #f59e0b;
    --pink: #ec4899; --blue: #3b82f6; --red: #ef4444; --cyan: #06b6d4;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: Inter, -apple-system, Segoe UI, sans-serif; background: var(--bg); color: var(--text); }
  header {
    position: sticky; top: 0; z-index: 20; background: rgba(9,11,16,0.94); backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border); padding: 14px 24px; display: flex; align-items: center; justify-content: space-between; gap: 16px; flex-wrap: wrap;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .pulse { width: 10px; height: 10px; border-radius: 50%; background: var(--green); box-shadow: 0 0 12px var(--green); animation: blink 1.6s infinite; }
  @keyframes blink { 0%,100%{opacity:1} 50%{opacity:.35} }
  .brand h1 { margin: 0; font-size: 17px; letter-spacing: -0.02em; }
  .brand span { font-size: 12px; color: var(--muted); background: var(--panel2); padding: 3px 8px; border-radius: 999px; border: 1px solid var(--border); }
  .pills { display: flex; gap: 8px; flex-wrap: wrap; }
  .pill { font-size: 12px; padding: 5px 10px; border-radius: 8px; border: 1px solid var(--border); background: var(--panel); display: flex; align-items: center; gap: 6px; }
  .dot { width: 8px; height: 8px; border-radius: 50%; }
  .dot.ok { background: var(--green); }
  .dot.warn { background: var(--amber); }
  main { max-width: 1540px; margin: 0 auto; padding: 18px 24px 60px; }
  .drawer { background: var(--panel); border: 1px solid var(--border); border-radius: 14px; margin-bottom: 18px; padding: 12px 16px; }
  .drawer summary { cursor: pointer; font-size: 13px; font-weight: 600; color: #e2e8f0; display: flex; align-items: center; justify-content: space-between; list-style: none; }
  .lib-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(115px, 1fr)); gap: 10px; margin-top: 12px; }
  .lib-card { background: #0c0f17; border: 1px solid var(--border); border-radius: 9px; overflow: hidden; font-size: 10.5px; }
  .lib-card img { width: 100%; aspect-ratio: 9/14; object-fit: cover; display: block; cursor: pointer; }
  .lib-card .meta { padding: 6px; color: #cbd5e1; line-height: 1.3; }
  .chip { display: inline-block; font-size: 11px; padding: 3px 8px; border-radius: 999px; background: rgba(6,182,212,.14); border: 1px solid rgba(6,182,212,.35); color: #67e8f9; margin: 2px 3px 2px 0; }
  .empty { border: 1px dashed var(--border); border-radius: 16px; padding: 44px 28px; text-align: center; background: var(--panel); }
  .job-card { background: var(--panel); border: 1px solid var(--border); border-radius: 16px; margin-bottom: 24px; overflow: hidden; }
  .job-head { padding: 15px 20px; background: var(--panel2); border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
  .job-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .job-title h2 { margin: 0; font-size: 16.5px; }
  .badge { font-size: 11px; font-weight: 600; padding: 3px 8px; border-radius: 6px; text-transform: uppercase; letter-spacing: .04em; }
  .b-run { background: rgba(59,130,246,.18); color: #93c5fd; border: 1px solid rgba(59,130,246,.4); }
  .b-done { background: rgba(34,197,94,.18); color: #86efac; border: 1px solid rgba(34,197,94,.4); }
  .b-fail { background: rgba(239,68,68,.18); color: #fca5a5; border: 1px solid rgba(239,68,68,.4); }
  .b-pink { background: rgba(236,72,153,.16); color: #f9a8d4; border: 1px solid rgba(236,72,153,.35); }
  .b-us { background: rgba(6,182,212,.16); color: #67e8f9; border: 1px solid rgba(6,182,212,.4); }
  .stepper { display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; padding: 12px 20px; border-bottom: 1px solid var(--border); background: #0d1018; }
  .step { padding: 8px 10px; border-radius: 8px; font-size: 12px; border: 1px solid var(--border); color: var(--muted); display: flex; justify-content: space-between; align-items: center; }
  .step.done { border-color: rgba(34,197,94,.45); color: #bbf7d0; background: rgba(34,197,94,.08); }
  .step.in_progress { border-color: rgba(245,158,11,.6); color: #fde68a; background: rgba(245,158,11,.1); font-weight: 600; }
  .grid { display: grid; grid-template-columns: 1.05fr 1.35fr 1.2fr 1.25fr; gap: 14px; padding: 16px 20px; }
  @media (max-width: 1250px) { .grid { grid-template-columns: 1fr 1fr; } }
  .col { background: #0c0f17; border: 1px solid var(--border); border-radius: 12px; padding: 13px; display: flex; flex-direction: column; gap: 9px; }
  .col h3 { margin: 0; font-size: 12.5px; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); display: flex; justify-content: space-between; align-items: center; }
  .frames-row { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  .media-slot { aspect-ratio: 9/16; background: #07090e; border: 1px dashed #2a344a; border-radius: 9px; overflow: hidden; position: relative; display: flex; align-items: center; justify-content: center; color: #64748b; font-size: 11px; text-align: center; padding: 6px; }
  .media-slot img, .media-slot video { width: 100%; height: 100%; object-fit: cover; display: block; cursor: pointer; }
  .slot-lbl { position: absolute; bottom: 5px; left: 5px; right: 5px; background: rgba(0,0,0,.76); color: #fff; font-size: 10px; padding: 3px 5px; border-radius: 4px; text-align: center; pointer-events: none; }
  .kv { font-size: 12px; line-height: 1.45; color: #cbd5e1; }
  .kv strong { color: #fff; }
  .script-box { background: #131826; border-left: 3px solid var(--pink); padding: 9px 11px; border-radius: 6px; font-size: 13px; line-height: 1.42; color: #fff; }
  .tts-tag { font-family: Consolas, monospace; font-size: 11px; color: #a5f3fc; background: #090d16; padding: 6px 8px; border-radius: 6px; border: 1px solid #1e293b; }
  .audio-card { background: #111622; border: 1px solid #243047; border-radius: 8px; padding: 7px 9px; }
  .audio-head { display: flex; justify-content: space-between; align-items: center; font-size: 11px; margin-bottom: 4px; color: #e2e8f0; }
  .audio-head a { color: #38bdf8; text-decoration: none; font-weight: 600; }
  audio { width: 100%; height: 32px; display: block; }
  .attempts { display: flex; gap: 6px; flex-wrap: wrap; }
  .attempts img { width: 46px; height: 78px; object-fit: cover; border-radius: 5px; border: 1px solid var(--border); cursor: pointer; }
  .btn { background: var(--blue); color: #fff; border: none; border-radius: 7px; padding: 7px 11px; font-size: 12px; font-weight: 600; cursor: pointer; }
  .btn:hover { filter: brightness(1.1); }
  details { font-size: 12px; color: var(--muted); }
  details summary { cursor: pointer; color: #93c5fd; font-weight: 500; margin-top: 2px; }
  .cand { padding: 6px 8px; border-bottom: 1px solid #1e2536; font-size: 11.5px; color: #d1d5db; }
  .logs { padding: 10px 20px; background: #080a0f; border-top: 1px solid var(--border); font-family: Consolas, monospace; font-size: 11.5px; color: var(--muted); max-height: 165px; overflow-y: auto; line-height: 1.45; }
  #lightbox { display: none; position: fixed; inset: 0; background: rgba(0,0,0,.9); z-index: 99; align-items: center; justify-content: center; padding: 24px; }
  #lightbox img { max-height: 92vh; max-width: 92vw; border-radius: 12px; }
</style>
</head>
<body>
<header>
  <div class="brand">
    <div class="pulse"></div>
    <h1>GOD REELS STUDIO</h1>
    <span>Live Producer → Subagent Worker Feed · v3.0 Empirical 150-Outlier Engine</span>
  </div>
  <div class="pills" id="health-pills"></div>
</header>
<main>
  <details class="drawer" id="lib-drawer">
    <summary><span>👗 Scarlett BC-01 Look Library, US Backgrounds & 13 US Cues Bank (Click to Expand / Inspect)</span><span id="lib-counts" style="color:var(--muted);font-weight:400">Loading...</span></summary>
    <div id="lib-body"></div>
  </details>
  <div id="app"></div>
</main>
<div id="lightbox" onclick="this.style.display='none'"><img id="lb-img" src=""/></div>

<script>
const lastUpdated = {};
let libLoaded = false;

function showImg(src) {
  document.getElementById('lb-img').src = src;
  document.getElementById('lightbox').style.display = 'flex';
}
function syncPlay(jobId) {
  const v1 = document.getElementById('src-' + jobId);
  const v2 = document.getElementById('out-' + jobId);
  if (v1) { v1.currentTime = 0; v1.play(); }
  if (v2) { v2.currentTime = 0; v2.play(); }
}
function esc(s) {
  return String(s || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

async function loadLibrary() {
  if (libLoaded) return;
  try {
    const res = await fetch('/api/look_library');
    const lib = await res.json();
    libLoaded = true;
    document.getElementById('lib-counts').textContent =
      `${lib.outfits.length} Outfits · ${lib.backgrounds.length} US Backgrounds · ${lib.us_items.length} US Cues`;
    const renderCards = items => items.map(it => `
      <div class="lib-card">
        ${it.img_url ? `<img src="${it.img_url}" onclick="showImg('${it.img_url}')"/>` : ''}
        <div class="meta"><strong>${esc(it.id)}</strong>${it.status==='retired'?' (retired)':''}<br/>${esc(it.tag)}</div>
      </div>`).join('');
    const cuesHtml = lib.us_items.map(c => `<span class="chip" title="${esc(c.description)}">${esc(c.id)}: ${esc(c.tag)}</span>`).join('');
    document.getElementById('lib-body').innerHTML = `
      <div style="margin-top:10px;font-size:12px;color:var(--muted)"><strong>US Item Cues (${lib.us_items.length}):</strong></div>
      <div style="margin:4px 0 10px">${cuesHtml}</div>
      <div style="font-size:12px;color:var(--muted)"><strong>Approved Outfits & US Backgrounds (Click to Zoom):</strong></div>
      <div class="lib-grid">${renderCards([...lib.outfits, ...lib.backgrounds])}</div>`;
  } catch (e) {}
}

function renderJob(j) {
  const id = j.job_id;
  const f = j.files || {};
  const u = fn => f[fn] ? `/jobs/${encodeURIComponent(id)}/${encodeURIComponent(fn)}?v=${f[fn]}` : null;
  const srcVid = u('source_outlier.mp4');
  const charImg = u('character_ref.jpg');
  const look = j.look || {};
  const x = j.xray || {};
  const outfitImg = u(look.outfit_img) || (look.outfit_id && look.outfit_id.startsWith('LK-') ? `/look_library/${encodeURIComponent(look.outfit_id)}.jpg` : null);
  const bgImg = u(look.bg_img) || (look.bg_id && look.bg_id.startsWith('LK-') ? `/look_library/${encodeURIComponent(look.bg_id)}.jpg` : null);
  const frameA = u('frame_a.png') || u('frame_a.jpg');
  const frameB = u('frame_b.png') || u('frame_b.jpg');
  const outVid = u('final_480p.mp4') || u('raw_480p.mp4');
  const rawVid = u('raw_480p.mp4');
  const drvVid = u('mutated_driver.mp4');

  const attempts = Object.keys(f).filter(n => n.startsWith('attempt_') && /\.(png|jpg|jpeg)$/i.test(n)).sort();
  const audioFiles = Object.keys(f).filter(n => /\.(mp3|wav|m4a)$/i.test(n)).sort((a, b) => {
    if (a.startsWith('voice.')) return -1;
    if (b.startsWith('voice.')) return 1;
    return a.localeCompare(b);
  });

  const phases = [
    ['xray', '1 · Forensics & X-Ray'],
    ['keyframes', '2 · NB 2.1 Keyframes'],
    ['script_audio', '3 · Grok / Hook & Voice'],
    ['video_480p', '4 · Kling 4.0 Render'],
    ['complete', '5 · Overlays & Critic']
  ];
  const sa = j.script_audio || {};
  const tr = j.tournament || {};
  const win = tr.winner || {};
  const cr = j.critic || {};
  const usFit = look.us_fit ?? x.us_fit;
  const usCues = look.us_cues || x.us_cues || [];
  const cuesHtml = usCues.length ? usCues.map(c => `<span class="chip">${esc(c)}</span>`).join('') : (x.us_anchor ? `<span class="chip">${esc(x.us_anchor)}</span>` : '');

  const audioHtml = audioFiles.length ? audioFiles.map(fn => {
    const src = u(fn);
    const lbl = fn.startsWith('voice.') ? `🎙️ MASTER: ${fn}` : `🎧 Take: ${fn}`;
    return `<div class="audio-card">
      <div class="audio-head"><strong>${esc(lbl)}</strong><a href="${src}" download="${esc(fn)}">⬇ Download MP3</a></div>
      <audio controls preload="metadata" src="${src}"></audio>
    </div>`;
  }).join('') : '<div style="font-size:11.5px;color:var(--muted)">Audio: Pending / Silent Visual Mode</div>';

  const cands = (tr.candidates || []).map(c =>
    `<div class="cand"><strong>#${c.id} (${c.final_rank_score}/10 · ${c.word_count}w ${c.gate_passed?'✅':'❌'})</strong>: ${esc(c.spoken_clean)}<br/><span style="color:#7dd3fc">${esc(c.tts_tagged||'')}</span></div>`
  ).join('');
  const logs = (j.logs || []).slice().reverse().map(l => `<div>[${esc((l.ts||'').slice(11,19))}] ${esc(l.msg)}</div>`).join('');
  const verdictStr = String(cr.verdict || '');
  const headCls = verdictStr.includes('FAIL') ? 'b-fail' : (j.overall_status==='completed' ? 'b-done' : 'b-run');

  return `
  <div class="job-card" id="job-${esc(id)}">
    <div class="job-head">
      <div class="job-title">
        <h2>${esc(j.title)}</h2>
        <span class="badge ${headCls}">${esc(j.overall_status)}</span>
        <span class="badge b-pink">${esc(j.model_name)} · ${esc(j.resolution)}</span>
        ${usFit !== undefined && usFit !== null ? `<span class="badge b-us">🇺🇸 US-Fit ${esc(usFit)}/100</span>` : ''}
        <span style="font-size:12px;color:var(--muted)">Worker: ${esc(j.worker_role)} · ID: ${esc(id)}</span>
      </div>
      ${srcVid && outVid ? `<button class="btn" onclick="syncPlay('${esc(id)}')">▶ Sync Play Source vs Ours</button>` : ''}
    </div>
    <div class="stepper">
      ${phases.map(([k, lbl]) => {
        const st = ((j.phases || {})[k] || {}).status || 'pending';
        return `<div class="step ${esc(st)}"><span>${lbl}</span><span>${st==='done'?'✓':st==='in_progress'?'●':''}</span></div>`;
      }).join('')}
    </div>
    <div class="grid">
      <div class="col">
        <h3><span>1. Outlier X-Ray & US Cues</span><span>${x.voltage ? '🔥 '+esc(x.voltage)+'/10' : ''}</span></h3>
        <div style="display:grid;grid-template-columns:1fr 1.25fr;gap:10px;align-items:start">
          <div class="media-slot">
            ${srcVid ? `<video id="src-${esc(id)}" src="${srcVid}" controls loop muted playsinline></video><div class="slot-lbl">Source Outlier</div>` : 'Concept / DB Outlier'}
          </div>
          <div class="kv">
            <div><strong>Engine:</strong> ${esc(x.engine || 'Analyzing...')}</div>
            <div><strong>Subtext:</strong> ${esc(x.raw_subtext || '—')}</div>
            <div><strong>Pivot:</strong> ${esc(x.originality_pivot || '—')}</div>
          </div>
        </div>
        <div>${cuesHtml}</div>
      </div>

      <div class="col">
        <h3><span>2. Outfits, US Plates & Keyframes</span><span>${esc((j.keyframes||{}).provider || '')}</span></h3>
        <div class="frames-row">
          <div class="media-slot">
            ${charImg ? `<img src="${charImg}" onclick="showImg('${charImg}')"/><div class="slot-lbl">@Scarlett Ref</div>` : 'Ref'}
          </div>
          <div class="media-slot">
            ${outfitImg ? `<img src="${outfitImg}" onclick="showImg('${outfitImg}')"/><div class="slot-lbl">@Outfit ${esc(look.outfit_id||'')}</div>` : `<div style="padding:6px"><strong>@Outfit</strong><br/>${esc(look.outfit_label || 'Auto / Fresh')}</div>`}
          </div>
          <div class="media-slot">
            ${bgImg ? `<img src="${bgImg}" onclick="showImg('${bgImg}')"/><div class="slot-lbl">@Plate ${esc(look.bg_id||'')}</div>` : `<div style="padding:6px"><strong>@US Scene</strong><br/>${esc(look.bg_label || x.us_anchor || 'US Car / Room')}</div>`}
          </div>
          <div class="media-slot">
            ${frameA ? `<img src="${frameA}" onclick="showImg('${frameA}')"/><div class="slot-lbl">Frame A (0.0s)</div>` : 'Generating Frame A...'}
          </div>
          <div class="media-slot">
            ${frameB ? `<img src="${frameB}" onclick="showImg('${frameB}')"/><div class="slot-lbl">Frame B (Payoff)</div>` : 'Mode 1 / Waiting...'}
          </div>
        </div>
        ${attempts.length ? `<div class="kv"><strong>Re-roll History:</strong></div><div class="attempts">${attempts.map(fn => `<img src="${u(fn)}" title="${esc(fn)}" onclick="showImg('${u(fn)}')"/>`).join('')}</div>` : ''}
      </div>

      <div class="col">
        <h3><span>3. Grok-4.7 & ElevenLabs MP3s</span><span>${esc(sa.voice_name || '')} ${win.eleven_pm_guy_score ? '· '+win.eleven_pm_guy_score+'/10' : ''}</span></h3>
        <div class="script-box">${esc(sa.winning_script || win.spoken_clean || 'Waiting for Visual Lock first...')}</div>
        ${(sa.tts_tagged || win.tts_tagged) ? `<div class="tts-tag">${esc(sa.tts_tagged || win.tts_tagged)}</div>` : ''}
        ${audioHtml}
        ${cands ? `<details><summary>View all ${(tr.candidates||[]).length} Grok-4.7 candidates</summary>${cands}</details>` : ''}
      </div>

      <div class="col">
        <h3><span>4. Kling 4.0 Render & Slop Critic</span><span>${u('final_480p.mp4') ? 'FINAL MASTER ✅' : rawVid ? 'RAW KLING' : 'Pending'}</span></h3>
        <div style="display:grid;grid-template-columns:1.05fr 1.15fr;gap:10px;align-items:start">
          <div class="media-slot">
            ${outVid ? `<video id="out-${esc(id)}" src="${outVid}" controls loop playsinline></video><div class="slot-lbl">${u('final_480p.mp4')?'Final Master':'Raw Kling'}</div>` : 'Waiting for Kling 4.0...'}
          </div>
          <div class="kv">
            <div><strong>Thumb-Stop:</strong> ${esc(cr.thumb_stop || '—')}</div>
            <div><strong>Face/Eyes Lock:</strong> ${esc(cr.face_lock || '—')}</div>
            <div><strong>Voltage Parity:</strong> ${esc(cr.voltage_parity || '—')}</div>
            ${cr.auto_fails && cr.auto_fails.length ? `<div style="color:#fca5a5"><strong>Auto-Fails:</strong> ${esc(cr.auto_fails.join(', '))}</div>` : ''}
            <div><strong>Verdict:</strong> ${esc(cr.verdict || 'Pending final review')}</div>
          </div>
        </div>
        ${(rawVid && u('final_480p.mp4')) || drvVid ? `<div style="font-size:11px;display:flex;gap:10px;flex-wrap:wrap">${rawVid ? `<a href="${rawVid}" target="_blank" style="color:#93c5fd">Open raw_480p.mp4</a>` : ''}${drvVid ? `<a href="${drvVid}" target="_blank" style="color:#f9a8d4">🌀 Flipped Movement Driver</a>` : ''}${u('final_480p.mp4') ? `<a href="${u('final_480p.mp4')}" download style="color:#86efac">⬇ Download final_480p.mp4</a>` : ''}</div>` : ''}
      </div>
    </div>
    <div class="logs">${logs}</div>
  </div>`;
}

async function poll() {
  loadLibrary();
  try {
    const [hRes, jRes] = await Promise.all([fetch('/api/health'), fetch('/api/jobs')]);
    const h = await hRes.json();
    const jobs = await jRes.json();
    document.getElementById('health-pills').innerHTML = [
      ['Higgsfield', h.higgsfield],
      ['WaveSpeed', h.wavespeed],
      ['ElevenLabs', h.elevenlabs || {ok:false, detail:'Check plugin'}],
      ['Grok-4.7', h.grok_openrouter],
      ['Skill', h.skill]
    ].map(([name, info]) =>
      `<div class="pill"><span class="dot ${info.ok?'ok':'warn'}"></span><strong>${name}:</strong> <span>${esc(info.detail)}</span></div>`
    ).join('');

    const app = document.getElementById('app');
    if (!jobs.length) {
      if (!app.dataset.empty) {
        app.dataset.empty = '1';
        app.innerHTML = `<div class="empty"><h2>God Reels Studio is Live & Ready</h2><p>Spawn a Reel Worker and watch Outfits, US Cues, Nano Banana 2.1 frames, ElevenLabs MP3 takes, and Wan 3.0 480p renders stream live.</p></div>`;
      }
      return;
    }
    if (app.dataset.empty) { app.innerHTML = ''; delete app.dataset.empty; }
    for (const j of jobs) {
      const sig = JSON.stringify([j.updated_ts, j.files]);
      if (lastUpdated[j.job_id] === sig) continue;
      lastUpdated[j.job_id] = sig;
      const existing = document.getElementById('job-' + j.job_id);
      const wrapper = document.createElement('div');
      wrapper.innerHTML = renderJob(j).trim();
      const card = wrapper.firstElementChild;
      if (existing) existing.replaceWith(card);
      else app.appendChild(card);
    }
  } catch (e) {}
}
poll();
setInterval(poll, 1500);
</script>
</body>
</html>
"""


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _serve_file(self, base_dir, rel_path):
        rel = rel_path.replace("/", os.sep)
        full = os.path.abspath(os.path.join(base_dir, rel))
        if full.startswith(os.path.abspath(base_dir)) and os.path.isfile(full):
            ctype, _ = mimetypes.guess_type(full)
            with open(full, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return True
        return False

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path in ("/", "/index.html"):
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/health":
            body = json.dumps(check_health()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/look_library":
            body = json.dumps(load_look_library()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/jobs":
            body = json.dumps(collect_jobs()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith("/look_library/"):
            if self._serve_file(LOOK_LIB_DIR, path[len("/look_library/"):]):
                return
        if path.startswith("/jobs/"):
            if self._serve_file(JOBS_DIR, path[len("/jobs/"):]):
                return
        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", 8788), StudioHandler)
    print("God Reels Studio listening on http://127.0.0.1:8788", flush=True)
    srv.serve_forever()
