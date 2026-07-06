"""Gmail read/reply/label operations."""

from __future__ import annotations

import base64
import html
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.message import EmailMessage
from html.parser import HTMLParser

from googleapiclient.discovery import Resource
from googleapiclient.errors import HttpError

from .config import LOOKBACK_DAYS, MAX_MESSAGES_PER_RUN, PROCESSED_LABEL_NAME

logger = logging.getLogger(__name__)


def _b64url_decode(data: str) -> bytes:
    """Decode a Gmail-style base64url string, tolerating missing '=' padding.

    Gmail's API is inconsistent about whether it returns padded base64url;
    `base64.urlsafe_b64decode` raises binascii.Error on unpadded input, so
    we pad it out to a multiple of 4 characters ourselves first.
    """
    padded = data + "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(padded)


@dataclass
class InboxMessage:
    id: str
    thread_id: str
    sender: str
    subject: str
    body: str
    message_id_header: str  # RFC822 Message-ID, needed for In-Reply-To/References
    references_header: str  # existing References chain, if any


class _HTMLTextExtractor(HTMLParser):
    """Minimal HTML -> plain text conversion (no external deps)."""

    _SKIP_TAGS = {"script", "style"}

    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._skip_depth == 0 and data.strip():
            self._chunks.append(data)

    def text(self) -> str:
        return html.unescape("".join(self._chunks))


def _html_to_text(html_content: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(html_content)
    return parser.text()


def _extract_body(payload: dict) -> str:
    """Walk a Gmail message payload and return readable text.

    Prefers text/plain; falls back to text/html (stripped to plain text)
    when a message has no plain-text part, which is common for
    HTML-only newsletters and some mail clients.
    """
    plain = _find_part_by_mime(payload, "text/plain")
    if plain:
        return plain

    html_body = _find_part_by_mime(payload, "text/html")
    if html_body:
        return _html_to_text(html_body)

    return ""


def _find_part_by_mime(payload: dict, mime_type: str) -> str:
    if payload.get("mimeType") == mime_type and "data" in payload.get("body", {}):
        return _b64url_decode(payload["body"]["data"]).decode("utf-8", errors="replace")

    for part in payload.get("parts", []) or []:
        found = _find_part_by_mime(part, mime_type)
        if found:
            return found
    return ""


def _header(headers: list[dict], name: str) -> str:
    for h in headers:
        if h.get("name", "").lower() == name.lower():
            return h.get("value", "")
    return ""


def list_recent_inbox_messages(
    gmail_service: Resource,
    days: int = LOOKBACK_DAYS,
    max_results: int = MAX_MESSAGES_PER_RUN,
) -> list[InboxMessage]:
    """Return inbox messages received in the last `days` days that have not
    already been handled (excludes messages carrying PROCESSED_LABEL_NAME).

    Fetches only the first page of results, up to `max_results` messages
    (Gmail API default/max page size is 500; we default to a much smaller
    MAX_MESSAGES_PER_RUN since this agent expects a handful of candidate
    emails per run, not a full mailbox dump). If your inbox routinely has
    more unprocessed candidates than that in the lookback window, pass a
    larger `max_results` explicitly or run the agent more often; this
    function does not walk `nextPageToken` beyond the first page.
    """
    after = (datetime.now() - timedelta(days=days)).strftime("%Y/%m/%d")
    query = f"in:inbox after:{after} -label:{PROCESSED_LABEL_NAME}"

    try:
        results = (
            gmail_service.users()
            .messages()
            .list(userId="me", q=query, maxResults=max_results)
            .execute()
        )
    except HttpError as e:
        logger.error("Failed to list inbox messages: %s", e)
        return []

    message_refs = results.get("messages", [])
    if results.get("nextPageToken"):
        logger.warning(
            "Inbox has more than %d unprocessed candidate message(s) in the "
            "last %d day(s); only the first page is being processed this run.",
            max_results,
            days,
        )
    messages: list[InboxMessage] = []

    for ref in message_refs:
        try:
            full = (
                gmail_service.users()
                .messages()
                .get(userId="me", id=ref["id"], format="full")
                .execute()
            )
        except HttpError as e:
            logger.error("Failed to fetch message %s: %s", ref["id"], e)
            continue

        payload = full.get("payload", {})
        headers = payload.get("headers", [])
        messages.append(
            InboxMessage(
                id=full["id"],
                thread_id=full["threadId"],
                sender=_header(headers, "From"),
                subject=_header(headers, "Subject"),
                body=_extract_body(payload),
                message_id_header=_header(headers, "Message-ID"),
                references_header=_header(headers, "References"),
            )
        )
    return messages


def create_calendar_confirmation_draft(gmail_service: Resource, summary: str) -> str:
    """Create a draft confirming a scheduled meeting (kept for local testing)."""
    msg = EmailMessage()
    msg["To"] = "me"
    msg["Subject"] = f"Scheduled: {summary}"
    msg.set_content(f"The meeting '{summary}' was booked on your calendar.")
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    draft = (
        gmail_service.users()
        .drafts()
        .create(userId="me", body={"message": {"raw": raw}})
        .execute()
    )
    return draft["id"]


def send_reply(gmail_service: Resource, original: InboxMessage, body_text: str) -> str:
    """Send a reply in the same Gmail thread, with proper RFC822 threading
    headers so mail clients (not just Gmail's threadId) render it as a
    reply rather than a new conversation."""
    reply = EmailMessage()
    reply["To"] = original.sender
    subject = original.subject or ""
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    reply["Subject"] = subject

    if original.message_id_header:
        reply["In-Reply-To"] = original.message_id_header
        references = f"{original.references_header} {original.message_id_header}".strip()
        reply["References"] = references

    reply.set_content(body_text)

    raw = base64.urlsafe_b64encode(reply.as_bytes()).decode()
    body: dict = {"raw": raw}
    if original.thread_id:
        body["threadId"] = original.thread_id

    try:
        sent = gmail_service.users().messages().send(userId="me", body=body).execute()
    except HttpError as e:
        logger.error("Failed to send reply for message %s: %s", original.id, e)
        raise
    return sent["id"]


def get_or_create_label(gmail_service: Resource, label_name: str = PROCESSED_LABEL_NAME) -> str:
    """Return the label id for `label_name`, creating it if it doesn't exist."""
    labels = gmail_service.users().labels().list(userId="me").execute().get("labels", [])
    for label in labels:
        if label["name"] == label_name:
            return label["id"]

    created = (
        gmail_service.users()
        .labels()
        .create(
            userId="me",
            body={
                "name": label_name,
                "labelListVisibility": "labelShow",
                "messageListVisibility": "show",
            },
        )
        .execute()
    )
    return created["id"]


def mark_processed(gmail_service: Resource, message_id: str, label_id: str) -> None:
    try:
        gmail_service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": [label_id]},
        ).execute()
    except HttpError as e:
        logger.error("Failed to label message %s as processed: %s", message_id, e)
