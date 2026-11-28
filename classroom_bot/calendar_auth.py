"""Load Google OAuth credentials without deserializing executable objects."""

import logging
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

logger = logging.getLogger(__name__)


def get_calendar_credentials(scopes):
    """Read a JSON token, refresh it or request authorization, then persist it.

    Paths are relative to the bot's working directory. Legacy token.pickle files
    are never loaded. Their owners must authorize once to create token.json.
    Network and persistence errors propagate to the caller.
    """
    client_file = Path("credentials.json")
    token_file = Path("token.json")
    if not client_file.is_file():
        raise FileNotFoundError("credentials.json not found")

    credentials = None
    if token_file.is_file():
        try:
            credentials = Credentials.from_authorized_user_file(str(token_file), scopes)
        except ValueError:
            logger.warning("Invalid token.json; Google authorization is required")

    if credentials and credentials.valid:
        return credentials

    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    else:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes)
        credentials = flow.run_local_server(port=0)

    token_file.write_text(credentials.to_json(), encoding="utf-8")
    return credentials
