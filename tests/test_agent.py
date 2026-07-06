"""agent.py orchestration tests using fully mocked Gmail/Calendar/Claude
clients -- no real credentials or network access required."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from gmail_calendar_agent.agent import process_message
from gmail_calendar_agent.calendar_client import CalendarError
from gmail_calendar_agent.classifier import ClassificationError, MeetingExtraction
from gmail_calendar_agent.gmail_client import InboxMessage


def _message(sender: str = "dana@example.com") -> InboxMessage:
    return InboxMessage(
        id="msg1",
        thread_id="thread1",
        sender=sender,
        subject="Quick sync?",
        body="Can we meet tomorrow?",
        message_id_header="<abc@mail.example.com>",
        references_header="",
    )


def test_process_message_skips_automated_sender_without_calling_llm():
    with patch("gmail_calendar_agent.agent.classify_and_extract") as mock_classify:
        status = process_message(
            _message(sender="no-reply@service.com"),
            gmail_service=MagicMock(),
            calendar_service=MagicMock(),
            claude_client=MagicMock(),
        )
    assert "skipped" in status
    mock_classify.assert_not_called()


def test_process_message_sends_clarification_when_time_missing():
    extraction = MeetingExtraction(
        is_meeting_invite=True, confidence=0.9, date="2026-07-08", time=None
    )
    gmail_service = MagicMock()
    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        status = process_message(
            _message(),
            gmail_service=gmail_service,
            calendar_service=MagicMock(),
            claude_client=MagicMock(),
        )

    assert "declined" in status
    assert "time" in status
    gmail_service.users.return_value.messages.return_value.send.assert_called_once()


def test_process_message_sends_clarification_when_date_missing():
    extraction = MeetingExtraction(
        is_meeting_invite=True, confidence=0.9, date=None, time="14:00"
    )
    gmail_service = MagicMock()
    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        status = process_message(
            _message(),
            gmail_service=gmail_service,
            calendar_service=MagicMock(),
            claude_client=MagicMock(),
        )

    assert "declined" in status
    assert "date" in status
    gmail_service.users.return_value.messages.return_value.send.assert_called_once()


def test_process_message_skips_non_meeting_email():
    extraction = MeetingExtraction(is_meeting_invite=False, confidence=0.95, reasoning="receipt")
    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        status = process_message(
            _message(),
            gmail_service=MagicMock(),
            calendar_service=MagicMock(),
            claude_client=MagicMock(),
        )
    assert "skipped" in status
    assert "not a meeting invite" in status


def test_process_message_books_event_when_slot_free():
    extraction = MeetingExtraction(
        is_meeting_invite=True,
        confidence=0.9,
        date="2026-07-08",
        time="14:00",
        duration_minutes=30,
        participants=["dana@example.com"],
        location="Room 1",
        topic="Quick sync",
    )
    calendar_service = MagicMock()
    calendar_service.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": []}}
    }
    calendar_service.events.return_value.insert.return_value.execute.return_value = {
        "id": "evt1",
        "htmlLink": "https://calendar.google.com/evt1",
    }

    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        status = process_message(
            _message(),
            gmail_service=MagicMock(),
            calendar_service=calendar_service,
            claude_client=MagicMock(),
        )

    assert "booked" in status
    calendar_service.events.return_value.insert.assert_called_once()


def test_process_message_declines_when_slot_busy():
    extraction = MeetingExtraction(
        is_meeting_invite=True, confidence=0.9, date="2026-07-08", time="14:00"
    )
    calendar_service = MagicMock()
    calendar_service.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": [{"start": "x", "end": "y"}]}}
    }
    gmail_service = MagicMock()

    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        status = process_message(
            _message(),
            gmail_service=gmail_service,
            calendar_service=calendar_service,
            claude_client=MagicMock(),
        )

    assert "declined" in status
    assert "busy" in status
    calendar_service.events.return_value.insert.assert_not_called()
    gmail_service.users.return_value.messages.return_value.send.assert_called_once()


def test_process_message_propagates_classification_error_for_caller_to_catch():
    with patch(
        "gmail_calendar_agent.agent.classify_and_extract",
        side_effect=ClassificationError("boom"),
    ):
        try:
            process_message(
                _message(),
                gmail_service=MagicMock(),
                calendar_service=MagicMock(),
                claude_client=MagicMock(),
            )
            assert False, "expected ClassificationError to propagate"
        except ClassificationError:
            pass


def test_process_message_propagates_calendar_error_for_caller_to_catch():
    extraction = MeetingExtraction(
        is_meeting_invite=True, confidence=0.9, date="2026-07-08", time="14:00"
    )
    calendar_service = MagicMock()
    calendar_service.freebusy.return_value.query.return_value.execute.side_effect = CalendarError(
        "boom"
    )

    with patch("gmail_calendar_agent.agent.classify_and_extract", return_value=extraction):
        try:
            process_message(
                _message(),
                gmail_service=MagicMock(),
                calendar_service=calendar_service,
                claude_client=MagicMock(),
            )
            assert False, "expected CalendarError to propagate"
        except CalendarError:
            pass
