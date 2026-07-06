"""Classifier tests against the sample emails in tests/sample_emails/.

These call the real Anthropic API, so they are skipped automatically when
ANTHROPIC_API_KEY is not set (e.g. in CI without secrets).
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from gmail_calendar_agent.classifier import classify_and_extract

SAMPLES_DIR = Path(__file__).parent / "sample_emails"

pytestmark = pytest.mark.skipif(
    "ANTHROPIC_API_KEY" not in os.environ,
    reason="requires ANTHROPIC_API_KEY to call the real Claude API",
)


def _load(name: str) -> str:
    return (SAMPLES_DIR / name).read_text(encoding="utf-8")


def test_clear_meeting_invite_is_detected():
    result = classify_and_extract(
        subject="Quick sync?", sender="dana.levi@example.com",
        body=_load("meeting_invite_clear.txt"),
    )
    assert result.is_meeting_invite is True
    assert result.missing_mandatory_fields == []


def test_meeting_invite_missing_time_flagged_as_incomplete():
    result = classify_and_extract(
        subject="Catching up", sender="yossi@example.com",
        body=_load("meeting_invite_missing_time.txt"),
    )
    assert result.is_meeting_invite is True
    assert "time" in result.missing_mandatory_fields


def test_receipt_email_is_not_a_meeting_invite():
    result = classify_and_extract(
        subject="Your order #48213 has shipped",
        sender="receipts@onlinestore.example.com",
        body=_load("not_a_meeting_receipt.txt"),
    )
    assert result.is_meeting_invite is False


def test_newsletter_is_not_a_meeting_invite():
    result = classify_and_extract(
        subject="This week in tech: 5 stories you shouldn't miss",
        sender="newsletter@techblog.example.com",
        body=_load("not_a_meeting_newsletter.txt"),
    )
    assert result.is_meeting_invite is False
