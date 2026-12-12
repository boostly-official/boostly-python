"""aiogram 3: tasks with buttons, the «Check» button, and the mandatory subscription (ОП) before every answer.

pip install boostly-sdk aiogram
Run: BOT_TOKEN=... BOOSTLY_API_KEY=... python examples/aiogram_bot.py
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Set, Tuple

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import boostly

client = boostly.AsyncBoostly()  # one client for the whole bot: connections are reused
rewarded: Set[Tuple[int, str]] = set()  # use your database in production


def tasks_keyboard(page: boostly.TaskList) -> InlineKeyboardMarkup:
    rows = []
    for task in page.tasks:
        rows.append([InlineKeyboardButton(text=task.title or "Open", url=task.url)])
        rows.append([InlineKeyboardButton(text="✅ Check", callback_data=f"check:{task.id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def gate_keyboard(gate: boostly.GateResult) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=t.title or "Subscribe", url=t.url)] for t in gate.tasks]
    rows.append([InlineKeyboardButton(text="✅ Check", callback_data="gate")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class GateMiddleware(BaseMiddleware):
    """Asks Boostly before each private message. If Boostly cannot answer, the user is let through."""

    async def __call__(self, handler: Any, event: Message, data: dict) -> Any:
        user = event.from_user
        if user is None or event.chat.type != "private":
            return await handler(event, data)
        gate = await client.gate(
            user.id,
            language_code=user.language_code,
            first_name=user.first_name,
            username=user.username,
            is_premium=user.is_premium,
        )
        if gate.access:
            return await handler(event, data)
        if gate.sent_by == "flyer" and not gate.tasks:
            return None  # Flyer has already sent its channels to the user through your bot: send nothing
        await event.answer(gate.text or "Subscribe to continue", reply_markup=gate_keyboard(gate))
        return None


async def cmd_tasks(message: Message) -> None:
    user = message.from_user
    assert user is not None
    page = await client.tasks(user.id, language_code=user.language_code, is_premium=user.is_premium)
    if not page.tasks:
        await message.answer("No tasks right now, come back later.")
        return
    await message.answer("Complete a task and press «Check»:", reply_markup=tasks_keyboard(page))


async def on_check(callback: CallbackQuery) -> None:
    task_id = (callback.data or "").removeprefix("check:")
    try:
        result = await client.check(callback.from_user.id, task_id)
    except boostly.BoostlyError:
        await callback.answer("Could not check now, try again in a minute.", show_alert=True)
        return
    key = (callback.from_user.id, result.id)
    if result.rewardable and key not in rewarded:
        rewarded.add(key)
        await callback.answer("Done! Reward added.", show_alert=True)
    elif result.rewardable:
        await callback.answer("Already rewarded.")
    else:
        await callback.answer("Not done yet.", show_alert=True)


async def on_gate_check(callback: CallbackQuery) -> None:
    user = callback.from_user
    gate = await client.gate_check(user.id)
    if gate.code == "gate_first":  # the sponsor list changed: ask for it again and show the new one
        gate = await client.gate(user.id, language_code=user.language_code, is_premium=user.is_premium)
        if not gate.access and gate.tasks and callback.message is not None:
            await callback.message.answer(gate.text or "Subscribe to continue", reply_markup=gate_keyboard(gate))
    await callback.answer("Thank you!" if gate.access else "Subscribe to all channels first.", show_alert=True)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    dp.message.middleware(GateMiddleware())
    dp.message.register(cmd_tasks, Command("tasks"))
    dp.callback_query.register(on_check, F.data.startswith("check:"))
    dp.callback_query.register(on_gate_check, F.data == "gate")
    return dp


async def main() -> None:
    bot = Bot(os.environ["BOT_TOKEN"])
    try:
        await build_dispatcher().start_polling(bot)
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
