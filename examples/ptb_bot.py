"""python-telegram-bot 21+: /tasks with buttons and the «Check» button.

pip install boostly-sdk python-telegram-bot
Run: BOT_TOKEN=... BOOSTLY_API_KEY=... python examples/ptb_bot.py
"""

from __future__ import annotations

import os

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

import boostly


def get_client(context: ContextTypes.DEFAULT_TYPE) -> boostly.AsyncBoostly:
    return context.bot_data["boostly"]  # type: ignore[no-any-return]


async def tasks(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if user is None or update.effective_message is None:
        return
    page = await get_client(context).tasks(user.id, language_code=user.language_code)
    if not page.tasks:
        await update.effective_message.reply_text("No tasks right now.")
        return
    rows = []
    for task in page.tasks:
        rows.append([InlineKeyboardButton(task.title or "Open", url=task.url)])
        rows.append([InlineKeyboardButton("✅ Check", callback_data=f"check:{task.id}")])
    await update.effective_message.reply_text("Your tasks:", reply_markup=InlineKeyboardMarkup(rows))


async def check(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query is None or query.data is None:
        return
    try:
        result = await get_client(context).check(query.from_user.id, query.data.removeprefix("check:"))
    except boostly.BoostlyError:
        await query.answer("Could not check now, try again later.", show_alert=True)
        return
    rewarded = context.user_data.setdefault("rewarded", set()) if context.user_data is not None else set()
    if result.rewardable and result.id not in rewarded:
        rewarded.add(result.id)
        await query.answer("Done! Reward added.", show_alert=True)
    else:
        await query.answer("Already rewarded." if result.rewardable else "Not done yet.", show_alert=True)


async def post_init(app: Application) -> None:
    app.bot_data["boostly"] = boostly.AsyncBoostly()


async def post_shutdown(app: Application) -> None:
    await app.bot_data["boostly"].close()


def build_application(token: str) -> Application:
    app = Application.builder().token(token).post_init(post_init).post_shutdown(post_shutdown).build()
    app.add_handler(CommandHandler("tasks", tasks))
    app.add_handler(CallbackQueryHandler(check, pattern=r"^check:"))
    return app


if __name__ == "__main__":
    build_application(os.environ["BOT_TOKEN"]).run_polling()
