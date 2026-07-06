# Gmail & Calendar Agent

AI agent that scans a Gmail inbox for free-text meeting requests, understands
them with Claude, checks Google Calendar availability, and either books the
event or replies declining it — built for the L08 bonus assignment
(Dr. Yoram Segal).

## What the agent does

1. **Connect** to the user's own Gmail account and Google Calendar via
   OAuth 2.0 (token-based; see [Google OAuth setup](#1-google-oauth-gmail--calendar-api-access)).
2. **Scan** the inbox for messages from the last 2 days that haven't
   already been handled (see [dedup](#duplicate-handling-protection) below).
   Only the first page of results is fetched, up to `MAX_MESSAGES_PER_RUN`
   (50 by default, see `config.py`) — if your inbox has more unprocessed
   candidates than that in the lookback window, a warning is logged and you
   should either raise that limit or run the agent more often.
3. **Filter** out obviously automated senders (`no-reply@`, `notifications@`,
   ...) as a cheap first pass, before spending an LLM call on them.
4. **Classify** with Claude: is this a genuine, free-form meeting request —
   not a formal Calendar Invite attachment, not a newsletter, not a receipt?
   Detection relies on the model's understanding of natural language, not
   keyword matching — the assignment notes that rigid rules alone only
   catch ~40% of real cases.
5. **Extract** with Claude, when it is a meeting request:
   - date
   - time
   - meeting duration (if stated)
   - location
   - participants / email addresses mentioned
   - meeting topic/subject
6. **Validate**: date and time are mandatory. If either is missing, the
   agent doesn't guess — it replies asking the sender to clarify, and logs
   the outcome clearly instead of silently dropping the email.
7. **Check availability** on the primary Google Calendar via a freebusy
   query, always performed *before* creating anything.
8. **Act**:
   - Slot free → create the Calendar event (with valid attendee email
     addresses attached, if any were extracted).
   - Slot busy → reply in the same email thread that the meeting can't be
     scheduled.
9. **Label** the message `gcal_agent_processed` once handled, so re-running
   the agent never processes the same email twice.

Any error on a single email (LLM/JSON parsing failure, Calendar API error,
malformed address, ...) is caught and logged — it never crashes the whole
run, and that message is simply retried on the next run.

See [PRD.md](PRD.md) for requirements and design decisions, [PLAN.md](PLAN.md)
for the architecture/data-flow diagram, and [TODO.md](TODO.md) for the setup
checklist and open items.

## Portability — this is not tied to one Gmail account or one machine

Nothing in the source code hardcodes a Gmail address, a file path specific
to any one computer, or a fixed timezone. Every account-specific value
comes from local, `.gitignore`d files:

- `credentials.json` / `token.json` — whichever Google account you
  authenticate with when you run the agent.
- `.env` — your own `ANTHROPIC_API_KEY`, and optionally your own
  `CLAUDE_MODEL` / `LOCAL_TIMEZONE` overrides.

A different team can clone this repo, drop in their own `credentials.json`
and `.env`, and run it against their own Gmail account without touching a
single line of code.

## Prerequisites

- Python 3.10+
- [uv](https://astral.sh/uv) for dependency management and running scripts
- A Google account with access to Google Cloud Console (to create the
  OAuth client below)
- An [Anthropic API key](https://console.anthropic.com/)

## Duplicate-handling protection

The inbox query used by `list_recent_inbox_messages` excludes messages
already carrying the `gcal_agent_processed` Gmail label
(`-label:gcal_agent_processed`). After the agent takes a final action on a
message — booked, declined, clarification requested, or determined "not a
meeting" — it applies that label via `gmail_client.mark_processed`. If an
error occurs mid-processing, the message is left unlabeled and retried on
the next run instead of being silently skipped forever.

## Project layout

```
src/gmail_calendar_agent/
  config.py            all tunables: scopes, lookback window, mandatory
                        fields, CLAUDE_MODEL / LOCAL_TIMEZONE (env-driven,
                        with sane fallbacks), processed-label name
  auth.py               Google OAuth (credentials.json + token.json)
  gmail_client.py        inbox read (text/plain + HTML fallback, tolerant
                          base64url decoding), in-thread replies,
                          gcal_agent_processed label management
  calendar_client.py     freebusy check + event creation + attendee
                          validation + explicit timeZone handling
  classifier.py           Claude-based meeting detection & structured
                          extraction, tolerant JSON parsing
  agent.py                end-to-end orchestrator, step-by-step logging,
                           per-email error isolation
scripts/verify_setup.py OAuth smoke test
tests/                  sample emails + unit tests (mocked Google/Anthropic calls)
```

## Setup

### 1. Google OAuth (Gmail + Calendar API access)

Follow **Appendix A** in the assignment PDF to:
1. Create/select a Google Cloud project.
2. Enable the **Gmail API** and **Google Calendar API**.
3. Configure the OAuth consent screen (Audience → External, add yourself as a **Test user**).
4. Create an OAuth Client of type **Desktop app**, download it, and save it
   as `credentials.json` in this repo's root.

> **Never commit `credentials.json` or `token.json`.** Both are already
> excluded in `.gitignore`. If either is ever committed, rotate the
> credential in Google Cloud Console immediately.

### 2. Configure `.env`

```bash
cp .env.example .env
```

Then edit `.env`:

| Variable | Required | Meaning |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Your Claude API key. |
| `CLAUDE_MODEL` | No | Overrides the model used for classification/extraction. Falls back to `claude-sonnet-5` in code if unset. |
| `LOCAL_TIMEZONE` | No | IANA timezone (e.g. `Asia/Jerusalem`, `Europe/London`) used to interpret extracted meeting times and to set the Calendar event's `timeZone`. Falls back to `Asia/Jerusalem` in code if unset — change it to your own timezone when deploying for a different team/account. |

### 3. Install dependencies (uv)

```bash
# install uv if you don't have it
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"   # Windows
curl -LsSf https://astral.sh/uv/install.sh | sh                                       # macOS/Linux

uv sync --extra dev
```

(On Windows, `tzdata` is installed automatically as a dependency — Windows
doesn't ship the IANA timezone database that Python's `zoneinfo` needs to
interpret `LOCAL_TIMEZONE`.)

### 4. Verify the OAuth setup

```bash
uv run scripts/verify_setup.py
```

A browser window opens for Google consent on first run; afterwards
`token.json` is cached. This should create one Gmail draft and one Calendar
event ~4 hours from now — confirming both APIs and the OAuth client work
before running the full agent.

### 5. Run the agent

```bash
uv run gmail-calendar-agent
```

Every step is logged, so a single run's output tells you exactly what
happened for each email — how many were scanned, which one was flagged as
a meeting invite, what got extracted, whether the slot was free or busy,
whether an event/reply was created, and whether it was marked processed:

```
2026-07-06 10:00:01 [INFO] gmail_calendar_agent.agent: Scanned 3 unprocessed inbox message(s) from the last 2 day(s).
2026-07-06 10:00:02 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com: classified as meeting_invite=True (confidence=0.95): explicit time and date given
2026-07-06 10:00:02 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com: extracted date=2026-07-07 time=14:00 duration=30 location=small conference room participants=[] topic=Quick sync
2026-07-06 10:00:03 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com: calendar slot 2026-07-07 14:00:00+03:00 -> 2026-07-07 14:30:00+03:00 is FREE
2026-07-06 10:00:03 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com: calendar event created (id=abc123, link=https://calendar.google.com/...)
2026-07-06 10:00:03 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com -> booked (event abc123, https://calendar.google.com/...)
2026-07-06 10:00:03 [INFO] gmail_calendar_agent.agent: [18f2a...] 'Quick sync?' from dana.levi@example.com: marked as gcal_agent_processed
2026-07-06 10:00:05 [INFO] gmail_calendar_agent.agent: [9ab31...] 'Catching up' from yossi@example.com: classified as meeting_invite=True (confidence=0.8): informal meeting request
2026-07-06 10:00:05 [INFO] gmail_calendar_agent.agent: [9ab31...] 'Catching up' from yossi@example.com: missing mandatory field(s) ['time'], sending clarification request
2026-07-06 10:00:06 [INFO] gmail_calendar_agent.agent: [9ab31...] 'Catching up' from yossi@example.com -> declined (missing fields: ['time'])
2026-07-06 10:00:07 [INFO] gmail_calendar_agent.agent: [c771e...] 'Your order shipped' from receipts@store.com: classified as meeting_invite=False (confidence=0.98): shipping notification, not a meeting
2026-07-06 10:00:07 [INFO] gmail_calendar_agent.agent: [c771e...] 'Your order shipped' from receipts@store.com -> skipped (not a meeting invite: shipping notification, not a meeting)
```

### 6. Run tests

```bash
uv sync --extra dev
uv run pytest
```

Most tests (Gmail body parsing, threading headers, label handling, calendar
freebusy/attendee validation, JSON-fence stripping) run against mocked
Google/Anthropic clients and need no credentials at all. The 4 tests in
`tests/test_classifier.py` call the real Claude API and are skipped
automatically if `ANTHROPIC_API_KEY` isn't set.

## Example test email

`tests/sample_emails/meeting_invite_clear.txt`:

```
From: dana.levi@example.com
Subject: Quick sync?

Hey,

Do you have 30 minutes tomorrow at 14:00 to go over the Q3 numbers?
Happy to hop on a call, or we can meet in the small conference room.

Thanks,
Dana
```

Expected result: classified as a meeting invite, extracted as
date = tomorrow's date, time = 14:00, duration = 30 minutes, location =
"small conference room", topic = "Quick sync". If the calendar slot is
free, this creates a Calendar event; if busy, it sends a decline reply in
the same thread.

See `tests/sample_emails/` for two more categories used to validate the
classifier: a meeting invite with no stated time (should trigger a
clarification reply, not a guess), and non-meeting emails (a shipping
receipt and a newsletter) that must never be scheduled.

### Example meeting-invite email (Hebrew)

```
מאת: dana.levi@example.com
נושא: אפשר לדבר?

היי,

יש לך 30 דקות מחר בשעה 14:00 לדבר על התקציב לרבעון הבא?
נוח לי גם בטלפון וגם פנים אל פנים במשרד.

תודה,
דנה
```

Expected result: מזוהה כהזמנה לפגישה (`is_meeting_invite=true`), עם תאריך =
מחר, שעה = 14:00, משך = 30 דקות (ברירת מחדל, לא צוין), מיקום = "במשרד",
נושא = "אפשר לדבר". אם הזמן פנוי ביומן — נוצר אירוע; אם תפוס — נשלחת תשובה
במייל שאי אפשר לקיים את הפגישה.

## What to screenshot for submission

1. Google Cloud Console showing **Gmail API** = `Enabled`.
2. Google Cloud Console showing **Google Calendar API** = `Enabled`.
3. A terminal run of `uv run scripts/verify_setup.py` completing
   successfully (draft + event created, OAuth working).
4. A terminal run of `uv run gmail-calendar-agent` showing the full log:
   how many messages were scanned, which one was classified as a meeting
   invite, what was extracted, and the final action taken.
5. The actual email that was read and classified (open in Gmail).
6. The Google Calendar event created from that email.
7. The reply email sent when the slot was busy or details were missing
   (shown inside the original Gmail thread, proving it replied in-thread).
8. The `gcal_agent_processed` label visible on a handled message in Gmail.
9. A second run of the agent over the same inbox window showing 0 messages
   reprocessed (proving no double-handling).

## Security

- `credentials.json` (OAuth client) and `token.json` (personal refresh
  token) are machine-local secrets and are `.gitignore`d — do not upload
  them to GitHub under any circumstances.
- `.env` (Anthropic API key) is likewise `.gitignore`d; only `.env.example`
  is committed.
- `.venv/` and `__pycache__/` are also excluded via `.gitignore`.
