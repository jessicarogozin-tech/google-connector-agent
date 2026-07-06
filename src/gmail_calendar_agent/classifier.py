"""LLM-based meeting-invite classification + detail extraction.

Design guideline from the assignment: rigid keyword rules alone only catch
~40% of real meeting-request emails, because people phrase invitations in
free, unstructured language ("can we grab 30 min tomorrow?" is a meeting
request; "your Amazon order shipped" is not, even though neither looks like
a formal Calendar Invite). The real detection power comes from combining a
cheap rule-based prefilter (skip obviously automated senders) with an LLM
call that reads the email the way a human would.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import datetime

from anthropic import Anthropic, APIError

from .config import CLAUDE_MODEL, MANDATORY_FIELDS

logger = logging.getLogger(__name__)

_AUTOMATED_SENDER_HINTS = (
    "no-reply@",
    "noreply@",
    "notifications@",
    "mailer-daemon@",
    "unsubscribe",
)

_JSON_OBJECT_RE = re.compile(r"\{.*\}", re.DOTALL)


class ClassificationError(RuntimeError):
    """Raised when the LLM call or its JSON response can't be used, so the
    caller can log and skip this one email instead of crashing the run."""


@dataclass
class MeetingExtraction:
    is_meeting_invite: bool
    confidence: float
    date: str | None = None
    time: str | None = None
    duration_minutes: int | None = None
    participants: list[str] = field(default_factory=list)
    location: str | None = None
    topic: str | None = None
    reasoning: str = ""

    @property
    def missing_mandatory_fields(self) -> list[str]:
        values = {"date": self.date, "time": self.time}
        return [f for f in MANDATORY_FIELDS if not values.get(f)]


def looks_automated(sender: str) -> bool:
    """Cheap rule-based prefilter to skip obvious bulk/automated mail
    before spending an LLM call on it."""
    sender_lower = sender.lower()
    return any(hint in sender_lower for hint in _AUTOMATED_SENDER_HINTS)


_SYSTEM_PROMPT = """You are a classifier embedded in a Gmail automation agent.
Given the raw text of one email, decide whether it is a genuine, free-form
request or proposal for a meeting/call/sync from a real person (not a
formal calendar-invite attachment, not a newsletter, not a receipt, not an
automated notification).

People ask for meetings in many informal ways: "can we hop on a call
tomorrow?", "let's meet Thursday at 3", "are you free next week to
discuss the proposal?". Use judgment based on meaning and intent, not
keyword matching.

If it is a meeting request, also extract whatever details are explicitly
present in the email. Do not guess or invent a date or time that isn't
actually stated or clearly implied relative to today's date, which is
{today}.

Respond with ONLY a JSON object, no prose before or after it, matching this
exact schema:
{{
  "is_meeting_invite": boolean,
  "confidence": number between 0 and 1,
  "date": "YYYY-MM-DD or null",
  "time": "HH:MM 24h or null",
  "duration_minutes": integer or null,
  "participants": [list of email addresses or names mentioned, may be empty],
  "location": "string or null",
  "topic": "short meeting subject/topic or null",
  "reasoning": "one short sentence explaining the decision"
}}"""


def _extract_json_object(raw_text: str) -> dict:
    """Parse a JSON object out of an LLM response, tolerating Markdown code
    fences (```json ... ``` or plain ```) and stray text around the object."""
    text = raw_text.strip()

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    if text.startswith("```"):
        text = text.strip("`")
        text = text.removeprefix("json").strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

    match = _JSON_OBJECT_RE.search(raw_text)
    if match:
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            pass

    raise ClassificationError(f"could not parse JSON from model response: {raw_text!r}")


def classify_and_extract(
    subject: str, sender: str, body: str, client: Anthropic | None = None
) -> MeetingExtraction:
    try:
        client = client or Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
    except KeyError as e:
        raise ClassificationError("ANTHROPIC_API_KEY is not set") from e

    user_content = f"From: {sender}\nSubject: {subject}\n\n{body}".strip()

    try:
        response = client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=500,
            system=_SYSTEM_PROMPT.format(today=datetime.now().strftime("%Y-%m-%d")),
            messages=[{"role": "user", "content": user_content}],
        )
    except APIError as e:
        raise ClassificationError(f"Claude API call failed: {e}") from e

    if not response.content or not getattr(response.content[0], "text", None):
        raise ClassificationError("Claude response had no text content")

    data = _extract_json_object(response.content[0].text)

    try:
        return MeetingExtraction(
            is_meeting_invite=bool(data["is_meeting_invite"]),
            confidence=float(data.get("confidence", 0.0)),
            date=data.get("date"),
            time=data.get("time"),
            duration_minutes=data.get("duration_minutes"),
            participants=data.get("participants") or [],
            location=data.get("location"),
            topic=data.get("topic"),
            reasoning=data.get("reasoning", ""),
        )
    except KeyError as e:
        raise ClassificationError(f"model response missing required field: {e}") from e
