"""Pure-function tests for classifier.py that need no network access."""

from __future__ import annotations

import pytest

from gmail_calendar_agent.classifier import (
    ClassificationError,
    MeetingExtraction,
    _extract_json_object,
    looks_automated,
)


@pytest.mark.parametrize(
    "sender,expected",
    [
        ("no-reply@service.com", True),
        ("notifications@github.com", True),
        ("Mailer-Daemon@mail.example.com", True),
        ("dana.levi@example.com", False),
        ("Yossi Cohen <yossi@example.com>", False),
    ],
)
def test_looks_automated(sender: str, expected: bool):
    assert looks_automated(sender) is expected


def test_extract_json_object_plain():
    raw = '{"is_meeting_invite": true, "confidence": 0.9}'
    data = _extract_json_object(raw)
    assert data["is_meeting_invite"] is True


def test_extract_json_object_fenced_with_language():
    raw = '```json\n{"is_meeting_invite": false, "confidence": 0.1}\n```'
    data = _extract_json_object(raw)
    assert data["is_meeting_invite"] is False


def test_extract_json_object_fenced_without_language():
    raw = '```\n{"is_meeting_invite": true, "confidence": 0.8}\n```'
    data = _extract_json_object(raw)
    assert data["is_meeting_invite"] is True


def test_extract_json_object_with_surrounding_prose():
    raw = 'Sure, here is the result:\n{"is_meeting_invite": true, "confidence": 0.7}\nLet me know if you need more.'
    data = _extract_json_object(raw)
    assert data["is_meeting_invite"] is True


def test_extract_json_object_unparseable_raises():
    with pytest.raises(ClassificationError):
        _extract_json_object("not json at all")


def test_missing_mandatory_fields_both_present():
    extraction = MeetingExtraction(is_meeting_invite=True, confidence=0.9, date="2026-07-08", time="14:00")
    assert extraction.missing_mandatory_fields == []


def test_missing_mandatory_fields_time_missing():
    extraction = MeetingExtraction(is_meeting_invite=True, confidence=0.9, date="2026-07-08", time=None)
    assert extraction.missing_mandatory_fields == ["time"]


def test_missing_mandatory_fields_both_missing():
    extraction = MeetingExtraction(is_meeting_invite=True, confidence=0.9)
    assert extraction.missing_mandatory_fields == ["date", "time"]
