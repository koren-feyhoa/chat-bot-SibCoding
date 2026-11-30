"""PostgreSQL operations for messenger bookings. Network calls stay outside transactions."""

import os
import uuid
from datetime import timedelta, timezone


def enabled():
    return bool(os.getenv("SIBCODING_DATABASE_URL"))


def connect():
    import psycopg

    return psycopg.connect(os.environ["SIBCODING_DATABASE_URL"], connect_timeout=5)


def create(booking, request_id=None):
    platform = "max" if booking["source"] == "max" else "tg"
    key = (
        uuid.uuid5(uuid.NAMESPACE_URL, f"sibcoding/{platform}/{booking['user_id']}/{request_id}")
        if request_id is not None
        else uuid.uuid4()
    )
    with connect() as conn:
        try:
            user = conn.execute(
                """
                INSERT INTO users(platform, platform_user_id, fullname) VALUES (%s,%s,%s)
                ON CONFLICT(platform,platform_user_id) DO UPDATE SET fullname=excluded.fullname
                RETURNING id""",
                (platform, booking["user_id"], booking["fullname"]),
            ).fetchone()[0]
            room = conn.execute(
                "SELECT id FROM spaces WHERE google_calendar_id=%s",
                (os.environ["GOOGLE_CALENDAR_ID"],),
            ).fetchone()
            if room is None:
                raise ValueError("Календарь аудитории отсутствует в таблице spaces")
            inserted = conn.execute(
                """
                INSERT INTO bookings(id,user_id,space_id,start_time,end_time,description)
                VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(id) DO NOTHING RETURNING id""",
                (
                    key,
                    user,
                    room[0],
                    booking["start_datetime"],
                    booking["end_datetime"],
                    booking["description"],
                ),
            ).fetchone()
            if inserted:
                conn.execute(
                    "INSERT INTO booking_notifications(booking_id,message) VALUES (%s,%s)",
                    (key, f"Новая заявка {key} на рассмотрение администратора"),
                )
        except Exception:
            conn.rollback()
            raise
    return str(key)


def load():
    from psycopg.rows import dict_row

    with connect() as conn:
        records = (
            conn.cursor(row_factory=dict_row)
            .execute(
                """
            SELECT b.id, b.start_time, b.end_time, b.created_at, b.description, b.status,
                   b.calendar_event_id AS event_id, b.reject_reason, u.platform, u.platform_user_id, u.fullname
            FROM bookings b JOIN users u ON u.id=b.user_id JOIN spaces s ON s.id=b.space_id
            WHERE s.google_calendar_id=%s ORDER BY b.created_at, b.id""",
                (os.environ["GOOGLE_CALENDAR_ID"],),
            )
            .fetchall()
        )
    result = {}
    local = timezone(timedelta(hours=7))
    for row in records:
        start = row["start_time"].astimezone(local)
        end = row["end_time"].astimezone(local)
        row.update(
            id=str(row["id"]),
            user_id=row["platform_user_id"],
            username=None,
            source="max" if row.pop("platform") == "max" else "telegram",
            date=start.strftime("%d.%m.%Y"),
            start_datetime=start.isoformat(),
            end_datetime=end.isoformat(),
            start_time=start.strftime("%H:%M"),
            end_time=end.strftime("%H:%M"),
            created_at=row["created_at"].isoformat(),
            db_record=True,
        )
        row["time_range"] = f"{row['start_time']}-{row['end_time']}"
        result[row["id"]] = row
    return result


def set_status(booking):
    previous = "approved" if booking["status"] == "cancelled" else "pending"
    with connect() as conn:
        updated = conn.execute(
            """UPDATE bookings SET status=%s,calendar_event_id=%s,reject_reason=%s
                                  WHERE id=%s AND status=%s RETURNING id""",
            (
                booking["status"],
                booking.get("event_id"),
                booking.get("reject_reason"),
                booking["id"],
                previous,
            ),
        ).fetchone()
        if not updated:
            raise ValueError("Статус заявки уже изменился")
