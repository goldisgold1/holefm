# HoleAI: Terms of Service and Data Processing Agreement (DRAFT)

> **Draft for lawyer review. Not legal advice and not ready to sign.** Written 2026-10-13 from how HoleAI actually works, so a
> lawyer can turn it into the real documents. Everything in [brackets] is a decision or a fact the owner and the lawyer fill in:
> the company, the governing law, prices, liability caps. Sections marked **(check)** are where the lawyer's judgement matters most.

## Part A: Terms of Service

### 1. Who and what
- **Provider:** [Company legal name, registration number, address] ("HoleAI", "we").
- **Customer:** the creator or agency that opens a HoleAI creator account ("you").
- **The service:** software that drafts and sends chat replies, paid messages (PPVs), check-ins and mass messages in your voice,
  on the platforms you connect (for example Stacked, Telegram, DropFans), plus the dashboard to watch, approve, change or stop it.
- **Adults only.** The service is for adult creators on adult platforms. You must be 18+ (or the age of majority where you live)
  and so must every fan the service talks to. **(check)** platform age verification is relied on; HoleAI does not verify fans itself.

### 2. Your account
- Each creator account is a separate, private workspace. Its data is never visible to another account.
- You are responsible for your logins, your team's logins and what your team does in the dashboard.
- You connect your own platform accounts and, where the service asks, your own AI key. You must have the right to do so under
  each platform's terms.

### 3. How the AI acts for you
- Replies are written by AI models in your style from your settings, your voice lines and your chats. You choose what it may sell
  (your vault items, prices, scripts, pacing, negotiation limits) and can pause it, take a chat over or stop everything at any time.
- **Disclosure (check):** where a platform or a law requires that fans are told messages are AI-assisted, you must make that
  disclosure (for example in your profile or the platform's labels). The AI never claims to be a human when sincerely asked.
- The AI has hard limits that you cannot switch off: no meeting fans, no contact off the platform, no minors, no non-consent,
  no content you have not approved, no prices outside your settings. Unsafe chats go to a person.
- You stay responsible for your content, your prices and your obligations to fans and platforms. **(check)** the allocation of
  responsibility for AI-written messages (who is the "speaker" towards the fan).

### 4. Acceptable use
You must not use the service to: deceive fans about what they buy; sell content you do not have the rights to or that is illegal;
target minors; harass; collect fans' contact details for use off the platform; break a platform's terms; or get around the
service's safety limits.

### 5. Fees
- [Plan, price, billing period, what counts as usage.] AI model costs: [included up to X / billed at cost / your own key].
- [Taxes, late payment, price changes with N days' notice.]

### 6. Availability and support
- [Target availability, maintenance windows, support channel and hours.] The service depends on third parties (platforms, AI
  providers, hosting); their outages are outside our control.

### 7. Intellectual property
- You keep all rights in your content, voice lines, persona and chats. You give us a licence to use them only to run the service
  for you.
- We keep all rights in the software and the shared "base" (prompts, selling logic, settings templates). The base never contains
  your text (see Part B, section 7).

### 8. Liability **(check)**
- [Liability cap, exclusions (lost profits, platform account actions), what is never excluded by law.]
- The AI can make mistakes. You are expected to watch the dashboard and use the review, pause and takeover tools.

### 9. Term and ending
- [Term, notice period.] When the account ends you can export your data for [30] days; then it is deleted from the live system and
  from backups within [N] days (backups are kept for 30 days; see Part B, section 9).

### 10. Law and disputes
- [Governing law, courts or arbitration, consumer-law carve-outs if any customers are consumers.]

## Part B: Data Processing Agreement (GDPR Article 28) **(check: whole part)**

### 1. Roles
- **You are the controller** of your fans' personal data (names, usernames, messages, purchases, notes). **We are your
  processor** and act only on your documented instructions: these terms and your settings in the dashboard.

### 2. What data, whose, why
| Data | Whose | Why |
| --- | --- | --- |
| Messages, photos fans send, timestamps | Fans | Reading and answering chats |
| Name, username, nickname, team notes, facts he tells (job, city, plans) | Fans | Personal replies, memory, follow-ups |
| Purchases, tips, prices, spend | Fans | Selling within your limits, analytics |
| Your persona, voice lines, vault descriptions | You | Writing in your voice |
| Team members' names, logins, activity | Your team | Access control, shift and send stats |

Special categories: fans may mention health or sexual life. **(check)** legal basis; HoleAI stores such facts "with care" (never
brought up unless the fan does) and the team can delete any fact.

### 3. Sub-processors
| Sub-processor | What it does | Where | Notes |
| --- | --- | --- | --- |
| [VPS host, e.g. provider name] | Hosts the service and the database | [Country] | Encrypted connections; server access by key only |
| OpenRouter and the model providers it routes to | Writes and checks replies, reads photos fans send | [US / various] | Requests sent with **data collection denied**; routes can be pinned to chosen providers |
| Stacked, Telegram, DropFans | The platforms you connect | [Their regions] | Your accounts with them; their own terms apply |
| Google Drive (the owner's account) | Encrypted nightly backup | [Google region] | Encrypted on our server before upload; Google cannot read it |
We tell you [N] days before adding or changing a sub-processor; you may object.

### 4. Security
- HTTPS everywhere; passwords hashed; API keys stored encrypted with a separate key; workspaces separated per account;
  role-based team permissions; audit log of actions; nightly backups, encrypted off the server.
- [Incident response, staff access policy, penetration testing if any.]

### 5. Breaches
We notify you without undue delay, and within [48] hours, of a personal data breach affecting your data, with what we know.

### 6. Fans' rights
We help you answer access, correction and deletion requests: the dashboard shows and edits what is stored about a fan; deletion on
request within [N] days.

### 7. The HoleAI base and anonymous numbers (opt-in)
- **The base never contains your text.** Prompts and selling logic are ours; your voice lines, chats and persona stay in your
  workspace and are used only for your account.
- **Optional sharing (off by default):** you may choose, in your Settings ("Help improve HoleAI"), to share anonymous numbers from
  your chats: how often each price band sells, heated turns before a buy, time to unlock, how often deals sell. Only counts leave
  your workspace, only once you have 5+ real fans and 10+ paid messages, and they are only ever shown pooled from 3 or more
  accounts. Never messages, names, fans, media or a single sale. You can switch it off any time; numbers already pooled are not
  personal data. **(check)** that this is anonymisation (not pseudonymisation) under GDPR Recital 26, and whether opt-in in the
  product is enough or a clause is needed.

### 8. International transfers **(check)**
Where data leaves the EEA/UK (for example to AI providers in the US): [Standard Contractual Clauses / UK addendum / the
provider's adequacy status].

### 9. Retention and deletion
- Live data: while your account is active. Backups: 14 days on the server, 30 days encrypted off the server.
- On termination: export for [30] days, then deletion from the live system; backups age out within 30 days.

### 10. Audits
[Information we provide on request; audit rights; costs.]

---
**Open questions for the lawyer:** company and governing law; consumer vs business customers; disclosure duty for AI-assisted
messages per platform and per country; whether fans' sexual-life data needs an explicit basis; the anonymisation test for
section 7; transfer mechanism for US AI providers; liability cap.
