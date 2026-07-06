"""Minimal smoke test for the Google OAuth setup (Appendix A, step 15).

Run this once after creating credentials.json to confirm the OAuth client,
Gmail API and Calendar API are all wired up correctly, before running the
full agent. It creates one Gmail draft and one Calendar event 4 hours from
now, matching the four "final checks" listed in the assignment appendix.

Usage:
    uv run scripts/verify_setup.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from gmail_calendar_agent.auth import get_calendar_service, get_gmail_service  # noqa: E402
from gmail_calendar_agent.calendar_client import create_event  # noqa: E402
from gmail_calendar_agent.gmail_client import create_calendar_confirmation_draft  # noqa: E402


def main() -> None:
    gmail_service = get_gmail_service()
    calendar_service = get_calendar_service()

    draft_id = create_calendar_confirmation_draft(gmail_service, "Setup verification draft")
    print(f"Draft created: {draft_id}")

    start = datetime.now().astimezone() + timedelta(hours=4)
    end = start + timedelta(hours=1)
    event_id, link = create_event(
        calendar_service,
        summary="Setup verification event",
        start=start,
        end=end,
        description="Created by scripts/verify_setup.py to confirm OAuth setup.",
    )
    print(f"Calendar event created: {event_id}")
    print(f"Event link: {link}")


if __name__ == "__main__":
    main()
