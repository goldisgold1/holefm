/* v224 readable test names (task_v224, Vincent 2026-10-28 22:04 ICT "Idk u decide lets close all the loops"): every Test ID
   in the dashboard's text shows as "account · idea · date" plus a plain status, e.g. "IG8 · C5 Direct Everyday Address
   (Qualification) · Oct 20 — Parked". The Test ID (camp_00XX) stays the internal id: it is the tooltip (title) and
   data-test-id of the name. Names come from /api/test-labels (core/reel_factory.py). Text only (not inputs, options,
   code/script); v220 put a grey label after the ID instead. */
(() => {
  'use strict';
  const ID = /\bcamp_\d{4,8}\b/g;
  const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'INPUT', 'SELECT', 'OPTION', 'CODE', 'PRE', 'TITLE']);
  let labels = {}, status = {}, busy = false;

  function nameEl(id) {
    const s = document.createElement('span');
    s.className = 'hf-tl-name';
    s.dataset.testId = id;
    s.title = 'Test: ' + labels[id];   /* v234: no Test IDs in visible text, titles or aria labels */
    s.textContent = labels[id];
    if (status[id]) {
      const t = document.createElement('span');
      t.className = 'hf-tl-status';
      t.textContent = ' — ' + status[id];
      t.style.cssText = 'color:#8a8f98;font-weight:400;font-size:.92em;white-space:nowrap';
      s.appendChild(t);
    }
    return s;
  }

  function decorate(node) {
    const txt = node && node.nodeValue;
    if (!txt) return;
    ID.lastIndex = 0;
    if (!ID.test(txt)) { ID.lastIndex = 0; return; }
    ID.lastIndex = 0;
    const p = node.parentElement;
    if (!p || SKIP.has(p.tagName) || p.closest('.hf-tl-name,[contenteditable="true"]')) return;
    const frag = document.createDocumentFragment();
    let last = 0, hit = false, m;
    while ((m = ID.exec(txt))) {
      const id = m[0];
      if (!labels[id] || labels[id] === id) continue;
      frag.appendChild(document.createTextNode(txt.slice(last, m.index)));
      frag.appendChild(nameEl(id));
      last = m.index + id.length;
      hit = true;
    }
    ID.lastIndex = 0;
    if (!hit) return;
    frag.appendChild(document.createTextNode(txt.slice(last)));
    p.replaceChild(frag, node);
  }

  function scan(root) {
    if (busy || !root) return;
    busy = true;
    try {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      const hits = [];
      while (w.nextNode()) { if (w.currentNode.nodeValue && w.currentNode.nodeValue.indexOf('camp_') >= 0) hits.push(w.currentNode); }
      hits.slice(0, 2000).forEach(decorate);
    } finally { busy = false; }
  }

  function refresh() {   // status changes: update names already on the page
    document.querySelectorAll('.hf-tl-name').forEach(el => {
      const id = el.dataset.testId;
      if (labels[id]) el.replaceWith(nameEl(id));
    });
  }

  let timer = null;
  const later = () => { clearTimeout(timer); timer = setTimeout(() => scan(document.body), 400); };

  function load() {
    fetch('/api/test-labels', {credentials: 'same-origin'}).then(r => r.ok ? r.json() : null).then(j => {
      if (j && j.labels) {
        labels = j.labels; status = j.status || {};
        window.hfTestLabels = labels; window.hfTestStatus = status;
        refresh(); scan(document.body);
      }
    }).catch(() => {});
  }
  document.addEventListener('DOMContentLoaded', () => {
    load();
    new MutationObserver(later).observe(document.body, {childList: true, subtree: true});
    setInterval(load, 5 * 60 * 1000);
  });
  window.hfTestLabel = id => labels[id] || id;
  window.hfTestName = id => (labels[id] || id) + (status[id] ? ' — ' + status[id] : '');
})();
