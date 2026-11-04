/* Storage (owner 2026-10-20): videos are kept only while analysis needs them; after that the dashboard shows the Instagram
   embed. A daily scan lists what can go; nothing is deleted until the owner presses Delete for that list. Data: /api/media-cleanup. */
(() => {
  'use strict';
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const gb = b => (b / 1073741824).toFixed(b >= 10737418240 ? 0 : 1) + ' GB';
  const KIND = {competitor: 'Competitor Reels (frames saved)', collected: 'Collected copies of competitor Reels', ours: 'Our posted Reels (read done)'};
  let R = null, sure = false;
  async function api(body) {
    const r = await fetch('/api/media-cleanup', body ? {method: 'POST', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {credentials: 'same-origin'});
    const d = await r.json().catch(() => ({}));
    if (!r.ok || d.error) throw new Error(d.error || 'HTTP ' + r.status);
    return d;
  }
  function draw(host, msg) {
    if (!R) { host.innerHTML = '<p class="stg-note">Loading…</p>'; return; }
    const kinds = Object.entries(R.kinds || {});
    host.innerHTML = `
      <p class="stg-note">Videos stay only while analysis needs them. After ${R.keep_days || 14} days (competitors: once their frames are saved; ours: once the 48 h read is done) the file can go and the dashboard plays the Instagram post instead. Nothing is deleted until you press Delete.</p>
      <div class="stg-tiles">${kinds.map(([k, v]) => `<div class="stg-tile"><span>${esc(KIND[k] || k)}</span><b>${v.count}</b><small>${gb(v.bytes)}</small></div>`).join('') || '<div class="stg-tile"><span>Nothing to clean</span><b>0</b></div>'}
        ${R.unknown_kept ? `<div class="stg-tile muted"><span>Kept: not a known Instagram post</span><b>${R.unknown_kept}</b><small>no embed to fall back on</small></div>` : ''}</div>
      <details class="stg-list"><summary>See the files (${R.total.count}${R.total.count > (R.files || []).length ? ', first ' + (R.files || []).length : ''})</summary>
        <ul>${(R.files || []).map(f => `<li><span><b>${esc(f.path.split('/').pop())}</b><small>${esc(f.why)} · ${f.age_days} days · ${(f.bytes / 1048576).toFixed(1)} MB</small></span>
          ${f.embed ? `<a href="${esc(f.embed)}" target="_blank" rel="noopener">Post</a>` : ''}<button type="button" class="stg-btn" data-keep="${esc(f.path)}">Keep</button></li>`).join('')}</ul></details>
      <div class="stg-acts">
        <button type="button" class="stg-btn danger" data-apply ${R.total.count ? '' : 'disabled'}>${sure ? `Click again to delete ${R.total.count} files (${gb(R.total.bytes)})` : `Delete ${R.total.count} files · free ${gb(R.total.bytes)}`}</button>
        <button type="button" class="stg-btn" data-refresh>Refresh the list</button>
        <small>List from ${esc(new Date(R.at).toLocaleString('en-US', {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'}))}${R.kept ? ` · ${R.kept} kept by you` : ''}</small>
      </div><p class="stg-msg" role="status">${esc(msg || '')}</p>`;
    host.querySelector('[data-refresh]').onclick = async () => { sure = false; draw(host, 'Scanning…'); try { R = await api({action: 'preview'}); draw(host); } catch (e) { draw(host, e.message); } };
    host.querySelector('[data-apply]').onclick = async () => {
      if (!sure) { sure = true; draw(host); return; }
      sure = false; draw(host, 'Deleting…');
      try { const d = await api({action: 'apply', report_id: R.report_id}); R = await api(); draw(host, `Deleted ${d.deleted} files, freed ${gb(d.freed_bytes)}.${d.skipped ? ' ' + d.skipped + ' no longer qualified and were left.' : ''}`); }
      catch (e) { draw(host, e.message); }
    };
    host.querySelectorAll('[data-keep]').forEach(b => b.onclick = async () => {
      b.disabled = true;
      try { await api({action: 'keep', path: b.dataset.keep, keep: true}); R = await api({action: 'preview'}); draw(host, 'Kept: it will never be deleted.'); }
      catch (e) { b.disabled = false; draw(host, e.message); }
    });
  }
  function mount() {
    const sec = document.getElementById('s-create'); if (!sec || sec.querySelector('#hf-storage')) return !!sec;
    const d = document.createElement('details'); d.className = 'rls-fold'; d.id = 'hf-storage';
    d.innerHTML = '<summary><b>Storage</b><small>Delete analysed videos and show the Instagram post instead</small></summary><div class="stg-body"></div>';
    sec.append(d);
    d.addEventListener('toggle', async () => { if (!d.open) return; const host = d.querySelector('.stg-body'); if (!R) { draw(host); try { R = await api(); } catch (e) { host.innerHTML = `<p class="stg-note">${esc(e.message)}</p>`; return; } } draw(host); });
    return true;
  }
  let n = 0; (function wait() { if (!mount() && n++ < 40) setTimeout(wait, 300); })();
})();
