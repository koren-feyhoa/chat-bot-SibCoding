import datetime
import logging
import os


def _has_overlap(start1, end1, start2, end2):
    return start1 < end2 and end1 > start2


def _parse_event_time(value):
    """Parse an event endpoint, preserving the exclusive end of all-day events."""
    if "dateTime" in value:
        result = datetime.datetime.fromisoformat(value["dateTime"].replace("Z", "+00:00"))
        if result.utcoffset() is None:
            raise ValueError("Calendar datetime must include a timezone")
        return result
    return datetime.datetime.fromisoformat(value["date"] + "T00:00:00+07:00")


def is_time_available(start_datetime: datetime.datetime, end_datetime: datetime.datetime) -> bool:
    """Check every calendar page for overlap with an aware half-open interval.

    Invalid request intervals raise ValueError before any calendar request.
    An unreadable busy event returns False because availability is unknown.
    Calendar API failures propagate to the caller.
    """
    if start_datetime.utcoffset() is None or end_datetime.utcoffset() is None:
        raise ValueError("Booking times must include a timezone")
    if start_datetime >= end_datetime:
        raise ValueError("Booking start must be before its end")

    from bot import get_calendar_service

    service = get_calendar_service()
    parameters = {
        "calendarId": os.getenv("GOOGLE_CALENDAR_ID"),
        "timeMin": (start_datetime - datetime.timedelta(days=1)).isoformat(),
        "timeMax": (end_datetime + datetime.timedelta(days=1)).isoformat(),
        "singleEvents": True,
        "orderBy": "startTime",
    }
    while True:
        response = service.events().list(**parameters).execute()
        for event in response.get("items", []):
            if event.get("status") == "cancelled" or event.get("transparency") == "transparent":
                continue
            try:
                event_start = _parse_event_time(event["start"])
                event_end = _parse_event_time(event["end"])
                if event_start >= event_end:
                    raise ValueError("Invalid calendar interval")
            except (KeyError, TypeError, ValueError):
                logging.warning("Не удалось разобрать событие; доступность не подтверждена")
                return False
            if _has_overlap(event_start, event_end, start_datetime, end_datetime):
                return False
        next_page = response.get("nextPageToken")
        if not next_page:
            return True
        parameters["pageToken"] = next_page


def format_booked_times(events):
    events_by_day = {}
    for event in events:
        try:
            start = datetime.datetime.fromisoformat(
                event["start"]["dateTime"].replace("Z", "+00:00")
            )
            end = datetime.datetime.fromisoformat(event["end"]["dateTime"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            logging.warning("Пропущено событие с неподдерживаемым форматом даты и времени")
            continue
        start = start.astimezone(datetime.timezone(datetime.timedelta(hours=7)))
        end = end.astimezone(datetime.timezone(datetime.timedelta(hours=7)))
        day_str = start.strftime("%d.%m.%Y")
        if day_str not in events_by_day:
            events_by_day[day_str] = []
        events_by_day[day_str].append((start, end))
    result = ["📅 Уже забронировали"]
    for day in sorted(
        events_by_day.keys(), key=lambda d: datetime.datetime.strptime(d, "%d.%m.%Y")
    ):
        result.append(f"\n📆 {day}:")
        for start, end in sorted(events_by_day[day]):
            result.append(f"⏰ {start.strftime('%H:%M')}-{end.strftime('%H:%M')}")
    print(f"[format_booked_times] Слоты по дням: {events_by_day}")
    return "\n".join(result)
