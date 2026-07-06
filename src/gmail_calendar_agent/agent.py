"""Orchestrates the full Gmail -> Claude -> Calendar workflow.

Steps (per assignment spec section 3.1):
  1. Scan inbox for emails from the last LOOKBACK_DAYS days that haven't
     already been handled (see PROCESSED_LABEL_NAME dedup below).
  2. Identify which ones are free-text meeting invitations (not formal
     Calendar Invite attachments) using an LLM, not rigid keyword rules.
  3. Extract meeting details (date, time, duration, participants, location,
     topic) via LLM.
  4. Check calendar availability for the requested slot.
  5. If free -> create the Google Calendar event.
  6. If busy -> reply to the sender that the meeting can't be scheduled.
  7. If date/time is missing -> reply asking for clarification instead of
     guessing.
  8. Label the message gcal_agent_processed so future runs never handle
     the same email twice.

Design decision (documented in PRD.md): date and time are mandatory fields.
An email that doesn't state both is treated as "not enough information" and
gets a clarification reply instead of a guessed-at event.

Meeting times are interpreted in LOCAL_TIMEZONE (config.py, overridable via
.env) rather than the host machine's own timezone, so behavior is the same
regardless of which computer/server runs the agent.

Errors from a single message (LLM parsing failure, Calendar API hiccup,
malformed sender address, ...) are caught and logged so one bad email never
crashes the whole run; that message is simply left unlabeled and retried on
the next run.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from anthropic import Anthropic

from .auth import get_calendar_service, get_gmail_service
from .calendar_client import CalendarError, create_event, is_slot_free
from .classifier import ClassificationError, classify_and_extract, looks_automated
from .config import LOCAL_TIMEZONE, LOOKBACK_DAYS, PROCESSED_LABEL_NAME
from .gmail_client import (
    InboxMessage,
    get_or_create_label,
    list_recent_inbox_messages,
    mark_processed,
    send_reply,
)

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)

DEFAULT_DURATION_MINUTES = 30


def _parse_start_time(date_str: str, time_str: str) -> datetime:
    """Interpret the extracted date/time as wall-clock time in
    LOCAL_TIMEZONE, independent of the host machine's own timezone."""
    naive = datetime.strptime(f"{date_str} {time_str}", "%Y-%m-%d %H:%M")
    return naive.replace(tzinfo=ZoneInfo(LOCAL_TIMEZONE))


def process_message(
    message: InboxMessage,
    gmail_service,
    calendar_service,
    claude_client: Anthropic,
) -> str:
    """Process a single inbox message. Returns a short status string for
    logging. Raises on unrecoverable per-message errors; the caller decides
    whether to label the message based on whether this returns normally."""
    tag = f"[{message.id}] {message.subject!r} from {message.sender}"

    if looks_automated(message.sender):
        logger.info("%s: skipped, sender looks automated", tag)
        return "skipped (automated sender)"

    extraction = classify_and_extract(
        subject=message.subject,
        sender=message.sender,
        body=message.body,
        client=claude_client,
    )
    logger.info(
        "%s: classified as meeting_invite=%s (confidence=%.2f): %s",
        tag,
        extraction.is_meeting_invite,
        extraction.confidence,
        extraction.reasoning,
    )

    if not extraction.is_meeting_invite:
        return f"skipped (not a meeting invite: {extraction.reasoning})"

    logger.info(
        "%s: extracted date=%s time=%s duration=%s location=%s participants=%s topic=%s",
        tag,
        extraction.date,
        extraction.time,
        extraction.duration_minutes,
        extraction.location,
        extraction.participants,
        extraction.topic,
    )

    missing = extraction.missing_mandatory_fields
    if missing:
        logger.info("%s: missing mandatory field(s) %s, sending clarification request", tag, missing)
        send_reply(
            gmail_service,
            message,
            "Thanks for reaching out! I couldn't tell the exact "
            f"{' and '.join(missing)} for this meeting from your email, "
            "so I haven't booked anything yet. Could you resend with a "
            "specific date and time?",
        )
        logger.info("%s: clarification reply sent", tag)
        return f"declined (missing fields: {missing})"

    start = _parse_start_time(extraction.date, extraction.time)
    duration = extraction.duration_minutes or DEFAULT_DURATION_MINUTES
    end = start + timedelta(minutes=duration)
    summary = extraction.topic or message.subject or "Meeting"

    slot_free = is_slot_free(calendar_service, start, end)
    logger.info("%s: calendar slot %s -> %s is %s", tag, start, end, "FREE" if slot_free else "BUSY")

    if slot_free:
        event_id, link = create_event(
            calendar_service,
            summary=summary,
            start=start,
            end=end,
            location=extraction.location or "",
            description=f"Auto-scheduled from email by {message.sender}.\n{message.body[:500]}",
            attendees=extraction.participants,
        )
        logger.info("%s: calendar event created (id=%s, link=%s)", tag, event_id, link)
        return f"booked (event {event_id}, {link})"

    send_reply(
        gmail_service,
        message,
        f"Thanks for the invite! Unfortunately I'm already booked on "
        f"{extraction.date} at {extraction.time}, so I can't confirm this "
        "meeting. Please suggest another time.",
    )
    logger.info("%s: decline reply sent (slot busy)", tag)
    return "declined (calendar slot busy)"


def run() -> None:
    gmail_service = get_gmail_service()
    calendar_service = get_calendar_service()
    claude_client = Anthropic()
    label_id = get_or_create_label(gmail_service, PROCESSED_LABEL_NAME)

    messages = list_recent_inbox_messages(gmail_service, days=LOOKBACK_DAYS)
    logger.info(
        "Scanned %d unprocessed inbox message(s) from the last %d day(s).",
        len(messages),
        LOOKBACK_DAYS,
    )

    for message in messages:
        tag = f"[{message.id}] {message.subject!r} from {message.sender}"
        try:
            status = process_message(message, gmail_service, calendar_service, claude_client)
        except (ClassificationError, CalendarError) as e:
            logger.warning("%s -> error, will retry next run: %s", tag, e)
            continue
        except Exception:
            logger.exception("%s -> unexpected error, will retry next run", tag)
            continue

        logger.info("%s -> %s", tag, status)
        mark_processed(gmail_service, message.id, label_id)
        logger.info("%s: marked as %s", tag, PROCESSED_LABEL_NAME)


def main() -> None:
    run()


if __name__ == "__main__":
    main()
