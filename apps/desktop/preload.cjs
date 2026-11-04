// hole.fm desktop bridge for Self Transcendence pages only: their HUD buttons open floating HUD windows here (the browser has none).
// Nothing else is exposed, and only to the Self address.
const { contextBridge, ipcRenderer } = require('electron');

const SELF = process.argv.find(a => a.startsWith('--holefm-self='))?.slice('--holefm-self='.length) || 'https://self.holeacquisition.com';
let selfOrigin = '';
try { selfOrigin = new URL(SELF).origin; } catch { /* no Self address */ }

if (selfOrigin && location.origin === selfOrigin) {
  const CHANNELS = new Set(['hud:show', 'hud:hide', 'hud:toggle-click-through', 'hud:fit', 'hud:preferences', 'map:show', 'map:hide', 'timer:show', 'timer:hide',
    'migrate:info', 'migrate:snapshot', 'calendar:info', 'calendar:connect', 'calendar:import-credentials']);
  contextBridge.exposeInMainWorld('holefmShell', {
    version: 3,
    calendar: true,
    // God Mode runs here (god-mode.cjs): the foreground watcher and the full-screen blocker (owner 2026-10-21).
    godMode: true,
    invoke: (channel, ...args) => CHANNELS.has(channel) ? ipcRenderer.invoke(`holefm-shell:${channel}`, ...args) : Promise.reject(new Error('Unknown action')),
    onClickThrough: callback => {
      const listener = (_event, enabled) => callback(Boolean(enabled));
      ipcRenderer.on('holefm-shell:click-through', listener);
      return () => ipcRenderer.removeListener('holefm-shell:click-through', listener);
    }
  });
}
