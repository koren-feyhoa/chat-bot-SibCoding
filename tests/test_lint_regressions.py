"""Regression checks for issues found while enabling Ruff."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import admin_cancel_callback
import bot
import pytest


@pytest.mark.parametrize(
    ("index", "total", "expected"),
    [
        (0, 1, [[bot.BTN_BACK]]),
        (0, 3, [[bot.BTN_NEXT], [bot.BTN_BACK]]),
        (1, 3, [[bot.BTN_PREV, bot.BTN_NEXT], [bot.BTN_BACK]]),
        (2, 3, [[bot.BTN_PREV], [bot.BTN_BACK]]),
    ],
)
def test_navigation_keyboard_boundaries(index, total, expected):
    keyboard = bot.get_booking_navigation_keyboard(index, total)
    assert [[button.text for button in row] for row in keyboard.keyboard] == expected


def test_pending_list_loads_once_and_keeps_legacy_status(monkeypatch):
    bookings = {"new": {"status": "pending"}, "old": {}, "done": {"status": "approved"}}
    loader = Mock(side_effect=lambda: monkeypatch.setattr(bot, "pending_bookings", bookings))
    monkeypatch.setattr(bot, "pending_bookings", None)
    monkeypatch.setattr(bot, "load_pending_bookings", loader)

    assert bot.get_pending_bookings_list() == ["new", "old"]
    assert bot.get_pending_bookings_list() == ["new", "old"]
    loader.assert_called_once_with()


@pytest.mark.parametrize(
    ("button", "start_index", "target_id"),
    [(bot.BTN_NEXT, 0, "second"), (bot.BTN_PREV, 1, "first")],
)
def test_reply_navigation_looks_up_booking_by_id(monkeypatch, button, start_index, target_id):
    bookings = {
        "first": {"status": "pending", "fullname": "Test First"},
        "second": {"status": "pending", "fullname": "Test Second"},
    }
    monkeypatch.setattr(bot, "pending_bookings", bookings)
    monkeypatch.setattr(bot, "is_admin", lambda user_id: True)
    update = SimpleNamespace(
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(id=123),
        message=SimpleNamespace(text=button, reply_text=AsyncMock()),
    )
    context = SimpleNamespace(user_data={"current_booking_index": start_index})

    asyncio.run(bot.handle_booking_navigation(update, context))

    assert bookings[target_id]["fullname"] in update.message.reply_text.call_args.args[0]


def test_admin_group_helper_accepts_existing_callers_parse_mode(monkeypatch):
    monkeypatch.setattr(bot, "get_admin_group_id", lambda: -100123)
    sender = AsyncMock()
    context = SimpleNamespace(bot=SimpleNamespace(send_message=sender))

    asyncio.run(bot.send_to_admin_group(context, "test", parse_mode="HTML"))

    sender.assert_awaited_once_with(
        chat_id=-100123, text="test", reply_markup=None, parse_mode="HTML"
    )


def test_cancel_callback_ignores_message_without_query():
    update = SimpleNamespace(callback_query=None)
    asyncio.run(admin_cancel_callback.admin_cancel_booking_callback(update, None))


def test_cancel_callback_rejects_missing_data():
    query = SimpleNamespace(data=None, answer=AsyncMock())
    update = SimpleNamespace(
        callback_query=query,
        effective_user=SimpleNamespace(id=123),
        effective_chat=SimpleNamespace(id=123),
    )

    asyncio.run(admin_cancel_callback.admin_cancel_booking_callback(update, None))

    query.answer.assert_awaited_once_with("Недоступно")
