# TODO

## Done (implemented by the coding agent)
- [x] Repo structure, `.gitignore` excluding `credentials.json` / `token.json` / `.env` / `__pycache__` / `.venv`
- [x] `pyproject.toml` (uv-managed) with Google + Anthropic dependencies
- [x] OAuth flow (`auth.py`)
- [x] Gmail read (text/plain + HTML fallback), in-thread reply, label management (`gmail_client.py`)
- [x] Calendar freebusy check (always before creation) + event creation + attendee email validation (`calendar_client.py`)
- [x] Claude-based classifier + extractor, robust JSON parsing, meeting topic extraction (`classifier.py`)
- [x] End-to-end orchestrator with step-by-step logging + per-message error isolation + dedup labeling (`agent.py`)
- [x] `gcal_agent_processed` Gmail label prevents double-handling of the same email
- [x] `CLAUDE_MODEL` and `LOCAL_TIMEZONE` read from `.env` with sane fallbacks (no hardcoded-only model id or timezone)
- [x] Calendar events and freebusy queries carry an explicit `timeZone` (via `zoneinfo` + `LOCAL_TIMEZONE`), independent of the host machine's own timezone
- [x] Padding-tolerant base64url decoding for Gmail message bodies
- [x] Documented, capped inbox pagination (`MAX_MESSAGES_PER_RUN`)
- [x] No hardcoded Gmail account, local file path, or machine-specific value anywhere in source code (verified by grep)
- [x] Sample test emails (2+ categories) + pytest suite (50 tests: 46 passing + 4 real-API tests skipped without secrets), including unit tests with mocked Google/Anthropic clients (no real credentials required to run them)
- [x] README / PRD / PLAN / TODO / SUBMISSION_NOTES_HE

## Must do before this counts as "working" (manual, one-time, per user)
- [ ] Create a Google Cloud project, enable **Gmail API** and **Google
      Calendar API** (Appendix A of the assignment PDF).
- [ ] Create an OAuth **Desktop app** client, download it as
      `credentials.json` into the repo root (never commit it).
- [ ] Add yourself as a **Test user** under Audience in Google Auth Platform.
- [ ] Set `ANTHROPIC_API_KEY` (copy `.env.example` to `.env`). Optionally
      override `CLAUDE_MODEL` and `LOCAL_TIMEZONE` in the same file if not
      using the defaults (`claude-sonnet-5` / `Asia/Jerusalem`).
- [ ] Run `uv sync --extra dev`, then `uv run scripts/verify_setup.py` and confirm:
      draft created, calendar event created, `token.json` generated.
- [ ] Run `uv run gmail-calendar-agent` against a real inbox with at least
      one meeting-invite email and one non-meeting email, and confirm the
      log output matches expectations (booked / declined / skipped).
- [ ] Re-run the agent a second time against the same inbox window and
      confirm 0 messages are reprocessed (proves the `gcal_agent_processed`
      label dedup works).
- [ ] Run `uv run pytest` and confirm all mocked unit tests pass.
- [ ] Take the screenshots listed in README.md's "What to screenshot for
      submission" section and add them to `README.md`.

## Before submitting to GitHub
- [ ] Double-check `git status` shows no `credentials.json` / `token.json` / `.env` staged.
- [ ] Push to a GitHub repo, make it public or share with the instructor
      (per the assignment's standing rules).
- [ ] Fill in the Moodle summary PDF using `SUBMISSION_NOTES_HE.md` as the
      Hebrew text source, with the repo link and group names.

## Future enhancements (out of v1 scope)
- [ ] When busy, propose the next free slot instead of a plain decline.
- [ ] Support multiple participants' calendars (not just the owner's).
- [ ] Handle timezone-explicit invites ("3pm EST") correctly.
