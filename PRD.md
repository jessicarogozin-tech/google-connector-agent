# PRD — Gmail & Calendar Agent

*Bonus assignment L08 (Dr. Yoram Segal) — Gmail & Calendar AI Agent.*

## 1. Problem

A user receives meeting requests as ordinary, free-form email text (not
formal `.ics` / Calendar Invite attachments) — e.g. "can we sync tomorrow
at 3?". Reading every email, cross-checking the calendar, and replying by
hand is repetitive. The agent should do this automatically for one Gmail
account.

## 2. Goal

Given the signed-in user's own Gmail account, the agent must:

1. Scan the inbox for emails received in the last 2 days that haven't
   already been handled in a previous run.
2. Identify, using free-language understanding (not keyword rules alone),
   which of those emails are genuine meeting requests.
3. Extract meeting details from the email body using an LLM: date, time,
   duration (if stated), location, participants/email addresses, and
   meeting topic.
4. Check the user's Google Calendar for availability in that slot.
5. If free → create the event on Google Calendar (with valid attendee
   addresses attached, if any were extracted).
6. If busy → reply to the sender, in the same email thread, that the
   meeting can't be scheduled.
7. If date or time is missing → reply asking for clarification instead of
   guessing, and log the outcome clearly.
8. Mark the email as handled (Gmail label) so it is never processed twice.

## 3. Scope

- **In scope:** one Gmail account, Gmail + Google Calendar APIs only,
  OAuth 2.0 (token-based) authentication.
- **Out of scope:** Outlook or any non-Google mail account, bank/other
  OAuth integrations, multi-account support, recurring events, timezone
  negotiation across participants.

## 4. Design decisions (per assignment's "Design Guidelines" section)

| Question | Decision | Rationale |
|---|---|---|
| Email missing date or time | Both `date` and `time` are **mandatory fields**. If either is missing, the agent does not guess — it sends a clarification reply and does not book anything. | Guessing a wrong time is worse than asking; matches the assignment's explicit prompt to define an own policy here. |
| Meeting-invite detection | Free-language LLM classification (Claude), not rigid keyword/regex rules, with a cheap rule-based prefilter that skips obviously automated senders (`no-reply@`, `notifications@`, ...) before spending an LLM call. | The assignment states rigid rules alone catch ~40% of real cases; combining rules + LLM is the real detection power. |
| Missing duration | Defaults to 30 minutes if the email doesn't state one. | Reasonable default for a "quick sync"-style request; documented, not silently assumed. |
| Busy slot | Agent replies declining and asks the sender to propose another time; it does not auto-suggest alternatives (v1 scope). | Keeps v1 simple; listed in TODO.md as a future enhancement. |
| Preventing duplicate handling | A Gmail label `gcal_agent_processed` is applied to every message once a final action is taken (booked / declined / clarification-requested / not-a-meeting). The inbox scan query excludes messages already carrying that label. | Assignment explicitly requires the same email is never processed twice, even if the agent is run repeatedly (e.g. on a schedule). |
| Extracted participants that aren't valid emails | Only extracted strings that pass a basic email-address regex are added as Calendar attendees; plain names are dropped. | The LLM may extract "John" as a participant without an address — Calendar attendees requires actual email addresses. |
| One bad email breaking the whole run | Errors during classification, JSON parsing, or Calendar API calls are caught per-message and logged; the message is left unlabeled (retried next run) instead of crashing the process. | The assignment requires clear error handling so a single problematic email doesn't take down the agent. |
| Email body format | The agent reads `text/plain` when present, and falls back to a stripped-down `text/html` when a message has no plain-text part (common for HTML-only mail). | Some meeting-invite emails (e.g. from webmail clients) are HTML-only. |
| Reply threading | Replies set `In-Reply-To`/`References` RFC822 headers in addition to Gmail's `threadId`, so they render as a reply in any mail client, not just Gmail's own thread view. | Correctness of "reply in the same thread" beyond Gmail-specific behavior. |
| Base64 decoding | Gmail message bodies are decoded via a tolerant base64url helper that pads the string before decoding, instead of failing when Gmail omits `=` padding. | Real Gmail API responses aren't always padded; a naive `base64.urlsafe_b64decode` call intermittently raises `binascii.Error`. |
| Timezone of extracted meeting times | Interpreted in `LOCAL_TIMEZONE` (an `.env`-configurable IANA name, default `Asia/Jerusalem`) via `zoneinfo`, and set explicitly as the Calendar event's `timeZone` — never inferred from the host machine's own OS timezone. | The agent must behave identically regardless of which computer/server it runs on. |
| Model selection | `CLAUDE_MODEL` is read from `.env` with a fallback to `claude-sonnet-5` in code; never hardcoded-only. | Lets a team pin/upgrade the model without touching source code. |
| Portability across accounts/teams | No Gmail address, local file path, or machine-specific value appears anywhere in source code; all of it comes from `.gitignore`d local files (`credentials.json`, `token.json`, `.env`). | This project is expected to be handed off to another team who will run it against their own Gmail account and their own GitHub repo. |
| Inbox scan size | Only the first page of Gmail's list API is fetched, capped at `MAX_MESSAGES_PER_RUN` (default 50, in `config.py`); a warning is logged if more unprocessed candidates exist. | Documented, deliberate limit rather than a silent truncation — this agent expects a handful of candidate emails per run, not a full mailbox dump. |
| Unexpected freebusy API shape | `is_slot_free` raises a clear `CalendarError` (not a raw `KeyError`) if the freebusy response doesn't have the expected `calendars[calendar_id]["busy"]` structure. | Fails loudly and specifically instead of crashing with an unhelpful traceback if Google's API contract ever shifts. |

## 5. Test data requirement

At least two categories of test emails are used to validate detection
(see `tests/sample_emails/`):
1. Genuine free-text meeting invites (with and without a stated time).
2. Non-meeting emails (receipts, newsletters) that must **not** trigger
   scheduling.

## 6. Non-functional requirements

- `credentials.json` and `token.json` must never be committed to git
  (enforced via `.gitignore`).
- The agent must run as a standalone script (`uv run`), independent of any
  interactive AI coding session, since it needs to run on a schedule.
