"""Calendar boundary scenarios using deterministic dates and mocked API pages."""

import datetime
from unittest.mock import Mock

import bot
import bot_utils
import pytest


def timestamp(value):
    return datetime.datetime.fromisoformat(value)


def timed_event(start, end):
    return {"start": {"dateTime": start}, "end": {"dateTime": end}}


@pytest.fixture
def calendar_pages(monkeypatch):
    def configure(pages):
        service = Mock()
        service.events.return_value.list.return_value.execute.side_effect = pages
        provider = Mock(return_value=service)
        monkeypatch.setattr(bot, "get_calendar_service", provider)
        monkeypatch.setenv("GOOGLE_CALENDAR_ID", "test-calendar")
        return service

    return configure


@pytest.mark.parametrize(
    ("start", "end", "overlaps"),
    [
        (8, 9, False),
        (9, 10, False),
        (9, 11, True),
        (10, 12, True),
        (10, 11, True),
        (11, 13, True),
        (9, 13, True),
        (12, 13, False),
    ],
)
def test_half_open_overlap_cases(start, end, overlaps):
    base = timestamp("2026-12-01T00:00:00+07:00")
    hour = datetime.timedelta(hours=1)
    assert (
        bot_utils._has_overlap(
            base + start * hour, base + end * hour, base + 10 * hour, base + 12 * hour
        )
        is overlaps
    )


def test_overlap_with_equivalent_timezones():
    assert bot_utils._has_overlap(
        timestamp("2026-12-01T10:00:00+07:00"),
        timestamp("2026-12-01T11:00:00+07:00"),
        timestamp("2026-12-01T03:30:00+00:00"),
        timestamp("2026-12-01T04:30:00+00:00"),
    )


@pytest.mark.parametrize(
    "items", [[], [timed_event("2026-12-01T09:00:00+07:00", "2026-12-01T10:00:00+07:00")]]
)
def test_empty_or_adjacent_calendar_is_available(calendar_pages, items):
    service = calendar_pages([{"items": items}])
    assert bot_utils.is_time_available(
        timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
    )
    assert service.events.return_value.list.call_args.kwargs["calendarId"] == "test-calendar"


def test_busy_calendar_blocks_request(calendar_pages):
    calendar_pages([{"items": [timed_event("2026-12-01T03:30:00Z", "2026-12-01T04:30:00Z")]}])
    assert not bot_utils.is_time_available(
        timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
    )


def test_last_fraction_of_all_day_event_is_busy(calendar_pages):
    calendar_pages([{"items": [{"start": {"date": "2026-12-01"}, "end": {"date": "2026-12-02"}}]}])
    assert not bot_utils.is_time_available(
        timestamp("2026-12-01T23:59:59.500000+07:00"),
        timestamp("2026-12-02T00:00:00+07:00"),
    )


def test_all_day_event_end_is_exclusive(calendar_pages):
    calendar_pages([{"items": [{"start": {"date": "2026-12-01"}, "end": {"date": "2026-12-02"}}]}])
    assert bot_utils.is_time_available(
        timestamp("2026-12-02T00:00:00+07:00"), timestamp("2026-12-02T01:00:00+07:00")
    )


def test_second_page_is_checked(calendar_pages):
    service = calendar_pages(
        [
            {"items": [], "nextPageToken": "second-page"},
            {"items": [timed_event("2026-12-01T10:00:00+07:00", "2026-12-01T11:00:00+07:00")]},
        ]
    )
    assert not bot_utils.is_time_available(
        timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
    )
    assert service.events.return_value.list.call_args.kwargs["pageToken"] == "second-page"


@pytest.mark.parametrize("marker", [{"status": "cancelled"}, {"transparency": "transparent"}])
def test_nonblocking_event_does_not_reserve_time(calendar_pages, marker):
    event = timed_event("2026-12-01T10:00:00+07:00", "2026-12-01T11:00:00+07:00") | marker
    calendar_pages([{"items": [event]}])
    assert bot_utils.is_time_available(
        timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
    )


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"start": {}, "end": {}},
        timed_event("invalid", "2026-12-01T11:00:00+07:00"),
        timed_event("2026-12-01T10:00:00", "2026-12-01T11:00:00"),
        timed_event("2026-12-01T11:00:00+07:00", "2026-12-01T10:00:00+07:00"),
    ],
)
def test_unreadable_event_cannot_prove_availability(calendar_pages, event, caplog):
    calendar_pages([{"items": [event]}])
    assert not bot_utils.is_time_available(
        timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
    )
    assert "событи" in caplog.text.lower()


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2026-12-01T11:00:00+07:00", "2026-12-01T10:00:00+07:00"),
        ("2026-12-01T10:00:00+07:00", "2026-12-01T10:00:00+07:00"),
        ("2026-12-01T10:00:00", "2026-12-01T11:00:00"),
    ],
)
def test_invalid_request_rejected_before_calendar_call(monkeypatch, start, end):
    provider = Mock(side_effect=AssertionError("Calendar must not be called"))
    monkeypatch.setattr(bot, "get_calendar_service", provider)
    with pytest.raises(ValueError):
        bot_utils.is_time_available(timestamp(start), timestamp(end))
    provider.assert_not_called()


def test_calendar_failure_propagates(calendar_pages):
    calendar_pages([RuntimeError("calendar unavailable")])
    with pytest.raises(RuntimeError, match="calendar unavailable"):
        bot_utils.is_time_available(
            timestamp("2026-12-01T10:00:00+07:00"), timestamp("2026-12-01T11:00:00+07:00")
        )


def test_display_sorts_days_times_and_converts_to_krasnoyarsk():
    events = [
        timed_event("2026-12-02T05:00:00Z", "2026-12-02T06:00:00Z"),
        timed_event("2026-12-01T05:00:00Z", "2026-12-01T06:00:00Z"),
        timed_event("2026-12-01T03:00:00Z", "2026-12-01T04:00:00Z"),
    ]
    text = bot_utils.format_booked_times(events)
    assert text.index("01.12.2026") < text.index("02.12.2026")
    assert text.index("10:00-11:00") < text.index("12:00-13:00")


@pytest.mark.parametrize("event", [{}, {"start": None}, timed_event("bad", "bad")])
def test_display_invalid_event_has_diagnostic(event, caplog):
    assert bot_utils.format_booked_times([event]) == "📅 Уже забронировали"
    assert "Пропущено событие" in caplog.text
