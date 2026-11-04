# Running TranscendenceOS on a server

The same app runs three ways:

| Mode | What it is | Data lives in |
| --- | --- | --- |
| **Desktop** | The Electron app, exactly as before. | `%APPDATA%\transcendence-os` on that PC |
| **Server** | A Node process serving the web app plus accounts and organizations. Open it in any browser, or install it as an app (PWA). | The server's data directory, one workspace per account |
| **Desktop → server** | The Electron app as a window onto a server account (Settings → Server connection). | The server; the local workspace is left untouched |

## Quick start (no Docker)

Needs Node.js 24 or newer (the server uses the built-in `node:sqlite`).

```powershell
npm.cmd install
npm.cmd run build:server
npm.cmd run start:server
```

Open <http://127.0.0.1:8790> and create the first account. **The first account is the server admin.** After that, sign-up is closed: people join with an invite from an organization, or the admin opens sign-up under **Server** in the sidebar.

Flags override the environment: `npm.cmd run start:server -- --port=8800 --host=0.0.0.0 --data-dir=D:\tos-data`.

For UI work, `npm.cmd run dev:web` serves the web app with hot reload on <http://127.0.0.1:5174> and proxies the API to a server on port 8795.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `TRANSCENDENCE_PORT` (or `PORT`) | `8790` | Listening port |
| `TRANSCENDENCE_HOST` | `127.0.0.1` | Interface to bind. Use `0.0.0.0` to accept LAN/Docker traffic. |
| `TRANSCENDENCE_DATA_DIR` | `./server-data` | Where accounts and workspaces are stored |
| `TRANSCENDENCE_PUBLIC_URL` | (request origin) | Public address used in invite links, e.g. `https://os.example.com` |
| `TRANSCENDENCE_TRUST_PROXY` | off | Honour `X-Forwarded-*` from a reverse proxy (Caddy, nginx, Cloudflare Tunnel) |
| `TRANSCENDENCE_COOKIE_SECURE` | `auto` | `auto` marks session cookies Secure when the request arrived over HTTPS |
| `TRANSCENDENCE_ALLOW_SIGNUP` | off | Let anyone create an account. Also switchable at runtime by the admin. |
| `TRANSCENDENCE_SECRET_KEY` | (generated) | 32 bytes, base64 (`openssl rand -base64 32`). Encrypts stored API keys. If unset, `secret.key` is created in the data directory. |
| `TRANSCENDENCE_LAN_SYNC` | off | Let server-hosted workspaces also use the old Wi-Fi Company pairing |
| `TRANSCENDENCE_WEB_ROOT` | `out/web` | Serve the web app from another folder |

## Docker and HTTPS

```powershell
docker compose up -d --build
```

`docker-compose.yml` runs the server plus Caddy, which gets and renews an HTTPS certificate:

1. Point a DNS name at the machine.
2. Put that name in `deploy/Caddyfile` and in `TRANSCENDENCE_PUBLIC_URL` in `docker-compose.yml`.
3. `docker compose up -d --build`, then open `https://<your-name>` and create the admin account.

LAN or Tailscale only, without a domain: `docker compose up -d --build transcendence` and open `http://<machine>:8790`.

Any other reverse proxy works if it passes `X-Forwarded-Proto`/`-For` (set `TRANSCENDENCE_TRUST_PROXY=1`) and does not buffer responses: live updates use Server-Sent Events on `/api/events`.

## Accounts and organizations

- **Accounts.** Email and password (12 characters or more). Each account has its own private workspace: goals, metrics, time tracking, sleep, accounting and everything else on the Personal side. Change your name or password and sign out other devices under **Account**.
- **Organizations** replace pairing PCs over Wi-Fi. Create one under **Organization**; your Company space becomes the organization's shared space and syncs live to every member's account.
- **Invites.** Owners and admins create invite codes (single-use by default, optional expiry and email lock) and share the link. The person opens it, creates an account or signs in, and joins.
- **Roles.** Owners can do everything, including making others owners and deleting the organization; there is always at least one. Admins invite people, remove members and change roles below owner. Members use the shared space.
- **Leaving** an organization keeps a personal copy of the Company data you had; it just stops syncing.
- An account belongs to one organization at a time.

The admin's **Server** page lists accounts and lets them create accounts, make someone a server admin, disable or re-enable an account, and open or close sign-up.

### Forgotten password

On the server machine, in the app folder:

```powershell
npm.cmd run reset-password -- you@example.com
```

It asks for the new password twice without showing it, then signs that account out everywhere. It works while the server is running. Add `--data-dir=<folder>` if the server uses a non-default data directory. With Docker: `docker compose exec -it transcendence node out/server/index.js reset-password you@example.com`.

## Using it from devices

- **Browser.** Open the address and sign in.
- **Install as an app.** In Chrome or Edge use *Install app* in the address bar; on iPhone/iPad use *Share → Add to Home Screen*. The installed app opens in its own window and works on phones (the sidebar becomes a drawer).
- **Desktop app.** Settings → **Server connection** → enter the address → **Connect**. The app restarts as a window onto your server account and keeps a tray icon. Choose **Use local workspace** in Settings (or **Use local workspace instead** in the tray menu) to go back; the local data was never changed.

## Moving your desktop data to the server

1. In the desktop app: Settings → **Back up SQLite**.
2. On the server, signed in to your account: Settings → **Restore backup**, and pick that file.

The restore replaces that account's workspace only. Afterwards:

- Re-enter API keys and tokens (Google, Notion and similar). On the desktop they were encrypted with Windows DPAPI, which only that PC can read.
- Re-create Company sharing with an organization; the old Wi-Fi pairing does not carry over.

## What stays desktop-only

These need the local machine and are hidden or inactive in a browser:

- Focus HUD, HUD map and other floating windows
- Activity watcher, distraction blocker and GOD MODE
- Launch at startup and Windows notifications
- Google Calendar connection (its OAuth flow uses a desktop loopback)

When the desktop app is connected to a server, these stay with the local workspace; switch back to use them.

## Backups

Everything is in the data directory:

```
server.sqlite                       accounts, sessions, organizations, invites, sync log
secret.key                          encrypts stored API keys (absent if TRANSCENDENCE_SECRET_KEY is set)
workspaces/<account-id>/            one workspace database per account, plus its local files
```

Back up the whole directory, including `secret.key`; without it, stored API keys cannot be decrypted. Each person can also download their own workspace from Settings → **Back up SQLite**.

## Security notes

- Passwords are hashed with scrypt. Sessions are HttpOnly, SameSite=Lax cookies that last 30 days from last use.
- Every API call checks the session, a CSRF token header and the Origin. Sign-in, sign-up and invite lookups are rate-limited.
- API keys stored in a workspace are encrypted with AES-256-GCM using a key derived per account.
- Put the server behind HTTPS before exposing it beyond your own network.
