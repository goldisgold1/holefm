/* Embed fallback (owner 2026-10-20: "switch to embedding Reels instead of saving"): when a Reel's video file is gone
   (deleted after analysis), play the Instagram post instead. The post code comes from the file name (Instagram codes are
   11 characters) or from a data-post-url on the video. */
(() => {
  'use strict';
  const CODE = /\/([A-Za-z0-9_-]{11})(?:_[^/]*)?\.(?:mp4|mov|m4v|webm)(?:[?#].*)?$/;
  function embedFor(v) {
    const url = v.dataset.postUrl || v.closest('[data-post-url]')?.dataset.postUrl;
    if (url) { const m = url.match(/instagram\.com\/(?:reel|p)\/([A-Za-z0-9_-]+)/); if (m) return m[1]; }
    const src = v.currentSrc || v.getAttribute('src') || v.dataset.src || (v.querySelector('source') || {}).src || '';
    const m = src.match(CODE); return m ? m[1] : null;
  }
  function swap(v) {
    if (!v || v.dataset.embedTried) return; v.dataset.embedTried = '1';
    const code = embedFor(v); if (!code) return;
    const f = document.createElement('iframe');
    f.className = 'hf-embed'; f.loading = 'lazy'; f.allow = 'autoplay; encrypted-media; picture-in-picture';
    f.src = `https://www.instagram.com/reel/${code}/embed/`; f.title = 'Instagram Reel ' + code;
    v.replaceWith(f);
  }
  document.addEventListener('error', e => {
    const t = e.target;
    if (t && t.tagName === 'VIDEO') swap(t);
    else if (t && t.tagName === 'SOURCE' && t.parentElement && t.parentElement.tagName === 'VIDEO') swap(t.parentElement);
  }, true);
  window.hfEmbedFallback = {swap};
})();
