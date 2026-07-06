"""Google OAuth token-based authentication (Appendix A of the assignment).

Requires a `credentials.json` OAuth Client (Desktop app type) downloaded from
Google Cloud Console to sit next to pyproject.toml. On first run this opens a
browser consent screen and caches the resulting refresh token in `token.json`
so subsequent runs do not require re-authentication.
"""

from __future__ import annotations

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import Resource, build

from .config import CREDENTIALS_FILE, SCOPES, TOKEN_FILE


def get_credentials() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDENTIALS_FILE.exists():
                raise FileNotFoundError(
                    f"{CREDENTIALS_FILE} not found. Follow Appendix A of the "
                    "assignment to create an OAuth Desktop client in Google "
                    "Cloud Console and download it as credentials.json."
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(CREDENTIALS_FILE), SCOPES
            )
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json(), encoding="utf-8")

    return creds


def get_gmail_service() -> Resource:
    return build("gmail", "v1", credentials=get_credentials())


def get_calendar_service() -> Resource:
    return build("calendar", "v3", credentials=get_credentials())
