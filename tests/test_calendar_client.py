"""calendar_client.py tests using a mocked Calendar service -- no real
Google account or network access required."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest

from gmail_calendar_agent.calendar_client import (
    CalendarError,
    create_event,
    is_slot_free,
    valid_emails,
)


def test_valid_emails_filters_out_plain_names():
    candidates = ["dana@example.com", "Dana Levi", "yossi@example.com", "not-an-email"]
    assert valid_emails(candidates) == ["dana@example.com", "yossi@example.com"]


def test_valid_emails_empty_list():
    assert valid_emails([]) == []


def test_valid_emails_extracts_from_name_and_angle_brackets_format():
    candidates = ["Dana Levi <dana@example.com>", "Just A Name", "yossi@example.com"]
    assert valid_emails(candidates) == ["dana@example.com", "yossi@example.com"]


def test_create_event_only_adds_valid_attendees():
    fake_service = MagicMock()
    fake_service.events.return_value.insert.return_value.execute.return_value = {
        "id": "evt1",
        "htmlLink": "https://calendar.google.com/evt1",
    }

    create_event(
        fake_service,
        summary="Sync",
        start=datetime(2026, 7, 8, 14, 0),
        end=datetime(2026, 7, 8, 14, 30),
        attendees=["dana@example.com", "Dana Levi", "bad-address"],
    )

    _, kwargs = fake_service.events.return_value.insert.call_args
    assert kwargs["body"]["attendees"] == [{"email": "dana@example.com"}]


def test_create_event_omits_attendees_key_when_none_valid():
    fake_service = MagicMock()
    fake_service.events.return_value.insert.return_value.execute.return_value = {
        "id": "evt1",
        "htmlLink": "",
    }

    create_event(
        fake_service,
        summary="Sync",
        start=datetime(2026, 7, 8, 14, 0),
        end=datetime(2026, 7, 8, 14, 30),
        attendees=["Dana Levi"],
    )

    _, kwargs = fake_service.events.return_value.insert.call_args
    assert "attendees" not in kwargs["body"]


def test_is_slot_free_true_when_no_busy_periods():
    fake_service = MagicMock()
    fake_service.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": []}}
    }

    assert is_slot_free(fake_service, datetime(2026, 7, 8, 14, 0), datetime(2026, 7, 8, 14, 30)) is True


def test_is_slot_free_false_when_busy_period_present():
    fake_service = MagicMock()
    fake_service.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {
            "primary": {
                "busy": [{"start": "2026-07-08T14:00:00", "end": "2026-07-08T14:30:00"}]
            }
        }
    }

    assert is_slot_free(fake_service, datetime(2026, 7, 8, 14, 0), datetime(2026, 7, 8, 14, 30)) is False


def test_is_slot_free_raises_calendar_error_on_unexpected_response_shape():
    fake_service = MagicMock()
    # Missing "calendars" key entirely -- e.g. an API contract change or a
    # malformed test double -- must not raise a raw, unhelpful KeyError.
    fake_service.freebusy.return_value.query.return_value.execute.return_value = {
        "unexpected": "shape"
    }

    with pytest.raises(CalendarError):
        is_slot_free(fake_service, datetime(2026, 7, 8, 14, 0), datetime(2026, 7, 8, 14, 30))


def test_is_slot_free_sends_explicit_timezone():
    fake_service = MagicMock()
    fake_service.freebusy.return_value.query.return_value.execute.return_value = {
        "calendars": {"primary": {"busy": []}}
    }

    is_slot_free(
        fake_service,
        datetime(2026, 7, 8, 14, 0),
        datetime(2026, 7, 8, 14, 30),
        time_zone="Asia/Jerusalem",
    )

    _, kwargs = fake_service.freebusy.return_value.query.call_args
    assert kwargs["body"]["timeZone"] == "Asia/Jerusalem"


def test_create_event_sets_explicit_timezone_on_start_and_end():
    fake_service = MagicMock()
    fake_service.events.return_value.insert.return_value.execute.return_value = {
        "id": "evt1",
        "htmlLink": "",
    }

    create_event(
        fake_service,
        summary="Sync",
        start=datetime(2026, 7, 8, 14, 0),
        end=datetime(2026, 7, 8, 14, 30),
        time_zone="Asia/Jerusalem",
    )

    _, kwargs = fake_service.events.return_value.insert.call_args
    assert kwargs["body"]["start"]["timeZone"] == "Asia/Jerusalem"
    assert kwargs["body"]["end"]["timeZone"] == "Asia/Jerusalem"


def test_create_event_raises_calendar_error_on_api_failure():
    from googleapiclient.errors import HttpError

    fake_service = MagicMock()
    fake_resp = MagicMock(status=500)
    fake_service.events.return_value.insert.return_value.execute.side_effect = HttpError(
        fake_resp, b"boom"
    )

    with pytest.raises(CalendarError):
        create_event(
            fake_service,
            summary="Sync",
            start=datetime(2026, 7, 8, 14, 0),
            end=datetime(2026, 7, 8, 14, 30),
        )
