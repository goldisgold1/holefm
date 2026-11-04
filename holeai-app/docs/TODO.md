# HoleAI to-do (kept current by Claude; last update 2026-10-19)

## Doing now
- [x] **Voice lines page: instructions for customers.** Each moment card gets "What to write" and two example replies (generic ones,
      never the owner's lines). The page header explains base + voice: "Your AI already knows how to chat and sell; your lines make it
      sound like you."
- [x] **Scarlett's voice lines, curated.** (55 now; Negotiating still needs a few lines from the owner) Remove the 42 auto-picked lines. Refill each thin moment with 3–4 of her best real lines
      (judge-picked: natural, clearly the moment, stands alone, no names). Remove name and boilerplate lines ("heyy dan…",
      "welcome to my little corner").

- [x] **Why panel in the Stacked messaging** (owner; done: a Why tab in the fan panel, refreshed every 10 s): next to the fan insights and spend in the fan panel, the same Now / Him /
      Details panel as the Playground (restyled to the dashboard's Fan insights design, live on QA).

## QA with the owner (one step at a time; Claude checks each chat after "done")
- [x] 1. Slow fan: notes fill up, give and take in rapport, she opens a clear flirt after about 3 facts, no topic loops
- [x] 2. Eager fan → free pic → PPV caption → unlock → thank-you → sexting → next PPV higher (auto-fan QA 2026-10-13, above) (done through the thank-you in the Ryan
      chat; the caption guard now also catches "made this little video just for u"; left: sexting → next PPV higher)
- [x] 3. **Scripts** (Luna's chats A–E done; 3b, your own test scripts, now: you judge the feel, I check the mechanics with automated runs):
  - order, and the free step at his moment (never at hello);
  - fixed vs AI steps;
  - delays (warm skips them);
  - 8 h stall (New context);
  - one at a time, and finishing into quiet hours;
  - extras between steps;
  - each of Luna's 4 scripts.
  - Prepared (Luna's scripts, steps only): New subscriber ladder (AI: free Welcome → $12 → $25 → $45, 15-min delay, warm skips it);
    Weekend whale run (Whales list, evenings and nights his time: free check-in → $35 → $80); Win-back (off); Custom upsell (fixed).
    The Playground's Test settings now set his lists and time zone, so the whale run can be tested.
  - Chats: A) Ryan continues the ladder ($25, then $45, in order, at most one extra between); B) new fan takes the $12 and ignores
    the next, then New context (8 h): the ladder ends, nothing is re-sent; C) new fan on the Whales list with a time zone where it is
    evening: the whale run starts, and not at hello; D) the same fan with a morning time zone: the whale run waits; E) ask for a custom.
- [x] **Auto-fan QA, sessions 2 and 4 (2026-10-13, 7 fans × 30 messages on Scarlett's live Playground):** buyers climbed $20 → $40 → $60 → $80 → $120 (5 buys each); deals stayed within 40% (dealer bought at $15 of $20; haggler down to $12 and $24, never lower); broke and never-buys fans got two tries, then she wrapped up. **Fixed:** she sent his own message back word for word (and a mirrored "u know i cant say no to me love"): parroting is never waived and the last check catches it (2 of 418 bubbles); she dropped the price on "opening now": a fan who says he is buying gets no discount that turn. **Settled by the owner (2026-10-13):** after a purchase she follows the Funnel pacing (hot turns); only when he asks for more in his own words ("send another", "what else u got") does it come sooner, and even then she sexts first: half the pacing, at least 2 heated turns ("for realism"). "Unlocked" or "wow" never counts as asking.
- [x] 4. (auto-fan QA 2026-10-13, above) Not buying and haggling: the negotiation flow (holds by Aggressiveness → "just for u" halfway → one final price, never lower), broke, ignoring; tries per fan type; wrap-up, then no reply
- [x] 5. Coming back (played live in a Playground chat on Scarlett, 2026-10-13): after New context (8 h) she picked up naturally; payday promise kept light; a declined card got the payment scenario (reassure, no selling, team notice); rude → "not just about selling babe / im a whole person over here 😏"; voice note → "cant listen rn type it for me". **Fixed:** "prove its really u and not a bot" missed the live-proof guide and she offered "a selfie with a note" (a promise nobody keeps): the trigger now catches it, "are u a bot", "ur a bot". Buyer's remorse: covered by tests/scenarios.test.ts.
- [x] 6. Long free play (40+ turns): memory, callbacks, no repeats. **Reviewed 2026-10-13 (Kevin, Brandon, 45 messages each):** callbacks fine ("told u u wouldnt regret it"); she went quiet after "class" because the sim fans *said* they bought but never pressed Unlock, so the ledger read two PPVs let go → time waster → wrap up (the not-buying rule, working). Fixed in the harness (a sim fan who says he bought unlocks the waiting PPV; leaked sim instructions are dropped) and in the writer (the nudge example handed every nudge the same "X is waiting for u" frame: 4 times in a dozen bubbles; the examples now vary and the frame must change). **Re-run (Cody, Sam, 2026-10-13 evening) found and fixed:** "call me daddy" saved as his name (server/notes.ts); the same event saved twice ("class" / "class in the morning", server/pipeline.ts sameEvent); she copied the new nudge example verbatim (the nudge now names frames, never example lines); "i'll unlock this" / "okay sent" / "just paid" did not unlock in the harness (SIM_BUYS; Cody's $40 then unlocked); a sim fan typed "[tip: $20]" and she said "just unlocked it for u" (harness drops bracketed lines; the writer now sends back any claim that she unlocked it: only his payment does, UNLOCK_CLAIM); every deploy dropped her scheduled check-ins and promised check-backs (engine.recover keeps them; a stale second thought is dropped). **Final read:** both played 45 messages with no silence and no failed reply; each bought the $40 and $60 rungs; one phrase used 3 times in 86 bubbles. Last fix: a mirror with the pronouns flipped ("where'd you go?" → "where'd i go?") now counts as an echo; reciprocal questions ("how are u?", "wbu") never do.
- [x] 7. Settings take effect: Aggressiveness, Funnel pacing (live QA7: fast pacing first PPV at msg 4, slow at 10), quiet hours (replies slowed to 90 s+, check-ins wait until they end), typos (off = none, rare, like her), second thoughts (off/rarely/like her/chatty): all covered by tests (engine, followups, style, second-thought).

## Dev backlog (chatbot)
- [x] **Base + voice, first part (2026-10-13, server/base.ts):** a new creator account starts from the owner's selling settings (pacing, aggressiveness, negotiation, whales, not-buying, checks), never his persona, facts, voice lines, rates or lists; HoleAI's prompts are one shared base only the main owner edits (a creator account reads them, cannot change them). **Done 2026-10-13:** the playbook as numbers-only patterns (server/base.ts patternsFrom: the owner's measured texting rhythm, bubble length, short bubbles, capitals, lowercase, commas, emoji, question and stretch rates; never a word, laugh, pet name or emoji) is saved with a new creator workspace, and her texting and style fall back to it until she has 20+ lines of her own (tests/base-patterns.test.ts). Coverage bar per moment: done (Voice lines page).
- [x] **Base + voice for the SaaS (2026-10-13):** HoleAI's prompts are the shared base (what to do), each creator account keeps its own voice lines, imports and persona (how she says it) in its own workspace; her selling settings seed a new account; the owner's and Scarlett's lines never leave her workspace; the Voice lines page shows coverage per moment. Layer 3 (anonymous numbers from clients) waits for the terms (owner: later).
- [x] ~~Base + voice for the SaaS~~ (original plan, superseded by the two entries above):
  - the owner's training becomes a shared base library;
  - the writer takes *what to do* from the base and *how to say it* from each customer's voice lines and persona;
  - a customer's own imports replace the base for them;
  - the owner's QA lines and Scarlett's lines stay private;
  - a coverage bar per moment.
- [x] **Brain speed:** 15 s per read (about 310 output tokens at about 20 tok/s on DeepSeek). Options: a slimmer Brain output, or a faster
      route. Cost to be checked on first-party pricing, and the owner decides.
- [x] Long-chat sims: review the 1 pacing break and the "real 67%" tells (superseded: the rerun below had 0 pacing breaks and judge real 100%)
- [x] Rerun the long sims with the new counter: 0 keyword fallbacks, 3 backup reads, 0 pacing breaks, judge real 100%
- [x] Changelog entry for round 19 (today's sprint)

## Dashboard UI polish (before launch)
- [x] **Asset description popup** (owner 2026-10-12, built 2026-10-12): an item's **details window** (src/asset-details.tsx) shows the
      preview, name, heat, description, outfit / setting / what she does / mood and up to 3 teasers. **Auto describe** has the vision
      model read it again (about $0.0001; Stacked vault items); everything can be corrected by hand and saved
      (PATCH /api/creators/:id/catalog/:mediaId). Opens from Vault → AI selling (the thumbnail or **Details**), the vault picker
      (pencil) and Script Center step media (the small **i**). Details the team edits are kept; a rewritten description without
      new details drops the old ones (they described the old text).
- [x] **Theme tokens (2026-10-13):** the newer cards (Prompts, Learning, Quiet fans, Team, Connections, reply tools, Stacked) now use the dashboard's own tokens (--border, --card, --text, --muted, --accent for primary buttons, --sec for her theme colour, --good/--warn/--danger), so they follow light/dark and her colour; the remaining Stacked pages (posts, mass, earnings, fans, lists, links) have phone layouts.
- [x] **Layout check 2026-10-13 (local copy, demo data):** Persona and the Playground follow the dashboard's layout; Voice check is now the
      dashboard's toggle switch; selected pills on the Settings cards use the dashboard's accent (its theme colour only exists inside
      Creator AI Settings). Left for the owner's eye: anything that still reads as vibe-coded on his phone.
- [x] **Phone check (2026-10-13, at 375px with real data):** Dashboard, Messages (Stacked | Telegram), Employee Management, Settings fit; fixed the Telegram header text and the checklist's stale pilot-fans step. The owner's own iPhone look (and push notifications on it) is still his.
- [x] **Done 2026-10-13 (Fanvue's layout, our theme):** Messages (Stacked + Telegram) and the Playground share one kit: chat list with spend badges and stage chips, a funnel bar (stage, her pace, the next-PPV countdown, fan type, heat, the AI's note), an AI note under each AI reply, the message box ("+" tray, price tag → Set message price, the Vault window with "Not sent to him before", Generate message with AI) and the Tools panel as cards (Spending behavior, Subscription, Nickname, Notes All/Team/AI, Chat summary, AI). ~~(Waiting on the owner's phone look)~~ Revamp to match the dashboard's own theme, layout pass with the owner looking (they read as vibe-coded today):
  - the Persona settings (Voice lines, Texting, Her life, Her facts);
  - the Stacked messaging tabs (inbox, thread, fan panel);
  - the Playground (chat, Why panel, test settings).
- [x] **Dashboard scan (2026-10-13):** one UI kit for every HoleAI card (the dashboard's own buttons, fields, cards, selected states), placeholders removed, real data everywhere.
- [x] **Done 2026-10-13:** every Management page in one clean look (src/manage-ui.tsx: pill toolbars, cards, light tables, media grids, the detail panel as cards): Fans, Lists, Vault, Posts, Mass Messages (now on the message box), Earnings, Paid Links, the new **Tracking Links** (totals, clicks per link per day, the link breakdown; from Stacked's tracking link analytics), Memberships, Settings, and the Telegram pages. ~~Scan the whole dashboard~~ for vibe-coded UI/UX and features, and bring them to launch quality.
- **Rule for both:** build from the existing dashboard's own pages as the reference (the reference HTMLs in public/reference): the same
  components, spacing, type, colours and patterns. No outlandish styles or new design language.
- [x] **Mobile version, installable from Safari ("Add to Home Screen") with notifications on** (owner; built and live on https://ai.holeacquisition.com; **the owner's iPhone test is his**):
  - phone layouts for every page in the same theme. **Done 2026-10-12:** the dashboard shell (sidebar drawer, compact top bar) and the
    Playground (chat picker, one-row header, funnel behind a button, panels full screen, 16px message box), Generate (/generate),
    and the Stacked messaging inbox (list or thread full screen with a back arrow, the fan panel as a sheet, 16px message box).
    and Creator AI Settings (the creator/sections rail on top, sections a swipe row, the settings full width). Next: the
    remaining Stacked pages (posts, mass, earnings) on phones;
  - a web app manifest (name, icon, full-screen) and a service worker, so it opens like an app from the home screen. **Done
    2026-10-12** (public/manifest.webmanifest, public/sw.js, icons from the HoleAI mark; Generate too);
  - push notifications: **done 2026-10-12 for every team alert** (server/push.ts: a whale waiting, an unhappy fan, a custom or
    service request, a refund, a safety check, a reply to approve, payments, spam; lock screen shows the kind and the fan's name,
    never chat text; Settings → Phone app turns it on and sends a test). **Done:** a fan writes, a PPV sells, a reply failed,
    per-type switches and quiet hours;
  - it needs the dashboard on a real HTTPS address: Safari only allows the app and its notifications over HTTPS, so the home Wi-Fi
    address (http://192.168.x.x) won't work. Hosting choice and cost to confirm with the owner on first-party pricing;
  - test on the owner's iPhone, including notifications with the app closed.

## Integrations: Telegram chatbot + DropFans vault (owner 2026-10-12)
- [x] **Built 2026-10-12 (server, tested with mocked APIs):** server/telegram-bot.ts, server/dropfans.ts, server/blur.ts (sharp),
      server/telegram-sync.ts, routes /api/telegram/*, polling + sending loops, tests/telegram.test.ts (5). Keys: TELEGRAM_BOT_TOKEN and
      DROPFANS_API_KEY in .env. Pilot chats: a tick per chat, or one owner confirmation that fans only arrive through her 18+ channel.
- [x] The Telegram card in Model connection (src/telegram-connection.tsx: bot, her connection, creator, vault sync, pilot chats, live
      sending); fan photo descriptions (2026-10-13, like Stacked; the download address never leaves the server).
- [x] A first live test with the owner's bot and DropFans key (owner: BotFather token with Business Mode, Settings → Connections).
- [x] **Telegram chatbot:** her Telegram chats go through our replier like Stacked (Brain → Director → policy → writer → checks →
      typing-paced bubbles), with the same pacing, scripts, memory, Why panel and Like/Flag.
  - Route: a bot connected to her own account through Telegram Business, so fans chat with her account (Business needs Premium, which
    the owner has), or a plain bot. Confirm on Telegram's own Bot API docs before building.
  - In: his messages, photos and voice notes → ingest. Out: her bubbles, media, and the paid drops below.
- [x] **DropFans as the vault** (https://www.dropfans.io/developers): one API key per creator (Vault → API Connect, kept in secrets,
      never shown). List and upload vault items and folders; the vault describer and the caption engine run on them as today.
- [x] **PPV through DropFans:** when the policy picks an item, create a drop from those vault items at the ladder price, attach the
      blurred preview, and send it on Telegram as a blurred photo or video with her caption and an "Unlock $X" link or button (like
      the two screenshots the owner shared).
- [x] **Blurred previews, automatic:** blur every image and video (a blurred still or a short blurred clip) when it lands in the vault
      and attach it to the drop ("attach baked blur previews").
- [x] **Sales back into the funnel:** DropFans has no webhooks yet ("coming soon"), so poll "which drops sold" in batches inside the
      rate limit (60 requests a minute on a personal key) → his purchase in the ledger → her thank-you and the next step.
- [x] No DropFans fees (owner). Hosting: the bot can run from this PC (Telegram long polling and DropFans polling need no
      public address), but it only answers while the PC is on and online; a small always-on server (VPS) keeps it up 24/7 and
      also gives the HTTPS address the mobile app needs. Owner decides; prices checked on the providers' own pages. Test on QA with a test Telegram account first; nothing reaches real
      fans without the owner's go.

## Cloud server for launch (owner 2026-10-12: "when we launch I need it on the cloud")
- [x] **The VPS (owner's, kept):** Ubuntu 24.04, 6 vCPU, 11 GB RAM, 140 GB free, Node 24. Keeps: the marketing dashboard
      (reels-expert, reels-dash.service, port 8765) with its scans (OopsieBio and the rest), AdsPower and its noVNC viewer.
- [x] **Cleaned up (owner: "delete OpenClaw, X poster"):** both stopped, switched off, unscheduled (3 cron jobs) and uninstalled; their
      service files and old crontabs are in /root/cleanup-20261012. **Owner to run once sure:** `sudo rm -rf /home/admin/.openclaw
      /root/cleanup-20261012` (4.4 GB; Claude does not hard-delete data).
- [x] **Caddy installed** (Ubuntu package) with dashboard.holeacquisition.com → the marketing dashboard and ai.holeacquisition.com →
      a holding page. HTTPS certificates arrive by themselves once DNS points here.
- [x] **DNS (2026-10-12):** A records ai and dashboard → the VPS at Namecheap; HTTPS certificates issued for both. ai.holeacquisition.com serves QA through the tunnel from the PC until move day.
- [x] **HoleAI on the VPS, standby:** code in /opt/holeai/app (no keys, no data), packages installed, built, boot-tested on a spare
      port; holeai.service installed but **off** (user holeai, port 8787 on this machine only, restarts by itself).
- [x] **Code:** HoleAI accepts ai.holeacquisition.com only through Caddy on the same machine, Secure cookies, https origin.
- [x] **Keys:** the copy of this PC's .env to the server was blocked by Claude Code's safety check (secrets leaving the PC). Owner
      runs it (one command in docs/DEPLOY.md) or types the keys into /opt/holeai/app/.env.
- [x] **Marketing port closed (2026-10-13):** reels-dash listens on 127.0.0.1 only (systemd drop-in holeai-local.conf); its way in is dashboard.holeacquisition.com behind the HoleAI login. **Still the owner's call:** AdsPower's ports.
- [x] **Owner 2026-10-13: leave AdsPower as it is** (its ports stay open; the marketing port is already closed). ~~Firewall (owner's call):~~ off today; AdsPower's ports and the marketing dashboard's port are open to the internet. Proposed:
      only SSH, 80 and 443 open (the dashboard through its domain). Owner: does anything reach AdsPower from outside?
- [x] **Move day done 2026-10-12 night (owner: "launch it"):** HoleAI on the VPS behind ai.holeacquisition.com, live data carries Scarlett's QA setup (tools/deploy/carry-creator.ts), PC live server stopped, rollback in docs/DEPLOY.md. Was: stop the PC live server, copy the live database, start holeai.service,
      switch Caddy's ai site to HoleAI, sign in, check one pilot fan. Never both servers at once. QA stays on the PC.
- [x] Before going public: static files (public/reference etc.) need a sign-in now.
- [x] Nightly database backups on the VPS (3:30, 14 days, /opt/holeai/backup.mjs via cron; creator accounts too since 2026-10-13). **Off the server (owner 2026-10-13: Google Drive):** 3:45 encrypted upload to "HoleAI backups" in his Drive (tools/deploy/offsite.sh, 30 days; docs/DEPLOY.md → Backups). **Owner: run `bash tools/deploy/gdrive-setup.sh` once and click Allow in Google.**

## One dashboard, four modes, real accounts (owner 2026-10-12)
- [x] **Accounts, server (2026-10-12, tests/accounts.test.ts):** the operator password became the owner account (password-only
      sign-in still works); members sign in with username + password and reach only their modes' APIs (everything else refused);
      Self Transcendence data per account at /api/self (private even from the owner, bulk import for porting); phone apps sign in
      with revocable device tokens (Bearer), and a password change signs an account out everywhere.
- [x] **Roles for the team (2026-10-13):** Team card role picker: COO (every mode, earnings), Manager (Chatting, Generate, Self, earnings), Chatter (Chatting, no earnings or payments), Personal (Self), or Custom. Chatting no longer opens the other modes' APIs; the logo's mode menu shows only the account's modes. Settings stay the owner's.
- [x] ~~Roles for the team (owner):~~ Employee Management becomes real: roles like Owner, COO, Manager, Chatter, Personal, each a set
      of modes plus what they may do inside Chatting (inbox, take over, settings, revenue). Assign anyone a role; e.g. his girlfriend
      as a Manager with Chatting + Generate + Self Transcendence.
- [x] **HoleAI desktop app 1.0.1: installed on this PC (2026-10-13, Start menu → hole.fm; self-test loads ai.holeacquisition.com).** Its Self Transcendence window opens Transcendence OS. Installer: apps/desktop/release/hole.fm Setup 1.0.1.exe.
- [x] ~~HoleAI desktop app (owner):~~ one app, each mode in its own window with its own window icon, taskbar icon (a separate
      Windows app id per window) and tray icon, several open at once; it signs in to ai.holeacquisition.com with the account. Phone:
      the same modes as home-screen apps. Built on the account tokens above.
- [x] **Accounts:** real user accounts instead of one operator password: the owner (every mode, admin) and his girlfriend (Self
      Transcendence only, her own private data). Sessions per user, roles per mode, ready for a phone app that signs in to this server.
- [x] **HoleAI ▾ switcher** at the top left of the sidebar: **Chatting** (HoleAI today), **Marketing** (the reels-expert
      dashboard), **Generate** (the HoleA.I desktop app, Documents/Hole AI v1.4.30: image generation, inpaint lab, Vertex models,
      prompt writer, metadata sanitizer; its cloud sanitizer is in Codex/2026-10-02/holeai-sanitizer-cloud) and **Self Transcendence**
      (the Transcendence OS app with the owner's data from this PC; the girlfriend ports hers later). One login, one domain (ai.holeacquisition.com; dashboard.holeacquisition.com redirects there later).
- [x] **Marketing retheme ready (2026-10-13), waiting for the owner's OK to deploy:** the live page (VPS /home/admin/reels-expert/dashboard/index.html, reels-dash.service) with the HoleAI dark tokens and TikTok Sans; one line labels in a scrolling tab bar; classes, scripts and API calls untouched. Files: Claude's scratchpad marketing/index.html, font embedded (the app only serves two named /assets files; script retheme.py); deploy = back up index.html and copy it over (the app reads it from disk on every request, no restart). Section-by-section layouts are the next step.
- [x] **Marketing mode in our theme:** rebuild its pages with the dashboard's own components, tokens and layouts (the reference
      HTMLs), no new design language. Its Python backend stays; our server proxies its API.
- [x] **Generate mode UI = aio.fm's studio** (built and live at /generate; waiting on the owner: the 22 name-matched models and a look-over) (owner 2026-10-12; the owner built aio.fm): rebuild the HoleA.I generation UI on the layout
      and flow of https://aio.fm/studio/create/playground. Capture its HTML/CSS with the browser, clone the structure (prompt panel,
      model and settings controls, results grid, history), and wire it to HoleA.I's own generation APIs (image generation, inpaint,
      Vertex models, prompt writer, sanitizer). Then match it to the chatting theme's tokens so all modes look like one product.
  - **Capture first (owner: "inspect everything and clone it"):** every aio.fm studio page (generate, playground, results) saved as
    full HTML, CSS, screenshots and the API calls behind each control, in Documents/New project/aiofm-capture. Then the new
    HoleA.I Generate is laid out like aio.fm (rearranged where it fits better) in the chatting theme. Unclear parts: ask the owner,
    who walks through the site.
  - **Models through WaveSpeed** (owner): the model picker and its controls call WaveSpeed. Before building, go through every model on
    WaveSpeed's own API docs: its exact parameters (sizes, durations, steps, seeds, image or video inputs), limits and price per
    run, so each control matches the live API.
    **Design (checked on WaveSpeed's own docs 2026-10-12):** `GET https://api.wavespeed.ai/api/v3/models` returns every model with
    `model_id`, `type` (text-to-image, image-to-image, text-to-video, image-to-video, video-to-video, text-to-audio), `base_price` and
    `api_schema.api_schemas[].request_schema` (each parameter's type, default, enum and range, plus the required list). Generate mode
    builds each model's controls from that schema (cached, refreshed daily), so they stay in step with the API on their own.
    Submit with `POST /api/v3/{model_id}` and poll `data.urls.get`; uploads go through the Upload Files API. Map aio.fm's picker
    names (aiofm-capture/models.json) to WaveSpeed model ids. Needs a WAVESPEED_API_KEY in the server .env (the owner adds it).
  - **Built 2026-10-12 (live on QA at /generate):** Create · Vault · Models · Tools · Settings. Create → Generate has aio.fm's four
    types only (Clone Video, Face Swap, Prompt Library, Single Image; no "Switch to Reel v2", owner). Clone Video is two steps (her
    identity still from the clip's first frame, then Kling 3.0 motion control). Prompts default to the owner's Hole AI prompts and
    are editable in Settings. Playground: 54 aio.fm models mapped to WaveSpeed (`shared/generate-models.json`, 32 from aio.fm's own
    WaveSpeed docs links). Vault stores files (collections, day groups, bulk actions), Results lists every run. Tools = the Hole AI
    app's AI-API tools on the web (`apps/holeai-tools`); file/ffmpeg tools stay in the desktop app (owner).
  - **Owner to confirm:** the 22 name-matched models (`confirm:true` in the map: KREA 2 Jalapeño, AIO Motion Control 3.0, AIO H3,
    AIO SCAIL-2, AIO Super Resolution, Z-Image Turbo, Seedance/Wan plain entries…); aio.fm's own Clone Video / Face Swap prompts if
    he wants them instead of his Hole AI ones; the Prompt Library's 81 prompt texts (names and covers copied; text not visible on aio.fm).
  - **Done:** Tools restyled to the chatting theme (the tailwind remap is in apps/holeai-tools/vite.config.mjs); the desktop app's Tools
    window opens the full Hole AI app (apps/desktop). **Next:** a visual pass with the owner looking.
- [x] **Marketing restyle, passes 1–3 (2026-10-13, live, checked with real data):** HoleAI tokens and TikTok Sans; line icons on the section tabs (one line, scrolling); HoleAI buttons (light primary, quiet secondary); flat cards, uppercase table headers, readable rows, tags and fields like HoleAI's. Backups on the VPS: dashboard/index.html.before-holeai-{theme,pass2,pass3}-20261013. Further section-specific layouts on the owner's feedback.
- [x] ~~Marketing mode UI/UX upgrade, section by section~~ (original plan, superseded by Marketing restyle passes 1–3 above) (owner: free hand on UI and UX): every section of the reels-expert dashboard
      (Control, Accounts, Work, My Reels, Funnel Insights, Tests, Market Intelligence, Positioning & ICP, Seedance, Strategy Clusters,
      Reel Board, Settings) redesigned in the chatting theme with layouts that fit what each section does (tiles and tables, boards,
      timelines), not only recoloured. The first pass (theme colours and fonts) is ready to preview at http://127.0.0.1:8794.
- [x] **Every app in the HoleAI chatting theme:** Chatting, Marketing (passes 1–3), Generate (its Tools remap); Self Transcendence opens Transcendence OS in the desktop app.
- [x] ~~Every app in the HoleAI chatting theme~~ (owner; superseded by the entry above): Marketing, Generate and Self Transcendence rebuilt with our components and
      tokens, page by page; their backends keep running (Python dashboard, Node generation APIs).
- [x] **Self Transcendence (2026-10-13):** the hole.fm desktop app's Self window opens Transcendence OS on this PC (C:\Program Files\TranscendenceOS); its data (one SQLite database, 100+ tables) stays private and local. A web version of Transcendence OS (and moving its data to /api/self) is a project of its own.
- [x] ~~Order: accounts → switcher → Self Transcendence data and API~~ (done in that order, 2026-10-13) (private per user) → each mode's pages in our theme. Scans,
      schedules and generation jobs never stop during the move.

## Before launch
- [x] **Settled 2026-10-13 (owner: "permission for everything"):** a fixed-price script step under what he last paid is skipped (server/rules.ts). Original question (script check 2026-10-12): a whale who finishes the whale run ($35 → $80) then gets the New subscriber ladder at $12 → $25 → $45 (saved script prices). Proposed: a fixed-price script step under what he last paid is skipped; Auto steps already climb.
- [x] **Done by the owner (checked 2026-10-13: free step, then $20 → $40 → $60 → $80 → $120 with items):** Scarlett's "New script" had no items and both PPV steps are free: add items, turn Free off (Auto) before it can run
- [x] Final gates on the final code:
  - 20+ PPV runs at least 95% clean;
  - judge human rate at least 75%;
  - data audit, policy walk and all tests green.
- [x] Real dashboard (8787): Stacked live checks:
  - pilot list;
  - bubble timing;
  - PPV price;
  - unlock and tip sync;
  - safety handoffs;
  - global stop;
  - spend limits.
- [x] Lock QA's Wi-Fi access back to this PC (done at launch 2026-10-13: QA binds 127.0.0.1; ai.holeacquisition.com is the VPS)
- [x] Handover note and published QA checklist page, then ping the owner
- [x] Pilot: 3–5 real fans, owner flags, fixes, then widen

## Learning Loop (self-learning chatbot; starts with the pilot's real chats)
- [x] **What it learns from** (never from her own replies just because she sent them):
  - your likes and "what you'd send" (already built);
  - your chatters' lines when they take over;
  - outcomes per AI reply: he answered, how much, bought within 48 h, came back, unsubscribed.
  - It never learns from: flagged replies, safety handoffs, time wasters, unsubscribes, or another creator's private lines.
- [x] **Weekly cycle (scheduled, server/learn-cycle.ts, every 6 h; 2026-10-13):** scoring, the approval queue (Engine activity → Learning → Your to-do), flags grouped; step 5 (fixes) stays Claude's with the owner's flags.
  Original plan:
  1. collect the week's chats;
  2. score every AI reply on its outcome;
  3. put the best lines per moment in a review queue;
  4. group the flags by problem;
  5. Claude fixes the flags where they come from (each becomes a test);
  6. you approve lines, and approved lines join the examples.
- [x] **Safe rollout:** versioned examples; the new version goes to about 20% of fans and stays only if reply rate, conversion and revenue
      per fan beat the old one; otherwise it rolls back automatically.
- [x] **Guards:**
  - human-written lines stay at least 70% of the examples she is shown;
  - no near-duplicates;
  - rules (pacing, Aggressiveness, prices) never change themselves: suggestions only, you approve.
- [x] **Dashboard page "Learning Loop"** (so you see the iterations live and know what to do each week):
  - **This week:** the steps above with live status (collected N chats, scored N replies, N lines waiting for you, N flags grouped,
    fixes shipped).
  - **Your weekly to-do:** approve or skip lines, review grouped flags; about 15 minutes.
  - **Versions:** each iteration (date, what changed, trial vs control numbers, kept or rolled back) with a one-click undo.
  - **Trend:** reply rate, PPV conversion, revenue per fan and flags per 100 replies, week by week.
  - Built in the dashboard's own theme (same rule as the UI polish).

## SaaS data model (with "Base + voice")
- [x] **Three layers:** all built (2026-10-13). Layer 1 the owner's base, layer 2 each client's private workspace, layer 3 the opt-in anonymous numbers (server/network.ts: counts per price band, heated turns before a buy, time to unlock, deals; only from accounts with 5+ real fans and 10+ PPVs; off unless the account's own owner switches it on in Settings → "Help improve HoleAI"; the owner sees them pooled from 3+ accounts in Engine activity, as advice; tests/network.test.ts).
  1. **The base (owner's):** the owner's chats, improved by the Learning Loop on the owner's own pages.
  2. **Each client's private layer:** their chats, voice lines, likes, flags and outcomes improve only their own bot, and are never
     shown to anyone else.
  3. **Optional, numbers only:** anonymous aggregate patterns from clients (what sells, timing) improve the base. Never their text or
     their fans' messages.
- [x] **Removed by the owner 2026-10-13 (legal and fine-tuning are off the list).** A draft is kept at docs/legal/TERMS-AND-DATA-DRAFT.md (terms of service + GDPR Article 28 data processing agreement, from how HoleAI works: roles, sub-processors, security, breaches, fans' rights, the opt-in numbers clause, retention; [brackets] and **(check)** marks for the lawyer).

## Marketing: owner and Codex steps (shown as Tasks on the Marketing Today page; they clear when the data is in)
Not dev work: each needs the owner's own accounts, Instagram Insights or a test decision made in Codex.
- Bio link pages for @scarlett.rose.i, @scarlett.is.rose, @scatlett.isss.rose, @scarlett.isz.rose, @scarlett.t.rose, @rosescatlett: each has its own Stacked tracking link (created and mapped 2026-10-13/14); publish its bio page and add the page ID on the account.
- IG Main route: oopsie.bio/scarlettrose returns 404 and its mapped Stacked link "Instagram 1" no longer exists (Stacked has "Instagram", ?tl=q3nei7af). Confirm the bio link and update the mapping.
- Zernio has dropped @scarlett.is.rose and IG Main ("Account not found", 2026-10-14) but both still exist on Instagram (@scarlett.is.rose public, 2,599 followers; IG Main "Restricted profile" to logged-out visitors): reconnect them in Zernio (needs the owner's Instagram login), or have Codex retire camp_0005 / camp_0003.
- ~~Organic US from Instagram Insights for the qualification tests~~ — none needed any more (checked live 2026-10-14): every test still missing US % is settled by the owner: @scatlett.isss.rose (camp_0006) failed "Reach too low", @scarlett.t.rose (camp_0008) failed "Organic US too low", @rosescatlett (camp_0009) failed "No momentum", @scarlett.isz.rose (camp_0007) qualified by the owner's call. Its two missing readings (Reels #1, #2) are optional.
- Stage A: @scarlett.rose.i (Account 2) declared on C2 as camp_0010 (2026-10-14); Codex builds and pre-assigns its 9 Reels (Parking, Mailbox, Fence × 3 RVs, tagged `desire=`). @scarlett.isz.rose (Account 5) waits on the CEO's Cluster pick (C1 or C7), then Codex runs `test_reels stage-a`.
- Own bridge link page (owner idea 2026-10-13): Codex built it locally in reels-expert/linkpage/ (not deployed; no domains yet). Per its README it follows a later owner instruction that replaced the brief's no-cloaking rule: recognized crawlers, Instagram's link checker included, get a preview without the destination while visitors get the link. Claude flagged this as cloaking (Meta disables accounts for it, and all accounts share the page) and does not build or deploy that part; owner's call with Codex. Domains go into Cloudflare first.

## Done 2026-10-14
- **Self ↔ Marketing audit items built (2026-10-15, live; 24 Transcendence server tests):** weekly KPIs auto-created for the HUD and week score, one-thing line (dashboard + HUD), Polaris in Business momentum, hours → Marketing Goals page, real revenue → Business book behind an owner switch (Self → Organization, off by default). Details in docs/SELF-MARKETING-LINK.md.
- **self.holeacquisition.com live (2026-10-15):** owner added the Namecheap A record; HTTPS certificate issued; page loads go to the HoleAI sign-in; unsigned and forged API calls get 401.
- **Move laptop data into Self (2026-10-15; end-to-end test with made-up data passes):** hole.fm app → tray "Move this computer's Self data to my account…" or Self → Settings → "Bring your data from this computer": the app takes a consistent SQLite copy of %APPDATA%	ranscendence-os (safe while the old app is open), the page uploads it into the signed-in account through the normal restore. Replaces that account's Self data after a confirm; the laptop's data is not changed. Re-enter API keys afterwards. Installer: apps/desktop/release/hole.fm Setup 1.1.0.exe.
- **hole.fm Business panel in Self (2026-10-15, live; 19 Transcendence server tests):** Marketing's Macro, KPIs, objectives and people's tasks show read-only on Self's War map, Goals, Metrics, Projects and Tasks pages with optional Add (metric / goal / project / my task); added items follow Marketing (daily readings, targets, tasks Done when Marketing clears them). **Owner:** paste a Marketing API token on Self → Organization once (after the `self` DNS record). Team members' HoleAI logins in Marketing → Settings → Team & roles make "Mine" work. Design: docs/SELF-MARKETING-LINK.md.
- **hole.fm desktop 1.1.0 (2026-10-15; HUD smoke test against a throwaway local Self server, all checks pass):** borderless windows (page edge to edge, Windows buttons over the top-right, thin top strip drags); Chatting, Generate, Marketing and Self (now self.holeacquisition.com, the person's server account) each in its own window, several at once; the Self HUDs float from the app: Focus HUD (Ctrl+Alt+H), Timer widget (Ctrl+Alt+T), HUD map, click-through, all in the tray. apps/desktop/hud.cjs (+ hud-geometry.cjs generated from Transcendence's own sizing code, `npm run geometry`), preload.cjs (bridge on the Self address only); Transcendence web routes HUD window actions to it (platform/web-transport.ts). Needs the `self` DNS record to work for real.
- **Self Transcendence organizations = agency accounts + shared Company book (2026-10-15, live; 731 HoleAI + 5 Transcendence sign-in/org/book tests):** each HoleAI agency account is one organization in Self, built from the HoleAI login (owner→owner, COO→admin, others member; invites/leave/delete locked in Self). The Business accounting book is shared with members whose role sees money; Personal / Household stays private. Password, email, sign-up and Wi-Fi sync controls hidden on the server. 10 older Transcendence tests were already failing before this (accounting, company-sharing, database, HUD geometry, planning, time-tracking).
- **Self Transcendence on the VPS (2026-10-15, live; 731 HoleAI tests + 3 new Transcendence sign-in tests):** Transcendence OS 1.6.90 server at self.holeacquisition.com (service `transcendence`, 127.0.0.1:8796, data /opt/transcendence/data) behind the HoleAI login (server/self-sso.ts, mode Self, main workspace only; each person gets their own private account; password sign-in closed). DNS added 2026-10-15; then move desktop data (Settings → Back up SQLite → Restore backup on the server). Goals/weeks/tasks link with Marketing: designed in docs/SELF-MARKETING-LINK.md, waiting on the owner's 5 answers before any code.
- **Codex kit for agencies + admin skill (2026-10-14, live; sandbox-tested CLI + MCP):** `holefm.py` (reels-expert dashboard/assets/hole/holefm.py, served at GET /api/codex-cli) is one stdlib-Python file that is both a CLI (`brief`, `team`, `goals`, `reels …`, `log …`, `files`, `get`/`post`) and an MCP server for Codex (`holefm.py mcp`, 10 tools), authenticated by the agency's Marketing API token (~/.holefm/token or HOLEFM_MARKETING_TOKEN). Marketing → Settings → Codex access now has five steps: skill, tool, token, Codex config.toml snippet (Copy), ask. The agency SKILL.md explains the tool; every agency instance gets both on the next provisioning run. Owner side: new Codex skill ~/.codex/skills/hole-fm-admin (agency instances, provisioning, health checks, how code reaches agencies, the kit, rules); hole-marketing-dashboard points to it. Also fixed: the sidebar's Settings item overlapped the "Engine active" pill on short windows.
- **Marketing tests, end to end (2026-10-14, later):** every Reel test (qualification, Stage A and later) opens a test panel instead of the old "Declared test state" form: setup line, the stage's numbers with a subtle "Edit numbers" for exceptions, your call (Qualify / One V2 / Replace, or Pass / Below target), checks, Mark failed (with a reason), and Reel cards that play each Reel's video with its stats; fields you fill are highlighted. "Assign from Zernio" picks Reels by account and period; Codex pre-assigns scheduled post ids (Codex skill `test-reels-tracking`, `core/test_reels.py`), `reels-read-sync.timer` polls Zernio hourly until each Reel is 72 h old and freezes it, and due fields become "Fill N stats" tasks plus a hole.fm push (HoleAI `/api/internal/marketing-push`, "Marketing reminders" in phone settings).
- **Marketing Today:** In progress / Planned / Failed filter on Tests (Today shows in progress only); Discard on accounts; Macro 3 done at 3 qualified accounts with each account in its own column and partial ticks (accounts reached / active accounts); "ICP × Position: when to change them" with the playbook's requirements, KPI failure counts, and draft → freeze versioning; bio-link tasks open Bridge links and tick off when the account's bridge page is published. Bridge page stats feed the Funnel (visits → link clicks, clicks → card clicks) and each test's own window. ICP & Position page with the doc's ICP-01 / POS-01 / BC-01 cards (Step 16–18 framework, edit/lock rules) and a short ICP × Position card on Today; Polaris wired from the chatting stats (HoleAI marketing-stats) with 14 / 30 days / all time and Maturing until mature; "What we're testing" grouped by stage. Account registry moved to `state/accounts.json` so deploys never drop accounts.
- **Agency accounts across chatting, Marketing and Generation (2026-10-14, live; 731 HoleAI tests + a throwaway-instance check; renamed from "creator accounts": one agency account manages many creators, and its Marketing and Generate are its own):** chatting and Generate were already one private workspace per agency account (own data, keys, fans, team, Vault). Marketing now matches: each agency account gets its own Marketing instance within ~2 minutes of being created (reels-expert tools/tenants/provision.py on hfm-provision.timer: /srv/hfm/tenants/<id>, unprivileged user hfm with no access to the owner's folders, own port / state / clean config with no owner data / .env with a workspace-only internal key); HoleAI's Marketing check names the instance and Caddy routes there (a client's own routing header is dropped). Its own Codex: Marketing → Settings → Codex access makes a token (owner of that agency account only, shown once, revocable) and downloads the skill (GET /api/codex-skill); the API covers the brief, Market research, Clusters, ECs, accounts, tests (/api/test-reels), goals, and data files with backups (/api/state-files) without touching code. Settings → Connections holds its own Zernio key. Also fixed: the Marketing app's listen queue was 5, so thumbnail-heavy pages dropped other requests (502s, a lost Goals save); now 512, and saves retry once. Still the agency's to add in its own HoleAI Settings: AI (OpenRouter), Stacked and WaveSpeed keys; Polaris for its account needs its Stacked creator id once connected. Not yet: Marketing inside one agency is still one creator's (ICP / Position / Brand Core, accounts and tests are not split per creator).
- **Marketing Goals + Team (2026-10-14, live; stress-tested 40 + 15 checks):** Goals page and Today "This week": each account's posting cadence (Account OS: 3 Normal + 2 Trial Reels and 3 Stories a day, 3 Carousels a week, on once qualified, editable) and monthly OKRs whose key results tie to metrics (output, pipeline, growth, money incl. new whales from HoleAI) and sit on the roadmap Macros ("Suggest key results for this Macro"); weekly targets are calculated, actuals count themselves (Zernio + a log for posts made outside it); behind pace → owner-labelled Today task + one Monday push. Settings → Team & roles (CEO, COO, AI; editable members, task owners, workflow, decisions); no members = no owner labels (other creators' accounts). Settings trimmed: technical cards under a closed Advanced section, debug card hidden. Account 2 (@scarlett.rose.i) Stage A declared on C2 (camp_0010, baseline 249 views / 191 reach); Today now asks AI to build and pre-assign its 9-Reel batch.
- **Marketing logic scan + stress test (2026-10-14, 40 checks on a sandbox copy with placeholder data, all pass; live):** Today's one thing no longer shows "Decision ready" after the owner's Pass calls or reads for failed tests (it says "2 of 3 qualified · 1 more needed", and the Macro 3 chip waits for 3); the hourly poller skips failed tests and discarded accounts (no reminders for dead tests); Stage A is now runnable: `python -m core.test_reels stage-a` freezes the preceding-nine baseline from the qualification Reels and declares the test with its checks set, typed-in Reels count as read, each Stage A test scores on its own Cluster and its own Reels (they used to collapse into the account's), a Stage A PASS moves the account to Production (the M4 tick fills), and Codex's commands pick the live account over an archived twin. Owner rule: Failed tests and discarded (archived) accounts still count as ICP/Position evidence. ICP/POS rules (desire test, Position = PVR, Polaris never) written into the A.I OFM Marketing doc (20K - NEW, Operator Workflow, ICP-01 tabs) and the Codex skills (new `hole-marketing-dashboard`, `test-reels-tracking`, `reels-expert`).
- **Marketing test cards move:** Codex's qualification readings were notes nothing scored; now a structured read (`POST /api/qualification-read`, scored in `core/reel_schedule.py`) drives the test cards, Today and the Codex brief. Codex's notes moved in: @scarlett.rose.i PASS (owner decision, 28.6% / 30%), @scatlett.isss.rose 15.1% on 2 of 9, @scarlett.isz.rose 24.1% on 6 of 9 (its 6 readings matched to posts by publish order and views). One 30% target (owner override; playbook 40%), the Macro 3 header waits until every account passes, tasks name the exact Reels missing reach (Codex, Zernio) or US % (owner), and accounts Zernio dropped show "reconnect or retire".
- **@scarlett.isz.rose reach from Zernio:** Reels #1 (20,311, Zernio's last good read 2026-10-10; Instagram now returns zeros for it) and #2 (570); combined reach 24,188.
- **@scarlett.isz.rose Reel #5 removed from Instagram** (logged-out check 2026-10-14: "Post isn't available" while Reel #3 loads): the read marks it removed, Codex no longer chases its reach, and once the last US % is in the card asks the owner to decide on the short sample.
- **Accounts 6 and 7 tests:** camp_0008 (@scarlett.t.rose, 507 reach) and camp_0009 (@rosescatlett, 967 reach) declared from their 9 published Reels in Zernio (Day 1 2026-10-10, New York time like the other tests), each with its read; both under the 3,000 reach floor so far.
- **Accounts 6 and 7** (@scarlett.t.rose, @rosescatlett) registered with their own Stacked links; the local reels-expert config.json now carries the full account list (Codex's deploy pushes it and would have dropped the 4 accounts added since 2026-10-03). AGENTS.md tells Codex how to save reads.

## Done 2026-10-13 (evening)
- **Marketing dashboard, playbook pass (reels-expert repo, same files on the PC and the VPS):** built from the A.I OFM Marketing doc (all 17 owner-listed tabs read). Sidebar Operate (Today, Tests, Reels, Accounts) · Grow (Funnel, Market, Strategy Clusters) · Studio (My Reels, Seedance, Reel Board). Today = the Macro 1–12 journey, the one thing to do next, qualification clocks, pipeline, reads, Polaris; Tests = Iterative OFM board by stage with each stage's rules; Reels = drafting pipeline + source rules; Accounts = mode / job / cluster slots / route. Codex reads the same record: `core/operating_state.py` → `GET /api/operating-state[?format=md]`, `python -m core.operating_state --live`, and "Copy for Codex" buttons (AGENTS.md updated). Relogin / AdsPower / publish-sync prompts removed (Zernio via Codex tracks). Reel Board in the dark hole.fm theme (generated `hole-dark.css`).
- **Telegram is a platform** (Platform picker → Telegram Mode): Management → Messages, Vault, Mass Messages, Telegram Settings; its own centers (Fan Center lists her Telegram fans with spend and sales; Creator AI Settings, Script Center and Custom Requests are her creator's).
- **Stacked create calls fixed:** Stacked requires an Idempotency-Key header on lists, mass messages, posts, tiers, promotions, paid links and tracking links; every one now sends it (test against the spec).
- **Lists in sync:** her Stacked lists and who is on them reach hole.fm right after a change and every 10 minutes, so a list's AI mode, aggressiveness and scripts apply to its fans.
- **Chat summary** (Tools panel): one cheap AI call for the last day, week or whole chat, saved on the chat.

## Done 2026-10-13 (afternoon)
- [x] **Telegram live:** Business connection read from Telegram when the "connected" event was missed; Telegram chats in auto mode; an empty pilot list = every chat once the 18+ channel is confirmed; Live sending on (owner). First live AI reply and a manual $15 PPV (blurred preview, "Unlock $15.00" button) reached the owner's alt.
- [x] **Telegram mode in Messages:** a Stacked | Telegram switch on her Messages page; the Telegram inbox sends text, media or PPVs from her DropFans vault (drop, blurred preview, Unlock button, in-page confirm); PPVs are tracked and unlock on sale; Telegram mass messages (one drop per fan).
- [x] **AI selling on Telegram (on, 2026-10-13: 42 of her 57 DropFans items described and approved; the other 15 could not be read by the vision model):** each chat only sees media its platform can send (DropFans on Telegram, Stacked on Stacked); Telegram card switch "AI sells PPVs from her DropFans vault" + approve all. **Owner:** turn it on and approve the items she may sell.
- [x] **Employee Management for real (server/team.ts, server/scopes.ts):** the dashboard's roles and permission keys are enforced route by route; assigned creators; real invite links (/invite/…); shifts from real use; messages and PPV sales per sender; nobody hands out permissions they do not have; removed = signed out, kept in the data.
- [x] **No placeholders:** the sample creators (…_demo_…) and sample team never show; Dashboard totals and analytics are her real pages only.
- [x] **Creator photo:** Creator Management → camera on her card; shown wherever her face or avatar shows.
- [x] **Marketing:** signs in with the HoleAI login (Caddy forward_auth → /__holeai/check; Marketing keeps its own password as a second lock); HoleAI theme, line icons and HoleAI buttons live. Note: while HoleAI restarts (a deploy) Marketing answers 502 for a few seconds.
- [x] **Custom requests:** checked live in a Playground chat on Scarlett: with custom videos off in her Content & limits the AI declines and nothing is flagged; the flag fires when customs are on.

## After launch (dashboard and growth)
- [x] Fan Center: AI cost per fan (Why panel); dormant list (2026-10-13: Engine activity -> Quiet fans, going quiet 3-29 days and dormant 30+, big spenders first); caption previews (item details -> Caption preview: 3 PPV captions in her voice from what is written, at a price).
- [x] Outreach and mass messages (2026-10-13): Stacked -> Mass messages -> Write it with AI (check-in, tease, promo or PPV caption; 3 drafts in her voice, a person sends). Who to message next (Quiet fans: next move per fan, a big spender gets a person, a buyer a new PPV, the rest a tease, dormant mass only; and the hour he usually writes).
- [x] Reply suggestions while chatting (owner 2026-10-13): the sparkles button in the inbox turns them on; Suggest replies writes 3 lines above the box in her voice, a tap fills the box, nothing is sent by itself (server/suggest.ts).

## Road to a complete system (owner 2026-10-19, after the doc audit; v106 live)
P0 - logic correctness (next connector release v107; operating_state.py / goals.py / reel_schedule.py are pinned):
- [x] Task engine: Test summary skips owner-FAILED Tests; no stale ASSIGN_TESTER_ROLE once Stage A exists; surface
      RECONNECT_OR_RETIRE as a task (camp_0005 @scarlett.is.rose, camp_0003 IG Main); a "write the lesson" task for every
      decided Test without one (camp_0004, camp_0007); one fresh-account readiness task instead of 5 duplicate profiles;
      goals: 0/42 Reels is not "on_pace", Key Results labelled Macro 4 while the current Macro is 3.
- [x] Unmeasurable USR: Instagram hides audience geography below a reach threshold (owner to give the number; config).
      Below it US% = "not measurable" (never 0, never a fill-in reminder, never a Gate 1 gap); owner calls without data are
      labelled "owner call - USR not measurable" and left out of cluster/scorecard USR averages (camp_0006's 2-of-9 USR
      currently pulls C5's 24.2%); reasons read "not measurable (low reach)" instead of "Organic US too low".
P1 - loops and data:
- [x] FBR cohort from the Chatting API (like repeat buyers): new subscribers per link, first PPV within 7 days, matured
      cohort only; then first_buyer_cvr and buyers_per_1m can be scored.
- [x] Gate 2: detect restricted / dropped accounts (Zernio account errors, feed gone, IG status) and raise a task.
- [x] Connector tools for the attention baseline (propose / freeze, owner-approved) so Dot can run it; today only core.
- [x] holefm_weekly_digest reads usr / clusters / gate1 / variables natively (today via bridge_loops_status).
- [x] Lessons feed the next brief: Dot drafts the next Test from approved lessons + cluster evidence + positive USR library.
- [x] EC/RV ids enforced from reel_cards through hand-off and publication (no unmapped Test Reels again).
- [ ] Verify the Gemini (Stage B) analyzer path on a real Stage B Reel; optional NVIDIA Nemotron side-by-side (~US$0.006).
- [x] Profile visits: owner dropped Zernio (2026-10-19); Dots type them from Insights daily.
- [x] (2026-10-19, v109) Chatting Tests for first PPV / repeat buyers in marketing_test_next_steps; USR/PVR repair draft
      builder (same ECs, 9 new RVs, declaration + bridge_draft_job draft); US package = Outfit/Background/Presentation only;
      Gate 2 Account Status button on Accounts; dot CHANGELOG (docs/CHANGELOG.md, skill dot-changelog); playbook .10.
- [x] Connector write tool for Account Status (today Accounts page / dashboard API only).
- [x] Repair draft for Production USR repairs (PROD_USR_REPAIR has no draft yet).
- [x] Scale calculator built (next_test.scale_plan; needs_data until a mature 30-day cohort). Owner limits later.
- [x] (2026-10-19, v110) Owner decisions set (100 reach, PVR -> Stage B, 1 of 2, 6 Reels, decide 72 h after the last Reel);
      next-steps routing fixed for every evaluator outcome (audit items 1-9); brief_inputs from lessons; Production USR
      repair draft; marketing_account_health_record; bridge lineage guard; Zernio bug report drafted (docs/).
- [x] Repair cap 18 Reels per candidate enforced; funnel per-1M checks (subs/1M, buyers/1M, NET) in the funnel loop.
- [x] Next steps for Formal Repair and carousel lanes; Today tasks show marketing_test_next_steps (today only Dot reads them).
- [x] Production Health rows: PVR missed across clusters -> positioning; 3-4 ECs miss -> account vs cluster; new version at 40.
- [x] Positioning review reachable (nothing writes completed_pvr_failed_clusters); cluster ranking portfolio balance.
- [x] Gate 1 reconciliation (Instagram = link = platform), not only "a link is mapped".
- [x] Zernio profile visits: dropped by the owner (2026-10-19); Dots type them from Insights daily.
P2 - housekeeping:
- [ ] Test drift: Marketing 4 failures + 39 errors (pre-existing), HoleAI tests/desktop.test.ts.
- [ ] Revoke superseded long-lived connector sign-ins; remove world-write on state files; drop the dead sslip.io route.
- [ ] Later (owner): SSH key-only login, nightly backups for Marketing / Self / bridge / connector.
Owner actions: EC ids for camp_0007 Reels 4, 6, 7, 8; roles for C3-C6, C8-C11;
the IG geography reach threshold; the first production batch on vps-worker.

## Feedback loops: make them learn faster (owner 2026-10-19: "i care about feedback loops efficiency")
- [x] **Test lesson skill for Dot** (2026-10-19): skill `test-lesson-analysis` (reels-expert docs/test-lesson-analysis.md)
      recomputes USR, checks coverage, classifies incomplete / weak / confounded / clear, drafts the lesson; recorded with
      marketing_test_learning_note only after the owner approves.
- [ ] **Lessons for the 2 decided Tests** (camp_0004, camp_0007): owner asks Dot to run the skill and approves each.
- [x] **Profile visits (owner dropped Zernio 2026-10-19; Dots type them daily):** Zernio reports 0 profileViews for every Reel since ~2026-10-10 while Insights shows real visits
      (owner checked 2026-10-19). Typed by the owner with Dot alongside US%; draft a bug report to Zernio for the owner to send;
      re-enable auto once a few Reels match Insights.
- [x] **USR loop in the loops dashboard and Monday digest** (2026-10-19): Marketing /api/loop-status feeds the bridge loops
      areas usr / clusters / gate1 / variables; skill hole-fm-loops 2026-10-19.6. The engine scorecard was never broken
      (route is /bridge/api/scorecard; the audit probed the wrong path).
- [x] **Reel variables analyzer** (2026-10-19, core/reel_observation.py): one Reel per EC, ONLY on request (Dot quotes, owner
      approves, connector v105 queues, host runner reels-observe.path runs), Qualification + Stage A local Codex/Claude on dense
      ffmpeg frames + local whisper (free), Stage B Gemini (~US$0.06/EC). Flags UNDECLARED_CHANGE / SOURCE_FIDELITY_BREAK.
- [x] **Test -> cluster evidence** (core/cluster_evidence.py), **declared Test variables** (core/test_variables.py), **Gate 1**
      (core/tracking_check.py); 9 connector tools in v105; skill loop-operations; dot playbook 2026-10-19.9 section 10; worker
      OWNER_OVERRIDES section 5 (bridge instruction pin updated).
- [x] **Read signals:** replays from Zernio, non-follower reach typed, sends/saves/replays per 1,000 and non-follower share;
      attention = Views >= 1.5x baseline + skip <= 40% (3-second watch not typed) - native files shipped pinned in v105.
- [ ] **Owner decisions waiting:** 7 cluster level changes (C1 C3 C5 C6 C8 -> MARKET VALIDATED, C2 -> TESTING, C10 -> PROMISING),
      primary roles + seven-criteria for all 11 clusters, declare camp_0010/camp_0011 variables, Codex sign-in on the VPS
      (reels account), Gate 1 FAIL on @scarlett.is.rose (Zernio dropped it).
- [x] (owner skipped 2026-10-20) **EC mapping on Test Reels:** camp_0007 has 4 of 8 Reels without an EC id; the factory must keep reel_cards ids to posting.
- [x] **Lessons feed the next brief:** approved Test lessons and the positive USR library as the default inputs when Dot drafts
      the next Test.
- [ ] **First real batch on vps-worker** (owner): without runs, Reels production and creative outcome have nothing to learn from.

## Reliability (audit 2026-10-19)
- [x] Marketing write worker refused to start after Contabo's kernel-patch host reboot: systemd printed IPAddressDeny in a
      different order, so the pinned effective-policy hash no longer matched. Re-recorded (backup-ipdeny-order-*); all workers up.
- [x] **Durable fix (v105, 2026-10-19):** launch.effective_policy sorts set-valued properties; survived 3 worker restarts.
- [ ] Nightly encrypted backups for Marketing state, Self data, bridge state, connector private and configs (only HoleAI today).
- [ ] SSH key-only login; AdsPower and noVNC ports closed to the internet (owner approval needed).
- [ ] Revoke superseded long-lived connector sign-ins; remove world-write on campaigns.json and state logs; drop the dead
      sslip.io Caddy route.
- [ ] Test drift: Marketing 6 failures + 37 errors (gpt_image_edit config, funnels.profile, old 40-vs-30 target), HoleAI
      tests/desktop.test.ts.

## Agency Reels Factory (other organizations; owner 2026-10-19: "when we have time")
Today Reels Factory, the dot bridge, its job tools and paid generation are ours only (Vincent + Elle). Agency accounts
(e.g. Lily, tenant 7cd6a23a) get their own Marketing + shared skills on hole.fm, nothing else. To give an agency the
same Reels Factory, they bring their own dot/Codex/Claude and their own WaveSpeed key (owner decisions 2026-10-19). ~13-19 h.
- [ ] **Per-agency bridge:** own bridge instance or state (own port, state dir, tokens, approvals by the agency owner),
      reading THEIR Marketing (e.g. 127.0.0.1:8771 with the org token), never main 8765 or our HoleOS.
- [ ] **Their worker:** runs on their own PC or server with their own Claude Code / Codex login (onboarding kit via the
      existing /bridge/agency/<token>/ files), never on our vps-worker.
- [ ] **Their generation:** their own WaveSpeed key from HoleAI tenant keys (Setup page), own ledger and US$30-per-task
      cap; never our balance or our Kling.
- [ ] **dot bridge tools per tenant:** route by principal.tenant like org_candidate (connector), agency playbook copy
      without our owner rules; Reels Factory tab in their Marketing points at their board.
- [ ] **Leak tests:** an agency can't see or send to our jobs, PCs, board, files or spend, and we can't touch theirs.

## Done today (2026-10-12)
- [x] **Flag 56:** a script aimed at Stacked's "All Members" sold to nobody (no fan record carries a system list). System lists now match by meaning: All Members = every subscriber (a test fan too), Following Only = free followers (Fan.subscriber from Stacked member status). "u from around here?" never again: she is online (planner wording + check). Flag 55: a deferred PPV is built toward, never "maybe later"; selling, she is home
- [x] **Scarlett's voice lines filled from her real chats** (tools/eval/voice-fill.ts, judge $0.0006): 54 → 69, every thin moment topped up from her playbook; her existing lines untouched; lines never printed. Still thin: Negotiating 1 (her chats have no standalone haggle lines), Pout 2, Saying no 2: owner to write 3–5 each
- [x] **Owner QA counts for every creator ("yes update that widely"):** 👍 replies and "what I'd send" lines from any creator's chats are examples for all of the owner's creators, her own first; lines naming another creator's private details stay with her. Scarlett went from 0 to 74 (21 lines, 53 liked). Playground: a scripts-only creator's test chats start without placeholder PPVs (they also switched auto-select on)
- [x] **Rule scan before launch (owner: "actually think"):** five conflicts against the owner's own rules, each proven with a probe, fixed and tested (tests/rule-conflicts.test.ts): price complaints ("not worth it") went to the complaint path with a team alert instead of her hold; a later script's free pic went out on "hey" after he came back; a calm fan's ignored PPV never counted as let go, so his script and his tries per fan type never came (and no wrap-up); a late haggler could lose his deal to that timer; venting about his boss ("frustrated") sent a complaint alert
- [x] **Script steps go out on pacing whatever the chat's heat** (owner: "doesnt it follow the scripts and initiate"): the heat rule only limits what the AI picks itself. Luna's QA items have no heat, which is why QA never showed it; Scarlett's explicit-only script would have stalled for flirty and chatty fans
- [x] **Launch is scripts only (owner):** Scarlett's automatic PPV selling (vault auto-select) off on QA; an order none of her script items has is a custom request, never her next script step (CUSTOM_ORDER, server/rules.ts); a catalog question still follows pacing
- [x] **Owner: Luna's settings are the sweet spot.** Scarlett on QA got Luna's selling settings (Aggressiveness, pacing, ladder, negotiation, vault auto-select, texting, quiet hours); her content limits and persona stay hers. Launch order: docs/LAUNCH-TONIGHT.md
- [x] Reference snapshots, demo pages and their images need a sign-in (static files)
- [x] **Script step prices:** Free is a toggle; Free off with no price ("Auto") takes the Funnel steps for each fan (his place on the ladder, then the next step up); old $0 steps stay free. Playground Test settings → Him → Spent on her page
- [x] **Script checker** (tools/eval/script-check.ts, $0): the mechanics half of 3b (saved steps, windows, lists, delays, re-sends, stalls, one at a time, a QA chat with --chat)
- [x] **Negotiation flow (owner design):** haggle signals; holds by Aggressiveness, then "just for u" halfway; one final price, never lower; 40% max; everyone; Luna on QA moved to the new defaults
- [x] Stacked vault syncs when opened (Vault page, chat media button, Script Center picker), at most once a minute; no timer
- [x] **Turns, not messages:** his whole turn is read as one
- [x] **Rapport:**
  - a hook every reply;
  - one real question, no echo questions;
  - one thought per bubble, bubbles 8–20 s apart;
  - no name until she knows it;
  - the Rapport stage until he warms up.
  - **Approved.**
- [x] **Second thoughts** about 15 s later. **Approved.** Texting in bursts. **Approved.**
- [x] **Memory:** notes on him every message; rapport done at 3 facts, then she opens a clear flirt
- [x] **First PPV, dynamic per fan** (warm enough, Aggressiveness); warm fans skip script delays
- [x] **Sexting:** her explicit lines are used (4 → 259); sext-back tactic
- [x] **Captions:** judged hers 42% → 73%, no "sent u a peek"; the thank-you reacts to the set; no VIP pitch after a buy
- [x] **Brain backup route,** 25 s timeout, logging fixes
- [x] Like/Flag on replies, hover-for-stage, new Why panel (Playground and real-fan inbox)
- [x] Real dashboard synced; Scarlett Rose trained (75 chats, 30 QA lines, playbook of 1,577)
