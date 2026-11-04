// hole.fm home-screen app (owner 2026-10-12: "add as an app with Safari, with notifications on"): shows the team's alerts pushed by
// the server (server/push.ts) and opens hole.fm when one is tapped. Nothing is cached: the dashboard always loads fresh.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));
self.addEventListener('push', event => {
  let msg = {title: 'hole.fm', body: 'Open hole.fm', url: '/'};
  try { msg = {...msg, ...event.data.json()}; } catch (_) {}
  event.waitUntil(self.registration.showNotification(msg.title, {body: msg.body, icon: '/icon-192.png', badge: '/badge-96.png', tag: msg.tag, renotify: !!msg.tag, data: {url: msg.url || '/'}}));
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || '/', self.location.origin).href;
  // A Marketing reminder links to the Marketing dashboard (another site): open it in its own window.
  if (!url.startsWith(self.location.origin)) { event.waitUntil(self.clients.openWindow(url)); return; }
  event.waitUntil(self.clients.matchAll({type: 'window', includeUncontrolled: true}).then(list => {
    const open = list.find(c => c.url.startsWith(self.location.origin));
    if (open) { open.focus(); return open.navigate ? open.navigate(url) : undefined; }
    return self.clients.openWindow(url);
  }));
});
