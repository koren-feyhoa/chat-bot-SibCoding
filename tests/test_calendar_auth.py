"""OAuth regression checks with synthetic credentials and mocked network calls."""

import datetime
from unittest.mock import Mock

import bot
import bot_utils
import calendar_auth
import pytest
from google.oauth2.credentials import Credentials


@pytest.fixture
def auth_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "credentials.json").write_text("{}", encoding="utf-8")
    return tmp_path


def test_missing_client_file_does_not_start_browser(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    start_flow = Mock()
    monkeypatch.setattr(calendar_auth.InstalledAppFlow, "from_client_secrets_file", start_flow)

    with pytest.raises(FileNotFoundError, match="credentials.json"):
        calendar_auth.get_calendar_credentials(["calendar"])

    start_flow.assert_not_called()


def test_valid_json_token_is_loaded_with_google_sdk(auth_directory, monkeypatch):
    credentials = Credentials(
        token="synthetic-token",
        refresh_token="synthetic-refresh",
        token_uri="https://oauth2.googleapis.com/token",
        client_id="synthetic-client",
        client_secret="synthetic-secret",
        expiry=datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
        + datetime.timedelta(hours=1),
    )
    token_path = auth_directory / "token.json"
    original = credentials.to_json()
    token_path.write_text(original, encoding="utf-8")
    start_flow = Mock()
    monkeypatch.setattr(calendar_auth.InstalledAppFlow, "from_client_secrets_file", start_flow)

    result = calendar_auth.get_calendar_credentials(["calendar"])

    assert result.token == "synthetic-token"
    assert token_path.read_text(encoding="utf-8") == original
    start_flow.assert_not_called()


@pytest.mark.parametrize("invalid_json", [None, "{broken-json", "{}"])
def test_new_or_invalid_token_requests_authorization(
    auth_directory, monkeypatch, invalid_json, caplog
):
    token_path = auth_directory / "token.json"
    if invalid_json is not None:
        token_path.write_text(invalid_json, encoding="utf-8")
    legacy_path = auth_directory / "token.pickle"
    legacy_path.write_bytes(b"never deserialize this file")
    credentials = Mock()
    credentials.to_json.return_value = '{"token": "synthetic-token"}'
    flow = Mock()
    flow.run_local_server.return_value = credentials
    create_flow = Mock(return_value=flow)
    monkeypatch.setattr(calendar_auth.InstalledAppFlow, "from_client_secrets_file", create_flow)

    assert calendar_auth.get_calendar_credentials(["calendar"]) is credentials

    create_flow.assert_called_once_with("credentials.json", ["calendar"])
    flow.run_local_server.assert_called_once_with(port=0)
    assert token_path.read_text(encoding="utf-8") == credentials.to_json.return_value
    assert legacy_path.read_bytes() == b"never deserialize this file"
    if invalid_json is not None:
        assert "Invalid token.json" in caplog.text


@pytest.mark.parametrize("refresh_fails", [False, True])
def test_expired_token_refresh_and_network_failure(auth_directory, monkeypatch, refresh_fails):
    token_path = auth_directory / "token.json"
    token_path.write_text("original", encoding="utf-8")
    credentials = Mock(valid=False, expired=True, refresh_token="synthetic-refresh")
    credentials.to_json.return_value = '{"token": "refreshed-synthetic-token"}'
    monkeypatch.setattr(
        calendar_auth.Credentials, "from_authorized_user_file", Mock(return_value=credentials)
    )
    request = object()
    monkeypatch.setattr(calendar_auth, "Request", lambda: request)
    if refresh_fails:
        credentials.refresh.side_effect = RuntimeError("network unavailable")
        with pytest.raises(RuntimeError, match="network unavailable"):
            calendar_auth.get_calendar_credentials(["calendar"])
        assert token_path.read_text(encoding="utf-8") == "original"
    else:
        assert calendar_auth.get_calendar_credentials(["calendar"]) is credentials
        assert token_path.read_text(encoding="utf-8") == credentials.to_json.return_value
    credentials.refresh.assert_called_once_with(request)


def test_bot_entry_point_uses_json_credentials(monkeypatch):
    credentials = object()
    provider = Mock(return_value=credentials)
    service = Mock()
    builder = Mock(return_value=service)
    monkeypatch.setattr(bot, "get_calendar_credentials", provider)
    monkeypatch.setattr(bot, "build", builder)
    monkeypatch.setenv("GOOGLE_CALENDAR_ID", "synthetic-calendar")

    assert bot.get_calendar_service() is service

    provider.assert_called_once_with(bot.SCOPES)
    builder.assert_called_once_with("calendar", "v3", credentials=credentials)
    service.calendars.return_value.get.assert_called_once_with(calendarId="synthetic-calendar")


def test_malformed_display_event_is_logged(caplog):
    result = bot_utils.format_booked_times([{"start": {}, "end": {}}])
    assert result == "📅 Уже забронировали"
    assert "Пропущено событие" in caplog.text
