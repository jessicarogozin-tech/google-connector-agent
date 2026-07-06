# PLAN — Implementation Plan

## Architecture

```
gmail-calendar-agent/
├── src/gmail_calendar_agent/
│   ├── config.py          constants + env overrides: scopes, lookback window,
│   │                       max messages/run, mandatory fields, CLAUDE_MODEL,
│   │                       LOCAL_TIMEZONE, gcal_agent_processed label name
│   │                       (loads .env itself so every module sees it)
│   ├── auth.py             OAuth flow (credentials.json + token.json -> Gmail/Calendar services)
│   ├── gmail_client.py     list inbox messages (text/plain + HTML fallback,
│   │                       padding-tolerant base64url decode), in-thread
│   │                       reply (In-Reply-To/References + threadId),
│   │                       get_or_create_label / mark_processed
│   ├── calendar_client.py  freebusy check (explicit timeZone, safe error
│   │                       handling), event creation (explicit timeZone,
│   │                       attendee email validation incl. "Name <email>")
│   ├── classifier.py       Claude API call: is-this-a-meeting? + structured
│   │                       extraction, robust JSON-fence stripping, ClassificationError
│   └── agent.py            orchestrates the workflow end to end, step-by-step
│                            logging, per-message error isolation
├── scripts/verify_setup.py OAuth smoke test (Appendix A step 15/21)
└── tests/
    ├── sample_emails/          >=2 categories of test emails (meeting vs. not)
    ├── test_classifier.py       real-API tests against the samples (skipped w/o key)
    ├── test_classifier_helpers.py  JSON-fence parsing, prefilter, mandatory fields (mocked)
    ├── test_gmail_client.py        body extraction, base64 padding, threading, labels, dedup query (mocked)
    ├── test_calendar_client.py     attendee validation, freebusy, timezone, error handling (mocked)
    └── test_agent.py               end-to-end orchestration per outcome (mocked)
```

## Data flow

```
Gmail inbox (last 2 days, excluding label:gcal_agent_processed)
        │
        ▼
looks_automated()  ──── skip obvious bulk senders (cheap prefilter)
        │
        ▼
classify_and_extract()  ── Claude: is_meeting_invite? + date/time/duration/
        │                   location/participants/topic (tolerant JSON parsing)
        │
   ┌────┴─────┐
   │ not a     │
   │ meeting   │──> skip (label as processed)
   └────┬─────┘
        │ is a meeting
        ▼
missing mandatory fields (date/time)? ──yes──> send_reply() clarification
        │ no                                    (label as processed)
        ▼
is_slot_free() on primary calendar
        │
   ┌────┴────┐
   │  free    │──> create_event() with valid-email attendees ──> booked
   │  busy    │──> send_reply() decline, same thread ──> declined
   └─────────┘         (either way: label as processed)

Any exception raised while handling one message (ClassificationError,
CalendarError, or unexpected) is caught in agent.run(), logged, and that
message is left unlabeled so it's retried on the next run — it never stops
the loop over the rest of the inbox.
```

## Build order

1. Repo scaffold, `.gitignore` (secrets never committed), `pyproject.toml`.
2. `auth.py` — OAuth client using `credentials.json`/`token.json` (Appendix A).
3. `gmail_client.py` — read inbox (plain + HTML fallback) + reply in-thread + label management.
4. `calendar_client.py` — freebusy query + event insert + attendee validation.
5. `classifier.py` — Claude prompt for classification + structured extraction + robust JSON parsing.
6. `agent.py` — orchestrator wiring the full workflow, logging, per-message error isolation, dedup labeling.
7. Sample test emails + unit tests (mocked, no real credentials needed) + real-API classifier tests (opt-in).
8. Docs: README, PRD, PLAN, TODO, SUBMISSION_NOTES_HE.
9. Manual step (user, outside this repo): create Google Cloud OAuth client,
   enable Gmail + Calendar APIs, download `credentials.json`, run
   `scripts/verify_setup.py`, then `uv run gmail-calendar-agent`.
10. Push to GitHub, share access with instructor / make public.

## Out of scope for v1 (see TODO.md)

- Auto-suggesting alternative times when busy.
- Multi-account / Outlook support.
- Recurring meetings, multi-timezone participants.
