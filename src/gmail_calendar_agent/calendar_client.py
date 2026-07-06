"""Google Calendar availability check + event creation."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError

from .config import LOCAL_TIMEZONE

logger = logging.getLogger(__name__)

_EMAIL_ONLY_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_EMAIL_ANYWHERE_RE = re.compile(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+")


class CalendarError(RuntimeError):
    """Raised when a Calendar API call fails or returns an unexpected shape."""


def valid_emails(candidates: list[str]) -> list[str]:
    """Filter a list of free-text-extracted strings down to real, usable
    email addresses. The LLM extraction step may return plain names
    ("John"), addresses ("john@example.com"), or "Name <email>" style
    strings; only an actual address becomes a Calendar attendee."""
    result: list[str] = []
    for raw in candidates:
        candidate = raw.strip()
        if _EMAIL_ONLY_RE.match(candidate):
            result.append(candidate)
            continue
        match = _EMAIL_ANYWHERE_RE.search(candidate)
        if match:
            result.append(match.group(0))
    return result


def is_slot_free(
    calendar_service: Resource,
    start: datetime,
    end: datetime,
    calendar_id: str = "primary",
    time_zone: str = LOCAL_TIMEZONE,
) -> bool:
    """Query freebusy for the given calendar over [start, end).

    Always called before create_event so an event is never booked into an
    already-busy slot. `time_zone` is sent explicitly (defaulting to
    LOCAL_TIMEZONE) rather than relying on the host machine's own timezone,
    so behavior doesn't depend on which computer runs the agent.
    """
    body = {
        "timeMin": start.isoformat(),
        "timeMax": end.isoformat(),
        "timeZone": time_zone,
        "items": [{"id": calendar_id}],
    }
    try:
        result = calendar_service.freebusy().query(body=body).execute()
    except HttpError as e:
        raise CalendarError(f"freebusy query failed: {e}") from e

    try:
        busy_periods = result["calendars"][calendar_id]["busy"]
    except (KeyError, TypeError) as e:
        raise CalendarError(
            f"unexpected freebusy response shape for calendar {calendar_id!r}: {result!r}"
        ) from e

    return len(busy_periods) == 0


def create_event(
    calendar_service: Resource,
    summary: str,
    start: datetime,
    end: datetime,
    location: str = "",
    description: str = "",
    attendees: list[str] | None = None,
    calendar_id: str = "primary",
    time_zone: str = LOCAL_TIMEZONE,
) -> tuple[str, str]:
    """Create a calendar event. Only called after is_slot_free() confirms
    the slot is open. `attendees` is filtered to syntactically valid email
    addresses; invalid entries (e.g. plain names) are silently dropped.
    `time_zone` (defaulting to LOCAL_TIMEZONE) is set explicitly on both
    start and end so the event lands at the intended wall-clock time
    regardless of the host machine's own timezone."""
    event: dict = {
        "summary": summary,
        "location": location,
        "description": description,
        "start": {"dateTime": start.isoformat(), "timeZone": time_zone},
        "end": {"dateTime": end.isoformat(), "timeZone": time_zone},
    }

    valid = valid_emails(attendees or [])
    if valid:
        event["attendees"] = [{"email": addr} for addr in valid]

    no_email_found = [c for c in (attendees or []) if not valid_emails([c])]
    if no_email_found:
        logger.info("Dropped attendee entries with no usable email address: %s", no_email_found)

    try:
        created = (
            calendar_service.events()
            .insert(calendarId=calendar_id, body=event)
            .execute()
        )
    except HttpError as e:
        raise CalendarError(f"event creation failed: {e}") from e

    return created["id"], created.get("htmlLink", "")
