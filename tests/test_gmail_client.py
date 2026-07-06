"""gmail_client.py tests that use fake payloads / a mocked Gmail service --
no real Google account or network access required."""

from __future__ import annotations

import base64
from unittest.mock import MagicMock

from gmail_calendar_agent.gmail_client import (
    InboxMessage,
    _b64url_decode,
    _extract_body,
    _html_to_text,
    get_or_create_label,
    list_recent_inbox_messages,
    mark_processed,
    send_reply,
)


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode()


def test_b64url_decode_handles_correctly_padded_input():
    encoded = base64.urlsafe_b64encode(b"hello world").decode()
    assert _b64url_decode(encoded) == b"hello world"


def test_b64url_decode_handles_missing_padding():
    encoded = base64.urlsafe_b64encode(b"hello world").decode().rstrip("=")
    assert not encoded.endswith("=")  # sanity check that padding was actually stripped
    assert _b64url_decode(encoded) == b"hello world"


def test_extract_body_plain_text_with_stripped_padding():
    raw_b64 = _b64("Let's meet tomorrow at 3pm.").rstrip("=")
    payload = {"mimeType": "text/plain", "body": {"data": raw_b64}}
    assert _extract_body(payload) == "Let's meet tomorrow at 3pm."


def test_extract_body_plain_text_only():
    payload = {
        "mimeType": "text/plain",
        "body": {"data": _b64("Let's meet tomorrow at 3pm.")},
    }
    assert _extract_body(payload) == "Let's meet tomorrow at 3pm."


def test_extract_body_html_fallback_when_no_plain_part():
    payload = {
        "mimeType": "text/html",
        "body": {"data": _b64("<p>Let's <b>meet</b> tomorrow<br>at 3pm.</p>")},
    }
    text = _extract_body(payload)
    assert "meet" in text
    assert "3pm" in text
    assert "<" not in text


def test_extract_body_prefers_plain_over_html_in_multipart():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/html", "body": {"data": _b64("<p>HTML version</p>")}},
            {"mimeType": "text/plain", "body": {"data": _b64("Plain version")}},
        ],
    }
    assert _extract_body(payload) == "Plain version"


def test_extract_body_falls_back_to_html_in_multipart_when_no_plain():
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "text/html", "body": {"data": _b64("<div>Only HTML here</div>")}},
        ],
    }
    assert "Only HTML here" in _extract_body(payload)


def test_html_to_text_strips_script_and_style():
    html_content = "<style>.x{color:red}</style><script>alert(1)</script><p>Visible text</p>"
    text = _html_to_text(html_content)
    assert "Visible text" in text
    assert "alert" not in text
    assert "color:red" not in text


def _sample_message(message_id_header: str = "<abc123@mail.example.com>") -> InboxMessage:
    return InboxMessage(
        id="msg1",
        thread_id="thread1",
        sender="dana@example.com",
        subject="Quick sync?",
        body="Can we meet tomorrow at 3pm?",
        message_id_header=message_id_header,
        references_header="",
    )


def test_send_reply_sets_threading_headers_and_thread_id():
    fake_service = MagicMock()
    fake_service.users.return_value.messages.return_value.send.return_value.execute.return_value = {
        "id": "sent1"
    }

    message = _sample_message()
    send_reply(fake_service, message, "Can't make that time, sorry!")

    send_call = fake_service.users.return_value.messages.return_value.send
    _, kwargs = send_call.call_args
    assert kwargs["body"]["threadId"] == "thread1"

    raw = kwargs["body"]["raw"]
    import base64 as b64mod

    decoded = b64mod.urlsafe_b64decode(raw).decode()
    assert "In-Reply-To: <abc123@mail.example.com>" in decoded
    assert "References: <abc123@mail.example.com>" in decoded
    assert "Subject: Re: Quick sync?" in decoded


def test_get_or_create_label_reuses_existing_label():
    fake_service = MagicMock()
    fake_service.users.return_value.labels.return_value.list.return_value.execute.return_value = {
        "labels": [{"id": "Label_1", "name": "gcal_agent_processed"}]
    }

    label_id = get_or_create_label(fake_service, "gcal_agent_processed")

    assert label_id == "Label_1"
    fake_service.users.return_value.labels.return_value.create.assert_not_called()


def test_get_or_create_label_creates_when_missing():
    fake_service = MagicMock()
    fake_service.users.return_value.labels.return_value.list.return_value.execute.return_value = {
        "labels": []
    }
    fake_service.users.return_value.labels.return_value.create.return_value.execute.return_value = {
        "id": "Label_new"
    }

    label_id = get_or_create_label(fake_service, "gcal_agent_processed")

    assert label_id == "Label_new"
    fake_service.users.return_value.labels.return_value.create.assert_called_once()


def test_mark_processed_calls_modify_with_label():
    fake_service = MagicMock()

    mark_processed(fake_service, "msg1", "Label_1")

    fake_service.users.return_value.messages.return_value.modify.assert_called_once_with(
        userId="me", id="msg1", body={"addLabelIds": ["Label_1"]}
    )


def test_list_recent_inbox_messages_query_excludes_processed_label():
    fake_service = MagicMock()
    fake_service.users.return_value.messages.return_value.list.return_value.execute.return_value = {
        "messages": []
    }

    list_recent_inbox_messages(fake_service, days=2)

    _, kwargs = fake_service.users.return_value.messages.return_value.list.call_args
    assert "-label:gcal_agent_processed" in kwargs["q"]
    assert "in:inbox" in kwargs["q"]


def test_list_recent_inbox_messages_returns_empty_list_on_api_error():
    from googleapiclient.errors import HttpError

    fake_service = MagicMock()
    fake_resp = MagicMock(status=500)
    fake_service.users.return_value.messages.return_value.list.return_value.execute.side_effect = (
        HttpError(fake_resp, b"boom")
    )

    assert list_recent_inbox_messages(fake_service, days=2) == []
