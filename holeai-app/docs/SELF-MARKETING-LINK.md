# Self Transcendence ↔ hole.fm Marketing

Status: **built and live** (2026-10-15). Owner decision: the business is **shown, not copied**. Marketing decides and measures
(automatic); Self is where a person plans (manual). They meet only where the person chooses to add something.

## What people see
- A **hole.fm Business** panel (clearly marked "Automatic", collapsible) on: Tasks & Projects → Quarters (War map: Macro, the one
  thing, KPIs, objectives, tasks), This week / Backlog (business tasks), Projects (Macro + objectives); the Goals, Input goals,
  Metrics, Projects and Tasks databases; and the KPIs & metrics page.
- Each item has an optional **Add** button: KPI → Metric or Goal, objective → Goal, Macro → Project, task → My task. Added items
  show "In your plan".
- Tasks have **Mine / Everyone**. "Mine" = the Marketing team member whose HoleAI login (Marketing → Settings → Team & roles) is
  yours; tasks with no login go to the agency owner. Codex / AI tasks never show.

## What keeps added items honest (server, src/server/holefm.ts)
- A metric added from a KPI gets the period-to-date reading every day (`source: hole.fm`, one reading per day, updated in place).
- A goal added from a KPI keeps Marketing's target.
- A task added from Marketing is marked **Done** by itself when Marketing clears it (Marketing tasks clear when their data is fixed;
  ticking them in Self does not fix the data).
- Every added item carries `holefmRef` so it is updated, never duplicated. Nothing in Self ever writes to Marketing.

## Who and how
- One connection per organization (= HoleAI agency account): an owner or admin pastes a Marketing API token (Marketing →
  Settings → Codex access) on Self's Organization page; it is stored encrypted for that organization.
- Only people with HoleAI's Marketing mode see the business; chatters and Personal-only accounts don't.
- Marketing side: `GET /api/business-view` (reels-expert core/business_view.py): Macro, the one thing, week cadence KPIs, month key
  results, objectives, people's tasks with owner, login and can_close.

## Tests
Transcendence `tests/server-business.test.ts` (connect, access, mine, readings, cleared tasks) with a fake Marketing.
