"""Exercise the Telegram booking handler on a migrated QA database, with no external messages."""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "classroom_bot"))
import booking_store
import bot


async def check():
    user = SimpleNamespace(id=998321, username="qa_student")
    identity = int(datetime.now(timezone.utc).timestamp() * 1000000)
    update = SimpleNamespace(
        update_id=identity,
        effective_user=user,
        message=SimpleNamespace(text="Учебная встреча", reply_text=AsyncMock()),
    )
    fields = dict(
        step="description",
        fullname="Учебный клиент",
        date="2026-12-15",
        start_time="10:00",
        end_time="11:00",
    )
    context = SimpleNamespace(
        user_data=fields.copy(), bot=SimpleNamespace(send_message=AsyncMock())
    )
    bot.pending_bookings = {}
    with patch.object(bot.bot_utils, "is_time_available", return_value=True):
        for _ in range(2):
            context.user_data.update(fields)
            await bot.process_booking_input(update, context)
    assert update.message.reply_text.await_count == 2
    (key,) = bot.pending_bookings
    with booking_store.connect() as conn:
        row = conn.execute(
            """SELECT count(*),min(b.status::text) FROM bookings b
                     JOIN booking_notifications n ON n.booking_id=b.id WHERE b.id=%s""",
            (key,),
        ).fetchone()
        assert row == (1, "pending"), row
    saved = booking_store.load()[key]
    assert (saved["date"], saved["start_time"], saved["description"]) == (
        "15.12.2026",
        "10:00",
        "Учебная встреча",
    )
    print(
        "PASS: Telegram handler; same update processed twice; one pending booking and one notification; reload OK."
    )


if __name__ == "__main__":
    asyncio.run(check())
