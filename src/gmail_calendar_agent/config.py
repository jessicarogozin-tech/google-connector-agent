"""Central configuration for the Gmail & Calendar agent.

Everything account-specific or deployment-specific is read from environment
variables (via `.env`, loaded by `python-dotenv` in agent.py/scripts), never
hardcoded — this project is meant to be cloned by any team and run against
their own Gmail account, their own Anthropic key, and their own timezone
without touching the source code.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

# Loaded here (rather than only in agent.py) so that CLAUDE_MODEL and
# LOCAL_TIMEZONE below pick up .env values regardless of which module is
# imported first.
load_dotenv()

# OAuth scopes required by the assignment: Gmail read/modify + Calendar read/write.
SCOPES = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/calendar",
]

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
CREDENTIALS_FILE = ROOT_DIR / "credentials.json"
TOKEN_FILE = ROOT_DIR / "token.json"

# How far back to scan the inbox for candidate meeting-invite emails.
LOOKBACK_DAYS = 2

# Max messages fetched per inbox scan (Gmail API page size). One run only
# looks at the first page; if your inbox regularly has more than this many
# candidate messages in the lookback window, call
# gmail_client.list_recent_inbox_messages with a larger `max_results` or run
# the agent more frequently.
MAX_MESSAGES_PER_RUN = 50

# Mandatory fields policy (design decision required by the assignment):
# an email that doesn't state both a date and a time is treated as
# "insufficient information" rather than guessed at, and is skipped
# with a decline/clarification reply instead of a calendar event.
MANDATORY_FIELDS = ["date", "time"]

# Anthropic model used for classification + extraction. Overridable via
# .env so a team can pin/upgrade the model without touching source code.
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5")

# IANA timezone used for interpreting extracted meeting times and for the
# Calendar event's start/end timeZone field. Overridable via .env; falls
# back to Asia/Jerusalem only because that's this course's default, not
# because the code depends on it.
LOCAL_TIMEZONE = os.environ.get("LOCAL_TIMEZONE", "Asia/Jerusalem")

# Gmail label applied to a message once the agent has taken a final action
# on it (booked / declined / clarification requested / not-a-meeting), so
# that re-running the agent never processes the same email twice.
PROCESSED_LABEL_NAME = "gcal_agent_processed"
