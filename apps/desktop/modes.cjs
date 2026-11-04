// hole.fm desktop: the modes and which window an address belongs to (a link to another mode opens that mode's own window).
const BASE = (process.env.HOLEFM_URL || 'https://ai.holeacquisition.com').replace(/\/$/, '');
const MODES = {
  chatting: { label: 'Chatting', url: `${BASE}/`, appId: 'fm.hole.chatting' },
  generate: { label: 'Generate', url: `${BASE}/generate`, appId: 'fm.hole.generate' },
  marketing: { label: 'Marketing', url: 'https://dashboard.holeacquisition.com/', appId: 'fm.hole.marketing' },
  // Self Transcendence on the server (owner 2026-10-15): the person's own account, private; the HUDs float from this app (hud.cjs).
  self: { label: 'Self Transcendence', url: process.env.HOLEFM_SELF_URL || 'https://self.holeacquisition.com/', appId: 'fm.hole.self' }
};
function modeOf(url, base = BASE) {
  try {
    const u = new URL(url);
    if (u.hostname === 'dashboard.holeacquisition.com') return 'marketing';
    if (MODES.self.url && u.origin === new URL(MODES.self.url).origin) return 'self';
    if (u.origin !== new URL(base).origin) return undefined;
    if (/^\/generate(\/|$)/.test(u.pathname) && !/^\/generate\/tools/.test(u.pathname)) return 'generate';
    if (/^\/self(\/|$)/.test(u.pathname)) return 'self';
    return 'chatting';
  } catch { return undefined; }
}
module.exports = { BASE, MODES, modeOf };
