"""aiogram 3: tasks with buttons, the «Check» button, and the mandatory subscription (ОП) before every answer.

pip install boostly-sdk aiogram
Run: BOT_TOKEN=... BOOSTLY_API_KEY=... python examples/aiogram_bot.py
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Set, Tuple

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import boostly

client: boostly.AsyncBoostly  # initialized at startup, reused for the whole bot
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
    try:
        page = await client.tasks(
            user.id,
            language_code=user.language_code,
            first_name=user.first_name,
            username=user.username,
            is_premium=user.is_premium,
        )
    except boostly.BoostlyError:
        await message.answer("Could not load tasks, try again later.")
        return
    if not page.tasks:
        await message.answer("No tasks right now, come back later.")
        return
    title = "Complete the first task:" if page.onboarding_required else "Complete a task and press «Check»:"
    await message.answer(title, reply_markup=tasks_keyboard(page))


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
    elif result.refresh_tasks:
        await callback.answer("Task list changed. Request /tasks again.", show_alert=True)
    elif result.code == "open_required":
        await callback.answer("Open the task using its button first.", show_alert=True)
    elif result.status == "pending":
        await callback.answer("Verification pending. Try again later.", show_alert=True)
    elif result.status == "verification_error":
        await callback.answer("Could not verify now. Try again later.", show_alert=True)
    else:
        await callback.answer("Not done yet.", show_alert=True)


async def on_gate_check(callback: CallbackQuery) -> None:
    user = callback.from_user
    try:
        gate = await client.gate_check(user.id)
        if gate.code == "gate_first":
            gate = await client.gate(
                user.id,
                language_code=user.language_code,
                first_name=user.first_name,
                username=user.username,
                is_premium=user.is_premium,
            )
    except boostly.BoostlyError:
        await callback.answer("Could not check now, try again later.", show_alert=True)
        return
    message = getattr(callback, "message", None)
    if isinstance(message, Message):
        keyboard = gate_keyboard(gate) if not gate.access and gate.tasks else None
        try:
            await message.edit_reply_markup(reply_markup=keyboard)
        except TelegramBadRequest as error:
            if "message is not modified" not in str(error).lower():
                raise
    elif message is not None and not gate.access and gate.tasks:
        await message.answer(gate.text or "Subscribe to continue", reply_markup=gate_keyboard(gate))
    await callback.answer("Thank you!" if gate.access else "Subscribe to all channels first.", show_alert=True)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    dp.message.middleware(GateMiddleware())
    dp.message.register(cmd_tasks, Command("tasks"))
    dp.callback_query.register(on_check, F.data.startswith("check:"))
    dp.callback_query.register(on_gate_check, F.data == "gate")
    return dp


async def main() -> None:
    global client
    async with boostly.AsyncBoostly() as client:
        bot = Bot(os.environ["BOT_TOKEN"])
        await build_dispatcher().start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
