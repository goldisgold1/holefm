/* Offline reference guard. Original application code is unchanged. */
(() => {
  const local = (value) => {
    try { const u = new URL(value, location.href); return u.origin === location.origin; }
    catch { return false; }
  };
  document.addEventListener('click', (event) => {
    const a = event.target instanceof Element ? event.target.closest('a[href]') : null;
    if (a && (!local(a.href) || a.hasAttribute('download'))) {
      event.preventDefault(); event.stopImmediatePropagation();
    }
  }, true);
  document.addEventListener('submit', (event) => {
    event.preventDefault(); event.stopImmediatePropagation();
  }, true);
  const nativeOpen = window.open.bind(window);
  window.open = (url, target, features) => local(url) ? nativeOpen(url, target, features) : null;
  // CSP blocks connection APIs as well; these guards avoid requests before dispatch.
  window.fetch = () => Promise.reject(new Error('Offline reference: connection requests are disabled.'));
  XMLHttpRequest.prototype.open = function () { throw new Error('Offline reference: connections are disabled.'); };
  window.WebSocket = class { constructor() { throw new Error('Offline reference: connections are disabled.'); } };
  window.EventSource = class { constructor() { throw new Error('Offline reference: connections are disabled.'); } };
  navigator.sendBeacon = () => false;
  if (navigator.serviceWorker) navigator.serviceWorker.register = () => Promise.reject(new Error('Offline reference: service workers are disabled.'));
})();
